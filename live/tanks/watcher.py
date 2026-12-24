"""Says when a World of Tanks battle starts and ends, and when a battle's results arrive.

- Start: the game's log says we entered a battle, and `temp.wotreplay` is being written (so watching an
  old replay doesn't count). If the log can't be read, the growing file is enough.
- End: the log says we left, or the file was emptied or stopped growing.
- Results: a saved replay is new or has changed. Leave a battle early and its results are only added
  when it finishes, perhaps after the next battle, so each one says which battle it belongs to.

Read-only. The log also holds other players' names: only the few lines below are looked at, and no line
is ever copied into our own logs. `poll()` returns events; `TanksThread` hands them to the main loop.
"""

from __future__ import annotations

import os
import re
import string
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .replay import OPENING, TankReplayError, read_replay, tank_in_opening
from .vehicles import Vehicles

LOG = "game.log"
TEMP = "temp.wotreplay"
POLL_SECONDS = 1.0
FIRST_LOOK = 4 * 1024 * 1024     # how much of the log to read back when the app starts
MAX_READ = 16 * 1024 * 1024
RECENT = 3 * 3600                # results saved this long before the app started may still be wanted
PENDING = 60.0                   # entered a battle but nothing recorded: not one of ours
GROWING_POLLS = 4                # the file alone starts a battle after growing this many times
AFTER_LEAVING = 15.0
EMPTY_POLLS = 3
STALLED = 90.0                   # the game crashed: the file stays but no longer grows
NAMING = 180.0                   # how long to look for the tank's id
READ_TRIES = 5

LINE = re.compile(
    rb"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\.\d+\] \[\w+\] \[Main\] \[SCRIPT\] (?:"
    rb"\[Avatar\] (?P<enter>client Avatar\.init)|\[Avatar\] (?P<leave>Avatar\.leaveArena)|"
    rb"\[scripts/client/game\.py, \d+\] \[SPACE\] Loading space: spaces/(?P<map>\w+))\s*$")

INSTALLS = ("Games/World_of_Tanks_ASIA", "Games/World_of_Tanks_EU", "Games/World_of_Tanks_NA",
            "Games/World_of_Tanks", "World_of_Tanks_ASIA", "World_of_Tanks_EU", "World_of_Tanks_NA",
            "World_of_Tanks", "Program Files (x86)/Steam/steamapps/common/World of Tanks",
            "SteamLibrary/steamapps/common/World of Tanks")


def find_game() -> Path | None:
    """The usual install places on every drive; the one played most recently."""
    if os.name != "nt":
        return None
    found = []
    for drive in string.ascii_uppercase[2:]:
        root = Path(f"{drive}:/")
        if not root.exists():
            continue
        for rel in INSTALLS:
            try:
                if (root / rel / "replays").is_dir():
                    found.append(((root / rel / LOG).stat().st_mtime, root / rel))
            except OSError:
                continue
    return max(found)[1] if found else None


class TanksWatcher:
    def __init__(self, root: Path, *, clock: Callable[[], float] = time.time):
        self.root, self.clock = Path(root), clock
        self.replays = self.root / "replays"
        self.battle: dict | None = None            # {"at", "map_code", "tank_id"}; `at` names the battle
        self.pending: dict | None = None           # entered, not recording yet
        self.pending_until = 0.0
        self.first = True
        self.log_ok = False
        self.pos = 0
        self.rest = b""
        self.size = 0                              # temp.wotreplay at the last poll
        self.grown = 0                             # polls in a row it has grown
        self.grew_at = self.opened_at = 0.0
        self.empty = 0
        self.left_at = float("-inf")
        self.files: dict[str, tuple] = {}          # replay → the (size, mtime) already dealt with
        self.waiting: dict[str, tuple] = {}        # replay → its (size, mtime) at the last poll
        self.tries: dict[str, int] = {}

    def poll(self) -> list[tuple[str, dict]]:
        """Raises FileNotFoundError when the game folder is missing."""
        if not self.replays.is_dir():
            raise FileNotFoundError(f"no replays folder in {self.root}")
        events: list[tuple[str, dict]] = []
        self._log(events)
        self._recording(events)
        self._saved(events)
        self.first = False
        return events

    # -- game.log ----------------------------------------------------------------------------------
    def _log(self, events: list) -> None:
        try:
            with open(self.root / LOG, "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                if self.first:
                    self.pos = max(0, size - FIRST_LOOK)
                elif size < self.pos:              # the game started a new log
                    self.pos, self.rest = 0, b""
                fh.seek(self.pos)
                data = fh.read(MAX_READ)
        except OSError:
            self.log_ok = False
            return
        self.log_ok = True
        self.pos += len(data)
        lines = (self.rest + data).split(b"\n")
        self.rest = lines.pop()[-4096:]
        for line in lines:
            if (b"Avatar" in line or b"[SPACE]" in line) and (m := LINE.match(line)):
                self._line(m, events)

    def _line(self, m: re.Match, events: list) -> None:
        if m["enter"]:
            if self.battle:                        # never saw it end
                self._end(events)
            at = datetime.strptime(m[1].decode(), "%Y-%m-%d %H:%M:%S").timestamp()
            self.pending = {"at": at, "map_code": None, "tank_id": None}
            self.pending_until = self.clock() + PENDING
        elif m["leave"]:
            self.pending = None
            if self.battle:
                self._end(events)
            self.left_at = self.clock()
        else:                                      # the garage loads a space too, but after leaving
            b = self.pending or self.battle
            if b and not b["map_code"]:
                b["map_code"] = m["map"].decode()
                if b is self.battle:
                    events.append(("info", dict(b)))

    # -- temp.wotreplay ----------------------------------------------------------------------------
    def _recording(self, events: list) -> None:
        now, temp = self.clock(), self.replays / TEMP
        try:
            size = temp.stat().st_size
        except OSError:
            size = 0
        grew = size > self.size and not self.first
        self.size = size
        self.grown = self.grown + 1 if grew else self.grown if size else 0
        self.empty = 0 if size else self.empty + 1
        if grew:
            self.grew_at = now
        if self.pending and grew:
            self._start(events, self.pending)
        elif self.pending and now > self.pending_until:
            self.pending = None
        elif (not self.battle and not self.pending and grew and self.grown >= GROWING_POLLS
              and now - self.left_at > AFTER_LEAVING):
            self._start(events, {"at": float(int(now)), "map_code": None, "tank_id": None})
        if not self.battle:
            return
        if self.empty >= EMPTY_POLLS or now - self.grew_at > STALLED:
            self._end(events)
        elif size and self.battle["tank_id"] is None and now - self.opened_at < NAMING:
            try:
                with open(temp, "rb") as fh:
                    tank = tank_in_opening(fh.read(OPENING))
            except OSError:
                return
            if tank is not None:
                self.battle["tank_id"] = tank
                events.append(("info", dict(self.battle)))

    def _start(self, events: list, battle: dict) -> None:
        self.battle, self.pending = battle, None
        self.opened_at = self.grew_at = self.clock()
        events.append(("start", dict(battle)))

    def _end(self, events: list) -> None:
        events.append(("end", dict(self.battle)))
        self.battle, self.left_at, self.grown = None, self.clock(), 0

    # -- saved replays -----------------------------------------------------------------------------
    def _saved(self, events: list) -> None:
        try:
            entries = [(e.name, e.stat()) for e in os.scandir(self.replays)
                       if e.name.endswith(".wotreplay") and e.name != TEMP and e.is_file()]
        except OSError:
            return
        for name, st in sorted(entries, key=lambda e: e[1].st_mtime):
            now = (st.st_size, st.st_mtime)
            if self.files.get(name) == now:
                continue
            if self.first and self.clock() - st.st_mtime > RECENT:
                self.files[name] = now
                continue
            if not st.st_size or self.waiting.get(name) != now:
                self.waiting[name] = now           # wait until the game stops writing it
                self.tries[name] = 0
                continue
            try:
                h = read_replay(self.replays / name)
            except TankReplayError:
                self.tries[name] += 1
                if self.tries[name] >= READ_TRIES:
                    self.files[name] = now         # leave it alone unless it changes
                    events.append(("unreadable", {"replay_file": name}))
                continue
            self.files[name] = now
            events.append(("result" if h["results"] else "saved", {**h, "replay_file": name,
                                                                           "saved_at": st.st_mtime}))


class TanksThread(threading.Thread):
    """Runs TanksWatcher once a second while it's switched on. `settings()` gives the `tanks` settings,
    `post(kind, data)` hands an event to the main loop, `status` is for the dashboard."""

    def __init__(self, settings: Callable[[], dict], post: Callable[[str, dict], None], vehicles: Vehicles,
                 poll_seconds: float = POLL_SECONDS, find: Callable[[], Path | None] = find_game):
        super().__init__(name="live-tanks", daemon=True)
        self.settings, self.post, self.vehicles, self.find = settings, post, vehicles, find
        self.poll_seconds = poll_seconds
        self.status: dict = {"state": "off", "folder": "", "message": ""}
        self.watcher: TanksWatcher | None = None
        self.found: Path | None = None
        self.look_at = 0.0
        self.problem: str | None = None
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        self.problem = self.vehicles.load()
        while not self._halt.wait(self.poll_seconds):
            self.tick()

    def root(self) -> Path | None:
        """The folder on the Settings page, or the one found (looked for at most every 30 s)."""
        if folder := (self.settings().get("folder") or "").strip():
            return Path(folder)
        if self.found is None and time.monotonic() >= self.look_at:
            self.look_at = time.monotonic() + 30
            self.found = self.find()
        return self.found

    def tick(self) -> None:
        if not self.settings().get("enabled"):
            self.watcher = None
            self.status = {"state": "off", "folder": "", "message": "Automatic start and end is off"}
            return
        root = self.root()
        if root is None:
            self.watcher = None
            self.status = {"state": "missing", "folder": "",
                           "message": "Couldn't find World of Tanks: type its folder in on the Settings page"}
            return
        if self.watcher is None or self.watcher.root != root:
            self.watcher = TanksWatcher(root)
        try:
            events = self.watcher.poll()
        except FileNotFoundError:
            self.status = {"state": "missing", "folder": str(root), "message": f"No replays folder in {root}"}
            return
        except Exception as exc:                     # never stop watching over one bad poll
            self.status = {"state": "error", "folder": str(root), "message": f"{type(exc).__name__}: {exc}"}
            return
        w = self.watcher
        self.status = {"state": "watching", "folder": str(root), "message": " · ".join(filter(None, (
            "In a battle" if w.battle else "Waiting for a battle",
            "" if w.log_ok else "can't read the game's log, so battles start a few seconds late",
            self.problem)))}
        for kind, data in events:
            self.post(kind, data)
