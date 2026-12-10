"""Watches the replays folder once a second and says when a battle starts and ends.

- Start: `tempArenaInfo.json` appears (or changes to another battle) in the newest version folder
- End: a new finished `.wowsreplay` of that battle appears and its size has stopped changing, or
  `tempArenaInfo.json` has been gone for END_GRACE seconds without one

`ReplayWatcher.poll()` only reads files and returns events; `WatcherThread` runs it and hands the
events to the app's main loop. Old files (there before the app started) never start or end a battle.
"""

from __future__ import annotations

import os
import re
import string
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .header import HeaderError, key, read_arena_info, read_replay_header

ARENA = "tempArenaInfo.json"
TEMP = "temp.wowsreplay"
POLL_SECONDS = 1.0
END_GRACE = 10.0            # arena file gone this long without a replay → the battle has ended anyway
STALE_ARENA = 25 * 60       # an arena file older than this at startup is left over, not a battle
VERSION_DIR = re.compile(r"^\d+(\.\d+)+$")

INSTALL_DIRS = ("Games/World_of_Warships", "World_of_Warships", "Wargaming.net/World_of_Warships",
                "Program Files (x86)/Steam/steamapps/common/World of Warships",
                "SteamLibrary/steamapps/common/World of Warships",
                "Games/World_of_Warships_EU", "Games/World_of_Warships_NA")


def find_replays_folder() -> Path | None:
    """The usual install places on every drive; the first `replays` folder found."""
    if os.name != "nt":
        return None
    for drive in string.ascii_uppercase[2:]:
        root = Path(f"{drive}:/")
        if not root.exists():
            continue
        for rel in INSTALL_DIRS:
            p = root / rel / "replays"
            if p.is_dir():
                return p
    return None


def newest_version_dir(root: Path) -> Path:
    """The game writes into a folder per version (`replays/15.11.0.0`); follow the newest one.
    Older clients wrote into `replays` itself."""
    best, best_v = root, ()
    try:
        entries = list(os.scandir(root))
    except OSError:
        return root
    for e in entries:
        if e.is_dir() and VERSION_DIR.match(e.name):
            v = tuple(int(x) for x in e.name.split("."))
            if v > best_v:
                best, best_v = Path(e.path), v
    return best


class ReplayWatcher:
    def __init__(self, root: Path, *, clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self.clock = clock
        self.started_at = clock()
        self.current: dict | None = None          # the battle in progress, from tempArenaInfo.json
        self.arena_seen: tuple | None = None       # (dir, mtime, size) of the arena file last read
        self.gone_since: float | None = None
        self.known: dict[Path, set[str]] = {}      # finished replays already accounted for, per folder
        self.growing: dict[str, int] = {}          # new replay → its size at the last poll
        self.last_ended: tuple | None = None
        self.first = True

    def folder(self) -> Path:
        return newest_version_dir(self.root)

    def poll(self) -> list[tuple[str, dict]]:
        """One look at the folder. Raises FileNotFoundError when the replays folder is missing."""
        if not self.root.is_dir():
            raise FileNotFoundError(f"replays folder not found: {self.root}")
        d = self.folder()
        events: list[tuple[str, dict]] = []
        self._arena(d, events)
        self._replays(d, events)
        self.first = False
        return events

    # -- tempArenaInfo.json ------------------------------------------------------------------------
    def _arena(self, d: Path, events: list) -> None:
        path = d / ARENA
        try:
            st = path.stat()
        except OSError:
            st = None
        if st is None:
            if self.current is not None:
                now = self.clock()
                self.gone_since = self.gone_since or now
                if now - self.gone_since >= END_GRACE:
                    self._end(events, self.current, None)
            self.arena_seen = None
            return
        self.gone_since = None
        seen = (str(d), st.st_mtime, st.st_size)
        if seen == self.arena_seen:
            return
        try:
            h = read_arena_info(path)
        except HeaderError:
            return                                   # half-written: try again next poll
        self.arena_seen = seen
        if self.current is not None and key(h) == key(self.current):
            return
        if self.first and self.clock() - st.st_mtime > STALE_ARENA:
            return                                   # left over from a crash, long ago
        if key(h) == self.last_ended:
            return
        if self.current is not None:                 # a new battle without seeing the old one end
            self._end(events, self.current, None)
        self.current = h
        events.append(("start", h))

    # -- finished replays --------------------------------------------------------------------------
    def _replays(self, d: Path, events: list) -> None:
        try:
            names = {e.name: e for e in os.scandir(d)
                     if e.name.endswith(".wowsreplay") and e.name != TEMP and e.is_file()}
        except OSError:
            return
        if d not in self.known:                      # first look at this folder: everything there is old
            self.known[d] = set(names)
            return
        known = self.known[d]
        for name, entry in names.items():
            if name in known:
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            if st.st_mtime < self.started_at - 5:    # an old replay copied in: not a battle of ours
                known.add(name)
                continue
            if st.st_size == 0 or self.growing.get(name) != st.st_size:
                self.growing[name] = st.st_size      # wait until the size stops changing
                continue
            try:
                h = read_replay_header(d / name)
            except HeaderError:
                continue
            known.add(name)
            self.growing.pop(name, None)
            if self.current is not None and key(h) == key(self.current):
                self._end(events, self.current, name, d)
            elif key(h) != self.last_ended:
                if self.current is not None:         # not the battle we thought was running
                    self._end(events, self.current, None)
                self._end(events, h, name, d)
            else:
                events.append(("replay", {**h, "replay_file": name,    # ended already: name it
                                           "replay_path": str(d / name)}))

    def _end(self, events: list, h: dict, replay_file: str | None, folder: Path | None = None) -> None:
        path = str(folder / replay_file) if folder is not None and replay_file else None
        events.append(("end", {**h, "replay_file": replay_file, "replay_path": path}))
        self.last_ended = key(h)
        self.current = None
        self.gone_since = None


class WatcherThread(threading.Thread):
    """Runs ReplayWatcher once a second while replays are switched on. `settings()` gives the current
    `replays` settings; `post(kind, header)` hands an event to the main loop; `status` is for the
    dashboard."""

    def __init__(self, settings: Callable[[], dict], post: Callable[[str, dict], None],
                 log: Callable[[dict], None] | None = None, poll_seconds: float = POLL_SECONDS):
        super().__init__(name="live-replays", daemon=True)
        self.settings, self.post, self.log = settings, post, log or (lambda _r: None)
        self.poll_seconds = poll_seconds
        self.status: dict = {"state": "off", "folder": "", "message": ""}
        self.watcher: ReplayWatcher | None = None
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        while not self._halt.wait(self.poll_seconds):
            self.tick()

    def tick(self) -> None:
        cfg = self.settings()
        if not cfg.get("enabled"):
            self.watcher = None
            self.status = {"state": "off", "folder": "", "message": "Automatic start and end is off"}
            return
        root = Path(cfg["folder"]) if cfg.get("folder") else find_replays_folder()
        if root is None:
            self.watcher = None
            self.status = {"state": "missing", "folder": "",
                           "message": "Couldn't find the replays folder: type it in on the Settings page"}
            return
        if self.watcher is None or self.watcher.root != root:
            self.watcher = ReplayWatcher(root)
        try:
            events = self.watcher.poll()
        except FileNotFoundError:
            self.status = {"state": "missing", "folder": str(root),
                           "message": f"No replays folder at {root}"}
            return
        except Exception as exc:                     # never stop watching over one bad poll
            self.status = {"state": "error", "folder": str(root), "message": f"{type(exc).__name__}: {exc}"}
            return
        battle = self.watcher.current
        self.status = {"state": "watching", "folder": str(self.watcher.folder()),
                       "message": (f"In a battle: {battle['ship_name']} on {battle['map']}" if battle
                                   else "Waiting for a battle")}
        for kind, h in events:
            self.log({"type": f"replay_{kind}", "ship": h.get("ship_name"), "map": h.get("map"),
                      "battle_type": h.get("battle_type"), "file": h.get("replay_file")})
            self.post(kind, h)
