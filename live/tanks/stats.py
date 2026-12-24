"""Most played, maps and classes from the Tanks replays folder, in the shape the overlay's cards already
use (live/replays/stats.py). Headers only, read-only; each file is read once."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from live.replays.stats import summarise

from .replay import TankReplayError, read_header
from .vehicles import CLASSES, Vehicles
from .watcher import TEMP


class TankStats:
    def __init__(self) -> None:
        self._seen: dict[tuple, dict | None] = {}

    def scan(self, root: Path) -> list[dict]:
        """One header per battle: the game can keep a second copy of the latest one."""
        try:
            found = [(e.path, (s := e.stat()).st_size, s.st_mtime) for e in os.scandir(root / "replays")
                     if e.name.endswith(".wotreplay") and e.name != TEMP]
        except OSError:
            found = []
        seen = {}
        for key in found:
            try:
                seen[key] = self._seen[key] if key in self._seen else read_header(Path(key[0]))
            except TankReplayError:
                seen[key] = None                     # half-written: read again when it changes
        self._seen = seen
        return list({(h["at"], h["vehicle"]): h for h in seen.values() if h}.values())

    def map_name(self, root: Path | None, code: str | None) -> str | None:
        """The map's name as the game writes it ('128_last_frontier_v' is Outpost), learnt from earlier
        replays. None for a map not played yet: no name is better than a wrong one."""
        if root is None or not code:
            return None
        return next((h["map"] for h in self.scan(root) if h["map_code"] == code and h["map"]), None)

    def summary(self, root: Path, vehicles: Vehicles, now: datetime) -> dict:
        rows = []
        for h in self.scan(root):
            if h["random"]:
                card = vehicles.card(tag=h["vehicle"]) or {}
                rows.append({"when": datetime.fromtimestamp(h["at"]), "ship_name": card.get("name"),
                             "map": h["map"], "class": card.get("class_short")})
        return summarise(rows, now, kind=lambda r: r["class"], order=CLASSES.values())
