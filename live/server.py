"""The live app's local server (127.0.0.1:8765). Standard library only.

Pages
  /                 dashboard (second monitor; also works as an OBS dock)
  /el/<name>        OBS: one overlay element per browser source, sized and placed in OBS (live/layout.py)
  /screen/<name>    OBS: Starting soon, Be right back or Stream ending, full screen (live/screens.py)
  /overlay          every in-battle element at its default box, whole screen (preview; older setups)
  /intermission     the same between battles
  /masks            OBS: chaos cover mirror (only needed with Game Capture)
  /preview          the overlay and intermission over a game screenshot, with fake data
  /spin /card /banner   the ship selector's OBS sources, as before
  /control  → /#effects      /selector → /#ships      (old bookmarks keep working)

The chaos and selector pages are served unchanged with one script added (live/web/bus.js), which
points their live feed at the shared /feed and their buttons at /api/chaos/… or /api/selector/….

Data
  /feed             one WebSocket (or SSE) connection carrying every module (live/feed.py);
                    ?m=chaos,live limits it
  /chaos/state /selector/state /live/state /live/sessions
  /preview/scenarios /preview/scenario?id= /preview/simulate /preview/backgrounds /preview/bg/<file>
  POST /api/chaos/<cmd>  /api/chaos/settings  /api/selector/<cmd>  /api/live/<cmd>
       (need an X-Live, X-Chaos or X-Selector header set to 1: other websites can't send one
        cross-origin without a CORS preflight this server never answers)
"""

from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from streamui.static import shared_file

from . import preview
from .feed import feed_stream, feed_websocket
from .screens import SCREENS

WEB_DIR = Path(__file__).parent / "web"
ROOT = Path(__file__).resolve().parent.parent
CHAOS_WEB = ROOT / "chaos" / "web"
SELECTOR_WEB = ROOT / "selector" / "web"
PREVIEW_DIR = Path("data") / "live" / "preview"
MAX_BODY = 65536

PAGES = {"/": "dashboard.html", "/overlay": "scene.html", "/intermission": "scene.html",
         "/preview": "preview.html"}
# Old pages, served with the bus script added: path → (file, module)
WRAPPED = {
    "/masks": (CHAOS_WEB / "masks.html", "chaos"),
    "/chaos/overlay": (CHAOS_WEB / "overlay.html", "chaos"),
    "/chaos/control": (CHAOS_WEB / "control.html", "chaos"),
    "/spin": (SELECTOR_WEB / "spin.html", "selector"),
    "/card": (SELECTOR_WEB / "card.html", "selector"),
    "/banner": (SELECTOR_WEB / "banner.html", "selector"),
    "/selector/control": (SELECTOR_WEB / "control.html", "selector"),
}
REDIRECTS = {"/control": "/#effects", "/selector": "/#ships"}
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".svg": "image/svg+xml"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
POST_HEADERS = ("X-Live", "X-Chaos", "X-Selector")


# Control pages shown inside the dashboard get its quiet look on top of their own (after their styles)
QUIET = {"/chaos/control", "/selector/control"}
# The chaos display gets the stream's look: fonts and colours before its own styles, Nightfall's after them
LOOK_FIRST = """<link rel="stylesheet" href="/flat.css">
<link rel="stylesheet" href="/live/web/look.css">
<script src="/live/web/look.js"></script>"""
LOOK_LAST = """<link rel="stylesheet" href="/live/web/chaos.css">
<script src="/live/web/chaos.js"></script>"""


def wrap_page(path: Path, module: str, quiet: bool = False, look: bool = False) -> bytes:
    """An existing page with the bus script added at the top of <head>, so it runs first. At the end of
    <head>, so it wins: the quiet stylesheet for the dashboard's control pages, or the stream's look."""
    text = path.read_text(encoding="utf-8")
    tag = f'<script src="/live/web/bus.js" data-feed="{module}"></script>'
    if look:
        tag += "\n" + LOOK_FIRST
    if "<head>" in text:
        text = text.replace("<head>", "<head>\n" + tag, 1)
    else:
        text = tag + text
    if quiet and "</head>" in text:
        text = text.replace("</head>", '<link rel="stylesheet" href="/live/web/embed.css">\n</head>', 1)
    if look:
        text = text.replace("</head>", f"{LOOK_LAST}\n</head>", 1)
    return text.encode("utf-8")


def auth_page(ok: bool, message: str) -> bytes:
    title = "Signed in" if ok else "Not signed in"
    return f"""<!doctype html><meta charset="utf-8"><title>Wargaming sign-in</title>
<link rel="stylesheet" href="/flat.css">
<body style="background:var(--paper);color:var(--ink);font:16px var(--sans);padding:40px">
<h1 style="font:40px var(--display)">{title}</h1>
<p>{html.escape(message)}</p><p><a href="/#ships">Back to the dashboard</a></p>
</body>""".encode()


def make_handler(app, preview_dir: Path = PREVIEW_DIR):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False,
                  headers: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, code: int = 200) -> None:
            self._send(code, json.dumps(data, default=str).encode(), "application/json")

        def do_GET(self):
            path, _, query = self.path.partition("?")
            q = {k: v[-1] for k, v in parse_qs(query).items()}
            if path in PAGES:
                self._send(200, (WEB_DIR / PAGES[path]).read_bytes(), "text/html; charset=utf-8")
            elif path in WRAPPED:
                file, module = WRAPPED[path]
                page = wrap_page(file, module, path in QUIET, look=path == "/chaos/overlay")
                self._send(200, page, "text/html; charset=utf-8")
            elif path.startswith("/el/"):
                self._send(200, (WEB_DIR / "element.html").read_bytes(), "text/html; charset=utf-8")
            elif path.startswith("/screen/") and path.removeprefix("/screen/") in SCREENS:
                self._send(200, (WEB_DIR / "screen.html").read_bytes(), "text/html; charset=utf-8")
            elif path in REDIRECTS:
                self._send(302, b"", "text/plain", headers={"Location": REDIRECTS[path]})
            elif path == "/feed":
                mods = set(q["m"].split(",")) if q.get("m") else None
                if self.headers.get("Upgrade", "").lower() == "websocket":
                    feed_websocket(self, app.feed, mods)
                else:
                    feed_stream(self, app.feed, mods)
            elif path in ("/chaos/state", "/selector/state", "/live/state"):
                self._json(app.feed.state(path.split("/")[1]))
            elif path == "/live/ping":                   # a page asking whether the app is back
                self._send(204, b"", "text/plain")
            elif path.startswith("/live/voice/"):        # what the alert showing says, never saved
                said = app.alerts.said
                if said and path == f"/live/voice/{said[0]}.wav":
                    self._send(200, said[1], "audio/wav")
                else:
                    self._send(404, b"not found", "text/plain")
            elif path == "/live/sessions":
                self._json(app.session_list())
            elif path == "/live/grind-tanks":
                self._json(app.grind_tanks())
            elif path.startswith("/live/tank-picture/"):
                self._tank_picture(path.removeprefix("/live/tank-picture/").removesuffix(".png"))
            elif path.startswith("/live/web/"):
                self._static(WEB_DIR, path[len("/live/web/"):], STATIC_TYPES)
            elif path == "/auth/login":
                app.signing_in = app.title_id            # the answer goes to this game's account
                sel = app.selector.app
                try:
                    if sel is None:
                        raise ValueError(f"The {app.title.words['vehicle']} spin isn't running")
                    self._send(302, b"", "text/plain", headers={"Location": sel.login_url()})
                except ValueError as exc:
                    self._send(400, auth_page(False, str(exc)), "text/html; charset=utf-8")
            elif path == "/auth/callback":
                sel = app.selectors[app.signing_in or app.title_id].app
                ok, message = (False, "The spin isn't running") if sel is None \
                    else sel.auth_callback(query)
                self._send(200 if ok else 400, auth_page(ok, message), "text/html; charset=utf-8")
            elif path == "/preview/scenarios":
                self._json(preview.scenario_list())
            elif path == "/preview/scenario":
                try:
                    self._json(preview.scenario(q.get("id", "fresh"), app.profile, app.content))
                except KeyError:
                    self._json({"ok": False, "error": "unknown scenario"}, 404)
            elif path == "/preview/simulate":
                self._json(preview.simulate(app.profile, app.content, battles=int(q.get("battles", 10))))
            elif path == "/preview/backgrounds":
                self._json(preview.backgrounds(preview_dir))
            elif path.startswith("/preview/bg/"):
                self._static(preview_dir, path[len("/preview/bg/"):], IMAGE_TYPES)
            elif (shared := shared_file(path)) is not None:
                body, ctype, cache = shared
                self._send(200, body, ctype, cache=cache)
            else:
                self._send(404, b"not found", "text/plain")

        def _static(self, base: Path, name: str, types: dict[str, str]) -> None:
            file = base / Path(name).name           # by file name only: no climbing out of the folder
            if file.suffix.lower() in types and file.is_file():
                self._send(200, file.read_bytes(), types[file.suffix.lower()])
            else:
                self._send(404, b"not found", "text/plain")

        def _tank_picture(self, tank_id: str):
            """The game's own large picture, or Wargaming's small public one if it can't be read."""
            tank = app.vehicles.rows.get(int(tank_id)) if tank_id.isdecimal() else None
            if tank is None:
                self._send(404, b"not found", "text/plain")
            elif body := app.tank_pictures.get(tank["tag"]):
                self._send(200, body, "image/png")
            elif icon := (tank.get("images") or {}).get("big_icon"):
                icon = icon.replace("http://", "https://", 1)
                self._send(302, b"", "text/plain", headers={"Location": icon})
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if not any(self.headers.get(h) == "1" for h in POST_HEADERS):
                self._send(403, b"forbidden", "text/plain")
                return
            path = self.path.split("?", 1)[0]
            parts = path.split("/")                 # ["", "api", module, cmd...]
            if len(parts) < 4 or parts[1] != "api" or not parts[3]:
                self._send(404, b"not found", "text/plain")
                return
            module, cmd = parts[2], "/".join(parts[3:])
            try:
                length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
                raw = self.rfile.read(length) if length else b""
                payload = json.loads(raw) if raw.strip() else {}
                if not isinstance(payload, dict):
                    raise ValueError("Expected a JSON object")
                if module == "chaos":
                    if cmd == "settings":
                        app.chaos_settings(payload)
                    else:
                        app.chaos_command(cmd)
                    reply = {}
                elif module == "selector":
                    reply = app.selector_command(cmd, payload)
                elif module == "live" and cmd == "microphone":
                    if app.headless or app.engine.dry_run:
                        raise ValueError("Microphone controls are off in dry runs.")
                    reply = app.microphone.change(payload.get("action"), payload.get("preset", "studio"))
                elif module == "live" and cmd == "voice_try":
                    reply = app.try_voice(payload)        # waits on the voice, not on the main loop
                elif module == "live" and cmd == "obs_scenes":
                    reply = app.obs_scenes()              # waits on OBS, not on the main loop
                elif module == "live" and cmd == "obs_sources":
                    reply = app.obs_sources(payload)       # the same
                elif module == "live":
                    reply = app.call(cmd, payload)
                else:
                    self._send(404, b"not found", "text/plain")
                    return
            except TimeoutError as exc:
                self._json({"ok": False, "error": str(exc)}, 503)
                return
            except (ValueError, TypeError, LookupError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
                return
            self._json({"ok": True, **(reply or {})})

    return Handler


def start_server(app, port: int = 8765, preview_dir: Path = PREVIEW_DIR) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, preview_dir))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="live-server", daemon=True).start()
    return server
