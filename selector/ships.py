"""Jack's ships for the selector: encyclopedia attributes + his random-battle record, from DuckDB.

Ratings are relative to Jack's *own* averages (server-wide expected values aren't in the public API):
    score = 0.5 * (win rate / group win rate) + 0.5 * (avg damage / group avg damage)
where the group is his battle-weighted average for the same class and tier (or tier band when that
tier has too few rated ships). 1.0 = his normal; below 1 = worse than usual. Ships with fewer than
MIN_RATED_BATTLES battles get no score.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import duckdb

MIN_RATED_BATTLES = 5
MIN_GROUP_SHIPS = 3
CLASS_NAMES = {"Destroyer": "DD", "Cruiser": "CA", "Battleship": "BB", "AirCarrier": "CV", "Submarine": "SS"}
CLASS_LABELS = {"Destroyer": "destroyer", "Cruiser": "cruiser", "Battleship": "battleship",
                "AirCarrier": "carrier", "Submarine": "submarine"}
NATION_LABELS = {"usa": "USA", "uk": "UK", "ussr": "USSR", "pan_asia": "Pan-Asia",
                 "pan_america": "Pan-America", "commonwealth": "Commonwealth", "europe": "Europe",
                 "netherlands": "Netherlands", "japan": "Japan", "germany": "Germany", "france": "France",
                 "italy": "Italy", "spain": "Spain"}
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X",
         11: "★"}


def tier_band(tier: int) -> str:
    return "low" if tier <= 4 else "mid" if tier <= 7 else "high"


def norm_name(name: str) -> str:
    """Case- and accent-insensitive key for matching names typed by hand (overrides, chat)."""
    s = unicodedata.normalize("NFKD", name.strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


@dataclass(frozen=True)
class Words:
    """What the pages and messages call the vehicles being spun, and the classes they come in."""
    vehicle: str = "ship"
    vehicles: str = "ships"
    place: str = "port"                       # where Jack keeps them
    classes: tuple[tuple[str, str], ...] = tuple(CLASS_NAMES.items())
    no_dates: bool = False                    # the API doesn't say when each was last played
    goals: tuple[tuple[str, str], ...] = ()   # what is left to do in one: extra filters (tanks only)

    def page(self) -> dict:
        return {"vehicle": self.vehicle, "vehicles": self.vehicles, "place": self.place,
                "classes": [list(c) for c in self.classes], "no_dates": self.no_dates,
                "goals": [list(g) for g in self.goals]}


SHIP_WORDS = Words()


@dataclass(frozen=True)
class Ship:
    ship_id: int
    name: str
    tier: int
    nation: str
    type: str                       # Destroyer / Cruiser / Battleship / AirCarrier / Submarine
    is_premium: bool = False
    is_special: bool = False
    battles: int = 0
    wins: int = 0
    damage: int = 0
    frags: int = 0
    survived: int = 0
    last_battle: datetime | None = None
    score: float | None = None      # see module docstring
    image: str | None = None        # largest available ship picture URL (Wargaming CDN), if synced
    goals: frozenset[str] = frozenset()     # see Words.goals

    @property
    def kind(self) -> str:
        return "premium" if self.is_premium else "special" if self.is_special else "tech tree"

    @property
    def win_rate(self) -> float | None:
        return 100 * self.wins / self.battles if self.battles else None

    @property
    def avg_damage(self) -> float | None:
        return self.damage / self.battles if self.battles else None

    @property
    def survival(self) -> float | None:
        return 100 * self.survived / self.battles if self.battles else None

    @property
    def test_ship(self) -> bool:
        """[Bracketed] names are Wargaming's test/rental copies (e.g. [Montana])."""
        return self.name.startswith("[")

    def to_card(self) -> dict:
        """What the overlays show."""
        return {
            "ship_id": self.ship_id, "name": self.name, "tier": self.tier,
            "tier_roman": ROMAN.get(self.tier, str(self.tier)), "nation": self.nation,
            "nation_label": NATION_LABELS.get(self.nation, self.nation.replace("_", " ").title()),
            "type": self.type, "class_label": CLASS_LABELS.get(self.type, self.type.lower()),
            "class_short": CLASS_NAMES.get(self.type, "?"), "kind": self.kind,
            "battles": self.battles, "wins": self.wins,
            "win_rate": None if self.win_rate is None else round(self.win_rate, 1),
            "avg_damage": None if self.avg_damage is None else round(self.avg_damage),
            "avg_kills": round(self.frags / self.battles, 2) if self.battles else None,
            "survival": None if self.survival is None else round(self.survival),
            "last_battle": self.last_battle.isoformat() if self.last_battle else None,
            "score": None if self.score is None else round(self.score, 2), "image": self.image,
        }


LATEST_SQL = """
WITH latest AS (SELECT max(snapshot_at) AS at FROM wg_snapshots WHERE account_id = ?)
SELECT s.ship_id, s.name, s.tier, s.nation, s.type, s.is_premium, s.is_special,
       st.battles, st.wins, st.damage_dealt, st.frags, st.survived_battles, st.last_battle_time
FROM wg_account_ship_stats_snapshots st
JOIN latest ON st.snapshot_at = latest.at
JOIN wg_ships s USING (ship_id)
WHERE st.account_id = ?
"""


def load_records(db_path: Path | str, account_id: int) -> tuple[dict[int, Ship], dict]:
    """Every ship in Jack's latest stats snapshot, plus the whole encyclopedia (for owned ships he has
    never played, which have no stats row). Returns ({ship_id: Ship}, info)."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(LATEST_SQL, [account_id, account_id]).fetchall()
        enc = con.execute("SELECT ship_id, name, tier, nation, type, is_premium, is_special "
                          "FROM wg_ships").fetchall()
        images = {}
        if con.execute("SELECT count(*) FROM information_schema.tables "
                       "WHERE table_name = 'wg_ship_images'").fetchall()[0][0]:
            images = dict(con.execute("""
                SELECT ship_id, coalesce(nullif(trim(large), ''), nullif(trim(medium), ''),
                                         nullif(trim(small), ''))
                FROM wg_ship_images
            """).fetchall())
        snap = con.execute("SELECT max(snapshot_at), arg_max(kind, snapshot_at) FROM wg_snapshots "
                           "WHERE account_id = ?", [account_id]).fetchall()[0]
    finally:
        con.close()
    ships: dict[int, Ship] = {}
    for sid, name, tier, nation, typ, prem, spec in enc:
        ships[sid] = Ship(sid, name, tier, nation, typ, bool(prem), bool(spec), image=images.get(sid))
    played = set()
    for sid, *_attrs, battles, wins, dmg, frags, surv, last in rows:
        played.add(sid)
        ships[sid] = replace(ships[sid], battles=battles or 0, wins=wins or 0, damage=dmg or 0,
                             frags=frags or 0, survived=surv or 0, last_battle=last)
    ships = rate(ships)
    return ships, {"snapshot_at": snap[0], "snapshot_kind": snap[1], "stats_ship_ids": played}


def rate(ships: dict[int, Ship]) -> dict[int, Ship]:
    """Attach `score` (see module docstring) to every ship with enough battles."""
    rated = [s for s in ships.values() if s.battles >= MIN_RATED_BATTLES]
    by_tier: dict[tuple, list[Ship]] = {}
    by_band: dict[tuple, list[Ship]] = {}
    for s in rated:
        by_tier.setdefault((s.type, s.tier), []).append(s)
        by_band.setdefault((s.type, tier_band(s.tier)), []).append(s)

    def avg(group: list[Ship]) -> tuple[float, float]:
        b = sum(s.battles for s in group)
        return sum(s.wins for s in group) / b, sum(s.damage for s in group) / b

    out = dict(ships)
    for s in rated:
        group = by_tier[(s.type, s.tier)]
        if len(group) < MIN_GROUP_SHIPS:
            group = by_band[(s.type, tier_band(s.tier))]
        g_wr, g_dmg = avg(group)
        parts = []
        if g_wr > 0:
            parts.append((s.wins / s.battles) / g_wr)
        if g_dmg > 0:
            parts.append((s.damage / s.battles) / g_dmg)
        out[s.ship_id] = replace(s, score=sum(parts) / len(parts) if parts else None)
    return out


def find_by_name(ships: dict[int, Ship], name: str) -> list[Ship]:
    """Exact accent/case-insensitive match first, then substring matches."""
    key = norm_name(name)
    exact = [s for s in ships.values() if norm_name(s.name) == key]
    return exact or [s for s in ships.values() if key in norm_name(s.name)]
