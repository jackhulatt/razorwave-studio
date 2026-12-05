"""Ship selector's local server (127.0.0.1:8766). Standard library only.

  /selector      control panel (desktop browser or OBS dock)
  /spin          OBS browser source: the wheel / reel
  /card          OBS browser source: ship card after a spin
  /banner        OBS browser source: compact "current ship + challenge" banner
  /events /state live feed (SSE) and current state
  /auth/login    → Wargaming sign-in; /auth/callback stores the token (secrets/wg_token.json)
  /theme.css /fonts/* /sounds.js /stage.js   shared stream UI (streamui)

Control actions are POSTs that need an ``X-Selector: 1`` header (other websites can't send it
cross-origin without a CORS preflight this server never answers).
"""

from __future__ import annotations

import html
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from streamui.hub import OverlayHub, sse_stream
from streamui.static import shared_file

WEB_DIR = Path(__file__).parent / "web"
PAGES = {"/selector": "control.html", "/control": "control.html", "/spin": "spin.html",
         "/card": "card.html", "/banner": "banner.html"}
MAX_BODY = 65536


def auth_page(ok: bool, message: str) -> bytes:
    colour, title = ("#2de2ff", "SIGNED IN") if ok else ("#ffb347", "NOT SIGNED IN")
    return f"""<!doctype html><meta charset="utf-8"><title>Wargaming sign-in</title>
<link rel="stylesheet" href="/theme.css">
<body style="background:var(--night);color:#fff;font:16px 'Segoe UI',system-ui,sans-serif;padding:40px">
<h1 style="font-family:var(--headline);letter-spacing:.08em;color:{colour}">{title}</h1>
<p>{html.escape(message)}</p><p><a style="color:var(--cyan)" href="/selector">Back to the selector</a></p>
</body>""".encode()


def make_handler(hub: OverlayHub, command: Callable[[str, dict], dict],
                 login_url: Callable[[], str], callback: Callable[[str], tuple[bool, str]]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False, headers: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/":
                self._send(302, b"", "text/plain", headers={"Location": "/selector"})
            elif path in PAGES:
                self._send(200, (WEB_DIR / PAGES[path]).read_bytes(), "text/html; charset=utf-8")
            elif path == "/state":
                self._send(200, json.dumps(hub.state(), default=str).encode(), "application/json")
            elif path == "/events":
                sse_stream(self, hub, "selector")
            elif path == "/auth/login":
                try:
                    self._send(302, b"", "text/plain", headers={"Location": login_url()})
                except ValueError as exc:
                    self._send(400, auth_page(False, str(exc)), "text/html; charset=utf-8")
            elif path == "/auth/callback":
                ok, message = callback(query)
                self._send(200 if ok else 400, auth_page(ok, message), "text/html; charset=utf-8")
            elif (shared := shared_file(path)) is not None:
                body, ctype, cache = shared
                self._send(200, body, ctype, cache=cache)
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.headers.get("X-Selector") != "1":
                self._send(403, b"forbidden", "text/plain")
                return
            path = self.path.split("?", 1)[0]
            if not path.startswith("/api/"):
                self._send(404, b"not found", "text/plain")
                return
            try:
                length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
                payload = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(payload, dict):
                    raise ValueError("Expected a JSON object")
                reply = command(path[len("/api/"):], payload)
            except (ValueError, TypeError, LookupError) as exc:
                self._send(400, json.dumps({"ok": False, "error": str(exc)}).encode(), "application/json")
                return
            body = json.dumps({"ok": True, **(reply or {})}, default=str).encode()
            self._send(200, body, "application/json")

    return Handler


def start_server(hub: OverlayHub, command: Callable[[str, dict], dict], login_url: Callable[[], str],
                 callback: Callable[[str], tuple[bool, str]], port: int = 8766) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(hub, command, login_url, callback))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="selector-server", daemon=True).start()
    return server
