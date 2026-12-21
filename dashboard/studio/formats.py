"""Studio corrections survive analytics refreshes and never change the source catalogue."""

import json
import math
import os
import tempfile
from pathlib import Path
from threading import Lock

from analytics.classify import FORMAT_LABELS
from analytics.db import connect

LOCK = Lock()


def studio_database(settings, demo):
    """The VPS reads the scheduler's published copy, including for format validation."""
    if demo:
        return settings.demo_db_path
    return settings.copy_db_path if os.getenv("RW_STUDIO_USE_COPY") == "1" else settings.db_path


def path_for(settings, demo):
    return settings.data_dir / ("formats-demo.json" if demo else "formats.json")


def read_formats(settings, demo):
    path = path_for(settings, demo)
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def save_format(settings, demo, payload):
    if not isinstance(payload, dict) or set(payload) != {"id", "format", "effort", "demo"}:
        raise ValueError
    vid, code, hours = payload["id"], payload["format"], payload["effort"]
    if payload["demo"] is not demo or not isinstance(vid, str):
        raise ValueError
    if code is not None and (not isinstance(code, str) or code not in FORMAT_LABELS):
        raise ValueError
    if hours is not None and (
        type(hours) not in (int, float) or not 0 < hours <= 10000 or not math.isfinite(hours)
    ):
        raise ValueError
    db = studio_database(settings, demo)
    with connect(db, read_only=True, lock_timeout_s=4) as con:
        if not con.execute("SELECT 1 FROM videos WHERE privacy='public' AND video_id=?", [vid]).fetchone():
            raise ValueError
    with LOCK:
        entries = read_formats(settings, demo)
        if code is None and hours is None:
            entries.pop(vid, None)
        else:
            entries[vid] = dict(format=code, effort=hours)
        with tempfile.NamedTemporaryFile(dir=settings.data_dir, mode="w", delete=False) as tmp:
            json.dump(entries, tmp)
        # Readable by Studio's group, so the analytics dashboard can share the corrections.
        os.chmod(tmp.name, 0o640)
        Path(tmp.name).replace(path_for(settings, demo))
