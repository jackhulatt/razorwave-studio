"""Studio corrections survive analytics refreshes and never change the source catalogue."""

import json
import math
import os
import re
import tempfile
from pathlib import Path
from threading import Lock

from analytics.classify import FORMAT_LABELS
from analytics.db import connect

LOCK = Lock()


class StaleSuggestion(Exception):
    """Another edit changed the row since the suggestion was shown."""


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
    suggestion = isinstance(payload, dict) and payload.get("suggestion") is True
    if suggestion:
        payload = payload.copy()
        del payload["suggestion"]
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
        if suggestion:
            current = entries.get(vid, {})
            if code is None or current.get("format") or current.get("effort") != hours:
                raise StaleSuggestion
        if code is None and hours is None:
            entries.pop(vid, None)
        else:
            entries[vid] = dict(format=code, effort=hours)
        with tempfile.NamedTemporaryFile(dir=settings.data_dir, mode="w", delete=False) as tmp:
            json.dump(entries, tmp)
        # Readable by Studio's group, so the analytics dashboard can share the corrections.
        os.chmod(tmp.name, 0o640)
        Path(tmp.name).replace(path_for(settings, demo))


# Words that say nothing about a video's format.
STOP = {
    "and",
    "the",
    "for",
    "with",
    "you",
    "your",
    "this",
    "that",
    "are",
    "was",
    "from",
    "but",
    "not",
    "all",
    "how",
    "what",
    "why",
    "who",
    "its",
    "it's",
    "get",
    "got",
    "one",
    "out",
    "world",
    "warships",
    "wows",
}
MIN_LIKENESS = 0.34


def words(title):
    return {w for w in re.findall(r"[\w']+", title.lower().replace("’", "'")) if len(w) > 2 and w not in STOP}


def suggest(videos):
    """Suggest a format for uploads without a manual one, from the closest title Jack has set.

    Likeness is the share of title words two titles have in common. Only uploads of the same
    kind count (an upload never learns from a stream), and only suggestions that differ from
    the automatic format are returned. Shorts are always Shorts."""
    taught = [(words(v["title"]), v) for v in videos if v.get("override")]
    out = {}
    for v in videos:
        if v.get("override") or v["kind"] == "short":
            continue
        mine = words(v["title"])
        best, like = 0.0, None
        for theirs, other in taught:
            if other["kind"] != v["kind"] or not (mine | theirs):
                continue
            score = len(mine & theirs) / len(mine | theirs)
            if score > best:
                best, like = score, other
        if like and best >= MIN_LIKENESS and like["override"] != v["auto"]:
            out[v["id"]] = dict(format=like["override"], like=like["title"], score=round(best, 2))
    return out
