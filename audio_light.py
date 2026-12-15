"""Opt-in 48 kHz Scarlett to VB-CABLE bridge. Never falls back to the speakers."""

import ctypes
import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager

import numpy as np

from audio_obs import BASE, LIGHT_FILTER, MIC, RATE, ffmpeg, idle, snapshot

CABLE = "CABLE Output (VB-Audio Virtual Cable)"
ROUTE = BASE / "light-route.json"
BLOCK = 480


@contextmanager
def audio_thread():
    """WASAPI needs COM on the thread opening the devices, not just the Tk thread."""
    if os.name != "nt":
        yield
        return
    ole = ctypes.windll.ole32
    result = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    if result not in (0, 1):
        raise RuntimeError(f"Windows audio initialisation failed (0x{result & 0xFFFFFFFF:08X}).")
    try:
        yield
    finally:
        ole.CoUninitialize()


@contextmanager
def local_device(name, factory, **options):
    try:
        stream = factory(**options)
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
    except Exception as exc:
        code = getattr(exc, "args", ())
        detail = f" (PortAudio {code[1]})" if len(code) > 1 else ""
        raise RuntimeError(
            f"Could not open {name} locally at 48 kHz{detail}. Check Windows audio settings."
        ) from exc
    try:
        yield
    finally:
        stream.close()


def endpoints(sd):
    devices = sd.query_devices()

    def find(name, direction):
        matches = [
            d["index"]
            for d in devices
            if d["name"] == name
            and sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI"
            and d["default_samplerate"] == RATE
            and d[f"max_{direction}_channels"] >= 2
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one 48 kHz WASAPI device for {name}.")
        return matches[0]

    return find("Microphone (Scarlett Solo USB)", "input"), find(
        "CABLE Input (VB-Audio Virtual Cable)", "output"
    )


def command(filters=LIGHT_FILTER):
    # FFmpeg's PCM demuxer sizes its packets from the declared clock. Use a
    # quarter clock for smaller pipe reads, then relabel (never resample) the
    # original samples at 48 kHz before timing the noise profile.
    return [
        ffmpeg(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-probesize",
        "32",
        "-analyzeduration",
        "0",
        "-f",
        "f32le",
        "-ar",
        str(RATE // 4),
        "-ac",
        "1",
        "-i",
        "pipe:0",
        "-af",
        f"asetrate={RATE},asetpts=N/SR/TB,{filters}",
        "-flush_packets",
        "1",
        "-f",
        "f32le",
        "pipe:1",
    ]


def set_device(obs, device):
    obs.request("SetInputSettings", dict(inputName=MIC, inputSettings={"device_id": device}, overlay=True))
    if snapshot(obs)["device"] != device:
        raise RuntimeError("OBS did not confirm the microphone change.")


def switch_filters(obs, previous, studio, bypass):
    for item in previous["filters"]:
        if studio or item["kind"] == "noise_suppress_filter":
            obs.request(
                "SetSourceFilterEnabled",
                dict(
                    sourceName=MIC,
                    filterName=item["name"],
                    filterEnabled=False if bypass else item["enabled"],
                ),
            )


def restore(obs, path=ROUTE):
    idle(obs)
    saved = json.loads(path.read_text(encoding="utf8"))
    previous = saved["previous"]
    current = snapshot(obs)
    if current["collection"] != previous["collection"] or current["device"] not in (
        previous["device"],
        saved["cable"],
    ):
        raise ValueError("Select the original OBS collection and Mic/Aux before restoring.")
    set_device(obs, previous["device"])
    switch_filters(obs, previous, saved.get("studio", False), False)
    if snapshot(obs) != previous:
        raise RuntimeError("Check the restored filters in OBS.")
    path.unlink()


def route(obs, path=ROUTE, *, studio=False):
    idle(obs)
    previous = snapshot(obs)
    options = obs.request(
        "GetInputPropertiesListPropertyItems", {"inputName": MIC, "propertyName": "device_id"}
    )["propertyItems"]

    def lookup(name):
        found = [item["itemValue"] for item in options if item["itemName"] == name and item["itemEnabled"]]
        if len(found) != 1:
            raise ValueError(f"Cannot identify {name} in OBS.")
        return found[0]

    cable = lookup(CABLE)
    if previous["device"] != lookup("Microphone (Scarlett Solo USB)"):
        raise ValueError("Expected Mic/Aux set to the Scarlett Solo in OBS.")
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x", encoding="utf8") as f:
        json.dump(dict(previous=previous, cable=cable, studio=studio), f, indent=2)
    try:
        switch_filters(obs, previous, studio, True)
        set_device(obs, cable)
        if any(
            f["enabled"] for f in snapshot(obs)["filters"] if studio or f["kind"] == "noise_suppress_filter"
        ):
            raise RuntimeError("Could not bypass OBS filters.")
    except Exception:
        restore(obs, path)
        raise


class Buffer:
    """Absorb pipe bursts and gently correct clock skew between the two USB/audio clocks."""

    def __init__(self):
        self.pending = deque()
        self.samples = np.empty(0, dtype=np.float32)
        self.ready = False
        self.gaps = 0

    def output(self, out, frames, timing, status):
        if status and self.ready:
            self.gaps += 1
        if self.pending:
            chunks = [self.samples]
            while self.pending:
                chunks.append(self.pending.popleft())
            self.samples = np.concatenate(chunks)
        n = len(self.samples)
        if n < frames or (not self.ready and n < 5 * BLOCK):
            out.fill(0)
            self.gaps += int(self.ready)
            self.ready = False
            return
        self.ready = True
        if n > 25 * BLOCK:
            self.samples = self.samples[-6 * BLOCK :]
            n = len(self.samples)
            self.gaps += 1
        take = frames + int(n > 8 * BLOCK) - int(n < 3 * BLOCK)
        data = self.samples[:take]
        if take != frames:
            data = np.interp(np.linspace(0, take - 1, frames), np.arange(take), data)
        out[:] = data[:, None]
        self.samples = self.samples[take:]


class Bridge:
    def __init__(self, studio=None):
        self.studio = studio
        self.peaks = deque(maxlen=25)
        self.last_clip = 0
        self.stop = threading.Event()
        self.buffer = Buffer()
        self.error = None
        self.count = 0
        self.started = 0
        self.peak = -120

    def run(self, sd):
        try:
            with audio_thread():
                self.run_filter(sd)
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.stop.set()

    def run_filter(self, sd):
        source, sink = endpoints(sd)
        with subprocess.Popen(
            command(self.studio.filters if self.studio else LIGHT_FILTER),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            try:
                self.pump(sd, proc, source, sink)
            finally:
                proc.kill()
                proc.wait()

    def pump(self, sd, proc, source, sink):
        incoming = queue.Queue(maxsize=30)

        def capture(data, frames, timing, status):
            if status:
                self.buffer.gaps += 1
            try:
                if self.studio and abs(data[:, 0]).max() >= 0.999:
                    self.last_clip = time.monotonic()
                incoming.put_nowait(data[:, 0].copy())
            except queue.Full:
                self.buffer.gaps += 1

        def feed():
            first = None
            while not self.stop.is_set():
                try:
                    block = incoming.get(timeout=0.1)
                    if self.studio:
                        if first is None:
                            first = block
                            continue
                        # Match the mono MME calibration level, without adding input 2.
                        block = self.studio.before.process(np.concatenate((first, block)) * 0.5)
                        first = None
                    proc.stdin.write(block.tobytes())
                    proc.stdin.flush()
                except queue.Empty:
                    continue
                except (OSError, ValueError):
                    return

        def read():
            while not self.stop.is_set():
                try:
                    chunk = proc.stdout.read(BLOCK * (8 if self.studio else 4))
                except (ValueError, OSError):
                    return
                if len(chunk) != BLOCK * (8 if self.studio else 4):
                    return
                block = np.frombuffer(chunk, dtype="<f4")
                if self.studio:
                    block = np.clip(self.studio.after.process(block), -0.794, 0.794)
                self.count += len(block)
                if self.studio or self.count > 4 * RATE:
                    self.buffer.pending.append(block)
                    self.peak = float(20 * np.log10(max(1e-6, float(abs(block).max()))))
                    self.peaks.append(self.peak)

        for fn in (feed, read):
            threading.Thread(target=fn, daemon=True).start()
        with (
            local_device(
                "VB-CABLE output",
                sd.OutputStream,
                device=sink,
                channels=2,
                samplerate=RATE,
                blocksize=BLOCK,
                latency=0.04,
                callback=self.buffer.output,
            ),
            local_device(
                "Scarlett microphone",
                sd.InputStream,
                device=source,
                channels=2,
                samplerate=RATE,
                blocksize=BLOCK,
                latency=0.04,
                callback=capture,
            ),
        ):
            self.started = time.monotonic()
            last = 0
            seen = self.started
            while not self.stop.wait(0.1):
                if self.count != last:
                    seen = time.monotonic()
                    last = self.count
                if proc.poll() is not None or time.monotonic() - seen > 2 or len(self.buffer.pending) > 100:
                    raise RuntimeError("Light audio stalled. Check Scarlett and VB-CABLE.")
