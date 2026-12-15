"""Dashboard control and metering. OBS owns the audio and keeps processing after Studio exits."""

import json
import math
import mmap
import os
import struct
import threading
import time
from collections import deque
from contextlib import closing

from .native_mic import MODES
from .obs import DEFAULT_PORT, ObsConnection


def probability():
    """Read the latest probability and heartbeat only. Silence is a valid 0% reading."""
    if os.name != "nt":
        return None
    import ctypes

    try:
        with mmap.mmap(-1, 8, tagname=r"Local\RazorwaveSpeechMeterV1", access=mmap.ACCESS_READ) as view:
            score, stamp = struct.unpack("<II", view[:8])
        age = (ctypes.windll.kernel32.GetTickCount() - stamp) & 0xFFFFFFFF
        return score if stamp and age < 500 and score <= 100 else None
    except OSError:
        return None


def connect():
    return closing(ObsConnection("127.0.0.1", DEFAULT_PORT, os.getenv("OBS_WEBSOCKET_PASSWORD", "")))


def identify(state, path):
    from .native_mic import same, target

    if path.exists():
        base = json.loads(path.read_text(encoding="utf8"))
        if same(state, base):
            return "original"
        for mode in MODES:
            if same(state, target(base, mode)):
                return mode
    return "custom"


class Microphone:
    def __init__(self):
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.worker = None
        self.peaks = deque(maxlen=10)
        self.last = self.sound = self.clip = 0.0
        self.missing = 0
        self.mode = "checking"
        self.warning = ""
        self.refresh = threading.Event()
        self.has_gate = False

    def inspect(self, obs):
        from .native_mic import BACKUP, MIC, current

        state = current(obs)
        self.mode = identify(state, BACKUP)
        self.has_gate = state["filters"].get("razorwave_speech", {}).get("enabled", False)
        self.warning = ""
        if obs.request("GetInputMute", {"inputName": MIC})["inputMuted"]:
            self.warning = "Mic/Aux muted"
        elif abs(obs.request("GetInputVolume", {"inputName": MIC})["inputVolumeDb"]) > 0.1:
            self.warning = "Check Mic/Aux fader"
        elif self.mode == "custom":
            self.warning = "Filters differ from saved presets"

    def sample(self, levels, now):
        peak = 20 * math.log10(max(1e-6, max(row[1] for row in levels)))
        if self.last and now - self.last > 0.5:
            self.missing += 1
        if not self.last or peak > -85:
            self.sound = now
        if peak >= -0.5:
            self.clip = now
        self.last = now
        self.peaks.append(peak)

    def watch(self):
        from .native_mic import MIC

        while not self.stop.is_set():
            try:
                self.refresh.clear()
                with connect() as obs:
                    self.inspect(obs)
                with connect() as meter:
                    meter.ws.send(json.dumps({"op": 3, "d": {"eventSubscriptions": 1 << 16}}))
                    check = time.monotonic() + 5
                    while not self.stop.is_set() and not self.refresh.is_set():
                        event = meter._recv().get("d", {})
                        if event.get("eventType") == "InputVolumeMeters":
                            for item in event["eventData"]["inputs"]:
                                if item["inputName"] == MIC and item.get("inputLevelsMul"):
                                    self.sample(item["inputLevelsMul"], time.monotonic())
                        if time.monotonic() > check:
                            # Don't mix request replies and volume events on one socket.
                            with connect() as obs:
                                self.inspect(obs)
                            check = time.monotonic() + 5
            except Exception as exc:
                self.warning = str(exc)
                self.mode = "offline"
                self.refresh.wait(3)

    def status(self):
        from .native_mic import BACKUP

        now = time.monotonic()
        active = self.mode not in ("checking", "offline")
        score = probability() if active and self.has_gate else None
        warning = self.warning
        if active and not warning:
            if now - self.last > 1:
                warning = "No recent meter signal"
            elif now - self.clip < 3:
                warning = "Mic peak near clipping"
            elif self.has_gate and score is None:
                warning = "Speech gate meter unavailable"
            elif now - self.sound > 15 and not self.has_gate:
                warning = "Quiet for 15 s · check if speaking"
        return dict(
            active=active,
            restore=BACKUP.exists(),
            preset=self.mode,
            peak=round(max(self.peaks.copy(), default=-120), 1) if now - self.last <= 1 else -120,
            warning=warning,
            speech=score,
            gaps=self.missing,
        )

    def change(self, action, preset="gentle"):
        if action not in ("status", "apply", "restore") or preset not in MODES:
            raise ValueError("Unknown microphone command.")
        with self.lock:
            if self.stop.is_set():
                raise ValueError("Studio is closing.")
            if self.worker is None:
                self.worker = threading.Thread(target=self.watch, daemon=True, name="obs-mic-meter")
                self.worker.start()
            if action != "status":
                from .native_mic import change

                try:
                    with connect() as obs:
                        change(obs, "restore" if action == "restore" else preset)
                        self.inspect(obs)
                except Exception as exc:
                    raise ValueError(str(exc)) from exc
                finally:
                    self.refresh.set()
            return self.status()

    def shutdown(self):
        self.stop.set()
        self.refresh.set()
