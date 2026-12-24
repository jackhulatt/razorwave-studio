"""Saved state on disk: data/live/state.json (the current game; state-wot.json for Tanks) and
data/live/history/ (finished games of both). Deleted ones move to data/live/deleted/, so they can come back.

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
        self.deleted_dir = directory / "deleted"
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

    def history(self, limit: int = 50, deleted: bool = False) -> list[dict]:
        """Finished games (or the deleted ones), newest first. Bad files are skipped."""
        folder = self.deleted_dir if deleted else self.history_dir
        if not folder.is_dir():
            return []
        out = []
        for path in sorted(folder.glob("*.json"), reverse=True)[:limit]:
            try:
                game = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(game, dict):
                out.append(game)
        return out

    def past_game(self, game_id: str) -> dict | None:
        return next((g for g in self.history(limit=10_000) if g.get("id") == game_id), None)

    def delete(self, game_id: str, back: bool = False) -> bool:
        """Move a finished game out of History, or ``back`` into it. False if it isn't there."""
        source, target = self.history_dir, self.deleted_dir
        if back:
            source, target = target, source
        name = f"{game_id}.json"
        if Path(name).name != name or not (source / name).is_file():
            return False
        if back and (target / name).exists():
            return False
        target.mkdir(parents=True, exist_ok=True)
        os.replace(source / name, target / name)
        return True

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
