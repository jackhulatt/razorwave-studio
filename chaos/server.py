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
from collections import deque
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB_DIR = Path(__file__).parent / "web"
FONT_DIR = WEB_DIR / "fonts"
FONT_TYPES = {".ttf": "font/ttf", ".woff2": "font/woff2"}
PAGES = {"/": "overlay.html", "/overlay": "overlay.html", "/masks": "masks.html", "/control": "control.html"}
PUSHED_EVENTS = {"spin_start", "spin_result", "spin_failed", "spin_cancelled", "effect_start",
                 "effect_end", "kill_switch", "timer_toggle", "dry_run_toggle", "focus_change",
                 "mode_change", "vote_start", "vote_end", "vote_cancelled", "chat_status", "effect_skipped",
                 "session_state", "settings_changed", "reset", "preset"}


class OverlayHub:
    """Thread-safe bridge between the main loop and any number of SSE clients."""

    def __init__(self):
        self._cond = threading.Condition()
        self._state: dict = {}
        self._state_seq = 0
        self._events: deque[tuple[int, dict]] = deque(maxlen=200)
        self._seq = 0

    def set_state(self, state: dict) -> None:
        with self._cond:
            if state != self._state:
                self._state = state
                self._state_seq += 1
                self._cond.notify_all()

    def publish_event(self, event: dict) -> None:
        if event.get("type") not in PUSHED_EVENTS:
            return
        with self._cond:
            self._seq += 1
            self._events.append((self._seq, event))
            self._cond.notify_all()

    def state(self) -> dict:
        with self._cond:
            return dict(self._state)

    def wait(self, last_event: int, last_state: int, timeout: float = 15.0):
        with self._cond:
            self._cond.wait_for(lambda: self._seq > last_event or self._state_seq != last_state, timeout)
            events = [(s, e) for s, e in self._events if s > last_event]
            return events, self._seq, self._state_seq, dict(self._state)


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
            elif path == "/sounds.js":
                self._send(200, (WEB_DIR / "sounds.js").read_bytes(), "text/javascript; charset=utf-8")
            elif path == "/state":
                self._send(200, json.dumps(hub.state()).encode(), "application/json")
            elif path.startswith("/fonts/"):
                font = FONT_DIR / Path(path).name               # .name: no path traversal
                if font.suffix in FONT_TYPES and font.is_file():
                    self._send(200, font.read_bytes(), FONT_TYPES[font.suffix], cache=True)
                else:
                    self._send(404, b"not found", "text/plain")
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
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last_event, last_state = hub.wait(10**12, -1, 0)[1], -1  # only new events
            try:
                while True:
                    events, last_event_new, state_seq, state = hub.wait(last_event, last_state)
                    for _seq, ev in events:
                        self.wfile.write(f"event: chaos\ndata: {json.dumps(ev)}\n\n".encode())
                    if state_seq != last_state:
                        self.wfile.write(f"event: state\ndata: {json.dumps(state)}\n\n".encode())
                    if not events and state_seq == last_state:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    last_event, last_state = last_event_new, state_seq
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return

    return Handler


def start_server(hub: OverlayHub, command: Callable[[str], None], port: int = 8765,
                 settings: Callable[[dict], None] | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(hub, command, settings))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="chaos-overlay", daemon=True).start()
    return server
