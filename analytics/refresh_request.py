"""A Studio button asks the scheduler for an early refresh through files in data/requests.

Studio creates the request file. The scheduler decides whether to honour it and enforces the
cool-down from its own memory, because Studio can write to this folder too. The marker files
only tell Studio what to display.
"""

import os
from datetime import datetime, timedelta
from pathlib import Path

COOLDOWN = timedelta(hours=1)
PENDING = "refresh"
STARTED = "refresh.started"
FINISHED = "refresh.finished"


def folder(data_dir: Path) -> Path:
    return data_dir / "requests"


def _stamp(path: Path):
    try:
        return datetime.fromisoformat(path.read_text(encoding="utf8").strip()[:40])
    except (OSError, ValueError):
        return None


def _write(path: Path, now: datetime) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(now.isoformat(), encoding="utf8")
    tmp.replace(path)


def state(data_dir: Path, now: datetime) -> dict:
    """What the Studio button shows. `available` is False while a refresh is queued, running
    or cooling down."""
    root = folder(data_dir)
    pending = (root / PENDING).exists()
    started = _stamp(root / STARTED) if (root / STARTED).exists() else None
    finished = _stamp(root / FINISHED)
    ready_at = finished + COOLDOWN if finished else None
    if started:
        phase = "running"
    elif pending:
        phase = "requested"
    elif ready_at and now < ready_at:
        phase = "cooling"
    else:
        phase = "idle"
    return dict(
        phase=phase,
        available=phase == "idle",
        started=started.isoformat() if started else None,
        finished=finished.isoformat() if finished else None,
        readyAt=ready_at.isoformat() if ready_at and now < ready_at else None,
    )


def ask(data_dir: Path, now: datetime) -> dict:
    """Create the request. Raises LookupError when the folder is not set up for Studio."""
    root = folder(data_dir)
    if not root.is_dir():
        raise LookupError(root)
    current = state(data_dir, now)
    if not current["available"]:
        return current
    try:
        # O_EXCL refuses to follow or replace an existing file or link.
        os.close(os.open(root / PENDING, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640))
    except FileExistsError:
        pass
    return state(data_dir, now)


def take(data_dir: Path, now: datetime, last_run: datetime | None) -> bool:
    """Scheduler side: consume a pending request if the cool-down since `last_run` (kept by the
    scheduler itself) allows, marking it started."""
    root = folder(data_dir)
    pending = root / PENDING
    if not pending.exists() and not pending.is_symlink():
        return False
    pending.unlink(missing_ok=True)
    if last_run and now - last_run < COOLDOWN:
        return False
    _write(root / STARTED, now)
    return True


def finish(data_dir: Path, now: datetime) -> None:
    root = folder(data_dir)
    if not root.is_dir():  # requests not set up on this machine
        return
    _write(root / FINISHED, now)
    (root / STARTED).unlink(missing_ok=True)


def clear_stale(data_dir: Path) -> None:
    """A restart mid-refresh leaves the started marker behind. Drop it at scheduler start."""
    (folder(data_dir) / STARTED).unlink(missing_ok=True)
