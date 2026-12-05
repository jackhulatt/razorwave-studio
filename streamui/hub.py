"""Live state + event feed shared by the stream tools' local servers (chaos engine, ship selector).

OverlayHub is a thread-safe bridge between a tool's main loop and any number of browser pages.
`sse_stream` writes it to one HTTP response as Server-Sent Events:
    event: <name>   data: {...}      one per pushed event
    event: state    data: {...}      whenever the state changes
"""

from __future__ import annotations

import json
import threading
from collections import deque


class OverlayHub:
    def __init__(self, pushed: set[str] | frozenset[str] | None = None):
        """`pushed`: event types that go to the pages (None = all of them)."""
        self._pushed = pushed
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
        if self._pushed is not None and event.get("type") not in self._pushed:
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


def sse_stream(handler, hub: OverlayHub, event_name: str) -> None:
    """Serve `hub` as an SSE stream on a BaseHTTPRequestHandler until the client goes away."""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    last_event, last_state = hub.wait(10**12, -1, 0)[1], -1  # only new events
    try:
        while True:
            events, last_event_new, state_seq, state = hub.wait(last_event, last_state)
            for _seq, ev in events:
                handler.wfile.write(f"event: {event_name}\ndata: {json.dumps(ev, default=str)}\n\n".encode())
            if state_seq != last_state:
                handler.wfile.write(f"event: state\ndata: {json.dumps(state, default=str)}\n\n".encode())
            if not events and state_seq == last_state:
                handler.wfile.write(b": keepalive\n\n")
            handler.wfile.flush()
            last_event, last_state = last_event_new, state_seq
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        return
