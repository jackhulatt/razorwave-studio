"""Saved state on disk: data/live/state.json (the current game; state-wot.json for Tanks) and
data/live/history/ (finished games of both).

- Saves are atomic (write a temp file, then replace), so a crash mid-save never leaves half a file.
- A save that fails (disk full, file locked by a virus scanner) is reported, never raised: the main loop
  must keep running.
- A state file that can't be read is moved aside (state.corrupt-<time>.json) and the app starts fresh,
  rather than refusing to launch mid-stream.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

from .titles import DEFAULT_TITLE

SAVE_RETRIES = 3


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for attempt in range(SAVE_RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:          # Windows: another program has the file open for a moment
            if attempt == SAVE_RETRIES - 1:
                raise
            time.sleep(0.05)


class StateStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "state.json"
        self.history_dir = directory / "history"
        self.settings_path = directory / "settings.json"
        self.last_error: str | None = None

    # -- current game ------------------------------------------------------------------------------
    def state_path(self, title: str = DEFAULT_TITLE) -> Path:
        return self.path if title == DEFAULT_TITLE else self.directory / f"state-{title}.json"

    def load(self, title: str = DEFAULT_TITLE) -> tuple[dict | None, str | None]:
        """(state, problem). A missing file is (None, None); an unreadable one is moved aside."""
        return self._load(self.state_path(title))

    def save(self, state: dict, title: str = DEFAULT_TITLE) -> bool:
        path = self.state_path(title)
        try:
            write_json_atomic(path, state)
        except OSError as exc:
            self.last_error = f"couldn't save {path}: {exc}"
            return False
        self.last_error = None
        return True

    # -- settings (overlay positions, looks) -----------------------------------------------------
    def load_settings(self) -> tuple[dict | None, str | None]:
        return self._load(self.settings_path)

    def save_settings(self, settings: dict) -> bool:
        try:
            write_json_atomic(self.settings_path, settings)
        except OSError as exc:
            self.last_error = f"couldn't save {self.settings_path}: {exc}"
            return False
        return True

    # -- history ---------------------------------------------------------------------------------
    def archive(self, game: dict) -> Path | None:
        name = f"{game.get('id') or datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        path = self.history_dir / name
        try:
            write_json_atomic(path, game)
        except OSError as exc:
            self.last_error = f"couldn't save {path}: {exc}"
            return None
        return path

    def history(self, limit: int = 50) -> list[dict]:
        """Summaries of finished games, newest first (bad files are skipped)."""
        if not self.history_dir.is_dir():
            return []
        out = []
        for path in sorted(self.history_dir.glob("*.json"), reverse=True)[:limit]:
            try:
                game = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append(game)
        return out

    # -- helpers ---------------------------------------------------------------------------------
    def _load(self, path: Path) -> tuple[dict | None, str | None]:
        if not path.exists():
            return None, None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
            return data, None
        except (OSError, ValueError) as exc:
            aside = path.with_name(f"{path.stem}.corrupt-{datetime.now():%Y%m%d-%H%M%S}.json")
            try:
                os.replace(path, aside)
            except OSError:
                aside = path
            return None, f"{path.name} couldn't be read ({exc}); moved it to {aside.name} and started fresh"
