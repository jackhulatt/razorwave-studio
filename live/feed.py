"""One live feed for every module (chaos, selector, live), multiplexed on one connection per page.

Each page opens one ``/feed`` and the page-side bus (live/web/bus.js) hands each module's updates to
whoever listens, including the reused chaos and selector pages (iframes share their parent page's
connection).

The pages use a WebSocket. Browsers allow only 6 open HTTP connections to one site, and OBS's browser
sources all share one browser, so with one OBS source per overlay element (Jack, 10 Dec) an SSE stream
per source would run out; WebSockets don't count towards that limit. SSE is still served for anything
that asks for it without an Upgrade.

Wire format, WebSocket (text frames, JSON):
    {"k": "hi", "boot": "..."}                sent first: which run of the app (pages reload when it changes)
    {"k": "st", "m": "chaos", "s": {...}}     a module's state changed (sent per module)
    {"k": "ev", "m": "chaos", "e": {...}}     a module's event
SSE:
    event: st   data: {"m": "chaos", "s": {...}}
    event: ev   data: {"m": "chaos", "e": {...}}
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import socket
import struct
import threading
from collections import deque

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
# One per run of the app. Sent first on every WebSocket ({"k": "hi", "boot": ...}): a page that sees a
# different one after reconnecting reloads itself, so OBS sources pick up new page code after a restart
# without Jack refreshing each one by hand.
BOOT_ID = secrets.token_hex(8)


class Feed:
    def __init__(self, pushed: dict[str, set[str] | frozenset[str] | None] | None = None):
        """``pushed``: module → event types that go to the pages (None or missing = all)."""
        self._pushed = pushed or {}
        self._cond = threading.Condition()
        self._states: dict[str, dict] = {}
        self._state_seq: dict[str, int] = {}
        self._events: deque[tuple[int, str, dict]] = deque(maxlen=400)
        self._seq = 0

    # -- producers (any thread) --------------------------------------------------------------------
    def set_state(self, module: str, state: dict) -> None:
        with self._cond:
            if state != self._states.get(module):
                self._states[module] = state
                self._state_seq[module] = self._state_seq.get(module, 0) + 1
                self._cond.notify_all()

    def publish(self, module: str, event: dict) -> None:
        allowed = self._pushed.get(module)
        if allowed is not None and event.get("type") not in allowed:
            return
        with self._cond:
            self._seq += 1
            self._events.append((self._seq, module, event))
            self._cond.notify_all()

    def module(self, name: str) -> ModuleHub:
        """An object with the streamui OverlayHub methods, for code that expects one (the selector)."""
        return ModuleHub(self, name)

    # -- consumers -------------------------------------------------------------------------------
    def state(self, module: str) -> dict:
        with self._cond:
            return dict(self._states.get(module, {}))

    def latest_seq(self) -> int:
        with self._cond:
            return self._seq

    def wait(self, last_event: int, last_states: dict[str, int], timeout: float = 15.0):
        """Block until there's something newer; returns (events, last_event, state_seqs, changed states)."""
        with self._cond:
            self._cond.wait_for(lambda: self._seq > last_event or any(
                last_states.get(m) != s for m, s in self._state_seq.items()), timeout)
            events = [(m, e) for s, m, e in self._events if s > last_event]
            changed = {m: dict(self._states[m]) for m, s in self._state_seq.items()
                       if last_states.get(m) != s}
            return events, self._seq, dict(self._state_seq), changed


class SharedModule:
    """One module on the pages, several sources behind it: each title has its own selector, and the
    pages see the one for the game being played. The others keep their state until they're shown."""

    def __init__(self, feed: Feed, name: str, shown: str):
        self.feed, self.name, self.shown = feed, name, shown
        self._states: dict[str, dict] = {}
        self._lock = threading.Lock()

    def source(self, key: str) -> SourceHub:
        return SourceHub(self, key)

    def show(self, key: str) -> None:
        with self._lock:
            if key == self.shown:
                return
            self.shown = key
            self.feed.publish(self.name, {"type": "ship_cleared"})     # a spin on screen is the other game's
            self.feed.set_state(self.name, self._states.get(key, {}))


class SourceHub:
    """What one of a SharedModule's sources publishes to: the streamui OverlayHub methods."""

    def __init__(self, shared: SharedModule, key: str):
        self.shared, self.key = shared, key

    def set_state(self, state: dict) -> None:
        with self.shared._lock:
            self.shared._states[self.key] = state
            if self.shared.shown == self.key:
                self.shared.feed.set_state(self.shared.name, state)

    def publish_event(self, event: dict) -> None:
        with self.shared._lock:
            if self.shared.shown == self.key:
                self.shared.feed.publish(self.shared.name, event)

    def state(self) -> dict:
        with self.shared._lock:
            return dict(self.shared._states.get(self.key, {}))


class ModuleHub:
    def __init__(self, feed: Feed, module: str):
        self.feed, self.name = feed, module

    def set_state(self, state: dict) -> None:
        self.feed.set_state(self.name, state)

    def publish_event(self, event: dict) -> None:
        self.feed.publish(self.name, event)

    def state(self) -> dict:
        return self.feed.state(self.name)


def feed_stream(handler, feed: Feed, modules: set[str] | None = None) -> None:
    """Serve ``feed`` as SSE on a BaseHTTPRequestHandler until the client goes away.
    The current state of every module is sent first, then only new events."""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    last_event, last_states = feed.latest_seq(), {}
    try:
        while True:
            events, last_event, last_states, changed = feed.wait(last_event, last_states)
            out = []
            for m, s in changed.items():
                if modules is None or m in modules:
                    out.append(f"event: st\ndata: {json.dumps({'m': m, 's': s}, default=str)}\n\n")
            for m, e in events:
                if modules is None or m in modules:
                    out.append(f"event: ev\ndata: {json.dumps({'m': m, 'e': e}, default=str)}\n\n")
            handler.wfile.write(("".join(out) or ": keepalive\n\n").encode())
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        return


# -- WebSocket ---------------------------------------------------------------------------------------
# Just enough of RFC 6455 for a server that only sends: text frames out, pings as keepalive, and a
# reader that notices the page going away. Standard library only, like the rest of the server.

def ws_accept(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()


def ws_frame(opcode: int, payload: bytes = b"") -> bytes:
    n = len(payload)
    if n < 126:
        head = struct.pack("!BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, n)
    return head + payload


def _read_exact(rfile, n: int) -> bytes:
    data = rfile.read(n)
    if data is None or len(data) < n:
        raise EOFError
    return data


def _ws_reader(rfile, closed: threading.Event) -> None:
    """Read (and drop) whatever the page sends until it closes or the connection drops."""
    try:
        while True:
            b1, b2 = _read_exact(rfile, 2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", _read_exact(rfile, 2))[0]
            elif n == 127:
                n = struct.unpack("!Q", _read_exact(rfile, 8))[0]
            if n > 65536:
                break
            _read_exact(rfile, (4 if b2 & 0x80 else 0) + n)
            if b1 & 0x0F == 0x8:                      # close
                break
    except (EOFError, OSError, ValueError):
        pass
    closed.set()


def feed_websocket(handler, feed: Feed, modules: set[str] | None = None, keepalive: float = 15.0) -> None:
    """Upgrade a BaseHTTPRequestHandler GET to a WebSocket and serve ``feed`` on it until the page goes
    away. The current state of every module is sent first, then only what changes."""
    key = handler.headers.get("Sec-WebSocket-Key", "")
    handler.close_connection = True
    if not key:
        handler.send_error(400, "Expected a WebSocket")
        return
    # written by hand: http.server answers in HTTP/1.0, and a WebSocket upgrade must be HTTP/1.1
    handler.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Accept: {ws_accept(key)}\r\n\r\n").encode())
    handler.wfile.flush()
    closed = threading.Event()
    threading.Thread(target=_ws_reader, args=(handler.rfile, closed), name="live-feed-ws",
                     daemon=True).start()
    last_event, last_states = feed.latest_seq(), {}
    try:
        handler.wfile.write(ws_frame(0x1, json.dumps({"k": "hi", "boot": BOOT_ID}).encode()))
        while not closed.is_set():
            events, last_event, last_states, changed = feed.wait(last_event, last_states, keepalive)
            out = []
            for m, s in changed.items():
                if modules is None or m in modules:
                    out.append({"k": "st", "m": m, "s": s})
            for m, e in events:
                if modules is None or m in modules:
                    out.append({"k": "ev", "m": m, "e": e})
            if closed.is_set():
                break
            frames = b"".join(ws_frame(0x1, json.dumps(o, default=str).encode()) for o in out)
            handler.wfile.write(frames or ws_frame(0x9))
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        pass
    finally:
        try:
            handler.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
