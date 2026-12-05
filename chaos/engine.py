"""Effect engine: which effects are active, for how long, and what that means right now.

Pure Python with an injectable clock and RNG, so timing, expiry, stacking, cooldowns and the
kill switch are unit-tested without touching real input hooks or windows.

Every change is broadcast as an event dict to listeners (the JSONL log and the OBS overlay).
Future plugins (bingo, AI captain) can add listeners, call ``activate`` and register effects.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .config import EffectDef, Profile

Listener = Callable[[dict], None]


@dataclass
class ActiveEffect:
    effect: EffectDef
    source: str
    started: float
    ends: float
    region: str | None = None                                   # the region picked for this run
    pulses: list[tuple[float, float, str]] = field(default_factory=list)   # (start, end, gag)

    def remaining(self, now: float) -> float:
        return max(0.0, self.ends - now)

    def style_at(self, now: float) -> str | None:
        """How the cover should look right now, or None if it shouldn't show."""
        if self.effect.kind == "mask":
            return self.effect.style
        if self.effect.kind == "pulse":
            for a, b, gag in self.pulses:
                if a <= now < b:
                    return gag
        return None

    def mask_visible(self, now: float) -> bool:
        return self.style_at(now) is not None


class Engine:
    def __init__(self, profile: Profile, clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None):
        self.profile = profile
        self.effects: dict[str, EffectDef] = dict(profile.effects)
        self.clock = clock
        self.rng = rng or random.Random()
        self.active: dict[str, ActiveEffect] = {}
        self.cooldown_until: dict[str, float] = {}
        self.dry_run = False
        self.focused = False
        self.listeners: list[Listener] = []

    # -- events --------------------------------------------------------------------------------
    def add_listener(self, fn: Listener) -> None:
        self.listeners.append(fn)

    def emit(self, type_: str, **data) -> None:
        event = {"type": type_, **data}
        for fn in list(self.listeners):
            try:
                fn(event)
            except Exception:  # a broken listener must never break enforcement or the kill switch
                pass

    # -- extension point -----------------------------------------------------------------------
    def register_effect(self, effect: EffectDef) -> None:
        self.effects[effect.id] = effect

    # -- selection -----------------------------------------------------------------------------
    def eligible(self, now: float | None = None) -> list[EffectDef]:
        now = self.clock() if now is None else now
        if len(self.active) >= self.profile.max_concurrent:
            return []
        return [e for e in self.effects.values()
                if e.id not in self.active and self.cooldown_until.get(e.id, 0.0) <= now and e.weight > 0
                and not (e.excludes & self.active.keys())]

    def pick(self, now: float | None = None) -> EffectDef | None:
        pool = self.eligible(now)
        if not pool:
            return None
        return self.rng.choices(pool, weights=[e.weight for e in pool], k=1)[0]

    def pick_options(self, k: int, now: float | None = None) -> list[EffectDef]:
        """Up to k different eligible effects, weighted, for a chat vote."""
        pool = self.eligible(now)
        out: list[EffectDef] = []
        while pool and len(out) < k:
            choice = self.rng.choices(pool, weights=[e.weight for e in pool], k=1)[0]
            out.append(choice)
            pool = [e for e in pool if e.id != choice.id and e.id not in choice.excludes]
        return out

    # -- lifecycle -----------------------------------------------------------------------------
    def activate(self, effect_id: str, source: str, duration: float | None = None,
                 force: bool = False) -> ActiveEffect | None:
        """Start an effect. ``force`` (manual fires from the control page) ignores the concurrency
        limit and cooldowns, restarts the effect if it's already running and replaces conflicting
        ones. Rolls never force."""
        now = self.clock()
        effect = self.effects.get(effect_id)
        if effect is None:
            self.emit("effect_skipped", effect=effect_id, source=source, reason="unknown effect")
            return None
        if force:
            if effect_id in self.active:
                self.end(effect_id, "restarted")
            for other in sorted(effect.excludes & self.active.keys()):
                self.end(other, f"replaced by {effect_id}")
            self.cooldown_until.pop(effect_id, None)
        reason = None
        if effect_id in self.active:
            reason = "already active"
        elif len(self.active) >= self.profile.max_concurrent and not force:
            reason = "too many active effects"
        elif self.cooldown_until.get(effect_id, 0.0) > now:
            reason = "cooling down"
        elif clash := sorted(effect.excludes & self.active.keys()):
            reason = f"conflicts with {', '.join(clash)}"
        if reason:
            self.emit("effect_skipped", effect=effect_id, source=source, reason=reason)
            return None

        dur = min(duration if duration is not None else effect.duration, self.profile.max_duration)
        region = self.rng.choice(effect.regions) if effect.regions else None
        active = ActiveEffect(effect, source, now, now + dur, region)
        if effect.kind == "pulse":
            active.pulses = self._pulse_schedule(effect, now, now + dur)
        self.active[effect_id] = active
        extra = {"region": region} if region else {}
        self.emit("effect_start", effect=effect_id, name=effect.name, kind=effect.kind, source=source,
                  duration=round(dur, 2), dry_run=self.dry_run, **extra)
        return active

    def _pulse_schedule(self, effect: EffectDef, start: float, end: float) -> list[tuple[float, float, str]]:
        pulses = []
        t = start + self.rng.uniform(1.0, effect.gap_min)          # first one comes quickly
        last = None
        while t < end:
            options = [g for g in effect.gags if g != last] or list(effect.gags)   # no gag twice in a row
            last = self.rng.choice(options)
            pulses.append((t, min(t + effect.pulse_seconds, end), last))
            t += effect.pulse_seconds + self.rng.uniform(effect.gap_min, effect.gap_max)
        return pulses

    def end(self, effect_id: str, reason: str) -> bool:
        active = self.active.pop(effect_id, None)
        if active is None:
            return False
        now = self.clock()
        self.cooldown_until[effect_id] = now + active.effect.cooldown
        self.emit("effect_end", effect=effect_id, name=active.effect.name, reason=reason,
                  lasted=round(now - active.started, 2))
        return True

    def shift(self, dt: float) -> None:
        """Move every running clock forward by dt (used when resuming from a pause)."""
        for a in self.active.values():
            a.started += dt
            a.ends += dt
            a.pulses = [(s + dt, e + dt, g) for s, e, g in a.pulses]
        self.cooldown_until = {k: v + dt for k, v in self.cooldown_until.items()}

    def kill(self, source: str = "kill_hotkey") -> list[str]:
        ended = list(self.active)
        for eid in ended:
            self.end(eid, "kill")
        self.emit("kill_switch", source=source, cleared=ended)
        return ended

    def tick(self) -> None:
        now = self.clock()
        for eid, active in list(self.active.items()):
            if now >= active.ends:
                self.end(eid, "expired")

    # -- what to enforce right now -------------------------------------------------------------
    @property
    def enforcing(self) -> bool:
        return self.focused and not self.dry_run

    def block_sets(self) -> tuple[frozenset[int], frozenset[str]]:
        keys: set[int] = set()
        mouse: set[str] = set()
        for a in self.active.values():          # any kind can block keys (e.g. no minimap blocks M)
            keys |= a.effect.keys
            mouse |= a.effect.mouse
        return frozenset(keys), frozenset(mouse)

    def mask_styles(self, now: float | None = None) -> dict[str, str]:
        """region → style for every cover that should be visible right now."""
        now = self.clock() if now is None else now
        out: dict[str, str] = {}
        for a in self.active.values():
            style = a.style_at(now)
            if a.region and style:
                out[a.region] = style
        return out

    def mask_captions(self, now: float | None = None) -> dict[str, str]:
        now = self.clock() if now is None else now
        return {a.region: a.effect.caption for a in self.active.values()
                if a.region and a.style_at(now) and a.effect.caption}

    def visible_masks(self, now: float | None = None) -> list[str]:
        return sorted(self.mask_styles(now))

    def snapshot(self, now: float | None = None) -> dict:
        now = self.clock() if now is None else now
        return {
            "focused": self.focused,
            "dry_run": self.dry_run,
            "active": [
                {"id": eid, "name": a.effect.name, "description": a.effect.description,
                 "kind": a.effect.kind, "source": a.source,
                 "remaining": round(a.remaining(now), 2), "duration": round(a.ends - a.started, 2)}
                for eid, a in sorted(self.active.items(), key=lambda kv: kv[1].ends)
            ],
            "masks": self.visible_masks(now),
            "mask_styles": self.mask_styles(now),
            "mask_captions": self.mask_captions(now),
            "mask_labels": {a.region: a.effect.name for a in self.active.values()
                            if a.region and a.style_at(now)},
        }
