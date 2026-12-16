"""Separate, offline noise profiles. Voice takes are for validation only."""

import json
import wave
from datetime import datetime

import numpy as np

RATE = 48000
SIZE = 1536
HOP = 384
WINDOW = np.hanning(SIZE).astype(np.float32)
STEPS = [
    ("Room", 10, "Stay quiet. Leave the mic and chair where you normally play."),
    (
        "Keys",
        30,
        "No talking. Use normal game keys, space, modifiers and short bursts of typing. Leave pauses.",
    ),
    ("Mouse", 15, "No talking. Click, scroll and move the mouse as you play."),
    ("Chair", 20, "No talking. Lean back, shift and turn naturally. Leave gaps between squeaks."),
    ("Desk", 15, "No talking. Rest and move your wrists or set down the mouse. Avoid hard taps."),
    ("Voice", 15, "Just talk. Include a quiet ending and words like ‘six’, ‘click’ and ‘today’."),
    ("Play", 25, "Keep talking as you play normally. Use keys and mouse, with brief pauses in speech."),
    ("Shift", 15, "Keep talking as you shift or turn in the chair. Include some quieter words."),
]
TARGETS = {"Keys": "Play", "Mouse": "Play", "Chair": "Shift", "Desk": "Play"}


def power_db(x):
    return float(10 * np.log10(max(1e-12, np.mean(x.astype(float) ** 2))))


def transform(x):
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, (SIZE, SIZE)), SIZE)[::HOP]
    return np.fft.rfft(frames * WINDOW)


def smooth(x, axis):
    pads = [(0, 0)] * x.ndim
    pads[axis] = (1, 1)
    v = np.moveaxis(np.pad(x, pads, mode="edge"), axis, 0)
    return np.moveaxis(0.5 * v[1:-1] + 0.25 * (v[2:] + v[:-2]), 0, axis)


def learn(samples, room):
    """Discard button noise and reserve the final quarter for a separate check."""
    split = len(samples) * 3 // 4
    train = samples[RATE // 2 : split]
    test = samples[split : -RATE // 2]
    if len(test) < RATE or len(train) < RATE:
        raise ValueError("Record at least six seconds.")
    energy = abs(transform(train)) ** 2
    # Ignore long pauses when learning intermittent clicks and squeaks.
    frame_db = 10 * np.log10(1e-12 + energy.sum(axis=1) * 2 / (SIZE * (WINDOW @ WINDOW)))
    active = frame_db > power_db(room) + 6
    if np.count_nonzero(active) < 15:
        raise ValueError("Too little activity above room tone. Repeat if needed.")
    ref = np.percentile(energy[active], 98, axis=0)
    return np.maximum(smooth(ref, 0), 1e-10).astype(np.float32), test


def reduce_noise(x, ref, strength):
    """Wiener-style attenuation with less reduction near likely voiced sounds."""
    spec = transform(x)
    power = smooth(smooth(abs(spec) ** 2, 0), 1)
    contrast = 10 * np.log10(1e-8 + np.max(power[:, 4:95] / ref[4:95], axis=1))
    voice = np.clip((contrast - 10) / 14, 0, 1)
    nearby = np.lib.stride_tricks.sliding_window_view(np.pad(voice, (4, 3)), 8).max(axis=1)
    voice = np.convolve(nearby, np.ones(5) / 5, "same")[:, None]
    floor = 0.035 + 0.45 * voice
    k = strength * (1 - 0.92 * voice)
    gain = floor + (1 - floor) * power / (power + k * ref)
    spec *= smooth(smooth(gain, 1), 0)
    out = np.zeros(len(x) + 2 * SIZE)
    for i, row in enumerate(np.fft.irfft(spec)):
        out[i * HOP : i * HOP + SIZE] += row * WINDOW
    return out[SIZE : SIZE + len(x)] / (WINDOW @ WINDOW / HOP)


def read(path):
    with wave.open(str(path)) as f:
        if (f.getnchannels(), f.getframerate(), f.getsampwidth()) != (1, RATE, 2):
            raise ValueError(f"Expected mono 48 kHz PCM in {path.name}")
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32768


def transient_check(original, filtered, room):
    """Use the same short noise events on both sides, excluding quiet gaps."""
    size = RATE // 100
    count = len(original) // size
    x = original[: count * size].reshape(count, size)
    y = filtered[: count * size].reshape(count, size)
    baseline = power_db(room)
    active = (abs(x).max(axis=1) > 10 ** ((baseline + 16) / 20)) | (
        (x**2).mean(axis=1) > 10 ** ((baseline + 7) / 10)
    )
    return dict(
        active_ms=int(active.sum()) * 10,
        active_reduction_dB=power_db(x[active]) - power_db(y[active]) if active.any() else None,
    )


def build(folder, save, notify):
    room = read(folder / "Room.wav")[RATE:-RATE]
    voice = read(folder / "Voice.wav")
    if power_db(room) < -105 or power_db(voice) < power_db(room) + 10:
        raise ValueError("Check the mic and repeat Room and Voice. Insufficient voice above room tone.")
    output = folder / datetime.now().strftime("previews-%H%M%S-%f")
    output.mkdir()
    report = {}
    profiles = {}
    checks = {}
    for name, target in TARGETS.items():
        if not (folder / f"{name}.wav").exists():
            continue
        notify(f"Checking {name.lower()} against speech…")
        try:
            ref, test = learn(read(folder / f"{name}.wav"), room)
        except ValueError as exc:
            report[name] = {"skipped": str(exc)}
            continue
        np.save(output / f"{name}.npy", ref)
        profiles[name] = ref
        checks[name] = test
        report[name] = {}
        clips = {"Voice": voice}
        if (folder / f"{target}.wav").exists():
            clips[target] = read(folder / f"{target}.wav")
        for label, strength in [("Mild", 3), ("Strong", 10)]:
            filtered = reduce_noise(voice, ref, strength)
            change = power_db(filtered) - power_db(voice)
            match = 10 ** (-change / 20)
            held = reduce_noise(test, ref, strength) * match
            report[name][label] = dict(
                voice_change_dB=change,
                isolated_reduction_dB=power_db(test) - power_db(held)
                if power_db(test) > power_db(room) + 3
                else None,
                **transient_check(test, held, room),
            )
            for title, original in clips.items():
                after = filtered if title == "Voice" else reduce_noise(original, ref, strength)
                pair = np.concatenate([original, np.zeros(RATE // 2), after * match])
                save(output / f"{name}-{label}-{title}.wav", pair * 0.85 / max(0.01, abs(pair).max()))
    if profiles.keys() == TARGETS.keys():
        notify("Comparing all four noise profiles together…")
        # Relative noise power weights chosen by listening to Jack's December takes.
        # Use the strongest estimate per bin so shared frequencies aren't counted twice.
        weights = {"Keys": 8, "Mouse": 3, "Desk": 0.6, "Chair": 0.1}
        ref = np.maximum.reduce([profiles[n] * weight for n, weight in weights.items()])
        np.save(output / "Combined.npy", ref)
        change = power_db(reduce_noise(voice, ref, 1)) - power_db(voice)
        match = 10 ** (-change / 20)
        report["Combined"] = dict(
            weights=weights,
            voice_change_dB=change,
            checks={n: transient_check(x, reduce_noise(x, ref, 1) * match, room) for n, x in checks.items()},
        )
        for title in ("Voice", "Play", "Shift"):
            path = folder / f"{title}.wav"
            if path.exists():
                x = read(path)
                pair = np.concatenate([x, np.zeros(RATE // 2), reduce_noise(x, ref, 1) * match])
                save(output / f"Combined-{title}.wav", pair * 0.85 / max(0.01, abs(pair).max()))
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    skipped = [name for name, value in report.items() if "skipped" in value]
    if not report or len(skipped) == len(report):
        raise ValueError("No usable noise profile. Record a clear noise-only take, then rebuild.")
    return "Saved previews • Original first, filtered second." + (
        " Skipped " + ", ".join(skipped) if skipped else ""
    )
