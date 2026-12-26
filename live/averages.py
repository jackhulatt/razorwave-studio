"""A fair damage number for the vehicle Jack is in, for the "over or under" prediction.

His own average in it (Wargaming, through the ship and tank selectors) counts for more with every battle.
A vehicle he has hardly played leans on what players typically do in it, times how he usually compares.
Wargaming's API only gives one player's figures, so the typical ones come from two public lists, fetched
once a week and kept in ``data/live/damage.json``. Nothing about Jack is sent.
"""

from __future__ import annotations

import json
import statistics
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .store import write_json_atomic

SOURCES = {"wows": "https://api.wows-numbers.com/personal/rating/expected/json/",
           "wot": "https://static.modxvm.com/wn8-data-exp/json/wn8exp.json"}
MAX_AGE = 7 * 86400
LEAN = 10                        # the typical figure counts as this many battles
ENOUGH = 50                      # battles before "how he usually compares" means anything
OWN_ONLY = 5                     # battles needed when there's no typical figure


def _download(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read(5_000_000))


def _read(title: str, raw: dict) -> dict[int, float]:
    if title == "wows":                              # a ship nobody plays is an empty list
        pairs = [(k, v.get("average_damage_dealt")) for k, v in raw["data"].items() if isinstance(v, dict)]
    else:
        pairs = [(r["IDNum"], r["expDamage"]) for r in raw["data"]]
    return {int(k): round(float(v), 1) for k, v in pairs if v}


def nice(damage: float) -> int:
    """Round to a number that reads well: 5,000s, 1,000s, 100s or 50s."""
    step = 5000 if damage >= 40000 else 1000 if damage >= 10000 else 100 if damage >= 1000 else 50
    return max(step, int(damage / step + 0.5) * step)


class Averages:
    def __init__(self, path: Path, download: Callable[[str], dict] = _download):
        self.path, self.download = path, download
        self.typical: dict[str, dict[int, float]] = {t: {} for t in SOURCES}
        self.at = dict.fromkeys(SOURCES, 0.0)
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            for title in SOURCES:
                self.typical[title] = {int(k): float(v) for k, v in saved[title]["damage"].items()}
                self.at[title] = float(saved[title]["at"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass                                     # it's only a copy: fetched again

    def refresh(self) -> None:
        """Runs on its own thread. A list that can't be fetched keeps the copy from last time."""
        for title, url in SOURCES.items():
            if time.time() - self.at[title] < MAX_AGE:
                continue
            try:
                if found := _read(title, self.download(url)):
                    self.typical[title], self.at[title] = found, time.time()
            except Exception as exc:                 # noqa: BLE001 - somebody else's site: anything can come back
                print(f"  couldn't fetch typical damage for {title}: {exc}", flush=True)
        try:
            write_json_atomic(self.path, {t: {"at": self.at[t], "damage": self.typical[t]} for t in SOURCES})
        except OSError as exc:
            print(f"  couldn't save typical damage: {exc}", flush=True)

    def start(self) -> None:
        threading.Thread(target=self.refresh, name="typical-damage", daemon=True).start()

    def line(self, title: str, vehicle_id: int | None, vehicles: dict) -> int | None:
        """The number to go over or under, or None when there's nothing fair to go on. ``vehicles``: the
        selector's, by id."""
        typical, mine = self.typical[title], vehicles.get(vehicle_id)
        battles, damage = (mine.battles, mine.damage) if mine else (0, 0)
        usual = typical.get(vehicle_id)
        if usual is None and mine:                   # too new for the list: others of its tier and class
            usual = statistics.median([typical[i] for i, v in vehicles.items() if i in typical
                                       and (v.tier, v.type) == (mine.tier, mine.type)] or [0]) or None
        if usual is None:
            return nice(damage / battles) if battles >= OWN_ONLY and damage else None
        played = [(v.battles, v.damage, typical[i]) for i, v in vehicles.items()
                  if v.battles and i in typical]
        if sum(b for b, _, _ in played) >= ENOUGH:
            usual *= min(2.0, max(0.5, sum(d for _, d, _ in played) / sum(b * t for b, _, t in played)))
        return nice((damage + LEAN * usual) / (battles + LEAN))
