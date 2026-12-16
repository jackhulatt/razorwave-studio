"""Controlled OBS filter trials and paired local captures for Audio Lab."""

import copy
import json
import queue
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import numpy as np

MIC = "Mic/Aux"
BASE = Path("data/audio-lab")
RATE = 48000
SECONDS = 24
LIGHT_FILTER = "asendcmd=0.5 afftdn sn start,asendcmd=3.5 afftdn sn stop,afftdn=nr=9:nf=-65:gs=8"
PRESET = {
    "noise_suppress_filter": dict(method="rnnoise"),
    "compressor_filter": dict(ratio=3.0, threshold=-24.0, attack_time=10, release_time=150, output_gain=3.0),
    "expander_filter": dict(
        ratio=2.0,
        threshold=-54.0,
        attack_time=5,
        release_time=250,
        output_gain=0.0,
        detector="RMS",
        presets="expander",
    ),
    "limiter_filter": dict(threshold=-1.0, release_time=90),
}


def idle(obs):
    for output in ("Stream", "Record"):
        if obs.request(f"Get{output}Status")["outputActive"]:
            raise RuntimeError("OBS is already streaming or recording. Finish that session first.")


def snapshot(obs):
    collection = obs.request("GetSceneCollectionList")["currentSceneCollectionName"]
    source = obs.request("GetInputSettings", {"inputName": MIC})
    filters = obs.request("GetSourceFilterList", {"sourceName": MIC})["filters"]
    chain = []
    for f in sorted(filters, key=lambda item: item["filterIndex"]):
        kind = f["filterKind"].removesuffix("_v2")
        if kind in PRESET:
            chain.append(
                dict(
                    kind=kind, name=f["filterName"], settings=f["filterSettings"], enabled=f["filterEnabled"]
                )
            )
    if len(filters) != 4 or len(chain) != 4 or {f["kind"] for f in chain} != PRESET.keys():
        raise ValueError("Expected just the four built-in Mic/Aux filters. Check your OBS scene collection.")
    return dict(collection=collection, device=source["inputSettings"].get("device_id"), filters=chain)


def preset(original, mode):
    trial = copy.deepcopy(original)
    trial["filters"].sort(key=lambda f: list(PRESET).index(f["kind"]))
    for f in trial["filters"]:
        f["settings"].update(PRESET[f["kind"]])
        f["enabled"] = True
        if f["kind"] == "noise_suppress_filter":
            f["enabled"] = mode != "gentle"
            if mode == "speex":
                f["settings"].update(method="speex", suppress_level=-9)
            else:
                # The backup retains the original Speex slider across trials.
                f["settings"].pop("suppress_level", None)
    return trial


def write_chain(obs, target):
    idle(obs)
    current = snapshot(obs)

    def identity(state):
        return state["collection"], state["device"], {f["kind"]: f["name"] for f in state["filters"]}

    if identity(current) != identity(target):
        raise ValueError("Different mic, collection or filter names. No changes made.")
    for index, f in enumerate(target["filters"]):
        key = dict(sourceName=MIC, filterName=f["name"])
        obs.request("SetSourceFilterSettings", dict(**key, filterSettings=f["settings"], overlay=False))
        obs.request("SetSourceFilterEnabled", dict(**key, filterEnabled=f["enabled"]))
        obs.request("SetSourceFilterIndex", dict(**key, filterIndex=index))
    actual = snapshot(obs)
    for a, b in zip(actual["filters"], target["filters"], strict=True):
        if a != b:
            raise RuntimeError(f"OBS did not confirm {b['name']}. Check Mic/Aux.")


def change(obs, mode, base=BASE):
    """Retain the original across repeated trials, even if the app restarts."""
    idle(obs)
    original = snapshot(obs)
    base.mkdir(parents=True, exist_ok=True)
    backup = base / "before-trial.json"
    restore = mode == "restore"
    if restore:
        if not backup.exists():
            raise ValueError("No active trial backup.")
        target = json.loads(backup.read_text(encoding="utf8"))
    else:
        if mode not in ("clean", "gentle", "speex"):
            raise ValueError("Unknown preset")
        target = preset(original, mode)
        if not backup.exists():
            temp = base / "pending-backup.json"
            temp.write_text(json.dumps(original, indent=2), encoding="utf8")
            temp.rename(backup)
        elif preset(json.loads(backup.read_text(encoding="utf8")), mode) != target:
            raise ValueError("OBS differs from the saved trial. Restore the original first.")
    try:
        write_chain(obs, target)
    except Exception as exc:
        if snapshot(obs) != original:
            try:
                write_chain(obs, original)
            except Exception as rollback:
                raise RuntimeError(f"Check OBS now. Rollback failed: {rollback}. Backup retained.") from exc
        raise
    if restore:
        backup.rename(base / datetime.now().strftime("restored-%Y%m%d-%H%M%S-%f.json"))
    return "Original filters restored." if restore else "Preset applied and checked. Original filters saved."


def verify_track(obs):
    idle(obs)

    def setting(category, name):
        return obs.request("GetProfileParameter", dict(parameterCategory=category, parameterName=name))[
            "parameterValue"
        ]

    tracks = obs.request("GetInputAudioTracks", {"inputName": MIC})["inputAudioTracks"]
    if (
        setting("Output", "Mode") != "Advanced"
        or int(setting("AdvOut", "RecTracks")) & 3 != 2
        or not tracks["2"]
    ):
        raise ValueError("Expected Advanced recording with track 2 first and Mic/Aux on track 2.")
    if obs.request("GetInputMute", {"inputName": MIC})["inputMuted"]:
        raise ValueError("Mic/Aux is muted.")


def record_pair(obs, sd, device, cancel, notify):
    """Only stop a recording we started. The OBS video remains in its usual folder."""
    verify_track(obs)
    raw = []
    blocks = queue.SimpleQueue()

    def collect(data, frames, timing, status):
        blocks.put((data[:, 0].copy(), bool(status)))

    with sd.InputStream(device=device, channels=1, samplerate=RATE, blocksize=RATE // 10, callback=collect):
        idle(obs)
        if cancel.is_set():
            return None
        obs.request("StartRecord")
        started = time.monotonic()
        try:
            # Drain samples buffered while OBS was starting.
            while not blocks.empty():
                blocks.get()
            for i in range(SECONDS * 10):
                if cancel.is_set():
                    break
                if i % 10 == 0:
                    sec = i // 10
                    prompt = (
                        "Stay quiet"
                        if sec < 5
                        else "Talk normally, then turn towards chat"
                        if sec < 15
                        else "Type only • no talking"
                        if sec < 18
                        else "Keep typing and talk"
                        if sec < 21
                        else "Finish with a loud reaction"
                    )
                    notify(f"{SECONDS - sec} s left  •  {prompt}")
                try:
                    data, lost = blocks.get(timeout=2)
                except queue.Empty as exc:
                    raise RuntimeError("No microphone data. Check the Scarlett.") from exc
                if lost:
                    raise RuntimeError("Input overflow. Repeat the test.")
                raw.append(data)
        finally:
            state = obs.request("GetRecordStatus")
            if (
                not state["outputActive"]
                or abs(state["outputDuration"] / 1000 - (time.monotonic() - started)) > 3
            ):
                raise RuntimeError("OBS recording changed. Check OBS and stop the test manually if needed.")
            path = obs.request("StopRecord")["outputPath"]
    if cancel.is_set() or len(raw) != SECONDS * 10:
        return None
    return np.concatenate(raw), path


def ffmpeg():
    binary = shutil.which("ffmpeg") or "C:/Program Files/ShareX/ffmpeg.exe"
    if not Path(binary).is_file():
        raise FileNotFoundError("FFmpeg missing. Install FFmpeg or ShareX before comparing.")
    return binary


def decode(path, *, minimum_seconds=0):
    # StopRecord may return while the muxer is still flushing. FFmpeg can
    # successfully decode an incomplete file, so check sample count as well.
    longest = 0
    for _ in range(24):
        result = subprocess.run(
            [
                ffmpeg(),
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-t",
                "30",
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-f",
                "f32le",
                "-",
            ],
            capture_output=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not result.returncode and result.stdout:
            samples = np.frombuffer(result.stdout, "<f4")
            longest = max(longest, len(samples) / RATE)
            if longest >= minimum_seconds:
                return samples
        time.sleep(0.25)
    if longest:
        raise RuntimeError(
            f"OBS audio still short ({longest:.2f} s). Retry the saved pair after OBS finishes."
        )
    raise RuntimeError("Could not read OBS recording. Check its recording folder.")


def envelope(x):
    size = RATE // 100
    return np.sqrt(np.mean(x[: len(x) // size * size].reshape(-1, size).astype(float) ** 2, axis=1))


def typing_levels(raw, processed, stats):
    """Allow a second to finish speaking and half a second before the next prompt."""
    offset = stats["offset_ms"] * RATE // 1000

    def peak(samples, shift):
        segment = samples[16 * RATE + shift : 17 * RATE + RATE // 2 + shift]
        return float(20 * np.log10(max(1e-6, float(abs(segment).max()))))

    before, after = peak(raw, 0), peak(processed, offset)
    return dict(
        raw_typing_peak_dBFS=before,
        obs_typing_peak_dBFS=after,
        typing_peak_reduction_dB=before - after + stats["speech_gain_dB"],
    )


def light_preview(path):
    """Use the first quiet seconds to profile the background for an offline comparison."""
    result = subprocess.run(
        [
            ffmpeg(),
            "-v",
            "error",
            "-i",
            str(path),
            "-af",
            LIGHT_FILTER,
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return np.frombuffer(result.stdout, "<f4")


def compare(raw, filtered):
    """Align 10 ms energy envelopes, then compensate for changes in speech level."""
    a, b = envelope(raw), envelope(filtered)
    if min(len(a), len(b)) < 2100:
        raise ValueError(f"Need 21 s of audio. Raw {len(a) / 100:.2f} s, OBS {len(b) / 100:.2f} s.")

    def similarity(offset):
        x, y = a[500:1500], b[500 + offset : 1500 + offset]
        x = x - x.mean()
        y = y - y.mean()
        return float(x @ y / max(1e-15, np.linalg.norm(x) * np.linalg.norm(y)))

    lag = max(range(-200, 201), key=similarity)
    if similarity(lag) < 0.55:
        raise ValueError("Tracks do not match reliably. Check track 2 and speak throughout the prompt.")
    start = max(0, -lag)
    end = min(len(a), len(b) - lag)

    def levels(v):
        return 20 * np.log10(np.maximum(v, 1e-6))

    x, y = levels(a[start:end]), levels(b[start + lag : end + lag])
    room = slice(220 - start, 440 - start)
    speech = slice(550 - start, 1450 - start)
    floor = np.median(x[room])
    upper = np.percentile(x[speech], 80)
    if upper - floor < 12 or floor <= -110:
        raise ValueError("Insufficient speech or room signal. Check the selected input.")
    shift = np.percentile(y[speech], 80) - upper
    reduction = floor - np.median(y[room]) + shift
    active = x[speech] > max(floor + 12, upper - 20)
    lost = active & (y[speech] - shift < x[speech] - 15)
    report = dict(
        raw_room_dBFS=float(floor),
        obs_room_dBFS=float(np.median(y[room])),
        speech_gain_dB=float(shift),
        room_reduction_dB=float(reduction),
        quieter_speech_percent=float(100 * lost.sum() / max(1, active.sum())),
        offset_ms=lag * 10,
        correlation=similarity(lag),
    )
    size = RATE // 100
    first = raw[start * size : end * size]
    second = filtered[(start + lag) * size : (end + lag) * size] * 10 ** (-shift / 20)
    scale = 0.85 / max(float(abs(first).max()), float(abs(second).max()), 0.01)
    return report, np.concatenate([first, np.zeros(RATE), second]) * scale
