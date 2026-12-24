"""Tank pictures for the card. Wargaming's public ones are 160 x 100, far too small for it, so the app
reads the 600 x 450 ones out of the installed game's own packages (plain zip files, only ever read)."""

from __future__ import annotations

import logging
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

FOLDERS = ("gui/maps/shop/vehicles/600x450/", "gui/maps/icons/vehicle/x380x304/")     # best first
MAX_BYTES = 4 * 1024 * 1024


class Pictures:
    def __init__(self, root: Callable[[], Path | None]):
        self.root = root
        self._lock = threading.Lock()
        self._key: tuple | None = None                       # the packages the index was made from
        self._index: dict[str, tuple[Path, str]] = {}        # folder + tag, lower case → where it is

    def get(self, tag: str) -> bytes | None:
        """The tank's picture as a PNG, or None (no game folder, or a tank it doesn't have)."""
        with self._lock:
            try:
                self._refresh()
                for folder in FOLDERS:
                    if found := self._index.get(f"{folder}{tag}.png".lower()):
                        with zipfile.ZipFile(found[0]) as z:
                            return z.read(found[1]) if z.getinfo(found[1]).file_size <= MAX_BYTES else None
            except (OSError, zipfile.BadZipFile, KeyError) as exc:      # a game update is replacing them
                log.warning("Tank picture not read: %s", exc)
                self._key = None
        return None

    def _refresh(self) -> None:
        root = self.root()
        files = sorted((root / "res" / "packages").glob("gui*.pkg")) if root else []
        key = tuple((f, f.stat().st_size, f.stat().st_mtime) for f in files)
        if key == self._key:
            return
        index = {}
        for f in files:
            with zipfile.ZipFile(f) as z:
                index |= {n.lower(): (f, n) for n in z.namelist() if n.lower().startswith(FOLDERS)}
        self._index, self._key = index, key
