"""Grind targets: which tanks Jack is working towards, and how much XP each still needs.

Wargaming doesn't publish the XP on a tank, so Jack types it once. After that every finished replay for the
tank adds its total XP (after bonuses, never free XP: checked against the garage on 24 December 2026), also
for battles played while the app was closed. Wargaming's own battle count says when a replay is missing.

`Grinds` belongs to the main loop. `GrindThread` reads the replays folder and asks Wargaming, and hands what
it finds to the main loop. Read-only in the game folder.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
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


def module_cost(tree: dict, target: int) -> int | None:
    """XP for the modules that must be researched before `target`, starting from a stock tank."""
    nodes = {int(k): v for k, v in (tree or {}).items()}

    def cost(i: int, seen: frozenset) -> int:
        if nodes[i].get("is_default"):
            return 0
        parents = [p for p, n in nodes.items() if i in (n.get("next_modules") or []) and p not in seen]
        before = min((cost(p, seen | {i}) for p in parents), default=0)
        return int(nodes[i].get("price_xp") or 0) + before
    return min((cost(i, frozenset()) for i, n in nodes.items() if target in (n.get("next_tanks") or [])),
               default=None)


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
        self.lookups: list[tuple[int, int]] = []  # asked for by the dashboard's form
        self.dirty = False
        self.changes = 0                          # goes up when the thread should look again from scratch
        if isinstance(saved, dict) and saved.get("version") == VERSION:
            self.targets = [t for t in saved.get("targets") or [] if self._sound(t)][:MAX_TARGETS]
            undo = saved.get("undo")
            if isinstance(undo, dict) and self._sound(undo.get("target")):
                self.undo = undo
            self.modules = {str(k): int(v) for k, v in (saved.get("modules") or {}).items()}

    @staticmethod
    def _sound(t) -> bool:
        return (isinstance(t, dict) and isinstance(t.get("tank_id"), int) and isinstance(t.get("base"), int)
                and isinstance(t.get("since"), int | float) and isinstance(t.get("counted"), dict))

    def to_dict(self) -> dict:
        return {"version": VERSION, "targets": self.targets, "undo": self.undo, "modules": self.modules}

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

    def _new(self, tank_id: int, next_id: int | None, need: int | None, base: int, since: float) -> dict:
        return {"tank_id": tank_id, "next_id": next_id, "need": need, "base": base, "since": since,
                "counted": {}, "battles0": None, "missing": 0, "missing_now": 0, "auto": False,
                "check": False, "stay": False}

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
            if t["next_id"] != next_id:
                t["stay"] = False
            t["next_id"] = next_id
            if t["auto"] and not typed and not p.get("need"):      # only picking where it goes next
                self._price(t)
            else:                                     # Jack has looked at the numbers: they're right
                t.update(need=need, auto=False, check=False, battles0=None, missing=0, missing_now=0)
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
            before = self.total(t)
            t["counted"][key] = int(xp)
            self._changed()
        else:
            before = self.total(t) - t["counted"][key]
        if not t["next_id"] or not t["need"]:
            return None
        return {"next": self._name(t["next_id"]), "before": before, "after": before + t["counted"][key],
                "need": t["need"]}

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

    def module_costs(self, costs: dict[str, int]) -> None:
        if new := {k: v for k, v in costs.items() if self.modules.get(k) != v}:
            self.modules.update(new)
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
            total, need = self.total(t), t["need"] if t["next_id"] else None
            out.append({"tank_id": t["tank_id"], "name": self._name(t["tank_id"]), "next_id": t["next_id"],
                        "next": self._name(t["next_id"]) if t["next_id"] else None, "need": need, "xp": total,
                        "ready": need is not None and total >= need, "in_battle": t["tank_id"] in waiting,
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
                "tanks": [t["tank_id"] for t in self.targets],
                "again": any(t["missing_now"] != t["missing"] for t in self.targets),
                "modules": [p for p in dict.fromkeys(pairs + self.lookups)
                            if f"{p[0]}-{p[1]}" not in self.modules]}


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
        if w["tanks"] and now >= self.scan_at:
            self.scan_at = now + SCAN_EVERY
            if found := self.scan(self.root(), w["since"]):
                self.post("battles", {"battles": found})
                return                                # counted before Wargaming's number is compared
        if w["modules"] and (now >= self.trees_at or w["modules"] != self.trees_for):
            self.trees_at, self.trees_for = now + ASK_EVERY, w["modules"]
            trees = self.trees(sorted({a for a, _ in w["modules"]}))
            self.post("modules", {"costs": {f"{a}-{b}": cost for a, b in w["modules"]
                                            if (cost := module_cost(trees.get(a) or {}, b)) is not None}})
        if w["tanks"] and now - self.asked_at >= (ASK_AGAIN if w["again"] else ASK_EVERY):
            self.asked_at = now
            if account := self.account():
                counts = self.counts(w["tanks"], account)
                self.post("counts", {"counts": {t: counts.get(t, 0) for t in w["tanks"]}})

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
