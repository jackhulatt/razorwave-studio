"""Solo triggers: a random timer and a hotkey-spun wheel. Neither needs a single chatter.

Both are driven by the main loop's ``tick``; no threads, so they test cleanly with a fake clock.
Chat triggers (Streamer.bot) will slot in next to these and call the same ``engine.activate``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .engine import Engine

RETRY_SECONDS = 10.0


class RandomTimer:
    """Fires a random eligible effect every [min, max] seconds, only while the game is focused."""

    def __init__(self, engine: Engine, min_interval: float, max_interval: float, enabled: bool = True,
                 rng: random.Random | None = None):
        self.engine = engine
        self.min_interval = min_interval
        self.max_interval = max_interval
        self.enabled = enabled
        self.rng = rng or engine.rng
        self.next_at = 0.0
        self.schedule()

    def schedule(self, delay: float | None = None) -> None:
        if delay is None:
            delay = self.rng.uniform(self.min_interval, self.max_interval)
        self.next_at = self.engine.clock() + delay

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if enabled:
            self.schedule()
        self.engine.emit("timer_toggle", enabled=enabled)

    def remaining(self) -> float | None:
        return max(0.0, self.next_at - self.engine.clock()) if self.enabled else None

    def tick(self) -> None:
        if not self.enabled or self.engine.clock() < self.next_at:
            return
        if not self.engine.focused:        # wait for the game; fire as soon as it's back
            return
        effect = self.engine.pick()
        if effect is None:
            self.schedule(RETRY_SECONDS)   # everything busy or cooling down
            return
        self.engine.emit("trigger", source="timer", effect=effect.id)
        self.engine.activate(effect.id, "timer")
        self.schedule()


@dataclass
class PendingSpin:
    result: str
    lands_at: float
    source: str


class Wheel:
    """Spin on a hotkey: the overlay animates for ``spin_seconds``, then the result is applied."""

    def __init__(self, engine: Engine, spin_seconds: float):
        self.engine = engine
        self.spin_seconds = spin_seconds
        self.pending: PendingSpin | None = None

    def spin(self, source: str = "wheel_hotkey") -> str | None:
        if self.pending:
            return None
        effect = self.engine.pick()
        options = [{"id": e.id, "name": e.name} for e in self.engine.effects.values()]
        if effect is None:
            self.engine.emit("spin_failed", source=source, reason="nothing eligible (all active or cooling)")
            return None
        index = next(i for i, o in enumerate(options) if o["id"] == effect.id)
        self.pending = PendingSpin(effect.id, self.engine.clock() + self.spin_seconds, source)
        self.engine.emit("spin_start", source=source, options=options, result_index=index,
                         result=effect.id, spin_seconds=self.spin_seconds)
        return effect.id

    def cancel(self) -> None:
        if self.pending:
            self.engine.emit("spin_cancelled", result=self.pending.result)
            self.pending = None

    def tick(self) -> None:
        if self.pending and self.engine.clock() >= self.pending.lands_at:
            spin, self.pending = self.pending, None
            self.engine.emit("spin_result", effect=spin.result, name=self.engine.effects[spin.result].name,
                             source=spin.source)
            self.engine.activate(spin.result, "wheel")
