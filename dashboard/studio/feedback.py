"""Local decisions retain the exact evidence reviewed, independently of later publications."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from dashboard.studio.formats import StaleSuggestion
from dashboard.studio.insights import generate

ACTIONS = ("Useful", "Already aware", "Misleading", "Investigate", "Experiment", "Planner draft", "Dismiss")


def path_for(settings, demo):
    return settings.data_dir / ("insights-demo.sqlite" if demo else "insights.sqlite")


def inbox(settings, demo):
    end, items = generate(settings, demo)
    path = path_for(settings, demo)
    history = {}
    if path.is_file():
        with closing(sqlite3.connect(path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='reviews'").fetchone():
                for key, payload, action, stamp in db.execute("SELECT * FROM reviews ORDER BY stamp DESC"):
                    history[key] = dict(json.loads(payload), actionTaken=action, stamp=stamp)
    return dict(
        demo=demo,
        end=end,
        items=[i for i in items if i["key"] not in history],
        history=list(history.values()),
        actions=ACTIONS,
    )


def decide(settings, demo, edit):
    if (
        not isinstance(edit, dict)
        or set(edit) != {"demo", "key", "version", "stamp", "decision"}
        or edit["demo"] is not demo
        or edit["decision"] not in (*ACTIONS, "Restore")
        or not all(isinstance(edit[k], str) for k in ("key", "version", "stamp"))
    ):
        raise ValueError
    key, action = edit["key"], edit["decision"]
    item = None
    if not edit["stamp"]:
        if action == "Restore":
            raise ValueError
        item = next((i for i in generate(settings, demo)[1] if i["key"] == key), None)
        if not item or item["version"] != edit["version"]:
            raise StaleSuggestion
    path = path_for(settings, demo)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        os.chmod(path, 0o600)
        db.execute(
            "CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY,payload TEXT,action TEXT,stamp TEXT)"
        )
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute("SELECT payload,stamp FROM reviews WHERE id=?", [key]).fetchone()
        if (saved[1] if saved else "") != edit["stamp"]:
            raise StaleSuggestion
        if action == "Restore":
            db.execute("DELETE FROM reviews WHERE id=?", [key])
        else:
            payload = saved[0] if saved else json.dumps(item, allow_nan=False)
            db.execute(
                "INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)",
                [key, payload, action, datetime.now(UTC).isoformat()],
            )
