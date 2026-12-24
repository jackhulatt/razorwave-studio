"""Grind targets: which tanks Jack is working towards, and how much XP each still needs.

Wargaming doesn't publish the XP on a tank, so Jack types it once. After that every finished replay for the
tank adds its total XP (after bonuses, never free XP: checked against the garage on 24 December 2026), also
for battles played while the app was closed. Wargaming's own battle count says when a replay is missing.

The game's log often has the exact XP on a tank: after about half of the battles, after research, and after a
bonus on the results screen (which no replay has). Whenever it does, the target takes that number.

`Grinds` belongs to the main loop. `GrindThread` reads the replays folder and asks Wargaming, and hands what
it finds to the main loop. Read-only in the game folder.
"""

from __future__ import annotations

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

MAX_TARGETS = 4
MAX_XP = 10_000_000
VERSION = 1
SETTLING = 900.0                 # Wargaming's count can trail for a few minutes after a target is set
SCAN_EVERY = 60.0
ASK_EVERY = 600.0                # Wargaming's battle counts
ASK_AGAIN = 120.0                # sooner when replays seem to be missing: twice before saying so
LOG_LAG = 10.0                   # a battle's replay is saved up to a few seconds after the log has its XP
LOG_BACK = 24 * 3600.0           # research before the first battle in a tank that moved up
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
    def __init__(self, vehicles: Vehicles, saved: dict | None = None,
                 clock: Callable[[], float] = time.time):
        self.vehicles, self.clock = vehicles, clock
        self.targets: list[dict] = []
        self.undo: dict | None = None             # the last target that moved up by itself
        self.modules: dict[str, int] = {}         # "from-to" → XP for the modules needed first
        self.paths: dict[str, dict[int, int]] = {}      # "from-to" → those modules and the XP for each
        self.lookups: list[tuple[int, int]] = []  # asked for by the dashboard's form
        self.dirty = False
        self.changes = 0                          # goes up when the thread should look again from scratch
        if isinstance(saved, dict) and saved.get("version") == VERSION:
            self.targets = [t for t in saved.get("targets") or [] if self._sound(t)][:MAX_TARGETS]
            undo = saved.get("undo")
            if isinstance(undo, dict) and self._sound(undo.get("target")):
                self.undo = undo
            self.modules = {str(k): int(v) for k, v in (saved.get("modules") or {}).items()}
            self.paths = {str(k): {int(i): int(x) for i, x in v.items()}
                          for k, v in (saved.get("paths") or {}).items()}

    @staticmethod
    def _sound(t) -> bool:
        return (isinstance(t, dict) and isinstance(t.get("tank_id"), int) and isinstance(t.get("base"), int)
                and isinstance(t.get("since"), int | float) and isinstance(t.get("counted"), dict))

    def to_dict(self) -> dict:
        return {"version": VERSION, "targets": self.targets, "undo": self.undo, "modules": self.modules,
                "paths": self.paths}

    def _changed(self, rescan: bool = False) -> None:
        self.dirty = True
        self.changes += rescan

    # -- what the game says ------------------------------------------------------------------------
    def next_tanks(self, tank_id: int) -> dict[int, int]:
        """The tanks this one leads to → their XP. Empty for premium tanks and ends of lines."""
        found = (self.vehicles.rows.get(tank_id) or {}).get("next_tanks") or {}
        return {int(k): int(v or 0) for k, v in found.items() if int(k) in self.vehicles.rows}

    def _name(self, tank_id: int | None) -> str:
        return (self.vehicles.tanks.get(tank_id) or {}).get("name") or "Unknown tank"

    def get(self, tank_id: int) -> dict | None:
        return next((t for t in self.targets if t["tank_id"] == tank_id), None)

    @staticmethod
    def total(t: dict) -> int:
        return t["base"] + sum(t["counted"].values())

    def need(self, t: dict) -> int | None:
        """What the target costs from here: modules it includes come off once they're researched."""
        if not t["next_id"] or not t["need"]:
            return None
        path = self.paths.get(f"{t['tank_id']}-{t['next_id']}") or {}
        spent = sum(path.get(i, 0) for i in t.get("unlocked") or [])
        tank = self.next_tanks(t["tank_id"]).get(t["next_id"], 0)
        return max(min(t["need"], tank), t["need"] - spent)

    @staticmethod
    def researched(t: dict) -> bool:
        return bool(t["next_id"]) and t["next_id"] in (t.get("unlocked") or [])

    def _new(self, tank_id: int, next_id: int | None, need: int | None, base: int, since: float) -> dict:
        return {"tank_id": tank_id, "next_id": next_id, "need": need, "base": base, "since": since,
                "counted": {}, "battles0": None, "missing": 0, "missing_now": 0, "auto": False,
                "check": False, "stay": False, "unlocked": [], "log_at": 0.0, "exact_at": 0.0, "saved": {}}

    # -- Jack's changes ------------------------------------------------------------------------------
    def set(self, p: dict) -> None:
        """Add a target, or change the one for this tank. `xp` is what's on the tank now; left out, the
        XP counted so far stays as it is."""
        tank_id, next_id = int(p.get("tank_id") or 0), int(p.get("next_id") or 0)
        leads = self.next_tanks(tank_id)
        if tank_id not in self.vehicles.rows:
            raise ValueError("Pick a tank")
        if not leads:
            raise ValueError(f"{self._name(tank_id)} doesn't lead to another tank")
        if next_id not in leads:
            raise ValueError("Pick the tank you're working towards")
        need = _whole(p.get("need") or leads[next_id], 1, "XP needed")
        t = self.get(tank_id)
        typed = p.get("xp") not in (None, "")
        if t is None:
            if len(self.targets) >= MAX_TARGETS:
                raise ValueError(f"{MAX_TARGETS} targets at most: remove one first")
            base = _whole(p["xp"], 0, "XP on the tank") if typed else 0
            self.targets.append(self._new(tank_id, next_id, need, base, self.clock()))
        else:
            if typed:
                fresh = self._new(tank_id, next_id, need, _whole(p["xp"], 0, "XP on the tank"), self.clock())
                t.update(fresh)
            same = t["next_id"] == next_id and need == self.need(t)
            if t["next_id"] != next_id:
                t["stay"] = False
            t["next_id"] = next_id
            if t["auto"] and not typed and not p.get("need"):      # only picking where it goes next
                self._price(t)
            else:                                     # Jack has looked at the numbers: they're right
                t.update(auto=False, check=False, battles0=None, missing=0, missing_now=0)
                if not same:                          # what's researched already is in the number he typed
                    t.update(need=need, unlocked=[], log_at=self.clock())
        self._changed(rescan=True)

    def remove(self, tank_id: int) -> None:
        if self.get(tank_id) is None:
            raise ValueError("That target has gone already")
        self.targets = [t for t in self.targets if t["tank_id"] != tank_id]
        self._changed()

    def take_back(self) -> None:
        """Undo the last target that moved up by itself, and leave it where it is from now on."""
        if not self.undo:
            raise ValueError("Nothing to undo")
        old, new_id = dict(self.undo["target"], stay=True), self.undo["new_id"]
        kept = [t for t in self.targets if t["tank_id"] not in (new_id, old["tank_id"])]
        if len(kept) >= MAX_TARGETS:
            raise ValueError(f"{MAX_TARGETS} targets at most: remove one first")
        kept.insert(min(self.undo["place"], len(kept)), old)
        self.targets, self.undo = kept, None
        self._changed(rescan=True)

    # -- battles ---------------------------------------------------------------------------------------
    def played(self, tank_id: int | None, at: float, before: bool = False) -> None:
        """A battle in this tank. If it's one Jack was working towards, he has it now: the target moves up.
        `before`: an older replay shows he has played it already, so the XP on it isn't known."""
        old = next((t for t in self.targets if t["next_id"] == tank_id and not t["stay"]
                    and at >= t["since"] - 1), None) if tank_id else None
        if old is None or "next_tanks" not in (self.vehicles.rows.get(tank_id) or {}):
            return                                    # not a target, or the tank list is an old one
        place = self.targets.index(old)
        self.undo = {"target": old, "new_id": tank_id, "place": place}
        leads = self.next_tanks(tank_id)
        self.targets.pop(place)
        if leads and self.get(tank_id) is None:
            only = next(iter(leads)) if len(leads) == 1 else None
            new = self._new(tank_id, only, None, 0, at)
            new.update(auto=True, battles0=0, check=before)
            self.targets.insert(place, new)
            self._price(new)
        self._changed(rescan=True)

    def _price(self, t: dict) -> None:
        """What a target that moved up needs: the next tank and the modules before it."""
        if t["auto"] and t["next_id"]:
            modules = self.modules.get(f"{t['tank_id']}-{t['next_id']}", 0)
            t["need"] = max(1, self.next_tanks(t["tank_id"]).get(t["next_id"], 0) + modules)

    def count(self, tank_id: int, at: float, saved_at: float, xp: int) -> dict | None:
        """A finished battle's XP, once. Returns where it took the target: {"next", "before", ...}."""
        t = self.get(tank_id)
        key = battle_key(at, tank_id)
        if t is None:
            return None
        if key not in t["counted"]:
            if saved_at < t["since"]:                  # its XP was on the tank when Jack typed it
                return None
            t["counted"][key] = int(xp)
            t.setdefault("saved", {})[key] = saved_at
            if saved_at <= t.get("exact_at", 0) + LOG_LAG:     # the log's number has this battle in it
                t["base"] -= int(xp)
            self._changed()
        need, after = self.need(t), self.total(t)
        if need is None or self.researched(t):
            return None
        return {"next": self._name(t["next_id"]), "before": max(0, after - t["counted"][key]), "after": after,
                "need": need}

    def update(self, u: dict) -> None:
        """What the game's log said (read_update), once per target."""
        for t in self.targets:
            if u["at"] <= t.get("log_at", 0) or u["at"] < t["since"] - (LOG_BACK if t["auto"] else 0):
                continue
            path = self.paths.get(f"{t['tank_id']}-{t['next_id']}")
            new = [i for i in u["unlocks"] if i not in t.setdefault("unlocked", [])
                   and (path is None or i in path or i == t["next_id"])]
            exact = u["xp"].get(t["tank_id"]) if u["at"] >= t["since"] else None
            if not new and exact is None:
                continue
            t["unlocked"] += new
            t["log_at"] = u["at"]
            if exact is not None:
                saved = t.get("saved") or {}
                later = sum(x for k, x in t["counted"].items() if saved.get(k, 0) > u["at"] + LOG_LAG)
                t["base"] = exact + later - sum(t["counted"].values())
                t["exact_at"] = u["at"]
                t["check"] = False
                if t["missing_now"]:                  # battles without a replay are in this number too
                    t["battles0"] += t["missing_now"]
                    t["missing"] = t["missing_now"] = 0
            self._changed()

    def battle_counts(self, counts: dict[int, int]) -> None:
        """Wargaming's own count of battles in each tank. More than the replays: some weren't counted.
        Said only when two answers in a row agree."""
        for t in self.targets:
            n = counts.get(t["tank_id"])
            if n is None:
                continue
            start = n - len(t["counted"])
            if t["battles0"] is None or (not t["auto"] and start > t["battles0"]
                                         and self.clock() - t["since"] < SETTLING):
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
            for t in self.targets:
                self._price(t)
            self._changed()

    def look_up(self, tank_id: int, next_id: int) -> None:
        """The form on the dashboard wants to offer the cost of the modules before this tank."""
        if next_id in self.next_tanks(tank_id):
            self.lookups = [*self.lookups[-5:], (tank_id, next_id)]

    # -- what's shown ------------------------------------------------------------------------------------
    def rows(self, waiting: set[int] = frozenset()) -> list[dict]:
        """`waiting`: tanks in a battle, or whose result hasn't come yet."""
        out = []
        for t in self.targets:
            total, need, done = self.total(t), self.need(t), self.researched(t)
            out.append({"tank_id": t["tank_id"], "name": self._name(t["tank_id"]), "next_id": t["next_id"],
                        "next": self._name(t["next_id"]) if t["next_id"] else None, "need": need, "xp": total,
                        "ready": need is not None and total >= need and not done, "researched": done,
                        "in_battle": t["tank_id"] in waiting,
                        "auto": t["auto"], "check": t["check"], "missing": t["missing"],
                        "choices": [{"id": i, "name": self._name(i), "xp": x}
                                    for i, x in self.next_tanks(t["tank_id"]).items()]})
        return out

    def undo_text(self) -> str | None:
        if not self.undo:
            return None
        return (f"{self._name(self.undo['target']['tank_id'])} is finished: you've played the "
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
        pairs = [(t["tank_id"], n) for t in self.targets for n in
                 ([t["next_id"]] if t["next_id"] else self.next_tanks(t["tank_id"]))]
        return {"changes": self.changes, "since": min((t["since"] for t in self.targets), default=None),
                "log_since": min((t["since"] - (LOG_BACK if t["auto"] else 0) for t in self.targets),
                                 default=None),
                "tanks": [t["tank_id"] for t in self.targets],
                "again": any(t["missing_now"] != t["missing"] for t in self.targets),
                "modules": [p for p in dict.fromkeys(pairs + self.lookups)
                            if f"{p[0]}-{p[1]}" not in self.paths]}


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
        self.log_pos: int | None = None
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
        if w["changes"] != self.changes:             # targets changed: look at everything again
            self.changes, self.sent = w["changes"], set()
            self.scan_at = self.trees_at = 0.0
            self.asked_at = float("-inf")
            if w["tanks"]:
                self.log_pos = 0
        if w["tanks"] and now >= self.scan_at:
            self.scan_at = now + SCAN_EVERY
            if found := self.scan(self.root(), w["since"]):
                self.post("battles", {"battles": found})
                return                                # counted before Wargaming's number is compared
        if updates := self.read_log(self.root(), w.get("log_since")):
            self.post("log", {"updates": updates})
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

    def read_log(self, root: Path | None, since: float | None) -> list[dict]:
        """What's new in the game's log. From the start of the file when the targets have changed; with no
        targets, only from now on (the Last battle card still wants the bonuses)."""
        if root is None:
            return []
        out = []
        try:
            with open(root / "game.log", "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                if self.log_pos is None:
                    self.log_pos = size
                elif size < self.log_pos:             # the game started a new log
                    self.log_pos = 0
                if size == self.log_pos:
                    return []
                self.log_pos = max(self.log_pos, size - MAX_LOG)
                fh.seek(self.log_pos)
                for line in fh:
                    if not line.endswith(b"\n"):      # still being written
                        break
                    self.log_pos += len(line)
                    if (u := read_update(line)) and (since is None or u["at"] >= since):
                        out.append(u)
        except OSError:
            return []
        return out

    def scan(self, root: Path | None, since: float) -> list[dict]:
        """Finished battles saved since the oldest target was set, in the order they were played."""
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
