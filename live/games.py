"""Which of Jack's games are open. Windows' own list of running programs, by name only: neither game is
opened, read or touched. `GameWatcher` posts the open titles whenever they change."""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable

from .titles import TITLES

POLL_SECONDS = 2.0


def running_programs() -> set[str]:
    """Lower-case program names, e.g. {'worldoftanks.exe', ...}."""
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)           # TH32CS_SNAPPROCESS
    if snap is None or snap == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), "couldn't list the running programs")
    try:
        entry = Entry(dwSize=ctypes.sizeof(Entry))
        names, more = set(), k.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            names.add(entry.szExeFile.lower())
            more = k.Process32NextW(snap, ctypes.byref(entry))
        return names
    finally:
        k.CloseHandle(snap)


def open_titles(programs: set[str]) -> frozenset[str]:
    return frozenset(t.id for t in TITLES.values() if programs.intersection(t.programs))


def title_to_pick(before: frozenset[str], now: frozenset[str]) -> str | None:
    """The game that just opened, or the only one left open. None when nothing changed or it can't tell."""
    if now == before:
        return None
    opened = now - before
    for choice in (opened, now):
        if len(choice) == 1:
            return next(iter(choice))
    return None


class GameWatcher(threading.Thread):
    def __init__(self, post: Callable[[frozenset[str]], None],
                 programs: Callable[[], set[str]] = running_programs, poll_seconds: float = POLL_SECONDS):
        super().__init__(name="live-games", daemon=True)
        self.post, self.programs, self.poll_seconds = post, programs, poll_seconds
        self.seen: frozenset[str] = frozenset()
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def tick(self) -> None:
        try:
            now = open_titles(self.programs())
        except OSError:                              # try again next time
            return
        if now != self.seen:
            self.seen = now
            self.post(now)

    def run(self) -> None:
        self.tick()
        while not self._halt.wait(self.poll_seconds):
            self.tick()
