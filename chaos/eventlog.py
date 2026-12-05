"""JSON-lines event log for the edit: one line per event with wall-clock and session-relative time.

Each line: {"ts": "2026-12-05T20:14:03.512+08:00", "t": 123.456, "type": "effect_start", ...}
``t`` is seconds since ``session_start``; line it up with the recording start to place markers
(brief 07 turns this into DaVinci Resolve timeline markers; OBS timecodes are a later addition).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TextIO


class EventLog:
    def __init__(self, path: Path, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now().astimezone()):
        self.path = path
        self.clock = clock
        self.now = now
        self.t0 = clock()
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: TextIO | None = path.open("a", encoding="utf-8")

    @classmethod
    def for_session(cls, directory: Path, **kwargs) -> EventLog:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return cls(directory / f"events-{stamp}.jsonl", **kwargs)

    def write(self, event: dict) -> None:
        record = {"ts": self.now().isoformat(timespec="milliseconds"),
                  "t": round(self.clock() - self.t0, 3), **event}
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            if self._fh:
                self._fh.write(line + "\n")
                self._fh.flush()           # survive a crash or a yanked power cable mid-stream

    __call__ = write                       # so it can be passed straight to engine.add_listener

    def close(self) -> None:
        with self._lock:
            if self._fh:
                self._fh.close()
                self._fh = None
