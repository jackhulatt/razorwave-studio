"""Facts across Jack's whole replays folder, for the side panel's cards (Jack, 11 Dec 2026: "most played"
this week, this month and this year as well as all time, and other cards viewers would find interesting).

Only the replay headers are read (date, ship, map, battle type), never the packets, so a scan of a few
hundred replays takes under a second. Read-only: nothing in the folder is written, moved or deleted.
Only the battle types Jack counts (Settings → Replays) are included."""

from __future__ import annotations

import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from live.replays.header import HeaderError, read_replay_header
from live.replays.watcher import VERSION_DIR

DATE_FORMAT = "%d.%m.%Y %H:%M:%S"
# the class letter in the vehicle code: 'PUSD510-Vampire-2' → D
CLASS_LETTERS = {"D": "DD", "C": "CA", "B": "BB", "A": "CV", "S": "SS"}
TOP = 5
MIN_BATTLES = 3                       # a period with fewer says too little to show


def replay_files(root: Path) -> list[tuple[Path, int]]:
    """Every finished replay, with its size, in the folder and its per-version folders
    (`replays/15.11.0.0`). Jack's own test folders (`_live_test`) and the game's live
    `temp.wowsreplay` are left out."""
    out: list[tuple[Path, int]] = []
    dirs = [root]
    try:
        dirs += sorted(Path(e.path) for e in os.scandir(root) if e.is_dir() and VERSION_DIR.match(e.name))
    except OSError:
        return out
    for d in dirs:
        try:
            out += [(Path(e.path), e.stat().st_size) for e in os.scandir(d)
                    if e.is_file() and e.name.endswith(".wowsreplay")
                    and not e.name.endswith("temp.wowsreplay")]
        except OSError:
            continue
    return out


def ship_class(vehicle: str) -> str | None:
    code = vehicle.partition("-")[0]
    return CLASS_LETTERS.get(code[3]) if len(code) > 3 else None


class ReplayStats:
    """Keeps each replay's header between scans: a new battle only reads the new file. Keyed on the
    file's size too, so a replay read while the game was still writing it is read again."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, int], dict | None] = {}

    def battles(self, root: Path, types) -> list[dict]:
        files = replay_files(root)
        keys = {(str(f), size): f for f, size in files}
        self._seen = {k: v for k, v in self._seen.items() if k in keys}
        for k, f in keys.items():
            if k not in self._seen:
                try:
                    h = read_replay_header(f)
                    h.update(when=datetime.strptime(h["started"], DATE_FORMAT), path=f, size=k[1])
                    self._seen[k] = h
                except (HeaderError, ValueError, KeyError):
                    self._seen[k] = None       # broken or half-written: skipped until its size changes
        wanted = set(types)
        return [h for h in self._seen.values() if h and h.get("match_group") in wanted]


def summarise(battles: list[dict], now: datetime, name=None, kind=None, order=None) -> dict:
    """Most played this week (from Monday), this month and this year; the maps and classes of this
    month. A period is left out when it has too few battles, or the same battles as a shorter one
    (early in the month, "this month" would only repeat "this week"). `name(ship_id)` gives the
    selector's proper ship name; the file's own name is the fallback. `kind(battle)` gives its class and
    `order` the classes' order on the card (Warships' own by default)."""
    kind = kind or (lambda h: ship_class(h.get("vehicle", "")))
    order = order or CLASS_LETTERS.values()

    def ship_name(h: dict) -> str:
        return (name(h.get("ship_id")) if name else None) or h.get("ship_name") or "Unknown ship"

    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    starts = [("week", "This week", day - timedelta(days=day.weekday())),
              ("month", "This month", day.replace(day=1)),
              ("year", "This year", day.replace(month=1, day=1))]
    periods, last = [], -1
    for key, label, start in starts:
        inside = [h for h in battles if start <= h["when"] <= now]
        if len(inside) < MIN_BATTLES or len(inside) == last:
            continue
        last = len(inside)
        top = Counter(ship_name(h) for h in inside).most_common(TOP)
        periods.append({"key": key, "label": label, "battles": len(inside),
                        "ships": len({ship_name(h) for h in inside}),
                        "top": [{"name": n, "battles": c} for n, c in top]})
    month = [h for h in battles if starts[1][2] <= h["when"] <= now]
    maps = Counter(h["map"] for h in month if h.get("map")).most_common(TOP)
    classes = Counter(c for c in map(kind, month) if c)
    first = min((h["when"] for h in battles), default=None)
    return {
        "periods": periods,
        "maps": [{"name": n, "battles": c} for n, c in maps] if len(month) >= MIN_BATTLES else [],
        "classes": {k: classes[k] for k in order if classes[k]}
                   if len(month) >= MIN_BATTLES else {},
        "month_label": now.strftime("%B"),
        "total": len(battles),
        "since": first.strftime("%B %Y") if first else None,
    }
