"""Filters, pools, weighting and the pick itself. Pure functions over Ship records (no I/O)."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime

from .ships import Ship

CLASSES = ("Destroyer", "Cruiser", "Battleship", "AirCarrier", "Submarine",
           "lightTank", "mediumTank", "heavyTank", "AT-SPG", "SPG")      # the last five: live/tanks/spin.py
KINDS = ("tech tree", "premium", "special")
GOALS = ("grinding", "targets", "unplayed", "no_ace", "under_50")      # worked out in live/tanks/spin.py
WEIGHTS = ("uniform", "worse", "fewer_battles", "older")


# --- Filters ------------------------------------------------------------------------------------

@dataclass
class Filters:
    classes: list[str] = field(default_factory=list)       # empty = any
    nations: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)          # tech tree / premium / special
    goals: list[str] = field(default_factory=list)          # tanks only; one has to fit all of them
    tier_min: int = 1
    tier_max: int = 11
    min_battles: int | None = None
    max_battles: int | None = None
    include_test_ships: bool = False                        # [Bracketed] rental/test copies

    @classmethod
    def from_dict(cls, d: dict | None) -> Filters:
        d = d or {}
        known = {f.name for f in fields(cls)}
        unknown = set(d) - known
        if unknown:
            raise ValueError(f"Unknown filter(s): {', '.join(sorted(unknown))}")
        f = cls(**d)
        f.validate()
        return f

    def validate(self) -> None:
        if bad := set(self.classes) - set(CLASSES):
            raise ValueError(f"Unknown class(es): {', '.join(sorted(bad))}")
        if bad := set(self.kinds) - set(KINDS):
            raise ValueError(f"Unknown kind(s): {', '.join(sorted(bad))}")
        if bad := set(self.goals) - set(GOALS):
            raise ValueError(f"Unknown goal(s): {', '.join(sorted(bad))}")
        if not 1 <= self.tier_min <= self.tier_max <= 11:
            raise ValueError("Tiers must satisfy 1 <= tier_min <= tier_max <= 11")
        for v in (self.min_battles, self.max_battles):
            if v is not None and v < 0:
                raise ValueError("Battle limits can't be negative")

    def to_dict(self) -> dict:
        return asdict(self)

    def matches(self, s: Ship) -> bool:
        return ((not self.classes or s.type in self.classes)
                and (not self.nations or s.nation in self.nations)
                and (not self.kinds or s.kind in self.kinds)
                and s.goals.issuperset(self.goals)
                and self.tier_min <= s.tier <= self.tier_max
                and (self.min_battles is None or s.battles >= self.min_battles)
                and (self.max_battles is None or s.battles <= self.max_battles)
                and (self.include_test_ships or not s.test_ship))


def apply_filters(ships: Iterable[Ship], filters: Filters) -> list[Ship]:
    return [s for s in ships if filters.matches(s)]


# --- Pools --------------------------------------------------------------------------------------
# Each pool takes the filtered owned ships and returns the candidates. `count` keeps the N most
# fitting ships for ranked pools (worst, comfort, least played); others ignore it.

def _rated(ships: list[Ship]) -> list[Ship]:
    return [s for s in ships if s.score is not None]


def _days_since(s: Ship, now: datetime) -> float:
    return (now - s.last_battle).total_seconds() / 86400 if s.last_battle else float("inf")


POOLS: dict[str, Callable[[list[Ship], int, datetime], list[Ship]]] = {
    "all": lambda ships, n, now: list(ships),
    "worst": lambda ships, n, now: sorted(_rated(ships), key=lambda s: (s.score, s.ship_id))[:n],
    "comfort": lambda ships, n, now: sorted(_rated(ships), key=lambda s: (-s.score, s.ship_id))[:n],
    "least_played": lambda ships, n, now: sorted(ships, key=lambda s: (s.battles, s.ship_id))[:n],
    "stale": lambda ships, n, now: [s for s in ships if _days_since(s, now) >= 182],
    "never_won": lambda ships, n, now: [s for s in ships if s.wins == 0],
    "recent": lambda ships, n, now: [s for s in ships if _days_since(s, now) <= 30],
}
POOL_HELP = {
    "all": "every owned ship that passes the filters",
    "worst": "lowest score vs Jack's own class/tier average (needs 5+ battles)",
    "comfort": "highest score vs Jack's own class/tier average (needs 5+ battles)",
    "least_played": "fewest random battles",
    "stale": "not played in randoms for 6+ months (or never)",
    "never_won": "no random-battle wins yet",
    "recent": "played in randoms in the last 30 days",
}


def pool_ships(kind: str, ships: list[Ship], count: int = 15, now: datetime | None = None) -> list[Ship]:
    if kind not in POOLS:
        raise ValueError(f"Unknown pool {kind!r}; choose from {', '.join(POOLS)}")
    return POOLS[kind](ships, count, now or datetime.now())


# --- Weighting ----------------------------------------------------------------------------------

def weights(ships: list[Ship], mode: str, now: datetime | None = None) -> list[float]:
    """Relative odds per ship. Every weight is > 0, so any candidate can come up."""
    if mode == "uniform" or not ships:
        return [1.0] * len(ships)
    if mode == "worse":                      # lower score = likelier; unrated ships count as average
        sc = [s.score if s.score is not None else 1.0 for s in ships]
        top = max(sc)
        return [0.25 + (top - x) for x in sc]
    if mode == "fewer_battles":
        return [1 / (1 + s.battles) ** 0.5 for s in ships]
    if mode == "older":
        now = now or datetime.now()
        return [min(_days_since(s, now), 3650) / 30 + 1 for s in ships]
    raise ValueError(f"Unknown weighting {mode!r}; choose from {', '.join(WEIGHTS)}")


def pick(ships: list[Ship], mode: str = "uniform", rng: random.Random | None = None,
         now: datetime | None = None) -> Ship:
    if not ships:
        raise LookupError("No ships match: loosen the filters or pick another pool")
    rng = rng or random.Random()
    return rng.choices(ships, weights=weights(ships, mode, now), k=1)[0]


# --- Presets ------------------------------------------------------------------------------------

@dataclass
class Preset:
    name: str
    label: str                       # shown on stream: "WORST SHIPS"
    pool: str = "all"
    count: int = 15
    weighting: str = "uniform"
    no_repeat: bool = True
    joke: str = ""                   # card line: "from the worst ships pool: good luck"
    challenge: str = ""              # corner banner line, e.g. "no zoom" (optional)
    filters: Filters = field(default_factory=Filters)

    @classmethod
    def from_dict(cls, name: str, d: dict) -> Preset:
        d = dict(d)
        known = {f.name for f in fields(cls)} - {"name", "filters"}
        unknown = set(d) - known - {"filters"}
        if unknown:
            raise ValueError(f"Preset {name!r}: unknown key(s) {', '.join(sorted(unknown))}")
        p = cls(name=name, label=d.pop("label", name.replace("_", " ").upper()),
                filters=Filters.from_dict(d.pop("filters", None)), **d)
        p.validate()
        return p

    def validate(self) -> None:
        if self.pool not in POOLS:
            raise ValueError(f"Preset {self.name!r}: unknown pool {self.pool!r}")
        if self.weighting not in WEIGHTS:
            raise ValueError(f"Preset {self.name!r}: unknown weighting {self.weighting!r}")
        if self.count < 1:
            raise ValueError(f"Preset {self.name!r}: count must be at least 1")
        self.filters.validate()

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("name")
        return d


def candidates(preset: Preset, owned: Iterable[Ship], exclude: set[int] = frozenset(),
               now: datetime | None = None) -> list[Ship]:
    """Owned ships → filters → pool → minus this session's earlier picks (if no_repeat)."""
    filtered = apply_filters(owned, preset.filters)
    pooled = pool_ships(preset.pool, filtered, preset.count, now)
    if preset.no_repeat:
        pooled = [s for s in pooled if s.ship_id not in exclude]
    return sorted(pooled, key=lambda s: s.ship_id)          # stable order: same seed, same pick
