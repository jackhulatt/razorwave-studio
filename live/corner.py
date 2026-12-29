"""The overlay's top right corner between battles: which cards take turns there, and the numbers on them
(docs/build/16-overlay-look.md, "What the corner shows between battles").

Last battle and Best battle tonight come from tonight's game. Best performer and Top this month come from
the replays folder, on stream or off. ``MonthReader`` reads those on its own thread, one at a time and never
during a battle. A Warships replay takes about a third of a second and can stop being readable after a patch,
so its numbers are kept in ``data/live/ship-results.json``. Tanks replays open with their results: nothing to
keep.

Only Jack's own numbers, and the replays are only ever read.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path

from .replays.stats import MIN_BATTLES, ReplayStats
from .store import write_json_atomic
from .tanks.replay import TankReplayError, read_replay
from .tanks.watcher import TEMP

LAST_S, GRINDS_S, POOL_S = 30.0, 30.0, 30.0       # each card's turn: tonight and what's next get the most
QUEUE_S = 20.0                                    # how long the next result waits, when two come at once
BEST_S, MONTH_S = 15.0, 5.0                       # best battle tonight, and each card about the month
TONIGHT_BEST, MONTH_BEST = 3, 5      # battles before "best" means anything: the first would always be one
PERFORMER = 5                        # battles this month before a ship or tank can be the best performer
NEARLY_ALL = .95                     # of the month's battles must be read before one is called its best
KEYS = ("files", "at", "vehicle", "name", "damage", "kills", "seen")
KINDS = ("last", "best", "performer", "top")                  # each can be turned off in the Dashboard

LOOK_EVERY = 30.0                    # seconds between looks at the folder
TRY_AGAIN = 1800.0                   # an unreadable replay: the definitions may be extracted by then
SETTLED = 60.0                       # a newer file may still be being written
SAVE_EVERY = 20


# ---- the month, from battles as MonthReader lists them (KEYS) ------------------------------------
# files: the game can keep two copies of a Tanks battle. seen: its numbers have been read
def _month(day: datetime) -> datetime:
    return day.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def in_month(battles: Iterable[dict], now: datetime, back: int = 0) -> list[dict]:
    """This month's battles, or with ``back=1`` last month's."""
    start, end = _month(now), now
    if back:
        start, end = _month(start - timedelta(days=1)), start - timedelta(microseconds=1)
    return [b for b in battles if start.timestamp() <= b["at"] <= end.timestamp()]


def _by_vehicle(battles: list[dict]) -> list[list[dict]]:
    found: dict = {}
    for b in battles:
        found.setdefault(b["vehicle"], []).append(b)
    return list(found.values())


def most_played(battles: list[dict]) -> list[dict]:
    """Every battle in the most played one, or [] if nothing has enough. A tie goes to the one played last."""
    top = max(_by_vehicle(battles), key=lambda g: (len(g), max(b["at"] for b in g)), default=[])
    return top if len(top) >= MIN_BATTLES else []


def _read(battles: list[dict]) -> list[dict]:
    return [b for b in battles if b["damage"] is not None]


def numbers(battles: list[dict]) -> dict:
    """What a month's card shows. ``battles`` counts every one, the rest only those that could be read."""
    read = _read(battles)
    out = {"battles": len(battles)}
    if read:
        out |= {"average": round(sum(b["damage"] for b in read) / len(read)),
                "kills": sum(b["kills"] or 0 for b in read), "best": max(b["damage"] for b in read)}
    return out


def month_top(battles: list[dict], now: datetime) -> dict | None:
    """The most played this month. In its first days nothing has enough battles, so the month before's."""
    for back in (0, 1):
        if group := most_played(in_month(battles, now, back)):
            label = f"Top in {(_month(now) - timedelta(days=1)).strftime('%B')}" if back else "Top this month"
            return {"vehicle": group[0]["vehicle"], "name": group[0]["name"], "label": label,
                    **numbers(group)}
    return None


def month_performer(battles: list[dict], typical: dict[int, float], now: datetime) -> dict | None:
    """The ship or tank he beats its typical damage by the most in. Plain damage would nearly always pick a
    big battleship. Nothing when he's at or under it in everything."""
    best = None
    for group in _by_vehicle(in_month(battles, now)):
        usual, read = typical.get(group[0]["vehicle"]), _read(group)
        if not usual or len(read) < PERFORMER:
            continue
        over = round(100 * (sum(b["damage"] for b in read) / len(read) / usual - 1))
        rank = (over, len(group), max(b["at"] for b in group))
        if over > 0 and (best is None or rank > best[0]):
            best = rank, group
    if best is None:
        return None
    (over, *_), group = best
    return {"vehicle": group[0]["vehicle"], "name": group[0]["name"], "label": "Best performer this month",
            "versus": over, **numbers(group)}


def to_read(battles: list[dict], now: datetime) -> list[dict]:
    """The ones whose numbers a card needs, newest first: all of this month's, and last month's most played
    while that's the one to show."""
    month = in_month(battles, now)
    wanted = month if most_played(month) else month + most_played(in_month(battles, now, 1))
    return sorted((b for b in wanted if not b["seen"]), key=lambda b: -b["at"])


# ---- tonight ----------------------------------------------------------------------------------
def damage(battle: dict) -> int | None:
    return (battle.get("replay") or {}).get("damage")


def _at(battle: dict) -> float:
    return datetime.fromisoformat(battle["started"]).timestamp()


def best_tonight(tonight: list[dict]) -> dict | None:
    """The most damage, from the second battle on. The first to do it keeps it."""
    read = [b for b in tonight if damage(b) is not None]
    return max(read, key=lambda b: (damage(b), -b["n"])) if len(read) > 1 else None


def how_good(battle: dict, tonight: list[dict], month: list[dict], now: datetime) -> str | None:
    """Whether this is the "month"'s best battle, or "tonight"'s. Equalling the best doesn't count."""
    mine = damage(battle)
    if mine is None:
        return None
    others = {b.get("replay_file"): damage(b) for b in tonight if b is not battle}
    read = [d for d in others.values() if d is not None]
    if read and mine <= max(read):                   # tonight's may not be in the month's list yet
        return None
    rest = [b for b in in_month(month, now) if battle.get("replay_file") not in b["files"]]
    # tonight's own numbers are there before the reader gets to their replays
    mates = [next((others[f] for f in b["files"] if f in others), b["damage"]) for b in rest]
    known = [d for d in mates if d is not None]
    seen = sum(b["seen"] or any(f in others for f in b["files"]) for b in rest)
    if (len(known) + 1 >= MONTH_BEST and seen >= NEARLY_ALL * len(rest) and mine > max(known)
            and _at(battle) >= _month(now).timestamp()):
        return "month"
    return "tonight" if len(read) + 1 >= TONIGHT_BEST else None


# ---- reading the month --------------------------------------------------------------------------
class MonthReader(threading.Thread):
    """``title()`` is the current game, and ``wanted()`` what to look at for it, or None: {"title", "root",
    "types", "vehicle"}. ``vehicle(tag)`` gives a tank's id and name. ``busy()`` is True during a battle.
    ``read(path)`` gives a Warships replay's results or raises. ``post(title, battles)`` gets this month's and
    last month's battles, once everything a card needs has been tried."""

    def __init__(self, path: Path, title: Callable[[], str], wanted: Callable[[], dict | None],
                 busy: Callable[[], bool],
                 read: Callable[[Path], dict], post: Callable[[str, list[dict]], None],
                 clock: Callable[[], float] = time.time):
        super().__init__(name="live-month", daemon=True)
        self.path, self.title, self.wanted, self.busy = path, title, wanted, busy
        self.read, self.post, self.clock = read, post, clock
        self.headers = ReplayStats()
        self.tanks: dict[tuple, dict | None] = {}     # (path, size, mtime) → what it says
        self.failed: dict[tuple[str, int], float] = {}
        self.look_at, self.looked = float("-inf"), ""
        self.sent: tuple | None = None
        self._halt = threading.Event()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.kept = {str(k): {"size": int(v["size"]), "damage": v["damage"], "kills": v["kills"]}
                         for k, v in saved.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.kept = {}                            # only a copy: read again from the replays

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        while not self._halt.wait(1.0):
            try:
                self.tick()
            except Exception as exc:                  # a nicety: the other cards carry on
                print(f"  couldn't read this month's battles: {type(exc).__name__}: {exc}", flush=True)
                self.look_at = self.clock() + LOOK_EVERY

    def tick(self) -> None:
        title, now = self.title(), self.clock()
        if self.busy() or title == self.looked and now < self.look_at:
            return
        self.looked, self.look_at = title, now + LOOK_EVERY
        want = self.wanted()
        if want is None:
            return
        battles = self.tank_battles(want) if want["title"] == "wot" else self.ship_battles(want)
        if want["title"] != "wot" and not self.read_ships(battles):
            self.look_at = float("-inf")              # a battle started part way: carry on after it
            return
        found = [{k: b[k] for k in KEYS} for b in battles]
        if (want["title"], found) != self.sent:
            self.sent = want["title"], found
            self.post(want["title"], found)

    def _recent(self, at: float) -> bool:
        now = datetime.fromtimestamp(self.clock())
        return at >= _month(_month(now) - timedelta(days=1)).timestamp()

    # -- Warships ----------------------------------------------------------------------------------
    def ship_battles(self, want: dict) -> list[dict]:
        out = []
        for h in self.headers.battles(want["root"], want["types"]):
            at = h["when"].timestamp()
            if h["ship_id"] and self._recent(at):
                kept = self.kept.get(h["path"].name) or {}
                fits = kept.get("size") == h["size"]
                out.append({"files": [h["path"].name], "path": h["path"], "size": h["size"], "at": at,
                            "vehicle": h["ship_id"], "name": h["ship_name"], "seen": fits,
                            "damage": kept["damage"] if fits else None,
                            "kills": kept["kills"] if fits else None})
        return out

    def read_ships(self, battles: list[dict]) -> bool:
        """Read what's missing. False when it had to stop."""
        now, fresh, done = self.clock(), 0, True
        for b in to_read(battles, datetime.fromtimestamp(now)):
            if self._halt.is_set() or self.busy():
                done = False
                break
            name = b["path"].name
            key = name, b["size"]
            if self.clock() - self.failed.get(key, float("-inf")) < TRY_AGAIN:
                continue
            try:
                if now - b["path"].stat().st_mtime < SETTLED:
                    continue
                r = self.read(b["path"])
            except Exception:                         # whatever is wrong with it, the rest go on
                self.failed[key] = self.clock()
                continue
            b.update(damage=r.get("damage"), kills=r.get("kills"), seen=True)
            self.kept[name] = {"size": b["size"], "damage": b["damage"], "kills": b["kills"]}
            fresh += 1
            if fresh % SAVE_EVERY == 0:
                self._save()
        if fresh % SAVE_EVERY:
            self._save()
        return done

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(self.path, self.kept)
        except OSError as exc:
            print(f"  couldn't save this month's battles: {exc}", flush=True)

    # -- Tanks -------------------------------------------------------------------------------------
    def tank_battles(self, want: dict) -> list[dict]:
        """One per battle: the game can keep a second copy of the latest one."""
        try:
            files = [(f, (s := f.stat()).st_size, s.st_mtime) for f in (want["root"] / "replays").iterdir()
                     if f.name.endswith(".wotreplay") and f.name != TEMP]
        except OSError:
            files = []
        seen = {}
        for key in files:
            if key in self.tanks:
                seen[key] = self.tanks[key]
                continue
            try:
                seen[key] = read_replay(key[0])
            except TankReplayError:
                seen[key] = None                      # half-written: read again when it changes
        self.tanks = seen
        out = {}
        for (path, _size, _mtime), h in seen.items():
            if h is None or not h["random"] or not self._recent(h["at"]):
                continue
            vehicle, name = want["vehicle"](h["vehicle"])
            r = h["results"] or {}
            row = {"files": [path.name], "at": h["at"], "vehicle": vehicle, "name": name,
                   "damage": r.get("damage"), "kills": r.get("kills"), "seen": bool(r)}
            if copy := out.get((h["at"], vehicle)):
                row = {**(row if r else copy), "files": sorted([*copy["files"], path.name])}
            out[h["at"], vehicle] = row
        return sorted(out.values(), key=lambda b: b["at"])
