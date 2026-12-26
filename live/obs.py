"""Switching OBS scenes when a battle starts and ends.

Jack, 9 Dec 2026: the facecam is bigger between battles, so each has its own OBS scene.

Talks to OBS's built-in WebSocket server (OBS 28+, protocol v5: Tools → WebSocket Server Settings). It asks
OBS to change the program scene and to list scenes, and (dashboard "Add missing sources") adds the overlay's
browser sources a scene lacks. It never moves or deletes a source, and never touches recording or streaming.
The password comes from ``.env`` (``OBS_WEBSOCKET_PASSWORD``), never from the repo or the settings file.

Protocol (github.com/obsproject/obs-websocket, docs/generated/protocol.md):
  server → Hello (op 0, with ``authentication: {challenge, salt}`` when a password is set)
  client → Identify (op 1, ``rpcVersion: 1``, the auth string, no event subscriptions)
  server → Identified (op 2); then Request (op 6) / RequestResponse (op 7)

A failed switch never stops the app or the game: the status says what went wrong and the next switch
tries again on a fresh connection.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from collections.abc import Callable
from urllib.parse import unquote

from chaos.chat import auth_string

DEFAULT_PORT = 4455
TIMEOUT = 5.0
OLD_SCREEN = "old-screen:"            # stands in for the address of one of OLD_FILES
STAGE_WIDTH = 2560                   # the overlay canvas the source boxes are drawn on
# browser sources we add: see-through, sound through OBS (chaos sounds), reloaded when shown
BROWSER_CSS = "body { background-color: rgba(0, 0, 0, 0); margin: 0px auto; overflow: hidden; }"
# pages the sources replace (the ship spin plays in the ship card now)
OLD_PAGES = ("/overlay", "/intermission", "/el/spin")
# the same for the Screens tab: the files Jack had in OBS before (26 Dec)
OLD_FILES = ("starting-soon-timer.html", "starting soon.html", "be right back.html", "stream ending.html")


class ObsError(RuntimeError):
    pass


class ObsConnection:
    """One identified connection. Not thread-safe: only the worker uses it."""

    def __init__(self, host: str, port: int, password: str):
        from websockets.sync.client import connect

        try:
            self._cm = connect(f"ws://{host}:{port}", open_timeout=TIMEOUT, close_timeout=1,
                               subprotocols=["obswebsocket.json"])
            self.ws = self._cm.__enter__()            # websockets wants the context manager entered
        except OSError:
            raise ObsError(f"OBS isn't reachable on {host}:{port} (is OBS open, with the WebSocket "
                           f"server on?)") from None
        except Exception as exc:
            raise ObsError(f"couldn't connect to OBS on {host}:{port}: {exc}") from None
        self._n = 0
        try:
            self._identify(password)
        except Exception:
            self.close()
            raise

    def _recv(self, timeout: float = TIMEOUT) -> dict:
        try:
            msg = json.loads(self.ws.recv(timeout=timeout))
        except TimeoutError:
            raise ObsError("OBS didn't answer") from None
        except Exception as exc:
            code = getattr(getattr(exc, "rcvd", None), "code", None)
            if code == 4009:
                raise ObsError("OBS refused the password (OBS_WEBSOCKET_PASSWORD in .env)") from None
            raise ObsError(f"OBS closed the connection: {exc}") from None
        if not isinstance(msg, dict):
            raise ObsError("OBS sent something unexpected")
        return msg

    def _identify(self, password: str) -> None:
        hello = self._recv()
        if hello.get("op") != 0:
            raise ObsError("OBS didn't say hello (is this the OBS WebSocket port?)")
        ident: dict = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = (hello.get("d") or {}).get("authentication")
        if auth:
            if not password:
                raise ObsError("OBS wants a password: set OBS_WEBSOCKET_PASSWORD in .env")
            ident["authentication"] = auth_string(password, auth["salt"], auth["challenge"])
        self.ws.send(json.dumps({"op": 1, "d": ident}))
        while True:
            msg = self._recv()
            if msg.get("op") == 2:
                return

    def request(self, kind: str, data: dict | None = None) -> dict:
        self._n += 1
        rid = f"live-{self._n}"
        body = {"requestType": kind, "requestId": rid}
        if data:
            body["requestData"] = data
        try:
            self.ws.send(json.dumps({"op": 6, "d": body}))
        except Exception as exc:
            raise ObsError(f"OBS connection lost: {exc}") from None
        deadline = time.monotonic() + TIMEOUT
        while True:
            msg = self._recv(max(0.1, deadline - time.monotonic()))
            d = msg.get("d") or {}
            if msg.get("op") == 7 and d.get("requestId") == rid:
                status = d.get("requestStatus") or {}
                if not status.get("result"):
                    raise ObsError(status.get("comment") or f"OBS refused {kind} (code {status.get('code')})")
                return d.get("responseData") or {}

    def close(self) -> None:
        try:
            self._cm.__exit__(None, None, None)
        except Exception:
            pass


def scene_names(response: dict) -> list[str]:
    """GetSceneList lists scenes bottom-up; the dashboard shows them in OBS's order (top first)."""
    scenes = response.get("scenes") or []
    ordered = sorted(scenes, key=lambda s: -int(s.get("sceneIndex", 0)))
    return [str(s.get("sceneName")) for s in ordered if s.get("sceneName")]


def old_file(settings: dict) -> bool:
    """Is this browser source one of the old screen files, added as a local file or by address?"""
    path = str(settings.get("local_file") or "") if settings.get("is_local_file") else ""
    url = str(settings.get("url") or "")
    if not path and url.lower().startswith("file:"):
        path = unquote(url.split("?", 1)[0])
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower() in OLD_FILES


def ours(url: str, app_port: int) -> bool:
    """Is this browser source one of the app's pages (on this machine, on the app's port)?"""
    rest = url.split("://", 1)[-1].split("/", 1)[0].lower()
    host, _, port = rest.partition(":")
    return host in ("localhost", "127.0.0.1", "[::1]") and port == str(app_port)


class ObsSwitcher(threading.Thread):
    """Changes OBS's program scene in the background. ``switch`` never blocks the main loop; only the
    newest waiting scene is sent (a quick start-then-cancel ends on the right scene)."""

    def __init__(self, password: str = "", on_status: Callable[[dict], None] = lambda s: None,
                 connection: Callable[[str, int, str], ObsConnection] = ObsConnection):
        super().__init__(name="live-obs", daemon=True)
        self.password, self.on_status, self._connect = password, on_status, connection
        self.host, self.port = "localhost", DEFAULT_PORT
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._conn: ObsConnection | None = None
        self._stop = threading.Event()
        self.status: dict = {"state": "idle", "scene": None, "error": None}

    def configure(self, host: str, port: int) -> None:
        if (host, port) != (self.host, self.port):
            self._jobs.put(("config", (host, port)))

    def switch(self, scene: str) -> None:
        if scene:
            self._jobs.put(("scene", scene))

    def refresh_pages(self, app_port: int, battle_scene: str = "") -> None:
        """App started: refresh every browser source showing one of our pages, as OBS's own Refresh
        button does. When given the battle scene, add its missing viewer chat source to an
        existing split layout. Quiet if OBS isn't running."""
        self._jobs.put(("refresh", (app_port, battle_scene)))

    def scenes(self, timeout: float = TIMEOUT + 2) -> dict:
        """Ask OBS for its scenes (dashboard "Check OBS"). Blocks the caller, not the main loop."""
        return self._ask("list", None, timeout)

    def add_sources(self, scene: str, which: str, base: str, title: str = "wows",
                    timeout: float = TIMEOUT * 6 + 2) -> dict:
        """Add the overlay sources ``scene`` lacks (live/layout.py, ``which``: battle | between) at
        ``title``'s default boxes, scaled to OBS's canvas, and hide the old whole-screen page in it.
        Returns ``{added: [names], hidden: [names]}``. Blocks the caller, not the main loop."""
        return self._ask("add", (scene, which, base, title), timeout)

    def _ask(self, kind: str, data, timeout: float):
        box: dict = {}
        done = threading.Event()
        self._jobs.put((kind, (data, box, done)))
        if not done.wait(timeout):
            raise TimeoutError("OBS didn't answer in time")
        if "error" in box:
            raise ValueError(box["error"])
        return box["reply"]

    def _scene_pages(self, scene: str) -> list[tuple[dict, str]]:
        """The scene's items, each with the page it shows ("" if it isn't a browser source)."""
        try:
            items = self._do("GetSceneItemList", {"sceneName": scene}).get("sceneItems") or []
        except ObsError:
            raise ObsError(f"There's no scene called “{scene}” in OBS") from None
        out = []
        for item in items:
            url = ""
            if item.get("inputKind") == "browser_source":
                got = self._do("GetInputSettings", {"inputName": item["sourceName"]})
                settings = got.get("inputSettings") or {}
                url = OLD_SCREEN if old_file(settings) else str(settings.get("url") or "")
            out.append((item, url))
        return out

    def _add(self, scene: str, which: str, base: str, title: str = "wows", *,
             chat_only: bool = False) -> dict:
        from live.layout import obs_plan, page_path
        from live.screens import SCREENS

        video = self._do("GetVideoSettings")
        k = float(video.get("baseWidth") or STAGE_WIDTH) / STAGE_WIDTH
        items = self._scene_pages(scene)
        # Only upgrade an existing split battle layout on startup. Leave custom scenes,
        # hidden sources and the old full-screen /overlay (which includes chat) alone.
        if chat_only:
            widget_urls = {host + "/el/widget" for host in (base, base.replace("localhost", "127.0.0.1"))}
            urls = {url for _, url in items if url}
            if urls.isdisjoint(widget_urls) or {page_path(u) for u in urls} & {"/overlay", "/el/battle-chat"}:
                return {"added": [], "hidden": []}
        names = {str(i.get("inputName")) for i in self._do("GetInputList").get("inputs") or []}
        added, hidden = [], []
        for src in obs_plan(which, [url for _, url in items], base, title):
            label, box = src["label"], src["box"]
            if chat_only and (src["name"] != "battle-chat" or label in names):
                continue
            if label in names:                    # already in OBS under that name: show it here too
                sid = self._do("CreateSceneItem", {"sceneName": scene, "sourceName": label})["sceneItemId"]
            else:
                sid = self._do("CreateInput", {
                    "sceneName": scene, "inputName": label, "inputKind": "browser_source",
                    "inputSettings": {"url": src["url"], "width": box["w"], "height": box["h"],
                                      "css": BROWSER_CSS, "reroute_audio": True},
                    "sceneItemEnabled": True})["sceneItemId"]
                names.add(label)
            self._do("SetSceneItemTransform", {"sceneName": scene, "sceneItemId": sid, "sceneItemTransform": {
                "positionX": round(box["x"] * k, 1), "positionY": round(box["y"] * k, 1),
                "scaleX": k, "scaleY": k, "alignment": 5, "rotation": 0, "boundsType": "OBS_BOUNDS_NONE"}})
            if src["name"] == "background" or which in SCREENS:      # under everything else in the scene
                self._do("SetSceneItemIndex", {"sceneName": scene, "sceneItemId": sid, "sceneItemIndex": 0})
            if src["name"] == "battle-chat":
                # Keep chat underneath existing chaos and cover sources.
                above = [item["sceneItemIndex"] for item, url in items if "sceneItemIndex" in item
                         and page_path(url) in ("/chaos/overlay", "/masks")]
                if above:
                    self._do("SetSceneItemIndex", {"sceneName": scene, "sceneItemId": sid,
                                                   "sceneItemIndex": min(above)})
            added.append(label)
        if chat_only:
            return {"added": added, "hidden": []}
        for item, url in items:
            old = url == OLD_SCREEN if which in SCREENS else page_path(url) in OLD_PAGES
            if url and old and item.get("sceneItemEnabled", True):
                self._do("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item["sceneItemId"],
                                                 "sceneItemEnabled": False})
                hidden.append(str(item["sourceName"]))
        return {"added": added, "hidden": hidden}

    def _refresh(self, app_port: int) -> list[str]:
        inputs = self._do("GetInputList", {"inputKind": "browser_source"}).get("inputs") or []
        done = []
        for i in inputs:
            name = str(i.get("inputName"))
            url = str((self._do("GetInputSettings", {"inputName": name}).get("inputSettings") or {})
                      .get("url") or "")
            if ours(url, app_port):
                self._do("PressInputPropertiesButton", {"inputName": name, "propertyName": "refreshnocache"})
                done.append(name)
        return done

    def stop(self) -> None:
        self._stop.set()
        self._jobs.put(("stop", None))

    # -- the worker ----------------------------------------------------------------------------
    def _report(self, **status) -> None:
        self.status = {**self.status, **status, "at": time.time()}
        try:
            self.on_status(dict(self.status))
        except Exception:
            pass

    def _drop(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _do(self, kind: str, data: dict | None = None) -> dict:
        """One request, on a fresh connection if the old one went away (one retry)."""
        for attempt in (1, 2):
            if self._conn is None:
                self._conn = self._connect(self.host, self.port, self.password)
            try:
                return self._conn.request(kind, data)
            except ObsError as exc:
                self._drop()
                if attempt == 2 or not ("lost" in str(exc) or "closed" in str(exc)):
                    raise
        raise ObsError("unreachable")                     # pragma: no cover

    def run(self) -> None:
        while not self._stop.is_set():
            kind, data = self._jobs.get()
            if kind == "stop":
                break
            if kind == "config":
                self.host, self.port = data
                self._drop()
                continue
            if kind == "scene":
                latest = data
                pending = []
                while True:                               # only the newest scene matters
                    try:
                        nxt = self._jobs.get_nowait()
                    except queue.Empty:
                        break
                    if nxt[0] == "scene":
                        latest = nxt[1]
                    else:
                        pending.append(nxt)
                for job in pending:
                    self._jobs.put(job)
                try:
                    self._do("SetCurrentProgramScene", {"sceneName": latest})
                    self._report(state="ok", scene=latest, error=None)
                except Exception as exc:
                    self._drop()
                    self._report(state="error", error=f"Couldn't switch to {latest!r}: {exc}")
            elif kind == "refresh":
                port, scene = data
                try:
                    self._refresh(port)
                except Exception:
                    self._drop()                          # OBS closed or no password yet: nothing to do
                    continue
                if scene:
                    try:
                        self._add(scene, "battle", f"http://localhost:{port}", chat_only=True)
                    except Exception as exc:
                        self._report(state="error", error=f"Couldn't add battle chat: {exc}")
            elif kind in ("list", "add"):
                args, box, done = data
                try:
                    if kind == "list":
                        reply = self._do("GetSceneList")
                        box["reply"] = {"scenes": scene_names(reply),
                                        "current": reply.get("currentProgramSceneName")}
                    else:
                        box["reply"] = self._add(*args)
                    self._report(state="ok", error=None)
                except Exception as exc:
                    self._drop()
                    box["error"] = str(exc)
                    self._report(state="error", error=str(exc))
                done.set()
        self._drop()
