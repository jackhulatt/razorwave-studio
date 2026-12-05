"""Local overlay server for OBS browser sources. Standard library only.

  /          HUD: active effects + countdowns, wheel animation, timer and status
  /masks     full-canvas mirror of the screen covers (for Game Capture, which can't see them)
  /control   buttons for testing (spin, fire an effect, kill, toggles); also works as an OBS dock
  /events    Server-Sent Events feed the pages listen to
  /state     current state as JSON

Bound to 127.0.0.1 only. Control actions are POSTs that need an ``X-Chaos`` header, which other
websites can't send cross-origin without a CORS preflight this server never answers.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from streamui.hub import OverlayHub as _SharedHub
from streamui.hub import sse_stream
from streamui.static import shared_file

WEB_DIR = Path(__file__).parent / "web"
PAGES = {"/": "overlay.html", "/overlay": "overlay.html", "/masks": "masks.html", "/control": "control.html"}
PUSHED_EVENTS = {"spin_start", "spin_result", "spin_failed", "spin_cancelled", "effect_start",
                 "effect_end", "kill_switch", "timer_toggle", "dry_run_toggle", "focus_change",
                 "mode_change", "vote_start", "vote_end", "vote_cancelled", "chat_status", "effect_skipped",
                 "session_state", "settings_changed", "reset", "preset"}


class OverlayHub(_SharedHub):
    """The shared hub (streamui.hub), pushing only the chaos events the pages use."""

    def __init__(self):
        super().__init__(PUSHED_EVENTS)


def make_handler(hub: OverlayHub, command: Callable[[str], None],
                 settings: Callable[[dict], None] | None = None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console for chaos messages
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in PAGES:
                self._send(200, (WEB_DIR / PAGES[path]).read_bytes(), "text/html; charset=utf-8")
            elif path == "/state":
                self._send(200, json.dumps(hub.state()).encode(), "application/json")
            elif (shared := shared_file(path)) is not None:     # theme, font, sounds (streamui)
                body, ctype, cache = shared
                self._send(200, body, ctype, cache=cache)
            elif path == "/events":
                self._stream()
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.headers.get("X-Chaos") != "1":
                self._send(403, b"forbidden", "text/plain")
                return
            path = self.path.split("?", 1)[0]
            if path == "/api/settings" and settings is not None:
                try:
                    length = min(int(self.headers.get("Content-Length") or 0), 65536)
                    settings(json.loads(self.rfile.read(length) or b"{}"))
                except (ValueError, TypeError) as exc:      # SettingsError is a ValueError
                    self._send(400, json.dumps({"ok": False, "error": str(exc)}).encode(), "application/json")
                    return
                self._send(200, b'{"ok": true}', "application/json")
            elif path.startswith("/api/"):
                command(path[len("/api/"):])
                self._send(200, b'{"ok": true}', "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def _stream(self):
            sse_stream(self, hub, "chaos")

    return Handler


def start_server(hub: OverlayHub, command: Callable[[str], None], port: int = 8765,
                 settings: Callable[[dict], None] | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(hub, command, settings))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="chaos-overlay", daemon=True).start()
    return server
