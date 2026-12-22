"""Local broadcast journal. No network operations on the game or chat threads."""

import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from analytics.live_events import BATTLE, FIELDS, MARKERS, MAX_BATCH, validate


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


class Summary:
    """A small running view, rebuilt from the journal on restart."""

    def __init__(self):
        self.channels = {}
        self.results = {}
        self.totals = dict(chat=0, votes=0, markers=0, battles=0, wins=0)
        self.telemetry = {}
        self.last_output = None
        self.scene_break = False
        self.title = ""
        self.automatic = False

    def apply(self, event):
        kind, d = event["kind"], event["data"]
        if kind == "start":
            self.title = d["title"]
            self.automatic = d["source"] == "obs"
        elif kind == "chat":
            self.totals["chat"] += d["messages"]
        elif kind == "vote_cast":
            self.totals["votes"] += 1
        elif kind in ("moment_marked", "marker"):
            self.totals["markers"] += 1
        elif kind in ("battle_result", "result_edited"):
            self.results[d["game"], d["n"]] = d.get("outcome")
            self.totals.update(battles=len(self.results), wins=list(self.results.values()).count("win"))
        elif kind in ("break_start", "break_end", "scene_break"):
            self.scene_break = kind == "scene_break"
        elif kind == "obs":
            self.telemetry = d
            self.last_output = datetime.fromisoformat(event["utc"])
        elif kind in ("platform", "audience", "sample"):
            channel = self.channels.setdefault(d["platform"], {})
            if kind == "platform":
                channel.update(title=d["title"], stream_id=d["stream_id"])
            else:
                channel.update(
                    viewers=d["viewers"], peak=max(channel.get("peak", 0), d["viewers"]), at=event["utc"]
                )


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
        self.summary = Summary()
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
                AND json_extract(event,'$.data.source') IN ('live','obs')
                AND sid NOT IN (SELECT sid FROM journal WHERE json_extract(event,'$.kind')='end')
                ORDER BY rowid DESC LIMIT 1""").fetchone()
            self.db = db
            if row:
                self.active = json.loads(row[0])
                last = db.execute(
                    """SELECT json_extract(event,'$.kind') FROM journal WHERE sid=?
                    AND json_extract(event,'$.kind') IN ('break_start','break_end','scene_break')
                    ORDER BY seq DESC LIMIT 1""",
                    [self.active["session"]],
                ).fetchone()
                self.paused = bool(last and last[0] != "break_end")
                for (raw,) in db.execute(
                    "SELECT event FROM journal WHERE sid=? ORDER BY seq", [self.active["session"]]
                ):
                    self.summary.apply(json.loads(raw))
                self.flush_chat()
                self.capture("resume")
            if self.enabled:
                self.worker = threading.Thread(target=self._run, daemon=True, name="Studio sync")
                self.worker.start()
        except (OSError, sqlite3.Error, ValueError):
            self.error = "Broadcast journal unavailable"
            self.db = None

    def state(self):
        title = self.summary.title
        if self.summary.automatic:
            title = next(
                (
                    self.summary.channels.get(p, {}).get("title")
                    for p in ("youtube", "twitch")
                    if self.summary.channels.get(p, {}).get("title")
                ),
                title,
            )
        return dict(
            title=title if self.active else None,
            automatic=self.automatic,
            totals=dict(self.summary.totals),
            channels={p: dict(c) for p, c in self.summary.channels.items()},
            previous=None if self.active else title,
            paused=self.paused,
            preview=self.preview,
            enabled=self.enabled,
            pending=self.pending,
            error=self.error or self.sync_error,
            last_sent=self.last_sent,
        )

    @property
    def automatic(self):
        return bool(self.active and self.active["data"]["source"] == "obs")

    def _insert(self, event):
        self.db.execute(
            "INSERT INTO journal(sid,seq,event) VALUES (?,?,?)",
            (event["session"], event["seq"], json.dumps(event, ensure_ascii=False)),
        )

    def marker(self, category, back, clocks=(), now=None):
        """Reconstruct what was in play at the selected time, even across game changes."""
        if category not in MARKERS or type(back) is not int or back not in (0, 30, 60, 120):
            raise ValueError("Invalid marker")
        with self.lock:
            if not self.active or self.db is None:
                raise ValueError("Start tracking first")
            start = datetime.fromisoformat(self.active["utc"])
            target = max(start, (now or datetime.now(UTC)) - timedelta(seconds=back))
            context = {}
            rows = self.db.execute(
                """SELECT event FROM journal WHERE sid=? AND
                json_extract(event,'$.kind') IN ('game_start','game_end','battle_start','battle_info',
                    'battle_cancelled','battle_end','battle_result') ORDER BY seq DESC""",
                [self.active["session"]],
            )
            for (raw,) in rows:
                event = json.loads(raw)
                if datetime.fromisoformat(event["utc"]) > target:
                    continue
                kind, d = event["kind"], event["data"]
                if kind == "game_end":
                    context = {}
                elif kind in ("battle_start", "battle_info"):
                    context = {k: v for k, v in d.items() if k in BATTLE}
                else:
                    context = {"game": d["game"], "mode": d["mode"]}
                break
            fields = dict(
                category=category,
                back=back,
                stream_ms=int((target - start).total_seconds() * 1000),
                **context,
            )
            for at, duration, recording in reversed(clocks):
                delta = (target - at).total_seconds()
                if 0 <= delta <= 5:
                    fields["stream_ms"] = duration + int(delta * 1000)
                    if recording is not None:
                        fields["record_ms"] = recording + int(delta * 1000)
                    break
            return self._append("marker", fields, target)

    def _append(self, kind, data, at=None):
        if self.db is None:
            raise ValueError("Broadcast journal unavailable")
        sid = self.active["session"] if self.active else uuid.uuid4().hex
        try:
            with self.db:
                seq = self.db.execute("SELECT coalesce(max(seq),0)+1 FROM journal WHERE sid=?", [sid])
                event = record(sid, seq.fetchone()[0], kind, data, at)
                self._insert(event)
                if kind == "chat":
                    self.db.execute("DELETE FROM counts WHERE platform=?", [data["platform"]])
            self.pending += 1
            if kind == "start":
                self.summary = Summary()
            self.summary.apply(event)
            return event
        except sqlite3.Error as exc:
            self.error = "Could not save broadcast data"
            raise ValueError(self.error) from exc

    def command(self, name, body, *, automatic=False, started=None):
        with self.lock:
            if name == "start":
                if self.active:
                    raise ValueError("Already tracking a broadcast")
                meta = {k: str(body.get(k) or "").strip() for k in FIELDS["start"]}
                if not meta["title"]:
                    raise ValueError("Enter a broadcast title")
                meta["source"] = "obs" if automatic else "live"
                self.active = self._append("start", meta, started)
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
                self._append(
                    "break_end" if self.paused else "scene_break" if automatic else "break_start", {}
                )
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
