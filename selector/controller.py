"""Selector state machine: idle → spinning → result → (locked), with presets, history and the log.

Everything time- or chance-based is injected (clock, rng) so tests can drive it. The app calls
`tick()` ~10 times a second; it finishes a spin when its animation time is up.

Events (written to the shared JSONL log, and pushed to the overlays):
    ship_spin_start   {preset, label, source, reroll, pool_size, mode, names, winner_index, duration}
    ship_spin_result  {ship, ship_id, tier, class, preset, label, source, reroll}
    ship_locked       {ship, ship_id, preset, challenge}
    ship_cleared, ship_session_reset, ship_preset {name}, ship_refresh {...}, ship_error {error}
"""

from __future__ import annotations

import json
import random
import time
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .core import POOL_HELP, Filters, Preset, candidates, pick
from .ships import SHIP_WORDS, Ship, Words

WHEEL_MAX = 12           # pools this size or smaller spin on a wheel; bigger ones on a reel
REEL_LENGTH = 34         # names that scroll past before the winner


def load_presets(defaults_path: Path, user_path: Path | None = None) -> dict[str, Preset]:
    with defaults_path.open("rb") as fh:
        raw = tomllib.load(fh)
    if user_path and user_path.exists():
        raw |= json.loads(user_path.read_text(encoding="utf-8"))
    return {name: Preset.from_dict(name, d) for name, d in raw.items()}


@dataclass
class SelectorController:
    presets: dict[str, Preset]
    emit: Callable[[dict], None]                       # → event log + overlay hub
    user_presets_path: Path | None = None
    rng: random.Random = field(default_factory=random.Random)
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = datetime.now
    spin_seconds: float = 6.0
    card_seconds: float = 15.0
    words: Words = SHIP_WORDS

    def __post_init__(self):
        self.ships: dict[int, Ship] = {}
        self.owned_ids: set[int] = set()
        self.owned_info: dict = {}
        self.data_info: dict = {}
        self.career: dict = career([], [])
        self.preset: Preset = self.presets.get("any") or next(iter(self.presets.values()))
        self.state = "idle"                            # idle / spinning / result / locked
        self.result: Ship | None = None
        self.result_meta: dict = {}
        self.locked: Ship | None = None
        self.locked_meta: dict = {}
        self.history: list[dict] = []                  # this session's results, newest last
        self.picked_ids: set[int] = set()              # for no_repeat
        self._spin_end = 0.0
        self._pending: tuple[Ship, dict] | None = None

    # --- data ----------------------------------------------------------------------------------
    def set_data(self, ships: dict[int, Ship], owned_ids: set[int], owned_info: dict,
                 data_info: dict) -> None:
        self.ships, self.owned_ids = ships, set(owned_ids)
        self.owned_info, self.data_info = owned_info, data_info
        self.career = career(self.ships.values(), self.owned)

    @property
    def owned(self) -> list[Ship]:
        return [self.ships[i] for i in self.owned_ids if i in self.ships]

    def candidates(self, preset: Preset | None = None) -> list[Ship]:
        return candidates(preset or self.preset, self.owned, self.picked_ids, self.now())

    # --- presets -------------------------------------------------------------------------------
    def select_preset(self, name: str) -> None:
        if name not in self.presets:
            raise ValueError(f"No preset called {name!r}")
        self.preset = self.presets[name]
        self.emit({"type": "ship_preset", "name": name, "label": self.preset.label})

    def update_preset(self, changes: dict) -> None:
        """Edit the current selection (pool, filters, weighting...) without saving it."""
        d = self.preset.to_dict() | {k: v for k, v in changes.items() if k != "filters"}
        if "filters" in changes:
            d["filters"] = self.preset.filters.to_dict() | changes["filters"]
        self.preset = Preset.from_dict(self.preset.name, d)

    def save_preset(self, name: str, label: str | None = None) -> None:
        name = "".join(c if c.isalnum() else "_" for c in name.strip().lower()).strip("_")
        if not name:
            raise ValueError("Give the preset a name")
        d = self.preset.to_dict() | ({"label": label} if label else {})
        preset = Preset.from_dict(name, d)
        self.presets[name] = preset
        self.preset = preset
        if self.user_presets_path:
            existing = {}
            if self.user_presets_path.exists():
                existing = json.loads(self.user_presets_path.read_text(encoding="utf-8"))
            existing[name] = preset.to_dict()
            self.user_presets_path.parent.mkdir(parents=True, exist_ok=True)
            self.user_presets_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
        self.emit({"type": "ship_preset", "name": name, "label": preset.label, "saved": True})

    # --- spinning ------------------------------------------------------------------------------
    def spin(self, source: str = "Jack") -> bool:
        """Start a spin with the current preset. While a result is showing, this is a reroll."""
        if self.state == "spinning":
            return False
        pool = self.candidates()
        if not pool:
            self.emit({"type": "ship_error", "error": f"No {self.words.vehicles} match: loosen the filters, "
                       f"pick another pool, or start a new session (no-repeat skips {self.words.vehicles} "
                       "already picked)"})
            return False
        reroll = self.state == "result"
        winner = pick(pool, self.preset.weighting, self.rng, self.now())
        mode = "wheel" if len(pool) <= WHEEL_MAX else "reel"
        if mode == "wheel":
            names = [s.name for s in pool]
            index = pool.index(winner)
        else:
            others = [s for s in pool if s.ship_id != winner.ship_id] or pool
            names = [self.rng.choice(others).name for _ in range(REEL_LENGTH)] + [winner.name]
            index = len(names) - 1
        meta = {"preset": self.preset.name, "label": self.preset.label, "joke": self.preset.joke,
                "challenge": self.preset.challenge, "source": source, "reroll": reroll}
        self.state, self.result, self._pending = "spinning", None, (winner, meta)
        self._spin_end = self.clock() + self.spin_seconds
        self.emit({"type": "ship_spin_start", **meta, "pool_size": len(pool), "mode": mode, "names": names,
                   "vehicle": self.words.vehicle, "vehicles": self.words.vehicles,
                   "winner_index": index, "duration": self.spin_seconds})
        return True

    def tick(self) -> None:
        if self.state == "spinning" and self._pending and self.clock() >= self._spin_end:
            ship, meta = self._pending
            self._pending = None
            self.state, self.result, self.result_meta = "result", ship, meta
            self.picked_ids.add(ship.ship_id)
            entry = {"ship": ship.name, "ship_id": ship.ship_id, "tier": ship.tier, "class": ship.type,
                     **meta}
            self.history.append(entry | {"at": self.now().isoformat(timespec="seconds"), "locked": False})
            self.emit({"type": "ship_spin_result", **entry, "card": ship.to_card(),
                       "card_seconds": self.card_seconds})

    def lock(self) -> bool:
        if self.state != "result" or self.result is None:
            return False
        self.state, self.locked, self.locked_meta = "locked", self.result, self.result_meta
        if self.history:
            self.history[-1]["locked"] = True
        self.emit({"type": "ship_locked", "ship": self.locked.name, "ship_id": self.locked.ship_id,
                   "preset": self.locked_meta.get("preset"), "challenge": self.locked_meta.get("challenge")})
        return True

    def clear(self) -> None:
        """Take the ship off the banner (keeps history and no-repeat)."""
        self.state, self.result, self.locked, self._pending = "idle", None, None, None
        self.emit({"type": "ship_cleared"})

    def new_session(self) -> None:
        """Forget this session's picks (no-repeat starts over) and clear the screen."""
        self.history.clear()
        self.picked_ids.clear()
        self.state, self.result, self.locked, self._pending = "idle", None, None, None
        self.emit({"type": "ship_session_reset"})

    def pool_help(self) -> dict[str, str]:
        out = {k: v.replace("ship", self.words.vehicle) for k, v in POOL_HELP.items()}
        if self.words.no_dates:                       # can't tell "not lately" from "not known"
            del out["stale"]
            out["recent"] = "in your saved replays from the last 30 days"
        return out

    # --- state for the pages -------------------------------------------------------------------
    def snapshot(self) -> dict:
        pool = self.candidates()
        shown = self.result or self.locked
        return {
            "state": self.state,
            "preset": {"name": self.preset.name, **self.preset.to_dict()},
            "presets": {n: p.label for n, p in self.presets.items()},
            "pool_help": self.pool_help(),
            "words": self.words.page(),
            "pool_size": len(pool),
            "pool_classes": class_counts(pool, self.words),
            "owned_classes": class_counts(self.owned, self.words),
            "career": self.career,
            "pool_preview": [s.name for s in sorted(pool, key=lambda s: (-s.tier, s.name))[:60]],
            "owned": self.owned_info | {"count": len(self.owned_ids)},
            "data": self.data_info,
            "nations": sorted({s.nation for s in self.owned}),
            "result": shown.to_card() if shown else None,
            "result_meta": (self.result_meta if self.result else self.locked_meta) if shown else None,
            "locked": self.locked.to_card() if self.locked else None,
            "locked_meta": self.locked_meta if self.locked else None,
            "history": self.history[-20:],
            "card_seconds": self.card_seconds,
        }


def class_counts(ships: Iterable[Ship], words: Words = SHIP_WORDS) -> dict[str, int]:
    """How many of each class (DD, CA, BB, CV, SS), in that order, for the stream's pool chart."""
    names = dict(words.classes)
    counts = {k: 0 for k in names.values()}
    for s in ships:
        k = names.get(s.type)
        if k:
            counts[k] += 1
    return {k: n for k, n in counts.items() if n}


def career(records: Iterable[Ship], owned: Iterable[Ship]) -> dict:
    """Jack's random-battle totals across every ship in his stats snapshot, and his most played ships:
    facts the port overlay falls back on before anything has happened tonight (Jack, 10 Dec)."""
    played = [s for s in records if s.battles]
    battles = sum(s.battles for s in played)
    wins = sum(s.wins for s in played)
    top = sorted(played, key=lambda s: (-s.battles, s.name))[:5]
    return {
        "battles": battles, "wins": wins, "ships_owned": len(list(owned)),
        "win_rate": round(100 * wins / battles, 1) if battles else None,
        "most_played": [{"name": s.name, "battles": s.battles,
                         "win_rate": None if s.win_rate is None else round(s.win_rate)} for s in top],
    }


def filters_from_form(d: dict) -> dict:
    """Coerce the control panel's JSON into Filters fields (empty strings mean 'no limit')."""
    out = {}
    for k in ("classes", "nations", "kinds", "goals"):
        if k in d:
            out[k] = [str(x) for x in d[k] or []]
    for k in ("tier_min", "tier_max"):
        if k in d and d[k] not in ("", None):
            out[k] = int(d[k])
    for k in ("min_battles", "max_battles"):
        if k in d:
            out[k] = None if d[k] in ("", None) else int(d[k])
    if "include_test_ships" in d:
        out["include_test_ships"] = bool(d["include_test_ships"])
    Filters.from_dict(out)                               # validate
    return out
