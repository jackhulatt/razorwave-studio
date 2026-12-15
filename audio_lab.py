"""Private Windows microphone check. Only saved calibration takes contain audio."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import wave
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import ttk

import numpy as np
from dotenv import load_dotenv

import audio_light
import audio_obs
import audio_profiles
from live.obs import DEFAULT_PORT, ObsConnection

RATE = 48000
BLOCK = RATE // 20
STEPS = [
    ("Room", 10, "Stay quiet with your usual fans and air conditioning running."),
    ("Usual", 30, "Speak at two fists away. Describe the last battle, including a quiet sentence."),
    ("Close", 30, "Repeat the same lines at 10 cm. Aim the end towards you. Keep gain unchanged."),
    ("Movement", 20, "Start close. Keep talking as you turn towards chat and lean back."),
    ("Keyboard", 15, "Type and click as you normally would, without talking."),
    ("Excited", 15, "At the closer position, give your best excited commentary."),
]


def db(value):
    return 20 * np.log10(np.maximum(value, 1e-6))


def likely_mono_clip(samples):
    """One saturated input averaged with a quiet input can plateau at half scale."""
    x = samples.reshape(-1)
    if not 0.4995 <= abs(x).max() <= 0.502:
        return False
    runs = 0
    for rail in (-0.5, 0.5):
        edges = np.flatnonzero(np.diff(abs(x - rail) < 0.0005, prepend=False, append=False))
        starts, ends = edges[::2], edges[1::2]
        # Require an abrupt transition to avoid flagging rounded bass peaks.
        abrupt = abs(x[np.maximum(starts - 1, 0)] - rail) > 0.002
        runs += np.count_nonzero((ends - starts >= 5) & abrupt)
    return bool(runs >= 3)


def measure(samples):
    frames = samples.astype(float).reshape(-1, BLOCK)
    levels = db(np.sqrt(np.mean(frames**2, axis=1)))
    low, typical, upper = np.percentile(levels, [20, 50, 80])
    return dict(
        low=low,
        median=typical,
        upper=upper,
        peak=db(abs(frames).max()),
        likely_mono_clip=likely_mono_clip(samples),
    )


def spectrum(samples):
    """Median one-second band levels, so isolated clicks don't dominate room tone."""
    frames = samples.reshape(-1, RATE)
    window = np.hanning(RATE)
    power = abs(np.fft.rfft(frames * window)) ** 2 * 2 / (RATE * sum(window**2))
    bands = [(20, 100), (100, 500), (500, 4000), (4000, 12000), (12000, 20000)]
    return {f"{lo}-{hi} Hz": float(db(np.sqrt(np.median(power[:, lo:hi].sum(axis=1))))) for lo, hi in bands}


def advice(stats):
    for name, levels in stats.items():
        if levels.get("likely_mono_clip"):
            return (
                f"{name} • Likely clipping before mono mixing (flat peaks at −6 dBFS). "
                "Lower the Scarlett gain and repeat."
            )
    if "Room" not in stats:
        return "Start with room tone to measure the background."
    floor = stats["Room"]["median"]
    if floor <= -110:
        return "Digital silence. Check the input and any Windows noise processing."
    if any(s["peak"] >= -0.5 for s in stats.values()):
        return "Very little headroom. Lower the Scarlett gain slightly and start a fresh set."
    lines = [f"Room {floor:.1f} dBFS RMS"]
    if {"Usual", "Close"} <= stats.keys():
        near = stats["Close"]["upper"]
        far = stats["Usual"]["upper"]
        lines.append(f"Closer position {near - far:+.1f} dB • close above room {near - floor:.1f} dB")
        if min(near, far) < floor + 10:
            return "Weak separation from room noise. Check the input and repeat both speech takes."
    if "Movement" in stats:
        moving = stats["Movement"]["upper"]
        if moving < floor + 12:
            lines.append("Little separation during movement. Try bringing the mic closer first.")
        else:
            threshold = round(floor + 6)
            lines.append(f"Test a gentle 2:1 expander at {threshold} dB, 250 ms release.")
            lines.append("Compare with bypass. Lower the threshold if endings fade.")
    return "\n".join(lines)


def preview(x, threshold, ratio, release):
    """Illustrative downward expansion in 5 ms windows, without other OBS filters."""
    frames = x.reshape(-1, RATE // 200).astype(float)
    levels = db(np.sqrt(np.mean(frames**2, axis=1)))
    targets = np.minimum(0, (levels - threshold) * (ratio - 1))
    gain = 0
    gains = []
    for target in targets:
        gain += (target - gain) * (1 - np.exp(-5 / (5 if target > gain else release)))
        gains.append(gain)
    envelope = np.interp(np.arange(len(x)), np.arange(len(gains)) * frames.shape[1], gains)
    return x * 10 ** (envelope / 20)


def save_wav(path, samples):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, RATE, 0, "NONE", ""))
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def obs_peaks(inputs):
    return {
        item["inputName"]: float(db(max(channel[1] for channel in item["inputLevelsMul"])))
        for item in inputs
        if item.get("inputLevelsMul")
    }


def health(raw, processed):
    raw_peak = max(raw, default=-120)
    if raw_peak >= -0.5:
        return "Scarlett near clipping"
    if len(raw) >= 10 and len(processed) >= 10:
        loud = np.percentile(raw, 75)
        if loud > -45 and np.percentile(processed, 75) < loud - 18:
            return "Large level drop in OBS • Check mute and filters"
    return ""


def watch_obs(stop, messages):
    """Separate connection. Reidentify subscribes only this client to metering."""
    try:
        obs = ObsConnection("127.0.0.1", DEFAULT_PORT, os.getenv("OBS_WEBSOCKET_PASSWORD", ""))
        try:
            obs.ws.send(json.dumps({"op": 3, "d": {"eventSubscriptions": 1 << 16}}))
            while not stop.is_set():
                event = obs._recv().get("d", {})
                if event.get("eventType") == "InputVolumeMeters":
                    messages.put(obs_peaks(event["eventData"]["inputs"]))
        finally:
            obs.close()
    except Exception as exc:
        messages.put(str(exc))


def analyse_pair(folder):
    info = json.loads((folder / "filters.json").read_text(encoding="utf8"))
    path = info["recording"]
    raw = audio_obs.decode(folder / "Raw.wav")
    processed = audio_obs.decode(path, minimum_seconds=audio_obs.SECONDS - 0.75)
    save_wav(folder / "OBS.wav", processed)
    stats, ab = audio_obs.compare(raw, processed)
    # Same two quiet seconds on both tracks after correcting for latency.
    offset = stats["offset_ms"] * RATE // 1000
    before = spectrum(raw[2 * RATE : 4 * RATE])
    after = spectrum(processed[2 * RATE + offset : 4 * RATE + offset])
    bands = {key: level - after[key] + stats["speech_gain_dB"] for key, level in before.items()}
    stats.update(raw_bands_dBFS=before, obs_bands_dBFS=after, matched_reduction_dB=bands)
    keyboard = ""
    if info.get("typing_only"):
        stats.update(audio_obs.typing_levels(raw, processed, stats))
        keyboard = f"Typing peak {stats['obs_typing_peak_dBFS']:.1f} dBFS in OBS. "
    save_wav(folder / "Listen-raw-then-OBS.wav", ab)
    try:
        light = audio_obs.light_preview(folder / "Raw.wav")
        _, reference = audio_obs.compare(raw, light)
        save_wav(folder / "Listen-raw-then-light.wav", reference)
        preview_note = "Open results for the OBS and offline light comparisons."
    except (OSError, subprocess.SubprocessError, ValueError):
        preview_note = "OBS comparison saved. Offline preview unavailable."
    (folder / "comparison.json").write_text(json.dumps(stats, indent=2), encoding="utf8")
    overall = "at least " if stats["obs_room_dBFS"] <= -120 else ""
    high = "at least " if after["4000-12000 Hz"] <= -120 else ""
    return (
        f"Quiet section, speech matched • {overall}{stats['room_reduction_dB']:.1f} dB reduction "
        f"overall, {high}{bands['4000-12000 Hz']:.1f} dB at 4–12 kHz. "
        f"{stats['quieter_speech_percent']:.1f}% of active frames fell by over 15 dB. "
        f"{keyboard}{preview_note}"
    )


class Trials:
    def __init__(self, lab):
        self.lab = lab
        self.win = tk.Toplevel(lab.root)
        self.win.title("Audio Lab  /  Hiss and speech")
        panel = ttk.Frame(self.win, padding=22)
        panel.pack(fill="both", expand=True)
        self.win.transient(lab.root)
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.busy = False
        self.folder = audio_obs.BASE
        self.events = queue.SimpleQueue()

        def label(text, size=11, colour="#c2cce2"):
            item = ttk.Label(
                panel, text=text, foreground=colour, font=("Segoe UI", size), wraplength=610, justify="left"
            )
            item.pack(anchor="w", pady=6)
            return item

        label("Hiss and speech", 19, "#68ebcd")
        label(
            "Open OBS with streaming and recording stopped. Changes persist until restored. "
            "The first trial saves your original Mic/Aux filters."
        )
        self.bridge = None
        self.light_busy = False
        label("Live light • experimental", 14, "#68ebcd")
        label(
            "Start sends the Scarlett mic to VB-CABLE. Other apps listening to the cable can hear it. "
            "Stay quiet for 4 seconds. Switch OBS replaces Mic/Aux and bypasses its noise suppression. "
            "Keep this window open. Stop and restore before leaving."
        )
        row = ttk.Frame(panel)
        row.pack(anchor="w")
        self.light_buttons = []
        for title, mode in [("Start light", "start"), ("Switch OBS", "route"), ("Stop and restore", "stop")]:
            item = ttk.Button(row, text=title, command=lambda m=mode: self.light_action(m))
            item.pack(side="left", padx=3)
            self.light_buttons.append(item)
        self.light_status = label("Mic closed", 11, "#68ebcd")
        self.routed = audio_light.ROUTE.exists()
        if self.routed:
            self.light_status.config(
                text="Saved routing found. Stop and restore before starting a new trial."
            )
        label("OBS presets", 14)
        label(
            "Try light Speex for hiss. All presets keep the gentle 2:1 expander, 3:1 compressor "
            "and limiter. The offline light preview uses a separate noise profile."
        )
        row = ttk.Frame(panel)
        row.pack(anchor="w")
        self.actions = []
        for title, mode in [
            ("Apply Speex −9 dB", "speex"),
            ("Suppression off", "gentle"),
            ("RNNoise", "clean"),
            ("Restore original", "restore"),
        ]:
            button = ttk.Button(row, text=title, command=lambda action=mode: self.run(action))
            button.pack(side="left", padx=3)
            self.actions.append(button)
        self.presets = self.actions.copy()
        label("Compare the current OBS mix with the raw mic", 14)
        label(lab.device.get() or "No input selected")
        label(
            "This saves a normal OBS video of the scene and its audio, plus a separate raw mic WAV. "
            "Stay quiet for 5 seconds. Follow prompts for speech, typing alone, both, then a loud reaction."
        )
        row = ttk.Frame(panel)
        row.pack(anchor="w")
        capture = ttk.Button(row, text="Record both · 24 s", command=lambda: self.run("pair"))
        capture.pack(side="left")
        self.actions.append(capture)
        retry = ttk.Button(row, text="Retry last pair", command=lambda: self.run("retry"))
        retry.pack(side="left", padx=4)
        self.actions.append(retry)
        self.cancel = threading.Event()
        self.stop_button = ttk.Button(row, text="Stop", command=self.cancel.set, state="disabled")
        self.stop_button.pack(side="left", padx=6)
        ttk.Button(row, text="Open results", command=self.open_results).pack(side="left")
        self.status = label(
            "Original backup available."
            if (self.folder / "before-trial.json").exists()
            else "Ready. No changes made.",
            12,
            "#68ebcd",
        )
        self.status.config(width=65)
        self.win.after(75, self.poll)

    def light_action(self, mode):
        if self.busy or self.light_busy:
            return
        if mode == "start":
            self.bridge = audio_light.Bridge()
            self.light_status.config(text="Stay quiet • learning room noise for 4 seconds")
            threading.Thread(target=self.bridge.run, args=(self.lab.sd,), daemon=True).start()
            return
        if mode == "stop" and self.bridge:
            self.bridge.stop.set()
            self.bridge = None
        if mode == "stop" and not self.routed:
            self.light_status.config(text="Light stopped. OBS unchanged.")
            return
        self.light_busy = True
        self.status.config(text="Updating OBS…")
        threading.Thread(target=self.light_worker, args=(mode,), daemon=True).start()

    def light_worker(self, mode):
        try:
            obs = ObsConnection("127.0.0.1", DEFAULT_PORT, os.getenv("OBS_WEBSOCKET_PASSWORD", ""))
            try:
                if mode == "route":
                    audio_light.route(obs)
                    result = "Mic/Aux now uses Light. Record both when ready."
                else:
                    audio_light.restore(obs)
                    result = "Previous Mic/Aux input and filters restored."
            finally:
                obs.close()
        except Exception as exc:
            result = str(exc)
            if audio_light.ROUTE.exists():
                result += " Check Mic/Aux. Retry Stop and restore with OBS idle."
        self.events.put(("light", result))

    def refresh_light(self):
        if self.bridge and self.bridge.stop.is_set():
            self.light_status.config(text=self.bridge.error or "Light stopped.")
            self.bridge = None
            if self.routed:
                self.status.config(text="Light stopped. Use Stop and restore to recover Mic/Aux.")
        ready = self.bridge is not None and self.bridge.buffer.ready
        if ready:
            self.light_status.config(
                text=f"Mic → VB-CABLE • {self.bridge.peak:.0f} dBFS • {self.bridge.buffer.gaps} interruptions"
            )
        if self.bridge is None and self.routed:
            self.light_status.config(text="Check Mic/Aux • saved routing needs restoring")
        available = [
            not self.bridge and not self.routed,
            ready and not self.routed,
            self.bridge or self.routed,
        ]
        for button, enabled in zip(self.light_buttons, available, strict=True):
            button.config(state="normal" if enabled and not self.busy and not self.light_busy else "disabled")
        for button in self.actions:
            blocked = (
                self.busy or self.light_busy or (button in self.presets and (self.routed or self.bridge))
            )
            button.config(state="disabled" if blocked else "normal")

    def open_results(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self.folder.resolve())

    def close(self):
        if self.light_busy:
            return
        if self.busy:
            self.cancel.set()
            self.status.config(text="Waiting for OBS to finish…")
            return
        if self.bridge:
            self.light_action("stop")
            return
        self.win.destroy()

    def run(self, mode):
        if self.light_busy or self.busy:
            return
        if mode == "pair" and ((self.bridge and not self.routed) or (self.routed and not self.bridge)):
            self.status.config(text="Switch OBS to Light or Stop and restore before recording.")
            return
        index = self.lab.device.current()
        if mode == "pair" and index < 0:
            self.status.config(text="Select the Scarlett in the main window first.")
            return
        self.busy = True
        self.cancel.clear()
        for button in self.actions:
            button.config(state="disabled")
        if mode == "pair":
            self.stop_button.config(state="normal")
        self.status.config(text="Reading saved pair…" if mode == "retry" else "Checking OBS…")
        device = self.lab.ids[index] if index >= 0 else None
        threading.Thread(target=self.worker, args=(mode, device), daemon=True).start()

    def worker(self, mode, device):
        if mode == "retry":
            try:
                latest = max(audio_obs.BASE.glob("pair-*/filters.json"), default=None)
                if latest is None:
                    raise ValueError("No saved pair yet.")
                self.folder = latest.parent
                result = analyse_pair(self.folder)
            except Exception as exc:
                result = str(exc)
            self.events.put((True, result))
            return
        result = "Stopped. Any OBS video remains in its recording folder."
        try:
            obs = ObsConnection("127.0.0.1", DEFAULT_PORT, os.getenv("OBS_WEBSOCKET_PASSWORD", ""))
            try:
                if mode != "pair":
                    result = audio_obs.change(obs, mode)
                else:
                    audio_obs.ffmpeg()
                    state = audio_obs.snapshot(obs)
                    pair = audio_obs.record_pair(
                        obs, self.lab.sd, device, self.cancel, lambda msg: self.events.put((False, msg))
                    )
                    if pair:
                        self.events.put((False, "Comparing recordings…"))
                        raw, path = pair
                        self.folder = audio_obs.BASE / datetime.now().strftime("pair-%Y%m%d-%H%M%S-%f")
                        self.folder.mkdir(parents=True)
                        save_wav(self.folder / "Raw.wav", raw)
                        state["recording"] = path
                        state["typing_only"] = True
                        state["input_index"] = device
                        (self.folder / "filters.json").write_text(
                            json.dumps(state, indent=2), encoding="utf8"
                        )
                        result = analyse_pair(self.folder)
            finally:
                obs.close()
        except Exception as exc:
            result = str(exc)
            if mode == "pair":
                result += " Check OBS recording status."
        self.events.put((True, result))

    def poll(self):
        while not self.events.empty():
            done, text = self.events.get()
            self.status.config(text=text)
            if done == "light":
                self.light_busy = False
                self.routed = audio_light.ROUTE.exists()
                if not self.routed and not self.bridge:
                    self.light_status.config(text="Mic closed")
                continue
            if done:
                self.busy = False
                self.stop_button.config(state="disabled")
                for button in self.actions:
                    button.config(state="normal")
        self.refresh_light()
        self.win.after(75, self.poll)


class Lab:
    def __init__(self, root, sd, noise=False):
        self.root, self.sd = root, sd
        self.steps = audio_profiles.STEPS if noise else STEPS
        self.processing = False
        self.updates = queue.SimpleQueue()
        root.configure(bg="#111522")
        root.geometry("780x730")
        root.minsize(740, 640)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 11), background="#111522", foreground="#edf1ff")
        style.configure("TButton", background="#303952", padding=8)
        style.map("TButton", background=[("active", "#475477")])
        style.configure("TCombobox", foreground="#121626")
        style.configure("Horizontal.TProgressbar", background="#53dfbe", troughcolor="#252c41")
        panel = ttk.Frame(root, padding=24)
        panel.pack(fill="both", expand=True)

        def label(text, size=11, colour="#c2cce2"):
            widget = ttk.Label(panel, text=text, font=("Segoe UI", size), foreground=colour, wraplength=685)
            widget.pack(anchor="w", pady=4)
            return widget

        label("Audio Lab", 22, "#68ebcd")
        label("OBS   /   Read-only peak meters • No audio saved")
        self.obs = label("Disconnected")
        self.history = deque(maxlen=200)
        self.graph = tk.Canvas(panel, height=55, bg="#202939", highlightthickness=0)
        self.graph.pack(fill="x", pady=4)
        self.graph.create_text(8, 25, anchor="w", fill="#c2cce2", text="Mic/Aux   •   Last 10 seconds")
        tools = ttk.Frame(panel)
        tools.pack(anchor="w")
        self.obs_button = ttk.Button(tools, text="Monitor OBS", command=self.toggle_obs)
        self.obs_button.pack(side="left")
        self.trials = None
        self.trial_button = ttk.Button(tools, text="Hiss and speech…", command=self.open_trials)
        self.trial_button.pack(side="left", padx=8)
        self.live_stream = None
        self.live_button = ttk.Button(tools, text="Compare live mic", command=self.toggle_live)
        self.live_button.pack(side="left")
        self.live_status = label("Live comparison opens the selected mic without saving audio.")
        self.obs_stop = None
        ttk.Separator(panel).pack(fill="x", pady=14)
        self.heading = label("", 15, "#68ebcd")
        label("Record saves each complete take locally. Stop discards the current take.")
        devices = sd.query_devices()
        self.ids = [d["index"] for d in devices if d["max_input_channels"]]
        names = [
            f"{devices[i]['name']}  /  {sd.query_hostapis(devices[i]['hostapi'])['name']}" for i in self.ids
        ]
        self.device = ttk.Combobox(panel, values=names, state="readonly")
        self.device.pack(fill="x", pady=5)
        if names:
            self.device.current(next((i for i, n in enumerate(names) if "Scarlett" in n), 0))
        self.step = ttk.Combobox(panel, state="readonly")
        self.step.pack(fill="x", pady=5)
        self.prompt = label("")
        self.step.bind(
            "<<ComboboxSelected>>", lambda _: self.prompt.config(text=self.steps[self.step.current()][2])
        )
        self.meter = ttk.Progressbar(panel, maximum=80)
        self.meter.pack(fill="x", pady=6)
        self.status = label("Mic closed • Keep Air off and gain fixed for the whole set.")
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=5)
        self.record = ttk.Button(row, text="Record take", command=self.start)
        self.record.pack(side="left")
        ttk.Button(row, text="Stop", command=self.stop).pack(side="left", padx=6)
        ttk.Button(row, text="Open results", command=self.open_folder).pack(side="left")
        self.new_button = ttk.Button(row, text="New set", command=self.reset)
        self.new_button.pack(side="right")
        self.mode_button = ttk.Button(row, command=self.switch_mode)
        self.mode_button.pack(side="right", padx=4)
        self.build_button = ttk.Button(row, text="Build previews", command=self.build_profiles)
        self.summary = label("", 11, "#68ebcd")
        self.stream = None
        self.reset()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self.poll)

    def open_trials(self):
        self.trials = Trials(self)

    def stop_live(self):
        if self.live_stream is not None:
            self.live_stream.close()
            self.live_stream = None
            self.live_button.config(text="Compare live mic")
            self.live_status.config(text="Live mic closed")
            self.record.config(state="normal")
            self.device.config(state="disabled" if self.stats else "readonly")
            self.trial_button.config(state="normal")

    def toggle_live(self):
        if self.live_stream is not None:
            self.stop_live()
            return
        if self.device.current() < 0:
            self.live_status.config(text="Choose a microphone first.")
            return
        if not self.obs_stop:
            self.toggle_obs()
        peaks = self.raw_peaks = deque(maxlen=20)
        self.history.clear()
        self.last_warning = 0

        def meter(data, frames, timing, status):
            peaks.append(float(db(abs(data[:, 0]).max())))

        try:
            self.live_stream = self.sd.InputStream(
                device=self.ids[self.device.current()],
                channels=1,
                samplerate=RATE,
                blocksize=BLOCK,
                callback=meter,
            )
            self.live_stream.start()
            self.live_status.config(text="Mic open • Waiting for OBS")
            self.live_button.config(text="Close live mic")
            for widget in (self.record, self.trial_button, self.device):
                widget.config(state="disabled")
        except Exception as exc:
            self.stop_live()
            self.live_status.config(text=str(exc))

    def switch_mode(self):
        self.steps = audio_profiles.STEPS if self.steps is STEPS else STEPS
        self.reset()

    def build_profiles(self):
        if self.stream is not None or self.live_stream is not None or self.processing:
            return
        if (
            not {"Room", "Voice"} <= self.stats.keys()
            or not self.stats.keys() & audio_profiles.TARGETS.keys()
        ):
            self.summary.config(text="Record Room, Voice and at least one noise source first.")
            return
        self.processing = True
        self.build_button.config(state="disabled")
        self.status.config(text="Mic closed • Building offline previews…")
        for widget in (self.new_button, self.mode_button, self.record, self.live_button, self.trial_button):
            widget.config(state="disabled")
        folder = self.folder

        def worker():
            try:
                result = audio_profiles.build(folder, save_wav, lambda msg: self.updates.put((False, msg)))
            except Exception as exc:
                result = str(exc)
            self.updates.put((True, result))

        threading.Thread(target=worker, daemon=True).start()

    def reset(self):
        if self.processing:
            return
        self.stop()
        noise = self.steps is audio_profiles.STEPS
        self.root.title("Razorwave  /  Audio Lab  •  " + ("Noise profiles" if noise else "Live light"))
        self.heading.config(
            text="Noise profiles   /   Offline only" if noise else "Scarlett calibration   /   48 kHz mono"
        )
        self.mode_button.config(text="Calibration" if noise else "Noise profiles")
        self.step.config(values=[f"{i}. {n}   ·   {t} s" for i, (n, t, _) in enumerate(self.steps, 1)])
        if noise:
            self.build_button.pack(side="left", padx=4)
        else:
            self.build_button.pack_forget()
        self.folder = Path("data/audio-lab") / (
            ("noise-" if noise else "") + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        )
        self.stats = {}
        self.room_bands = {}
        self.device.config(state="readonly")
        self.step.current(0)
        self.prompt.config(text=self.steps[0][2])
        self.summary.config(
            text="Keep gain and mic position fixed. Stay silent for takes 1–5."
            if noise
            else advice(self.stats)
        )

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self.folder.resolve())

    def toggle_obs(self):
        if self.obs_stop:
            self.stop_live()
            self.obs_stop.set()
            self.obs_stop = None
            self.obs_button.config(text="Monitor OBS")
            self.obs.config(text="Disconnected")
            return
        self.obs_stop = threading.Event()
        self.history.clear()
        self.events = queue.SimpleQueue()
        self.last_signal = time.monotonic()
        self.obs.config(text="Connecting…")
        self.obs_button.config(text="Disconnect")
        threading.Thread(target=watch_obs, args=(self.obs_stop, self.events), daemon=True).start()

    def update_obs(self):
        while self.obs_stop and not self.events.empty():
            peaks = self.events.get()
            if isinstance(peaks, str):
                self.toggle_obs()
                self.obs.config(text=peaks[:150])
                return
            mic = peaks.get("Mic/Aux")
            if mic is None:
                self.stop_live()
                self.graph.delete("trace")
                self.history.clear()
                self.obs.config(text="Mic/Aux unavailable. Check the OBS source name.")
                continue
            self.history.append(mic)
            if self.live_stream is not None:
                values = list(self.raw_peaks)
                warning = health(values, list(self.history)[-20:])
                if warning:
                    self.warning = warning
                    self.last_warning = time.monotonic()
                held = self.warning if self.last_warning and time.monotonic() - self.last_warning < 4 else ""
                self.live_status.config(
                    text=f"Mic open • Raw peak {max(values, default=-120):.1f} dBFS   {held}"
                )
            self.graph.delete("trace")
            width = self.graph.winfo_width()
            points = [
                (width - i * width / 200, min(54, max(1, -level * 0.9)))
                for i, level in enumerate(reversed(self.history))
            ]
            if len(points) > 1:
                self.graph.create_line(points, fill="#68ebcd", width=2, tags="trace")
            if mic > -60:
                self.last_signal = time.monotonic()
            warning = "Near full scale in last 10 s" if max(self.history) >= -0.5 else ""
            if time.monotonic() - self.last_signal > 10:
                warning = "Quiet for 10 s • Check mic if speaking"
            line = "     ".join(
                f"{n}  {peaks[n]:.1f} dBFS"
                for n in ("Mic/Aux", "Desktop Audio", "WOWS (Audio)")
                if n in peaks
            )
            self.obs.config(text=line + "   " + warning)

    def start(self):
        if self.device.current() < 0:
            self.status.config(text="No input found. Connect the Scarlett and reopen Audio Lab.")
            return
        name, seconds, _ = self.steps[self.step.current()]
        self.take = name
        self.blocks = []
        self.total = seconds * 20
        messages = self.messages = queue.SimpleQueue()
        remaining = self.total

        def capture(data, frames, timing, status):
            nonlocal remaining
            if remaining:
                messages.put((data[:, 0].copy(), str(status)))
                remaining -= 1
            if not remaining:
                raise self.sd.CallbackStop

        try:
            self.stream = self.sd.InputStream(
                device=self.ids[self.device.current()],
                channels=1,
                samplerate=RATE,
                blocksize=BLOCK,
                callback=capture,
            )
            self.stream.start()
            self.last_block = time.monotonic()
            for widget in (
                self.device,
                self.step,
                self.record,
                self.trial_button,
                self.live_button,
                self.mode_button,
                self.new_button,
                self.build_button,
            ):
                widget.config(state="disabled")
        except Exception as exc:
            self.stop()
            self.status.config(text=str(exc))

    def stop(self):
        if self.processing:
            return
        self.stop_live()
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.blocks = []
        self.meter.config(value=0)
        self.step.config(state="readonly")
        self.device.config(state="disabled" if getattr(self, "stats", {}) else "readonly")
        self.record.config(state="normal")
        self.trial_button.config(state="normal")
        self.live_button.config(state="normal")
        for button in (self.mode_button, self.new_button, self.build_button):
            button.config(state="normal")
        self.status.config(text="Mic closed")

    def finish(self):
        x = np.concatenate(self.blocks)
        self.stop()
        name = self.take
        self.folder.mkdir(parents=True, exist_ok=True)
        save_wav(self.folder / f"{name}.wav", x)
        self.stats[name] = measure(x)
        self.device.config(state="disabled")
        noise = self.steps is audio_profiles.STEPS
        result = (
            f"{len(self.stats)} of {len(self.steps)} saved • Stay silent for takes 1–5."
            if noise
            else advice(self.stats)
        )
        self.summary.config(text=result)
        if name == "Room":
            self.room_bands = spectrum(x)
        report = {
            "input": self.device.get(),
            "levels_dBFS": self.stats,
            "notes": result,
            "room_bands_dBFS": self.room_bands,
        }
        (self.folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        if {"Room", "Movement"} <= self.stats.keys():
            with wave.open(str(self.folder / "Movement.wav")) as f:
                raw = np.frombuffer(f.readframes(f.getnframes()), "<i2") / 32768
            threshold = round(self.stats["Room"]["median"] + 6)
            save_wav(self.folder / "Movement-heavy.wav", preview(raw, -30, 8, 200))
            save_wav(self.folder / "Movement-gentle.wav", preview(raw, threshold, 2, 250))
        warning = "Likely clipping • " if self.stats[name]["likely_mono_clip"] else ""
        self.status.config(
            text=f"Saved {name} • {warning}Peak {self.stats[name]['peak']:.1f} dBFS • Mic closed"
        )
        for i, (step, _, prompt) in enumerate(self.steps):
            if step not in self.stats:
                self.step.current(i)
                self.prompt.config(text=prompt)
                break
        else:
            if noise:
                self.prompt.config(text="Complete. Open results for the audio files and preview folders.")
                self.build_profiles()
            else:
                self.prompt.config(text="Complete. Open results to compare the three Movement recordings.")

    def poll(self):
        try:
            while not self.updates.empty():
                done, message = self.updates.get()
                self.summary.config(text=message)
                if done:
                    self.processing = False
                    self.stop()
            self.update_obs()
            if self.stream is not None and time.monotonic() - self.last_block > 3 and self.messages.empty():
                raise RuntimeError("No audio received. Check the input and retry.")
            while self.stream is not None and not self.messages.empty():
                block, error = self.messages.get()
                self.last_block = time.monotonic()
                if error:
                    raise RuntimeError(error)
                self.blocks.append(block)
                peak = db(abs(block).max())
                self.meter.config(value=max(0, 80 + peak))
                left = (self.total - len(self.blocks)) / 20
                self.status.config(text=f"Recording {self.take} • {left:.1f} s left • Peak {peak:.1f} dBFS")
                if not left:
                    self.finish()
        except Exception as exc:
            self.stop()
            self.status.config(text=str(exc))
        finally:
            self.root.after(50, self.poll)

    def close(self):
        if self.processing:
            self.summary.config(text="Finishing the local audio files. Close again when saved.")
            return
        if self.trials and (self.trials.busy or self.trials.bridge or self.trials.light_busy):
            self.trials.close()
            return
        self.stop()
        if self.obs_stop:
            self.obs_stop.set()
        self.root.destroy()


if __name__ == "__main__":
    import sounddevice

    load_dotenv()
    window = tk.Tk()
    Lab(window, sounddevice, noise="--noise" in sys.argv)
    window.mainloop()
