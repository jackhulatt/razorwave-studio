"""Results from a finished replay, read in a separate process with a time limit, so a broken or
unexpected file can never hang or crash the app. The app keeps working without it (M1 behaviour)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from live.replays.defs import Defs, DefsError
from live.replays.header import HeaderError, clean
from live.replays.results import summarise
from live.replays.stream import packets, read_replay

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DEFS = REPO / "wows-defs" / "res"
TIMEOUT = 60


class ReadError(Exception):
    pass


def scripts_dir(setting: str = "") -> Path:
    """The defs setting (empty: `wows-defs/res` in the repo) → its `scripts` folder."""
    base = Path(setting) if setting else DEFAULT_DEFS
    return base / "scripts" if (base / "scripts").is_dir() else base


def read_here(path: Path, defs_setting: str = "") -> dict:
    """Decode in this process (the child process, or tests). Raises ReadError."""
    try:
        defs = Defs(scripts_dir(defs_setting))
    except DefsError as exc:
        raise ReadError(f"game definitions not found or unreadable ({exc}). "
                        "Extract them into wows-defs/res after each patch") from None
    try:
        header, data = read_replay(path)
        version = clean(header)["version"]
    except HeaderError as exc:
        raise ReadError(str(exc)) from None
    try:
        out = summarise(data, defs, packets)
    except Exception as exc:
        raise ReadError(f"couldn't read results (game version {version}): {exc}") from None
    if out["survived"] is None:
        raise ReadError(f"couldn't find your ship in this replay (game version {version}: "
                        "re-extract the game definitions?)")
    return {**out, "version": version}


def read_results(path: Path, defs_setting: str = "", timeout: float = TIMEOUT) -> dict:
    """Decode in a child process. Raises ReadError with a message for the dashboard."""
    cmd = [sys.executable, "-m", "live", "replay", "--results", "--json", str(path)]
    if defs_setting:
        cmd[5:5] = ["--defs", defs_setting]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(cmd, cwd=REPO, capture_output=True, timeout=timeout, creationflags=flags)
    except subprocess.TimeoutExpired:
        raise ReadError(f"reading {Path(path).name} took over {timeout:.0f} s") from None
    except OSError as exc:
        raise ReadError(f"couldn't start the replay reader: {exc}") from None
    lines = done.stdout.decode("utf-8", "replace").strip().splitlines()
    try:
        reply = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise ReadError("the replay reader stopped without an answer") from None
    if not isinstance(reply, dict):
        raise ReadError("the replay reader gave a broken answer")
    if reply.get("error"):
        raise ReadError(str(reply["error"]))
    return reply
