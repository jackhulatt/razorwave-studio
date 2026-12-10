"""Keep the admin console from ever stopping the app.

A click in a Windows console window starts "select" mode, and while it's on, anything printed to
the window waits. The app prints a line per battle from its main loop, so one stray click froze
the battle buttons, hotkeys and saving until Esc was pressed (Jack, 10 Dec 2026). Two guards:

- ``quick_edit_off``: turn select-on-click off for this console (right-click > Mark still works).
- ``BackgroundStdout``: prints go into a queue that a separate thread writes out, so even a
  console paused some other way only delays the text, never the app.
"""
from __future__ import annotations

import atexit
import queue
import sys
import threading
import time

ENABLE_QUICK_EDIT_MODE = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080
STD_INPUT_HANDLE = -10
MAX_QUEUED = 2000          # a paused console never grows memory without limit; extra lines are dropped


def quick_edit_off() -> bool:
    """Windows only; True if the console's mode was changed. Never raises."""
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(STD_INPUT_HANDLE)
        mode = wintypes.DWORD()
        if not k32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        new = (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS
        return bool(k32.SetConsoleMode(handle, new))
    except Exception:
        return False


class BackgroundStdout:
    """A stand-in for sys.stdout whose write() never blocks."""

    def __init__(self, target) -> None:
        self.target = target
        self.lines: queue.Queue[str] = queue.Queue(MAX_QUEUED)
        self.dropped = 0
        threading.Thread(target=self._pump, name="console-writer", daemon=True).start()

    def write(self, text: str) -> int:
        try:
            self.lines.put_nowait(text)
        except queue.Full:
            self.dropped += 1
        return len(text)

    def flush(self) -> None:          # the writer thread flushes; callers mustn't wait
        pass

    def _pump(self) -> None:
        while True:
            text = self.lines.get()
            try:
                if self.dropped:
                    self.target.write(f"  ({self.dropped} console lines dropped while paused)\n")
                    self.dropped = 0
                self.target.write(text)
                self.target.flush()
            except Exception:
                pass

    def drain(self, timeout: float = 1.0) -> None:
        """At exit: give the writer a moment to print what's left (unless the console is paused)."""
        end = time.monotonic() + timeout
        while not self.lines.empty() and time.monotonic() < end:
            time.sleep(0.02)

    def __getattr__(self, name):      # encoding, isatty, reconfigure, ... come from the real stream
        return getattr(self.target, name)


def guard() -> None:
    """Call once at startup on Windows (reconfigure etc. still reach the real stream)."""
    quick_edit_off()
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, BackgroundStdout):
            wrapped = BackgroundStdout(stream)
            setattr(sys, name, wrapped)
            atexit.register(wrapped.drain)
