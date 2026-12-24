"""Every tank's proper name, tier, class and nation, from Wargaming's public list. Kept in data/live, so
the app only asks once a week and works offline afterwards."""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

API = "https://api.worldoftanks.asia/wot/"       # Jack's Tanks account is on ASIA
MAX_AGE = 7 * 24 * 3600
CLASSES = {"lightTank": "LT", "mediumTank": "MT", "heavyTank": "HT", "AT-SPG": "TD", "SPG": "SPG"}
NATIONS = {"usa": "USA", "uk": "UK", "ussr": "USSR", "czech": "Czechoslovakia"}
ROMAN = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")


def fetch_vehicles() -> dict:
    from wows.client import WGClient
    from wows.config import get_wg_settings
    client = WGClient(get_wg_settings().application_id, API, retries=1)
    return client.call("encyclopedia/vehicles", fields="tank_id,name,tier,type,nation,tag,is_premium,"
                       "images.big_icon,next_tanks",
                       language="en")["data"]


def tag_name(tag: str) -> str:
    """'GB159_FV4602_Victorious' → 'FV4602 Victorious'."""
    return re.sub(r"^[A-Za-z]+\d+_", "", tag).replace("_", " ").strip() or "Unknown tank"


class Vehicles:
    def __init__(self, path: Path, fetch: Callable[[], dict] = fetch_vehicles):
        self.path, self.fetch = path, fetch
        self.tanks: dict[int, dict] = {}
        self.tags: dict[str, dict] = {}
        self.rows: dict[int, dict] = {}              # as Wargaming sends them, for the spin
        self._lock = threading.Lock()                # the watcher and the spin both load it

    def load(self) -> str | None:
        """Read the saved list, and fetch a new one when it's missing or old. Returns a problem, if any."""
        with self._lock:
            return self._load()

    def _load(self) -> str | None:
        age = None
        try:
            self._use(json.loads(self.path.read_text(encoding="utf-8")))
            age = time.time() - self.path.stat().st_mtime
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        full = all("next_tanks" in t for t in self.rows.values())      # saved before the grinds needed it?
        if self.tanks and full and age is not None and age < MAX_AGE:
            return None
        try:
            rows = {k: v for k, v in self.fetch().items() if v}
            self._use(rows)
        except Exception as exc:                     # offline: the old list, or the replay's own names
            return f"Couldn't update the tank list ({type(exc).__name__})"
        from ..store import write_json_atomic
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(self.path, rows)
        except OSError as exc:
            return f"Couldn't save the tank list ({exc.strerror or exc})"
        return None

    def _use(self, rows: dict) -> None:
        tanks, tags = {}, {}
        for key, t in rows.items():
            card = {"ship_id": int(key), "name": t["name"], "tier": t["tier"],
                    "tier_roman": ROMAN[t["tier"]] if 0 < t["tier"] < len(ROMAN) else str(t["tier"]),
                    "class_short": CLASSES.get(t["type"]),
                    "nation_label": NATIONS.get(t["nation"], t["nation"].title())}
            tanks[int(key)] = tags[t["tag"]] = card
        if not tanks:
            raise ValueError("empty tank list")
        self.tanks, self.tags = tanks, tags
        self.rows = {int(k): t for k, t in rows.items()}

    def card(self, tank_id: int | None = None, tag: str = "") -> dict | None:
        """What the overlay shows. A tank the list doesn't have is named from the replay, or not at all."""
        found = self.tanks.get(tank_id) or self.tags.get(tag)
        if found:
            return dict(found)
        return {"ship_id": tank_id, "name": tag_name(tag)} if tag else None
