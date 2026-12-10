"""One live feed for every module (chaos, selector, live), multiplexed on a single SSE connection.

Browsers allow only ~6 open connections per site, and every OBS source, the dashboard and preview
would each hold several if every module had its own stream. So each page opens one ``/feed`` and
the page-side bus (live/web/bus.js) hands each module's updates to whoever listens, including the
reused chaos and selector pages (iframes share their parent page's connection).

Wire format (SSE):
    event: st   data: {"m": "chaos", "s": {...}}     a module's state changed (sent per module)
    event: ev   data: {"m": "chaos", "e": {...}}     a module's event
"""

from __future__ import annotations

import json
import threading
from collections import deque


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
