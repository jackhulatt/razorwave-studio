"""Operator notes live in Studio state, separate from the published analytics database."""

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from analytics.db import connect
from dashboard.studio.formats import studio_database

TARGETS = (
    "Content",
    "Stream",
    "Battle",
    "Marker",
    "Format",
    "Ship",
    "Thumbnail",
    "Experiment",
    "Competitor video",
    "Planner record",
)
DEBRIEF = ("Successes", "Problems", "Next changes", "Clips", "Enjoyment")
LEAD = ("Evidence", "Game changes", "Footage", "Viewer requests", "Next step")


def path_for(settings, demo):
    return settings.data_dir / ("journal-demo.sqlite" if demo else "journal.sqlite")


def save_entry(settings, demo, entry):
    if not isinstance(entry, dict) or set(entry) != {"id", "demo", "kind", "target", "ref", "fields"}:
        raise ValueError
    if entry["demo"] is not demo or not all(
        isinstance(entry[k], str) for k in ("id", "kind", "target", "ref")
    ):
        raise ValueError
    if not re.fullmatch("[0-9a-f-]{36}", entry["id"]) or entry["target"] not in TARGETS:
        raise ValueError
    if not 1 <= len(entry["ref"].strip()) <= 512 or not entry["ref"].isprintable():
        raise ValueError
    if entry["kind"] not in ("Note", "Hypothesis", "Debrief", "Research lead"):
        raise ValueError
    debrief = entry["kind"] == "Debrief"
    if debrief and entry["target"] != "Stream":
        raise ValueError
    fields = entry["fields"]
    allowed = DEBRIEF if debrief else ("Text",)
    if entry["kind"] == "Research lead":
        if entry["target"] != "Ship" or not isinstance(fields,dict) or "Evidence" not in fields:
            raise ValueError
        allowed = LEAD
    if not isinstance(fields, dict) or not fields or fields.keys() - set(allowed):
        raise ValueError
    if any(not isinstance(v, str) or not v.strip() or len(v) > 2000 for v in fields.values()):
        raise ValueError
    if "Enjoyment" in fields and fields["Enjoyment"] not in ("1", "2", "3", "4", "5"):
        raise ValueError
    path = path_for(settings, demo)
    path.parent.mkdir(exist_ok=True, parents=True)
    payload = json.dumps(entry, sort_keys=True)
    with closing(sqlite3.connect(path)) as db, db:
        os.chmod(path, 0o600)
        db.execute("CREATE TABLE IF NOT EXISTS entries (id TEXT PRIMARY KEY, created TEXT, payload TEXT)")
        db.execute(
            "INSERT OR IGNORE INTO entries VALUES (?,?,?)",
            (entry["id"], datetime.now(UTC).isoformat(), payload),
        )
        if db.execute("SELECT payload FROM entries WHERE id=?", [entry["id"]]).fetchone()[0] != payload:
            raise ValueError


def read_entries(settings, demo):
    path = path_for(settings, demo)
    entries = []
    if path.is_file():
        with closing(sqlite3.connect(path)) as db:
            entries = [
                dict(json.loads(raw), created=created)
                for created, raw in db.execute("SELECT created,payload FROM entries ORDER BY created DESC")
            ]
    return dict(demo=demo, targets=TARGETS, prompts=DEBRIEF, entries=entries)


def markers(settings, demo, sid):
    if not re.fullmatch("[0-9a-f]{32}", sid):
        raise ValueError
    path = studio_database(settings, demo)
    with connect(path, read_only=True, lock_timeout_s=4) as con:
        rows = con.execute(
            """SELECT seq, at_utc, kind, payload FROM live_events_v1
            WHERE session_id=? AND kind IN ('start','marker','moment_marked','battle_result',
                'result_edited','replay_results','battle_info','battle_start','battle_cancelled')
                ORDER BY seq""",
            [sid],
        ).fetchall()
    results, items = {}, []
    for seq, at, kind, raw in rows:
        d = json.loads(raw)
        if kind == "start":
            started = at
        elif kind in ("marker", "moment_marked"):
            if kind == "moment_marked":
                d.update(category="Moment", stream_ms=max(0, int((at - started).total_seconds() * 1000)))
            items.append(dict(seq=seq, at=at.isoformat(), **d))
        else:
            # Cancelled battles can reuse a number. Keep each attempt's results separate.
            attempts = results.setdefault((d["game"], d["n"]), [])
            if not attempts or kind == "battle_start":
                attempts.append((at, seq, {}))
            result = attempts[-1][2]
            if kind == "battle_cancelled":
                result["cancelled"] = True
            elif kind != "battle_start":
                key = {"replay_results": "replay", "battle_info": "info"}.get(kind, "saved")
                result[key] = d
    for marker in items:
        marker["results"] = {}
        attempts = results.get((marker.get("game"), marker.get("n")), [])
        for at, seq, result in reversed(attempts):
            if at <= datetime.fromisoformat(marker["at"]):
                marker["results"] = result
                marker["attempt"] = seq
                break
    return sorted(items, key=lambda m: m["stream_ms"])
