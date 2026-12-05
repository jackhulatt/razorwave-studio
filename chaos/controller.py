"""Glue between triggers, the engine, the input filter and the overlay. No Windows APIs.

The Windows app calls ``step()`` every 50 ms on the main thread. Commands from hotkeys (hook
thread) and the control page (HTTP threads) arrive on a queue and are only acted on here, so the
engine is only ever touched by one thread.
"""

from __future__ import annotations

import queue
import time
from collections.abc import Callable

from .config import Box
from .engine import Engine
from .inputs import InputFilter
from .triggers import RandomTimer, Wheel

FOCUS_POLL_SECONDS = 0.2


class Controller:
    def __init__(self, engine: Engine, timer: RandomTimer, wheel: Wheel, filt: InputFilter,
                 focus: Callable[[], str], regions: dict[str, Box], screen: tuple[int, int],
                 log_path: str = ""):
        self.engine, self.timer, self.wheel, self.filt = engine, timer, wheel, filt
        self.focus = focus
        self.regions = regions
        self.screen = screen
        self.log_path = log_path
        self.commands: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.foreground = ""
        self._next_focus_poll = 0.0

    # thread-safe entry point for hotkeys and the control page
    def command(self, cmd: str) -> None:
        self.commands.put(cmd)

    def _handle(self, cmd: str) -> None:
        eng = self.engine
        if cmd == "kill":
            self.wheel.cancel()
            eng.kill(source="kill")
            self.timer.schedule()            # a fresh full interval after a kill
        elif cmd == "spin":
            self.wheel.spin("wheel_hotkey")
        elif cmd == "timer":
            self.timer.set_enabled(not self.timer.enabled)
        elif cmd == "dry-run" or cmd == "dry_run":
            eng.dry_run = not eng.dry_run
            eng.emit("dry_run_toggle", dry_run=eng.dry_run)
        elif cmd.startswith("effect/"):
            eng.activate(cmd.split("/", 1)[1], "manual")

    def _poll_focus(self) -> None:
        now = self.engine.clock()
        if now < self._next_focus_poll:
            return
        self._next_focus_poll = now + FOCUS_POLL_SECONDS
        try:
            self.foreground = self.focus()
        except Exception:
            self.foreground = ""
        focused = self.foreground in self.engine.profile.processes
        if focused != self.engine.focused:
            self.engine.focused = focused
            self.engine.emit("focus_change", focused=focused, process=self.foreground)

    def step(self) -> dict:
        while True:
            try:
                self._handle(self.commands.get_nowait())
            except queue.Empty:
                break
        self._poll_focus()
        self.engine.tick()
        self.wheel.tick()
        self.timer.tick()
        keys, mouse = self.engine.block_sets()
        self.filt.publish(keys, mouse, self.engine.enforcing)   # also feeds the watchdog
        return self.state()

    def mask_labels(self) -> dict[str, str]:
        """Region → effect name for every cover that should be visible right now."""
        now = self.engine.clock()
        return {a.effect.region: a.effect.name for a in self.engine.active.values()
                if a.effect.region and a.mask_visible(now)}

    def state(self) -> dict:
        snap = self.engine.snapshot()
        snap.update({
            "timer_remaining": None if self.timer.remaining() is None else round(self.timer.remaining(), 1),
            "spinning": self.wheel.pending is not None,
            "screen": list(self.screen),
            "regions": {k: list(v) for k, v in self.regions.items()},
            "effects": [{"id": e.id, "name": e.name} for e in self.engine.effects.values()],
            "foreground": self.foreground,
            "log": self.log_path,
            "time": round(time.time(), 1),
        })
        return snap
