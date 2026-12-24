"""Background reads only. All lifecycle decisions run on Live's main loop."""

import queue
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta

from .obs import ObsConnection
from .platforms import Twitch, YouTube
from .titles import scene_roles

GRACE = 30


class Monitor:
    def __init__(self, journal, start, password, clock=time.monotonic):
        self.journal, self.start, self.clock = journal, start, clock
        self.password = password
        self.stop = threading.Event()
        self.inbox = queue.SimpleQueue()
        self.address = None
        self.platforms = {"youtube": YouTube(), "twitch": Twitch()}
        self.busy = set()
        self.due = {}
        self.sid = None
        self.channels = {}
        self.idle_since = None
        self.stream = {}
        self.status = "Off"
        self.scene = None
        self.next_report = 0
        self.clocks = deque(maxlen=90)

    def _watch(self):
        connection = target = None
        while not self.stop.is_set():
            address = self.address
            if connection and target != address:
                connection.close()
                connection = None
            if address:
                try:
                    if connection is None:
                        target = address
                        connection = ObsConnection(*address, self.password)
                    output = connection.request("GetStreamStatus")
                    at = datetime.now(UTC)
                    scene = None
                    if output.get("outputActive"):
                        try:
                            rec = connection.request("GetRecordStatus")
                            if rec.get("outputActive") and not rec.get("outputPaused"):
                                output["record_ms"] = rec.get("outputDuration")
                        except Exception:
                            pass
                        output["observed"] = at
                        try:
                            scene = connection.request("GetCurrentProgramScene").get(
                                "currentProgramSceneName"
                            )
                        except Exception:
                            pass
                    self.inbox.put(("obs", address, output, scene))
                except Exception:
                    if connection:
                        connection.close()
                        connection = None
                    self.inbox.put(("obs", address, None, None))
            self.stop.wait(2)
        if connection:
            connection.close()

    def _lookup(self, name, sid, pinned):
        try:
            match = self.platforms[name](pinned)
            status = "Live" if match else "No matching stream"
        except FileNotFoundError:
            status, match = "Not configured", None
        except LookupError:
            status, match = "Check broadcast ID", None
        except Exception:
            status, match = "Lookup failed · retrying", None
        self.inbox.put((name, sid, match, status))

    def tick(self, cfg):
        b = self.journal
        if b.preview:
            return
        address = (cfg["host"], cfg["port"]) if cfg["follow"] else None
        if address != self.address:
            self.address = address
            self.status = "Connecting" if address else "Off"
            self.stream = {}
            self.idle_since = self.scene = None
            if address and not hasattr(self, "watcher"):
                self.watcher = threading.Thread(target=self._watch, daemon=True, name="OBS stream")
                self.watcher.start()
        while not self.inbox.empty():
            key, identity, result, info = self.inbox.get_nowait()
            if key == "obs":
                if address and identity == address:
                    self.observe(result, info, cfg)
            else:
                self.busy.discard(key)
                if cfg["sample"] and b.active and identity == b.active["session"]:
                    self.accept(key, result, info)
        sid = b.active["session"] if b.active and cfg["sample"] else None
        if sid != self.sid:
            self.sid = sid
            self.channels, self.due = {}, {}
        if sid and self.idle_since is None:
            for name in self.platforms:
                if name in self.busy or self.clock() < self.due.get(name, 0):
                    continue
                pinned = b.active["data"][name] or b.summary.channels.get(name, {}).get("stream_id")
                self.busy.add(name)
                self.due[name] = self.clock() + 60
                threading.Thread(
                    target=self._lookup, args=(name, sid, pinned), daemon=True, name=name + " viewers"
                ).start()

    def accept(self, name, match, status):
        b = self.journal
        self.channels[name] = {"status": status}
        if not match:
            return
        self.channels[name].update(description=match["description"])
        if match["viewers"] is None:
            self.channels[name]["status"] = "Live · count unavailable"
        title = match["title"] or b.active["data"]["title"]
        previous = b.summary.channels.get(name, {})
        if (previous.get("stream_id"), previous.get("title")) != (match["stream_id"], title):
            b.capture("platform", platform=name, stream_id=match["stream_id"], title=title)
        if match["viewers"] is not None:
            b.capture("sample", platform=name, viewers=match["viewers"])

    def observe(self, output, scene, cfg):
        b, now = self.journal, self.clock()
        if not output or type(output.get("outputActive")) is not bool:
            self.status, self.idle_since = "OBS unavailable", None
            return
        if output.get("outputReconnecting"):
            self.status, self.idle_since = "Reconnecting", None
            if b.active and not self.stream.get("reconnecting") and self.stream:
                self.stream = {**self.stream, "reconnecting": True}
                b.capture("obs", **self.stream)
            return
        if not output["outputActive"]:
            self.status = "Waiting for stream"
            if b.automatic:
                if self.idle_since is None:
                    self.idle_since = now
                    if self.stream:
                        b.capture("obs", **self.stream)
                self.status = "Finishing · waiting for results"
                if now - self.idle_since < GRACE:
                    return
                b.command("end", {})
                self.status = "Finished"
            self.idle_since = self.scene = None
            self.stream = {}
            return
        self.status = "Streaming"
        duration = output.get("outputDuration", 0)
        if type(duration) is not int or not 0 <= duration <= 10**12:
            raise ValueError("Invalid OBS duration")
        started = datetime.now(UTC) - timedelta(milliseconds=duration)
        if b.automatic and self.idle_since is None and not self.stream:
            # A different OBS output may have started while Live was closed.
            last = b.summary.last_output
            if last and started > last + timedelta(seconds=GRACE):
                b.command("end", {})
        self.idle_since = None
        if not b.active:
            self.clocks.clear()
            self.start(
                {
                    "title": started.astimezone().strftime("Stream %d %b %Y %H:%M"),
                    "preset": cfg["stream_preset"],
                },
                started,
            )
            self.scene = None
            self.next_report = 0
        self.clocks.append((output.get("observed", datetime.now(UTC)), duration, output.get("record_ms")))
        health = dict(
            duration_ms=duration,
            skipped=output.get("outputSkippedFrames"),
            frames=output.get("outputTotalFrames"),
            reconnecting=False,
        )
        if "outputCongestion" in output:
            health["congestion_pct"] = max(0, min(100, round(output["outputCongestion"] * 100)))
        if now >= self.next_report or self.stream.get("reconnecting"):
            b.capture("obs", **health)
            self.next_report = now + 30
        self.stream = health
        if scene and scene != self.scene:
            self.scene = scene
            role = "break" if scene == cfg["break_scene"] else scene_roles(cfg).get(scene, (None, "other"))[1]
            b.capture("scene", scene=role)
            if (role == "break" and not b.paused) or (role != "break" and b.summary.scene_break):
                b.command("break", {}, automatic=True)

    def state(self):
        return dict(status=self.status, stream=self.stream, channels=dict(self.channels))
