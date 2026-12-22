"""Live v1 wire format and SSH inbox. Only the scheduler opens DuckDB for writes."""

import hashlib
import json
import logging
import math
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MAX_BATCH = 48
MAX_BYTES = 256 * 1024
GAME = {"game", "mode"}
MARKERS = (
    "Highlight",
    "Funny moment",
    "Great battle",
    "Idea",
    "Community insight",
    "Technical issue",
    "Note",
)
BATTLE = GAME | {"n", "ship", "map", "battle_type", "tier", "class_short"}
RESULT = BATTLE | {"outcome", "survived"}
STATS = {"damage", "kills", "spotting", "potential", "assists", "captures"}
FIELDS = {
    "start": {"title", "topic", "preset", "youtube", "twitch", "source"},
    "end": set(),
    "break_start": set(),
    "break_end": set(),
    "resume": set(),
    "game_start": GAME,
    "game_end": GAME,
    "activity": GAME | {"action"},
    "battle_start": BATTLE,
    "battle_info": BATTLE,
    "battle_cancelled": BATTLE,
    "battle_end": BATTLE | {"seconds"},
    "battle_result": RESULT,
    "result_edited": RESULT,
    "replay_results": RESULT | STATS,
    "moment_marked": GAME | {"n"},
    "marker": BATTLE | {"category", "back", "stream_ms", "record_ms"},
    "effect_start": {"effect"},
    "effect_end": {"effect"},
    "vote_start": set(),
    "vote_end": {"effect", "voters", "decided_by"},
    "vote_cancelled": set(),
    "vote_cast": {"platform"},
    "chat": {"platform", "messages"},
    "audience": {"platform", "viewers"},
    "platform": {"platform", "stream_id", "title"},
    "sample": {"platform", "viewers"},
    "obs": {"duration_ms", "skipped", "frames", "congestion_pct", "reconnecting"},
    "scene_break": set(),
    "scene": {"scene"},
}
ENUMS = {
    "category": set(MARKERS),
    "platform": {"youtube", "twitch"},
    "source": {"live", "obs", "archive"},
    "outcome": {"win", "loss", "draw"},
    "scene": {"battle", "between", "break", "other"},
    "decided_by": {"chat", "random"},
}


def validate(event):
    if not isinstance(event, dict) or set(event) != {"version", "session", "seq", "utc", "kind", "data"}:
        raise ValueError("Unexpected event fields")
    if type(event["version"]) is not int or event["version"] != 1:
        raise ValueError("Unsupported event version")
    if not isinstance(event["session"], str) or not re.fullmatch("[0-9a-f]{32}", event["session"]):
        raise ValueError("Invalid session ID")
    kind, data, seq = event["kind"], event["data"], event["seq"]
    if type(seq) is not int or not 1 <= seq <= 10000000 or (seq == 1) != (kind == "start"):
        raise ValueError("Invalid sequence")
    if not isinstance(event["utc"], str) or not event["utc"].endswith("+00:00"):
        raise ValueError("Expected UTC")
    stamp = datetime.fromisoformat(event["utc"])
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds():
        raise ValueError("Expected UTC")
    if not isinstance(kind, str) or kind not in FIELDS or not isinstance(data, dict):
        raise ValueError("Unknown event or payload")
    fields = FIELDS[kind]
    contextual = kind == "marker" and not (data.keys() & BATTLE)
    if data.keys() - fields or ("game" in fields and not contextual and not GAME <= data.keys()):
        raise ValueError("Unknown event or payload")
    if kind == "marker":
        if not {"category", "back", "stream_ms"} <= data.keys():
            raise ValueError("Incomplete marker")
        if (data.keys() & (BATTLE - GAME)) and "n" not in data:
            raise ValueError("Missing battle number")
    elif BATTLE <= fields and "n" not in data:
        raise ValueError("Missing battle number")
    if (
        kind in {"start", "chat", "audience", "scene", "vote_cast", "platform", "sample"}
        and data.keys() != fields
    ):
        raise ValueError("Missing fields")
    if kind == "obs" and not {"duration_ms", "reconnecting"} <= data.keys():
        raise ValueError("Missing stream state")
    for key, value in data.items():
        if key == "back":
            valid = type(value) is int and value in (0, 30, 60, 120)
        elif key in STATS | {
            "messages",
            "viewers",
            "voters",
            "n",
            "tier",
            "duration_ms",
            "skipped",
            "frames",
            "stream_ms",
            "record_ms",
        }:
            valid = type(value) is int and 0 <= value <= 10**12
        elif key == "congestion_pct":
            valid = type(value) is int and 0 <= value <= 100
        elif key == "seconds":
            valid = type(value) in (int, float) and 0 <= value <= 10**7 and math.isfinite(value)
        elif key in {"survived", "reconnecting"}:
            valid = type(value) is bool
        else:
            valid = isinstance(value, str) and len(value) <= 160 and value.isprintable()
            if valid and key in ("title", "game", "mode", "effect", "action"):
                valid = bool(value.strip())
            if valid and key in ENUMS:
                valid = value in ENUMS[key]
            if valid and key in ("youtube", "twitch"):
                valid = re.fullmatch(r"[\w-]{0,64}", value, re.ASCII)
            if valid and key == "stream_id":
                valid = re.fullmatch(r"[\w-]{1,64}", value, re.ASCII)
        if not valid:
            raise ValueError(f"Invalid {key}")
    return event


def decode(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Batch too large")
    batch = json.loads(raw)
    if not isinstance(batch, list) or not 1 <= len(batch) <= MAX_BATCH:
        raise ValueError("Invalid batch")
    return [validate(event) for event in batch]


def receive(directory, raw):
    """Acknowledge only after the complete, validated batch is on disk."""
    decode(raw)
    digest = hashlib.sha256(raw).hexdigest()
    folder = directory / "live-inbox"
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    Path(f.name).replace(folder / (digest + ".json"))
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return digest


def drain(settings):
    """Publish before removing files. Replaying a committed batch after a crash is safe."""
    folder = settings.data_dir / "live-inbox"
    if not folder.is_dir():
        return
    files, rows = [], []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime_ns)[:32]:
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != path.stem:
                raise ValueError("Bad digest")
            batch = decode(raw)
        except (ValueError, RecursionError):
            path.replace(path.with_suffix(".invalid"))
            logging.warning("Quarantined invalid Live batch")
            continue
        files.append(path)
        rows.extend((e["session"], e["seq"], e["utc"], e["kind"], json.dumps(e["data"])) for e in batch)
    if not rows:
        return
    from .db import connect
    from .pipeline import copy_db

    if not settings.db_path.is_file():
        raise FileNotFoundError("Missing primary channel database")
    with connect(settings.db_path, lock_timeout_s=2) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS live_events_v1 (
            session_id VARCHAR, seq INTEGER, at_utc TIMESTAMPTZ, kind VARCHAR, payload VARCHAR,
            PRIMARY KEY(session_id, seq))""")
        con.begin()
        con.executemany("INSERT INTO live_events_v1 VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING", rows)
        con.commit()
    copy_db(settings)
    for path in files:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    # Fixed SSH command inside the pipeline container. No public HTTP listener.
    print(receive(Path(os.environ["RW_DATA_DIR"]), sys.stdin.buffer.read(MAX_BYTES + 1)))
