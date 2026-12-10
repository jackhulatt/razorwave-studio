"""Switching OBS scenes when a battle starts and ends.

Jack, 9 Dec 2026: the facecam is bigger between battles, so each has its own OBS scene.

Talks to OBS's built-in WebSocket server (OBS 28+, protocol v5: Tools → WebSocket Server Settings). It only
asks OBS to change the program scene and to list scenes; it never touches sources, recording or streaming.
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

from chaos.chat import auth_string

DEFAULT_PORT = 4455
TIMEOUT = 5.0
STAGE_WIDTH = 2560                   # the overlay canvas the layout boxes are drawn on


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

    def scenes(self, timeout: float = TIMEOUT + 2) -> dict:
        """Ask OBS for its scenes (dashboard "Check OBS"). Blocks the caller, not the main loop."""
        return self._ask("list", None, timeout)

    def place(self, scene: str, items: list[dict], timeout: float = TIMEOUT * 3 + 2) -> list[str]:
        """Move and size sources in ``scene`` (/preview "Move OBS sources"). Each item is
        ``{source, box: [x, y, w, h] on the 2560x1440 stage, show, crop}``; the boxes are scaled to
        OBS's own canvas. Returns the sources moved. Blocks the caller, not the main loop."""
        return self._ask("place", (scene, items), timeout)

    def _ask(self, kind: str, data, timeout: float):
        box: dict = {}
        done = threading.Event()
        self._jobs.put((kind, (data, box, done)))
        if not done.wait(timeout):
            raise TimeoutError("OBS didn't answer in time")
        if "error" in box:
            raise ValueError(box["error"])
        return box["reply"]

    def _place(self, scene: str, items: list[dict]) -> list[str]:
        video = self._do("GetVideoSettings")
        k = float(video.get("baseWidth") or STAGE_WIDTH) / STAGE_WIDTH
        done = []
        for item in items:
            source = item["source"]
            try:
                found = self._do("GetSceneItemId", {"sceneName": scene, "sourceName": source})
            except ObsError:
                raise ObsError(f"There's no source called “{source}” in the scene “{scene}”") from None
            sid = found["sceneItemId"]
            x, y, w, h = (round(v * k, 1) for v in item["box"])
            self._do("SetSceneItemTransform", {"sceneName": scene, "sceneItemId": sid, "sceneItemTransform": {
                "positionX": x, "positionY": y, "alignment": 5, "rotation": 0,
                "boundsType": "OBS_BOUNDS_SCALE_OUTER" if item.get("crop") else "OBS_BOUNDS_SCALE_INNER",
                "boundsAlignment": 0, "boundsWidth": w, "boundsHeight": h,
                "cropToBounds": bool(item.get("crop"))}})
            self._do("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": sid,
                                             "sceneItemEnabled": bool(item.get("show", True))})
            done.append(source)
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
            elif kind in ("list", "place"):
                args, box, done = data
                try:
                    if kind == "list":
                        reply = self._do("GetSceneList")
                        box["reply"] = {"scenes": scene_names(reply),
                                        "current": reply.get("currentProgramSceneName")}
                    else:
                        box["reply"] = self._place(*args)
                    self._report(state="ok", error=None)
                except Exception as exc:
                    self._drop()
                    box["error"] = str(exc)
                    self._report(state="error", error=str(exc))
                done.set()
        self._drop()
