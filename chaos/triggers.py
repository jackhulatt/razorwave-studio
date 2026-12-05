"""Solo triggers: a random timer and a hotkey-spun wheel. Neither needs a single chatter.

Both are driven by the main loop's ``tick``; no threads, so they test cleanly with a fake clock.
Chat triggers (Streamer.bot) will slot in next to these and call the same ``engine.activate``.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from .config import EffectDef
from .engine import Engine

RETRY_SECONDS = 10.0


class RandomTimer:
    """Every [min, max] seconds, only while the game is focused, calls ``fire`` (a roll or a chat
    vote). Without a ``fire`` callback it applies a random eligible effect directly."""

    def __init__(self, engine: Engine, min_interval: float, max_interval: float, enabled: bool = True,
                 rng: random.Random | None = None, fire: Callable[[], bool] | None = None):
        self.engine = engine
        self.fire = fire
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
        if not self.engine.focused and not self.engine.profile.rolls_when_unfocused:
            return                         # wait for the game; fire as soon as it's back
        if self.fire is not None:
            self.schedule() if self.fire() else self.schedule(RETRY_SECONDS)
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

    def spin(self, source: str = "wheel_hotkey", result: EffectDef | None = None,
             options: list[EffectDef] | None = None) -> str | None:
        """Roll the reel. ``result``/``options`` come from a chat vote; otherwise a random pick
        from everything eligible, with every effect shown on the reel."""
        if self.pending:
            return None
        effect = result or self.engine.pick()
        shown = options or list(self.engine.effects.values())
        options_out = [{"id": e.id, "name": e.name} for e in shown]
        if effect is None:
            self.engine.emit("spin_failed", source=source, reason="nothing eligible (all active or cooling)")
            return None
        index = next(i for i, o in enumerate(options_out) if o["id"] == effect.id)
        options = options_out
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
            effect = self.engine.effects[spin.result]
            self.engine.emit("spin_result", effect=spin.result, name=effect.name, source=spin.source,
                             description=effect.description,
                             duration=round(min(effect.duration, self.engine.profile.max_duration)))
            self.engine.activate(spin.result, spin.source)
