"""The XP on every tank Jack plays, and which grinds are on stream.

Wargaming doesn't publish the XP on a tank, but the game writes enough down to work it out, whether or not
this app is open:

- Its log often has the exact XP on a tank: after about half of the battles, after research, and after a
  bonus on the results screen (which no replay has). Whenever it does, the tank's record takes that number.
- Every finished replay adds its total XP (after bonuses, never free XP: checked against the garage on
  24 December 2026). They fill the gaps in between.
- Wargaming's own battle count says when a result is missing.
- With the small game mod in `live/tanks/mod`, the game itself writes the exact XP on every tank and
  everything researched whenever he's in the garage. It's optional: without it, or if a patch breaks it, the
  rest still works.

So the app catches up when it starts, however long it was closed. A tank whose XP it doesn't know yet says so.

`Grinds` belongs to the main loop. `GrindThread` reads the game's folder and asks Wargaming, and hands what
it finds to the main loop. Read-only in the game folder.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .replay import TankReplayError, read_replay
from .vehicles import API, Vehicles
from .watcher import TEMP

MAX_SHOWN = 4                    # on stream at once, and pinned at most
MAX_XP = 10_000_000
VERSION = 2
SETTLING = 900.0                 # Wargaming's count can trail for a few minutes after he types the XP
SETTLING_FOLLOWED = 6 * 3600.0   # and for hours after battles; nobody is waiting on a tank just followed
FIRST_DAYS = 7 * 24 * 3600.0     # how far back the first run reads
LOOK_BACK = 2 * 24 * 3600.0      # and later ones, before the last replay seen: a result can come late
STALE = 7 * 24 * 3600.0          # not played for this long while others were: off the stream unless pinned
SCAN_EVERY = 60.0
ASK_EVERY = 600.0                # Wargaming's battle counts
ASK_AGAIN = 120.0                # sooner when replays seem to be missing: twice before saying so
LOG_LAG = 10.0                   # a battle's replay is saved up to a few seconds after the log has its XP
TANK_TYPE = 1                    # an id's last four bits: a tank, not a module
MAX_OTHERS = 60                  # tanks on the dashboard's list
ASK_TANKS = 30                   # the tanks played last, whose battles are checked with Wargaming
MAX_ASK = 100                    # Wargaming's limit for one question
MOD_FILE = Path("mods/configs/razorwave_xp.json")
MOD_FORMAT = 1
MOD_LAG = 120.0                  # a battle can be over this long before the game's XP has it in
MAX_LOG = 256 * 1024 * 1024      # the log is about 10 MB a day; never read more than this at once

TANK_XP = re.compile(rb"'vehTypeXP': \{([^{}]*)\}")
UNLOCKS = re.compile(rb"'unlocks': set\(\[([\dL, ]*)\]\)")
BONUS = re.compile(rb"'applyAdditional(?:WoTPlus)?XPCount': [1-9]")


def module_path(tree: dict, target: int) -> dict[int, int] | None:
    """The modules that must be researched before `target` → their XP, starting from a stock tank."""
    nodes = {int(k): v for k, v in (tree or {}).items()}

    def path(i: int, seen: frozenset) -> dict[int, int]:
        if nodes[i].get("is_default"):
            return {}
        parents = [p for p, n in nodes.items() if i in (n.get("next_modules") or []) and p not in seen]
        before = min((path(p, seen | {i}) for p in parents), key=lambda m: sum(m.values()), default={})
        return {**before, i: int(nodes[i].get("price_xp") or 0)}
    return min((path(i, frozenset()) for i, n in nodes.items() if target in (n.get("next_tanks") or [])),
               key=lambda m: sum(m.values()), default=None)


def module_cost(tree: dict, target: int) -> int | None:
    path = module_path(tree, target)
    return None if path is None else sum(path.values())


def read_update(line: bytes) -> dict | None:
    """What a line of the game's log says about XP: the exact XP on tanks, anything researched, and whether
    a results-screen bonus was used. Only these numbers are kept. The game cuts very long lines short."""
    if b"onClientUpdate: diff" not in line:
        return None
    xp = {int(k): 0 if v == b"None" else int(v) for m in TANK_XP.finditer(line)
          for k, v in re.findall(rb"(\d+): (\d+|None)", m[1])}
    unlocks = [int(i) for m in UNLOCKS.finditer(line) for i in re.findall(rb"\d+", m[1])]
    if not xp and not unlocks:
        return None
    try:
        at = datetime.strptime(line[1:24].decode(), "%Y-%m-%d %H:%M:%S.%f").timestamp()
    except ValueError:
        return None
    return {"at": at, "xp": xp, "unlocks": unlocks, "bonus": len(xp) == 1 and bool(BONUS.search(line))}


def read_builds(raw) -> dict[int, dict]:
    """Tank → its equipment and crew skills, from version 1.1.0 of the mod. A bad one is left out, and never
    costs Jack the XP."""
    out = {}
    for tank_id, b in raw.items() if isinstance(raw, dict) else ():
        try:
            build = {k: [" ".join(x.split()) for x in b[k] if x.strip()] for k in ("equipment", "skills")}
            out[int(tank_id)] = build
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    return out


def read_garage(root: Path, account: int | None) -> dict | None:
    """What the game mod saved: the exact XP on every tank and everything researched, plus the builds it has
    seen (``read_builds``). None if there's no file, it's half-written, or it isn't this account's."""
    try:
        d = json.loads((root / MOD_FILE).read_bytes())
        if d["format"] != MOD_FORMAT or d["account"] != account:
            return None
        xp = {int(k): int(v) for k, v in d["xp"].items()}
        found = {"at": float(d["at"]), "xp": xp, "unlocks": [int(i) for i in d["unlocks"]]}
        if builds := read_builds(d.get("builds")):
            found["builds"] = builds
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    sound = found["unlocks"] and all(v >= 0 for v in xp.values()) and found["at"] < time.time() + 60
    return found if sound else None


def battle_key(at: float, tank_id: int) -> str:
    return f"{int(at)}-{tank_id}"


def _whole(raw, low: int, what: str) -> int:
    try:
        value = int(str(raw).replace(",", "").replace(" ", ""))
    except ValueError:
        raise ValueError(f"{what}: type a whole number") from None
    if not low <= value <= MAX_XP:
        raise ValueError(f"{what}: between {low:,} and {MAX_XP:,}")
    return value


class Grinds:
    """An XP record for every tank Jack plays, and which of them are on stream: the ones he pinned, then the
    ones he played last. A record is never dropped, so any tank can come back with its XP up to date."""

    def __init__(self, vehicles: Vehicles, saved: dict | None = None,
                 clock: Callable[[], float] = time.time):
        self.vehicles, self.clock = vehicles, clock
        self.tanks: dict[int, dict] = {}
        self.unlocked: dict[int, float] = {}      # tanks and modules the log saw being researched → when
        self.have: set[int] = set()               # other tanks he has: played, by Wargaming's own count
        self.garage: dict[int, int] = {}          # from the game mod: the XP on every tank (none: not listed)
        self.garage_at = 0.0                      # and when it wrote that; 0: never
        self.researched_all: set[int] = set()     # and everything he has researched
        self.undo: dict | None = None             # the last tank that was finished by itself
        self.modules: dict[str, int] = {}         # "from-to" → XP for the modules needed first
        self.paths: dict[str, dict[int, int]] = {}      # "from-to" → those modules and the XP for each
        self.lookups: list[tuple[int, int]] = []  # asked for by the dashboard's form
        self.start = self.looked = clock() - FIRST_DAYS      # read the log from here; replays seen up to here
        self.dirty = False
        self.changes = 0                          # goes up when the thread should look again from scratch
        if isinstance(saved, dict) and saved.get("version") in (1, VERSION):
            self._load(_from_v1(saved) if saved["version"] == 1 else saved)

    def _load(self, saved: dict) -> None:
        for t in saved.get("tanks") or []:
            if self._sound(t):
                new = self._new(t["tank_id"], t["since"])
                self.tanks[t["tank_id"]] = {**new, **{k: t[k] for k in new if k in t}}
        undo = saved.get("undo")
        if isinstance(undo, dict) and undo.get("tank_id") in self.tanks and undo.get("new_id") in self.tanks:
            self.undo = undo
        self.unlocked = {int(k): float(v) for k, v in (saved.get("unlocked") or {}).items()}
        self.have = {int(i) for i in saved.get("have") or []}
        self.modules = {str(k): int(v) for k, v in (saved.get("modules") or {}).items()}
        self.paths = {str(k): {int(i): int(x) for i, x in v.items()}
                      for k, v in (saved.get("paths") or {}).items()}
        self.garage = {int(k): int(v) for k, v in (saved.get("garage") or {}).items()}
        self.garage_at = float(saved.get("garage_at") or 0.0)
        self.researched_all = {int(i) for i in saved.get("researched_all") or []}
        self.start = float(saved.get("start") or self.start)
        self.looked = float(saved.get("looked") or self.looked)

    @staticmethod
    def _sound(t) -> bool:
        return (isinstance(t, dict) and isinstance(t.get("tank_id"), int) and isinstance(t.get("base"), int)
                and isinstance(t.get("since"), int | float) and isinstance(t.get("counted"), dict))

    def to_dict(self) -> dict:
        return {"version": VERSION, "tanks": list(self.tanks.values()), "undo": self.undo,
                "unlocked": self.unlocked, "have": sorted(self.have), "modules": self.modules,
                "paths": self.paths, "garage": self.garage, "garage_at": self.garage_at,
                "researched_all": sorted(self.researched_all), "start": self.start, "looked": self.looked}

    def _changed(self, rescan: bool = False) -> None:
        self.dirty = True
        self.changes += rescan

    @staticmethod
    def _new(tank_id: int, since: float) -> dict:
        return {"tank_id": tank_id,
                "base": 0, "known": False,             # `known`: base is what's on the tank, not a guess
                "since": since, "counted": {}, "saved": {},
                "exact_at": 0.0,                       # when the game last logged the XP on it
                "typed": False,                        # Jack typed the XP himself
                "last": 0.0,                           # his last battle in it
                "next_id": None, "chosen": 0.0,        # None: the only tank left to research, if there's one
                "need": None, "from": 0.0,             # None: worked out. Else typed by Jack, at this time
                "pinned": 0.0, "hidden": False, "stay": False,
                "battles0": None, "asked": None, "missing": 0, "missing_now": 0}

    def _ensure(self, tank_id: int, at: float) -> dict:
        """This tank's record. A new one starts from zero if the log saw it being researched; otherwise
        its XP isn't known until the game logs it or Jack types it."""
        if tank_id not in self.tanks:
            got = self.unlocked.get(tank_id)
            t = self.tanks[tank_id] = self._new(tank_id, at if got is None else got)
            if got is not None:
                t.update(known=True, battles0=0)
            if self.garage_at:                        # the game mod knows every tank
                t.update(base=self.garage.get(tank_id, 0), known=True, exact_at=self.garage_at)
            self._changed()
        return self.tanks[tank_id]

    # -- what the game says ------------------------------------------------------------------------
    def next_tanks(self, tank_id: int) -> dict[int, int]:
        """The tanks this one leads to → their XP. Empty for premium tanks and ends of lines."""
        found = (self.vehicles.rows.get(tank_id) or {}).get("next_tanks") or {}
        return {int(k): int(v or 0) for k, v in found.items() if int(k) in self.vehicles.rows}

    def _name(self, tank_id: int | None) -> str:
        return (self.vehicles.tanks.get(tank_id) or {}).get("name") or "Unknown tank"

    def get(self, tank_id: int | None) -> dict | None:
        return self.tanks.get(tank_id)

    @staticmethod
    def total(t: dict) -> int:
        return t["base"] + sum(t["counted"].values())

    def _last(self, tank_id: int | None) -> float:
        return (self.tanks.get(tank_id) or {}).get("last") or 0.0

    def left(self, t: dict) -> dict[int, int]:
        """The tanks after this one that he doesn't have yet, as far as the app knows."""
        return {i: x for i, x in self.next_tanks(t["tank_id"]).items() if not self._got_tank(i)}

    def _got_tank(self, i: int) -> bool:
        return self._has(i) or i in self.have or bool(self._last(i))

    def _choices(self, t: dict) -> list[dict]:
        """Every tank after this one, for the dashboard's "Going for" menu. `got`: he has it already."""
        return [{"id": i, "name": self._name(i), "xp": x, "got": self._got_tank(i)}
                for i, x in self.next_tanks(t["tank_id"]).items()]

    def _has(self, i: int) -> bool:
        """This tank or module is researched, as far as the log or the game mod says."""
        return i in self.unlocked or i in self.researched_all

    def next_of(self, t: dict) -> int | None:
        """What he's working towards: the one picked, or the only one left."""
        if t["next_id"]:
            return t["next_id"]
        left = self.left(t)
        return next(iter(left)) if len(left) == 1 else None

    def _path(self, t: dict) -> dict[int, int] | None:
        return self.paths.get(f"{t['tank_id']}-{self.next_of(t)}")

    def need(self, t: dict) -> int | None:
        """What the next tank costs from here: the tank, and the modules before it that he hasn't researched,
        as far as the app knows."""
        n = self.next_of(t)
        if not n:
            return None
        path, tank = self._path(t) or {}, self.next_tanks(t["tank_id"]).get(n, 0)
        if t["need"] is None:
            return max(1, tank + sum(x for i, x in path.items() if not self._has(i)))
        spent = sum(x for i, x in path.items() if self.unlocked.get(i, 0) > t["from"])
        return max(min(t["need"], tank), t["need"] - spent)

    def researched(self, t: dict) -> bool:
        return bool(t["next_id"]) and (t["next_id"] in self.researched_all or self.unlocked.get(
            t["next_id"], 0) > (t["from"] if t["need"] is not None else 0))

    def finished(self, t: dict) -> bool:
        """He has moved on: his last battle in the next tank is later than in this one."""
        last = self._last(t["next_id"])
        return bool(last) and not t["stay"] and last > t["last"] and last >= t["chosen"] - 1

    # -- Jack's changes ------------------------------------------------------------------------------
    def set(self, p: dict) -> None:
        """Change what a tank is working towards. `xp` is what's on it now, and `need` what it costs. Left
        out, the app goes on working them out itself ("auto" goes back to that). `pin` keeps it on stream."""
        tank_id, next_id = int(p.get("tank_id") or 0), int(p.get("next_id") or 0)
        leads = self.next_tanks(tank_id)
        if tank_id not in self.vehicles.rows:
            raise ValueError("Pick a tank")
        if not leads:
            raise ValueError(f"{self._name(tank_id)} doesn't lead to another tank")
        if next_id not in leads:
            raise ValueError("Pick the tank you're working towards")
        auto = p.get("need") == "auto"
        need = None if auto or p.get("need") in (None, "") else _whole(p["need"], 1, "XP needed")
        xp = None if p.get("xp") in (None, "") else _whole(p["xp"], 0, "XP on the tank")
        if p.get("pin"):
            self._room(tank_id)
        t, now = self._ensure(tank_id, self.clock()), self.clock()
        if t["next_id"] != next_id:
            t.update(next_id=next_id, chosen=now, stay=False, need=None)
            if self.undo and self.undo["tank_id"] == tank_id:      # he's grinding it again: nothing to undo
                self.undo = None
        if auto:
            t["need"] = None
        elif need is not None and (need != self.need(t) or self._path(t) is None):
            t.update({"need": need, "from": now})      # what's researched already is in the number he typed
        if xp is not None:
            t.update(base=xp, known=True, typed=True, since=now, counted={}, saved={}, exact_at=0.0,
                     battles0=None, asked=None, missing=0, missing_now=0)
        if p.get("pin"):
            t.update(pinned=t["pinned"] or now, hidden=False)
        self._changed(rescan=True)

    def _room(self, tank_id: int) -> None:
        if sum(bool(t["pinned"]) for t in self.tanks.values() if t["tank_id"] != tank_id) >= MAX_SHOWN:
            raise ValueError(f"{MAX_SHOWN} pinned tanks at most: unpin one first")

    def _known(self, tank_id: int) -> dict:
        if (t := self.get(tank_id)) is None:
            raise ValueError("The app hasn't seen you play that tank")
        return t

    def pin(self, tank_id: int, on: bool = True) -> None:
        """A pinned tank stays on stream, whatever he plays."""
        t = self._known(tank_id)
        if on:
            self._room(tank_id)
            again = self.finished(t)
            if (again or not t["next_id"]) and not self.left(t):
                raise ValueError(f"There's nothing left to research after the {self._name(tank_id)}")
            if again:                                  # there's another tank after it
                t.update(next_id=None, need=None, chosen=self.clock())
            t["hidden"] = False
        t["pinned"] = self.clock() if on else 0.0
        self._changed()

    def hide(self, tank_id: int, on: bool = True) -> None:
        """Off the stream until he asks for it again. Its XP is still counted."""
        t = self._known(tank_id)
        t["hidden"] = on
        if on:
            t["pinned"] = 0.0
        self._changed()

    def take_back(self) -> None:
        """Undo the last tank that was finished by itself, and leave it where it is from now on."""
        if not self.undo:
            raise ValueError("Nothing to undo")
        old, new = self.tanks[self.undo["tank_id"]], self.tanks[self.undo["new_id"]]
        old["stay"] = True
        if self.undo.get("pinned"):
            old["pinned"], new["pinned"] = self.undo["pinned"], 0.0
        self.undo = None
        self._changed()

    # -- battles ---------------------------------------------------------------------------------------
    def played(self, tank_id: int | None, at: float, before: bool = False) -> None:
        """A battle in this tank: it's on stream from now on. If it's one he was working towards, he has it
        now, and it takes over. `before`: an older replay shows he has played it already."""
        if "next_tanks" not in (self.vehicles.rows.get(tank_id) or {}) or at <= self._last(tank_id):
            return                                    # seen already, or the tank list is an old one
        towards = [t for t in self.tanks.values() if self.next_of(t) == tank_id or
                   (tank_id in self.next_tanks(t["tank_id"]) and self.researched(t))]
        first = (tank_id not in self.tanks and tank_id not in self.have and not before
                 and any(t["next_id"] == tank_id and at >= t["chosen"] - 1 for t in towards))
        t = self._ensure(tank_id, at)
        if first and not t["known"]:                  # he was working towards it: nothing on it yet
            t.update(known=True, battles0=0)
        if self.finished(t):                          # back in a tank he had moved on from
            t.update(next_id=None, need=None, chosen=at)
        t["last"] = at
        for old in towards:
            old["next_id"] = tank_id
            self._hand_over(old)
        self._changed()

    def _hand_over(self, old: dict) -> None:
        """A finished tank passes its pin on to the next one."""
        if not self.finished(old) or old["hidden"]:
            return
        new = self.tanks[old["next_id"]]
        self.undo = {"tank_id": old["tank_id"], "new_id": new["tank_id"], "pinned": old["pinned"]}
        if old["pinned"] and self.next_tanks(new["tank_id"]):
            new["pinned"] = new["pinned"] or old["pinned"]
        old["pinned"] = 0.0

    def count(self, tank_id: int, at: float, saved_at: float, xp: int) -> dict | None:
        """A finished battle's XP, once. Returns where it took the bar: {"next", "before", ...}."""
        if tank_id not in self.vehicles.rows:
            return None
        t, key = self._ensure(tank_id, at), battle_key(at, tank_id)
        if key not in t["counted"]:
            if saved_at < t["since"]:                  # its XP was on the tank already
                return None
            t["counted"][key] = int(xp)
            t["saved"][key] = saved_at
            if saved_at <= t["exact_at"] + LOG_LAG:    # the log's number has this battle in it
                t["base"] -= int(xp)
            self._changed()
        need, after = self.need(t), self.total(t)
        if need is None or not t["known"] or self.researched(t) or self.finished(t):
            return None
        return {"next": self._name(self.next_of(t)), "before": max(0, after - t["counted"][key]),
                "after": after, "need": need}

    def scanned(self, battles: list[dict]) -> None:
        """The thread has handed over every replay up to here: a later start needn't go further back."""
        self.looked = max([self.looked, *(b["saved_at"] for b in battles)])
        self._changed()

    def update(self, u: dict) -> None:
        """What the game's log said (read_update). Reading a line again changes nothing."""
        if u["at"] < self.start:
            return
        for i in u["unlocks"]:
            if i not in self.unlocked:
                self.unlocked[i] = u["at"]
                self._changed()
            if i in self.vehicles.rows:
                self._got(i, u["at"])
        for tank_id, xp in u["xp"].items():
            if tank_id not in self.vehicles.rows:
                continue
            if tank_id not in self.tanks:
                self.tanks[tank_id] = self._new(tank_id, u["at"])
            self._exact(self.tanks[tank_id], xp, u["at"])

    def _exact(self, t: dict, xp: int, at: float) -> None:
        """The game says this was on the tank at this time. Battles since then go on top."""
        if at <= t["exact_at"] or at < t["since"]:
            return
        later = sum(x for k, x in t["counted"].items() if t["saved"].get(k, 0) > at + LOG_LAG)
        t.update(base=xp + later - sum(t["counted"].values()), exact_at=at, known=True, typed=False)
        if t["missing_now"]:                          # battles without a result are in this number too
            t["battles0"] += t["missing_now"]
            t["missing"] = t["missing_now"] = 0
        self._changed()

    def in_garage(self, g: dict) -> None:
        """What the game mod saved (read_garage). Reading it again changes nothing."""
        if g["at"] <= self.garage_at:
            return
        first, before = not self.garage_at, self.garage
        new = [] if first else [i for i in g["unlocks"] if not self._has(i)]
        self.garage, self.garage_at, self.researched_all = dict(g["xp"]), g["at"], set(g["unlocks"])
        self.update({"at": g["at"], "xp": {}, "unlocks": new})
        for tank_id, t in self.tanks.items():
            xp = self.garage.get(tank_id, 0)
            # the same number as before can't have a battle in it that only just finished
            same = not first and xp == before.get(tank_id, 0)
            self._exact(t, xp, g["at"] - (MOD_LAG if same else 0))
        self._changed()

    def _got(self, tank_id: int, at: float) -> None:
        """He researched this tank: there's nothing on it yet, and it's where the one before it was going."""
        t = self._ensure(tank_id, at)
        if not t["known"] and at <= t["since"]:
            t.update(known=True, since=at, battles0=0)
            self._changed()
        for old in self.tanks.values():
            if (old["next_id"] is None and tank_id in self.next_tanks(old["tank_id"]) and at >= old["chosen"]
                    and not 0 < t["last"] < old["last"]):
                old["next_id"] = tank_id
                self._hand_over(old)
                self._changed()

    def battle_counts(self, counts: dict[int, int]) -> None:
        """Wargaming's own count of battles in each tank. More than the results: some weren't counted.
        Said only when two answers in a row agree. A tank he has ever played is one he has."""
        if new := {i for i, n in counts.items() if n} - self.have:
            self.have |= new
            self._changed()
        now = self.clock()
        for t in self.tanks.values():
            n = counts.get(t["tank_id"])
            if n is None:
                continue
            start = n - len(t["counted"])
            if t["battles0"] is None:
                t.update(battles0=start, asked=now)
                self._changed()
            elif t["asked"] is not None and start > t["battles0"] and (
                    now - t["since"] < SETTLING if t["typed"] else now - t["asked"] < SETTLING_FOLLOWED):
                t["battles0"] = start
                self._changed()
            missing = max(0, start - t["battles0"])
            shown = min(missing, t["missing_now"])
            if (missing, shown) != (t["missing_now"], t["missing"]):
                t["missing_now"], t["missing"] = missing, shown
                self._changed()

    def module_paths(self, paths: dict[str, dict[int, int]]) -> None:
        if new := {k: v for k, v in paths.items() if self.paths.get(k) != v}:
            self.paths.update(new)
            self.modules.update({k: sum(v.values()) for k, v in new.items()})
            self._changed()

    def look_up(self, tank_id: int, next_id: int) -> None:
        """The form on the dashboard wants to show the cost of the modules before this tank."""
        if next_id in self.next_tanks(tank_id):
            self.lookups = [*self.lookups[-5:], (tank_id, next_id)]

    # -- what's shown ------------------------------------------------------------------------------------
    def _going(self, t: dict) -> bool:
        return not t["hidden"] and not self.finished(t) and bool(self.next_of(t) or self.left(t))

    def shown(self) -> list[dict]:
        """On stream: pinned tanks first, then what he played last. One he hasn't touched for a week of
        play makes room, even if nothing takes its place. So does one that's done, once he plays another."""
        going = [t for t in self.tanks.values() if self._going(t)]
        pinned = sorted((t for t in going if t["pinned"]), key=lambda t: t["pinned"])
        newest = max((t["last"] for t in self.tanks.values()), default=0.0)
        latest = max((t["last"] for t in going), default=0.0)
        recent = sorted((t for t in going if not t["pinned"] and t["last"] and newest - t["last"] < STALE
                         and (t["last"] == latest or not self.researched(t))), key=lambda t: -t["last"])
        return [*pinned, *recent][:MAX_SHOWN]

    def rows(self, waiting: set[int] = frozenset()) -> list[dict]:
        """`waiting`: tanks in a battle, or whose result hasn't come yet."""
        return [self._row(t, waiting) for t in self.shown()]

    def now(self, tank_id) -> dict | None:
        """The tank he's in, for the battle widget: it needn't be one of the four on stream."""
        t = self.tanks.get(tank_id)
        if t is None or t["hidden"]:
            return None
        r = self._row(t)
        return {k: r[k] for k in ("tank_id", "next", "need", "xp", "known", "ready", "researched")}

    def _row(self, t: dict, waiting: set[int] = frozenset()) -> dict:
        total, need, done, n = self.total(t), self.need(t), self.researched(t), self.next_of(t)
        path = self._path(t) or {}
        leads = self.next_tanks(t["tank_id"])
        return {"tank_id": t["tank_id"], "name": self._name(t["tank_id"]), "next_id": n,
                "next": self._name(n) if n else None, "need": need, "xp": total, "known": t["known"],
                "ready": t["known"] and need is not None and total >= need and not done,
                "researched": done, "in_battle": t["tank_id"] in waiting, "pinned": bool(t["pinned"]),
                "auto": t["need"] is None, "missing": t["missing"] if t["known"] else 0,
                "modules": sum(x for i, x in path.items() if not self._has(i))
                if t["need"] is None else 0,
                "price": leads.get(n), **self._source(t),
                "choices": self._choices(t)}

    @staticmethod
    def _source(t: dict) -> dict:
        """Where its XP comes from: the game's own figure, and the battles added since."""
        exact = t["exact_at"] or None
        since = [k for k in t["counted"] if not exact or t["saved"].get(k, 0) > exact + LOG_LAG]
        return {"exact_at": exact, "added": len(since)}

    def others(self) -> list[dict]:
        """For the dashboard: every other tank with a record, the last played first."""
        on = {t["tank_id"] for t in self.shown()}
        rest = [t for t in self.tanks.values() if t["tank_id"] not in on and (t["last"] or self.total(t))]
        rest.sort(key=lambda t: -t["last"])
        return [{"tank_id": t["tank_id"], "name": self._name(t["tank_id"]), "xp": self.total(t),
                 "known": t["known"], "last": t["last"] or None, "hidden": t["hidden"], **self._source(t),
                 "next_id": self.next_of(t), "choices": self._choices(t),
                 "can_pin": bool(self.left(t) or (t["next_id"] and not self.finished(t)))}
                for t in rest[:MAX_OTHERS]]

    def undo_text(self) -> str | None:
        if not self.undo:
            return None
        return (f"{self._name(self.undo['tank_id'])} is finished: you've played the "
                f"{self._name(self.undo['new_id'])}")

    def tree(self, garage: set[int]) -> list[dict]:
        """For the dashboard: every tank that leads somewhere, the garage first."""
        rows = []
        for tid, t in self.vehicles.rows.items():
            if leads := self.next_tanks(tid):
                rows.append({"id": tid, "name": t["name"], "tier": t["tier"], "garage": tid in garage,
                             "next": [{"id": i, "name": self._name(i), "xp": x} for i, x in leads.items()]})
        return sorted(rows, key=lambda r: (not r["garage"], -r["tier"], r["name"]))

    def wanted(self) -> dict:
        """What the thread should look for."""
        shown = self.shown()
        pairs = [(t["tank_id"], n) for t in shown for n in
                 ([self.next_of(t)] if self.next_of(t) else self.left(t))]
        recent = sorted(self.tanks.values(), key=lambda t: -t["last"])[:ASK_TANKS]
        ask = [*(t["tank_id"] for t in [*shown, *recent]),
               *(i for t in [*shown, *recent] for i in self.next_tanks(t["tank_id"]))]
        return {"ready": bool(self.vehicles.rows), "changes": self.changes, "since": self.looked - LOOK_BACK,
                "log_since": self.start, "shown": [t["tank_id"] for t in shown],
                "tanks": list(dict.fromkeys(ask))[:MAX_ASK],
                "again": any(t["missing_now"] != t["missing"] for t in self.tanks.values()),
                "modules": [p for p in dict.fromkeys(pairs + self.lookups)
                            if f"{p[0]}-{p[1]}" not in self.paths]}


def _from_v1(saved: dict) -> dict:
    """The file from before every tank had a record: up to four targets that Jack set himself."""
    old = [t for t in [*(saved.get("targets") or []), (saved.get("undo") or {}).get("target")]
           if Grinds._sound(t)]
    tanks = {}
    for t in old:
        if t["tank_id"] in tanks:
            continue
        battles = [int(k.split("-")[0]) for k in t["counted"]]
        tanks[t["tank_id"]] = {
            **{k: t[k] for k in ("tank_id", "base", "since", "counted", "saved", "exact_at", "next_id",
                                 "battles0", "missing", "missing_now", "stay") if k in t},
            "known": not t.get("check"), "need": None if t.get("auto") else t.get("need"),
            "from": t["since"], "chosen": t["since"], "last": float(max(battles, default=t["since"]))}
    seen = {i: t.get("log_at") or t["since"] for t in old for i in t.get("unlocked") or []}
    undo = saved.get("undo") or {}
    return {**saved, "tanks": list(tanks.values()),
            "undo": {"tank_id": (undo.get("target") or {}).get("tank_id"), "new_id": undo.get("new_id")},
            "unlocked": {i: at for i, at in seen.items() if i % 16 != TANK_TYPE},
            "have": [i for i in seen if i % 16 == TANK_TYPE]}


def fetch_counts(tanks: list[int], account: int) -> dict[int, int]:
    rows = _client().get("tanks/stats", account_id=account, tank_id=tanks, fields="tank_id,all.battles") or {}
    return {r["tank_id"]: int(r["all"]["battles"]) for r in rows.get(str(account)) or []}


def fetch_trees(tanks: list[int]) -> dict[int, dict]:
    rows = _client().get("encyclopedia/vehicles", tank_id=tanks, fields="modules_tree", language="en") or {}
    return {int(k): (v or {}).get("modules_tree") or {} for k, v in rows.items()}


def _client():
    from wows.client import WGClient
    from wows.config import get_wg_settings
    return WGClient(get_wg_settings().application_id, API, retries=1)


class GrindThread(threading.Thread):
    """Catches up on battles the app didn't see. `wanted()` is Grinds.wanted (a fresh dict, safe to read
    here); `post(kind, data)` hands findings to the main loop."""

    def __init__(self, wanted: Callable[[], dict], root: Callable[[], Path | None],
                 post: Callable[[str, dict], None], account: Callable[[], int | None],
                 counts: Callable[[list[int], int], dict[int, int]] = fetch_counts,
                 trees: Callable[[list[int]], dict[int, dict]] = fetch_trees):
        super().__init__(name="live-grinds", daemon=True)
        self.wanted, self.root, self.post, self.account = wanted, root, post, account
        self.counts, self.trees = counts, trees
        self.changes: int | None = None
        self.sent: set[tuple] = set()              # (path, size, mtime) already handed over
        self.scan_at = self.trees_at = 0.0
        self.trees_for: list = []
        self.asked_at = float("-inf")
        self.log_pos = 0
        self.mod_seen: tuple | None = None         # (mtime, size) of the game mod's file, already handed over
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        while not self._halt.wait(1.0):
            try:
                self.tick(time.monotonic())
            except Exception as exc:                 # offline or a bad file: try again later
                self.post("problem", {"error": type(exc).__name__})

    def tick(self, now: float) -> None:
        w = self.wanted()
        if not w["ready"]:                           # without the tank list nothing can be placed yet
            return
        if w["changes"] != self.changes:             # targets changed: look at everything again
            self.changes, self.sent = w["changes"], set()
            self.scan_at = self.trees_at = 0.0
            self.asked_at = float("-inf")
            self.log_pos, self.mod_seen = 0, None
        if now >= self.scan_at:
            self.scan_at = now + SCAN_EVERY
            if found := self.scan(self.root(), w["since"]):
                self.post("battles", {"battles": found})
                return                                # counted before Wargaming's number is compared
        if updates := self.read_log(self.root(), w["log_since"]):
            self.post("log", {"updates": updates})
        if garage := self.read_mod(self.root()):
            self.post("garage", garage)
        if w["modules"] and (now >= self.trees_at or w["modules"] != self.trees_for):
            self.trees_at, self.trees_for = now + ASK_EVERY, w["modules"]
            trees = self.trees(sorted({a for a, _ in w["modules"]}))
            self.post("modules", {"paths": {f"{a}-{b}": path for a, b in w["modules"]
                                            if (path := module_path(trees.get(a) or {}, b)) is not None}})
        if w["tanks"] and now - self.asked_at >= (ASK_AGAIN if w["again"] else ASK_EVERY):
            self.asked_at = now
            if account := self.account():
                counts = self.counts(w["tanks"], account)
                self.post("counts", {"counts": {t: counts.get(t, 0) for t in w["tanks"]}})

    def read_log(self, root: Path | None, since: float) -> list[dict]:
        """What's new in the game's log. From the start of the file when the app starts, or when Jack
        changed something."""
        if root is None:
            return []
        out = []
        try:
            with open(root / "game.log", "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                if size < self.log_pos:               # the game started a new log
                    self.log_pos = 0
                if size == self.log_pos:
                    return []
                self.log_pos = max(self.log_pos, size - MAX_LOG)
                fh.seek(self.log_pos)
                for line in fh:
                    if not line.endswith(b"\n"):      # still being written
                        break
                    self.log_pos += len(line)
                    if (u := read_update(line)) and u["at"] >= since:
                        out.append(u)
        except OSError:
            return []
        return out

    def read_mod(self, root: Path | None) -> dict | None:
        """The game mod's file, if it has changed."""
        if root is None:
            return None
        try:
            s = os.stat(root / MOD_FILE)
        except OSError:
            return None
        seen = (s.st_mtime, s.st_size)
        if seen == self.mod_seen or (found := read_garage(root, self.account())) is None:
            return None
        self.mod_seen = seen
        return found

    def scan(self, root: Path | None, since: float) -> list[dict]:
        """Finished battles saved since then, in the order they were played."""
        if root is None:
            return []
        try:
            files = [(e.path, (s := e.stat()).st_size, s.st_mtime) for e in os.scandir(root / "replays")
                     if e.name.endswith(".wotreplay") and e.name != TEMP]
        except OSError:
            return []
        out = {}
        for key in files:
            if key in self.sent or not key[1] or key[2] < since - 1:
                continue
            try:
                h = read_replay(Path(key[0]))
            except TankReplayError:
                continue                              # half-written: read again next time
            self.sent.add(key)
            if h["results"]:
                out[battle_key(h["at"], h["tank_id"])] = {
                    "tank_id": h["tank_id"], "at": h["at"], "saved_at": key[2],
                    "xp": h["results"]["xp_total"]}
        return sorted(out.values(), key=lambda b: b["at"])
