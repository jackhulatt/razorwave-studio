"""Local broadcast journal. No network operations on the game or chat threads."""

import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from analytics.live_events import FIELDS, MAX_BATCH, validate


def send(raw):
    """The operator's existing SSH identity authenticates a single fixed receiver command."""
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=8",
            "rw-vps",
            "cd razorwave-studio && sudo -n docker compose exec -T pipeline python -m analytics.live_events",
        ],
        input=raw,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout.strip() == hashlib.sha256(raw).hexdigest().encode()


def record(sid, seq, kind, data, at=None):
    utc = (at or datetime.now(UTC)).astimezone(UTC).isoformat()
    return validate(dict(version=1, session=sid, seq=seq, utc=utc, kind=kind, data=data))


def details(kind, event):
    return {key: event[key] for key in FIELDS[kind] if event.get(key) is not None}


def battle_info(battle):
    ship = battle.get("ship") or {}
    return {
        "ship": ship.get("name"),
        "map": battle.get("map"),
        "battle_type": battle.get("battle_type"),
        "n": battle["n"],
        "tier": ship.get("tier"),
        "class_short": ship.get("class_short"),
    }


class Broadcast:
    def __init__(self, folder: Path, preview=False, *, sender=send, enabled=None):
        self.preview = preview
        self.enabled = not preview and (
            (os.getenv("RW_LIVE_SYNC") == "1" or (folder / "sync.enabled").exists())
            if enabled is None
            else enabled
        )
        self.sender = sender
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.active = None
        self.paused = False
        self.pending = 0
        self.error = self.sync_error = ""
        self.last_sent = None
        self.flush_at = time.monotonic() + 60
        self.db = None
        self.worker = None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / ("preview.sqlite" if preview else "broadcasts.sqlite")
            db = sqlite3.connect(path, timeout=0.1, check_same_thread=False)
            db.execute("""CREATE TABLE IF NOT EXISTS journal(
                sid TEXT, seq INTEGER, event TEXT NOT NULL, delivered INTEGER DEFAULT 0,
                PRIMARY KEY(sid, seq))""")
            db.execute("CREATE INDEX IF NOT EXISTS unsent ON journal(delivered)")
            db.execute("""CREATE TABLE IF NOT EXISTS counts(
                platform TEXT PRIMARY KEY, messages INTEGER NOT NULL)""")
            self.pending = db.execute("SELECT count(*) FROM journal WHERE delivered=0").fetchone()[0]
            row = db.execute("""SELECT event FROM journal WHERE json_extract(event,'$.kind')='start'
                AND json_extract(event,'$.data.source')='live'
                AND sid NOT IN (SELECT sid FROM journal WHERE json_extract(event,'$.kind')='end')
                ORDER BY rowid DESC LIMIT 1""").fetchone()
            self.db = db
            if row:
                self.active = json.loads(row[0])
                last = db.execute(
                    """SELECT json_extract(event,'$.kind') FROM journal WHERE sid=?
                    AND json_extract(event,'$.kind') IN ('break_start','break_end')
                    ORDER BY seq DESC LIMIT 1""",
                    [self.active["session"]],
                ).fetchone()
                self.paused = bool(last and last[0] == "break_start")
                self.flush_chat()
                self.capture("resume")
            if self.enabled:
                self.worker = threading.Thread(target=self._run, daemon=True, name="Studio sync")
                self.worker.start()
        except (OSError, sqlite3.Error, ValueError):
            self.error = "Broadcast journal unavailable"
            self.db = None

    def state(self):
        return dict(
            title=self.active["data"]["title"] if self.active else None,
            paused=self.paused,
            preview=self.preview,
            enabled=self.enabled,
            pending=self.pending,
            error=self.error or self.sync_error,
            last_sent=self.last_sent,
        )

    def _insert(self, event):
        self.db.execute(
            "INSERT INTO journal(sid,seq,event) VALUES (?,?,?)",
            (event["session"], event["seq"], json.dumps(event, ensure_ascii=False)),
        )

    def _append(self, kind, data):
        if self.db is None:
            raise ValueError("Broadcast journal unavailable")
        sid = self.active["session"] if self.active else uuid.uuid4().hex
        try:
            with self.db:
                seq = self.db.execute("SELECT coalesce(max(seq),0)+1 FROM journal WHERE sid=?", [sid])
                event = record(sid, seq.fetchone()[0], kind, data)
                self._insert(event)
                if kind == "chat":
                    self.db.execute("DELETE FROM counts WHERE platform=?", [data["platform"]])
            self.pending += 1
            return event
        except sqlite3.Error as exc:
            self.error = "Could not save broadcast data"
            raise ValueError(self.error) from exc

    def command(self, name, body):
        with self.lock:
            if name == "start":
                if self.active:
                    raise ValueError("Already tracking a broadcast")
                meta = {k: str(body.get(k) or "").strip() for k in FIELDS["start"]}
                if not meta["title"]:
                    raise ValueError("Enter a broadcast title")
                meta["source"] = "live"
                self.active = self._append("start", meta)
                self.wake.set()
                self.flush_at = time.monotonic() + 60
                return
            if not self.active:
                raise ValueError("Start tracking a broadcast first")
            if name == "end":
                self.flush_chat()
                self._append("end", {})
                self.wake.set()
                self.active = None
                self.paused = False
            elif name == "break":
                self._append("break_end" if self.paused else "break_start", {})
                self.paused = not self.paused
            elif name == "audience":
                self._append(name, {"platform": body.get("platform"), "viewers": body.get("viewers")})
            else:
                raise ValueError("Unknown broadcast action")

    def capture(self, kind, **values):
        if not self.active or kind not in FIELDS or kind in {"start", "end"}:
            return
        with self.lock:
            if self.active:
                try:
                    self._append(kind, details(kind, values))
                except (ValueError, TypeError):
                    self.error = "Incomplete broadcast data · check the local journal"

    def message(self, platform):
        with self.lock:
            if self.active and platform in ("youtube", "twitch"):
                if self.db is None:
                    return
                try:
                    with self.db:
                        self.db.execute(
                            """INSERT INTO counts VALUES (?,1) ON CONFLICT(platform)
                            DO UPDATE SET messages=messages+1""",
                            [platform],
                        )
                except sqlite3.Error:
                    self.error = "Could not save chat count"

    def flush_chat(self):
        with self.lock:
            if self.db is None or not self.active:
                return
            try:
                for platform, count in self.db.execute("SELECT * FROM counts").fetchall():
                    self._append("chat", {"platform": platform, "messages": count})
            except sqlite3.Error as exc:
                self.error = "Could not read chat counts"
                raise ValueError(self.error) from exc
            self.flush_at = time.monotonic() + 60

    def tick(self):
        if self.active and time.monotonic() >= self.flush_at:
            try:
                self.flush_chat()
            except ValueError:
                self.flush_at = time.monotonic() + 60

    def deliver(self):
        with self.lock:
            if not self.enabled or self.db is None or not self.pending:
                return False
            batch = self.db.execute(
                "SELECT rowid,event FROM journal WHERE delivered=0 ORDER BY rowid LIMIT ?", [MAX_BATCH]
            ).fetchall()
        raw = ("[" + ",".join(row[1] for row in batch) + "]").encode()
        if not self.sender(raw):
            raise OSError("Missing receipt")
        with self.lock:
            if self.db is None:
                return False
            with self.db:
                self.db.executemany("UPDATE journal SET delivered=1 WHERE rowid=?", [(r[0],) for r in batch])
            self.pending -= len(batch)
            self.last_sent = datetime.now(UTC).isoformat()
            self.sync_error = ""
        return True

    def _run(self):
        delay = 0
        while True:
            self.wake.wait(delay)
            self.wake.clear()
            if self.stop.is_set():
                return
            try:
                sent = self.deliver()
                delay = 1 if sent and self.pending else 15
            except (OSError, subprocess.SubprocessError, sqlite3.Error):
                self.sync_error = "Offline · saved here, retrying"
                delay = min(300, max(15, delay * 2))

    def close(self):
        self.stop.set()
        self.wake.set()
        with self.lock:
            try:
                self.flush_chat()
            except ValueError:
                pass
            if self.db:
                self.db.close()
                self.db = None
