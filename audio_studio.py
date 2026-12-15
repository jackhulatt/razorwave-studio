"""Streaming version of the keyboard profile and gentle de-esser (mono 48 kHz)."""

from pathlib import Path

import numpy as np

from audio_obs import BASE, RATE
from audio_profiles import read

PROFILE = BASE / "studio-keys.npy"
BATCH = 960
PAD = 1200


def smooth(x, axis, count):
    for _ in range(count):
        edge = [(0, 0)] * x.ndim
        edge[axis] = (1, 1)
        v = np.moveaxis(np.pad(x, edge, mode="edge"), axis, 0)
        x = np.moveaxis((v[:-2] + 2 * v[1:-1] + v[2:]) / 4, 0, axis)
    return x


def learn(path: Path, start=5, end=11):
    """Extract only spectral power from a keys-only portion of a calibration file."""
    x = read(path)
    if not 0 <= start < end <= len(x) / RATE or end - start < 2:
        raise ValueError("Choose at least two seconds of isolated keys.")
    z = spectra(np.pad(x, 384), 768)[int(start * 500) : int(end * 500)]
    if abs(z).max() < 1e-4:
        raise ValueError("No keyboard sound detected.")
    return np.maximum(np.percentile(smooth(abs(z) ** 2, 1, 4), 99.97, axis=0), 1e-16)


def spectra(x, size):
    frames = np.lib.stride_tricks.sliding_window_view(x, size)[:: size // 8]
    return np.fft.rfft(frames * np.sqrt(np.hanning(size)))


class Studio:
    def __init__(self, gentle=False, profile=PROFILE):
        self.ref = np.load(profile, allow_pickle=False)
        if self.ref.shape != (385,) or not np.isfinite(self.ref).all() or self.ref.min() <= 0:
            raise ValueError("Invalid keyboard calibration.")
        self.gentle = gentle
        self.before = Window(768, self.keys)
        self.after = Window(960, self.deess)

    @property
    def filters(self):
        ratio, makeup = (2, 6.7) if self.gentle else (3, 7.5)
        return (
            f"highpass=f=75,acompressor=threshold=0.025:ratio={ratio}:attack=5:"
            f"release=150:makeup={makeup}:detection=peak,"
            "alimiter=limit=0.794:level=false:latency=true"
        )

    def keys(self, z, freq):
        ratio = 10 * np.log10(1e-10 + smooth(abs(z) ** 2, 1, 4) / self.ref)
        voice = np.percentile(ratio[:, 3:64], 92, axis=1)
        voice = np.lib.stride_tricks.sliding_window_view(np.pad(voice, 7), 15).max(1)
        gain = 22 * (1 - 0.68 * np.clip((voice[:, None] - 1) / 16, 0, 1)) * np.clip((10 - ratio) / 13, 0, 1)
        gain *= np.clip((freq - 110) / 400, 0.12, 1)
        return smooth(gain, 0, 4)

    def deess(self, z, freq):
        def level(low, high):
            power = np.sum(abs(z[:, (freq >= low) & (freq < high)]) ** 2, axis=1)
            return 10 * np.log10(np.maximum(power / 480**2, 1e-12))

        lo, hi = level(100, 3800), level(4800, 12000)
        cut = np.clip((hi + 43) * 0.24, 0, 3.5) * np.clip((hi - lo + 5) / 9, 0, 1)
        held = np.lib.stride_tricks.sliding_window_view(np.pad(cut, (5, 2)), 8).max(1)
        return np.convolve(held, np.ones(9) / 9, "same")[:, None] * np.clip((freq - 3400) / 1800, 0, 1)


class Window:
    """Process 20 ms batches with past/future context. Keep only the fully overlapped centre."""

    def __init__(self, size, attenuation):
        self.size = size
        self.hop = size // 8
        self.window = np.sqrt(np.hanning(size))
        self.freq = np.fft.rfftfreq(size, 1 / RATE)
        self.attenuation = attenuation
        self.pad = ((PAD + self.hop - 1) // self.hop) * self.hop
        self.history = np.zeros(2 * self.pad)
        self.indices = (
            np.arange(size)[None, :]
            + self.hop * np.arange(1 + (2 * self.pad + BATCH - size) // self.hop)[:, None]
        )
        self.norm = np.bincount(self.indices.ravel(), np.tile(self.window**2, len(self.indices)))

    def process(self, block):
        if len(block) != BATCH:
            raise ValueError("Expected 20 ms of mono audio")
        x = np.concatenate((self.history, block))
        self.history = x[BATCH:]
        z = np.fft.rfft(x[self.indices] * self.window)
        z *= 10 ** (-self.attenuation(z, self.freq) / 20)
        frames = np.fft.irfft(z) * self.window
        y = np.bincount(self.indices.ravel(), frames.ravel())
        centre = slice(self.pad, self.pad + BATCH)
        return (y[centre] / self.norm[centre]).astype("<f4")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Learn Studio's keyboard profile from a mono 48 kHz WAV.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--start", type=float, default=5)
    parser.add_argument("--end", type=float, default=11)
    args = parser.parse_args()
    profile = learn(args.file, args.start, args.end)
    PROFILE.parent.mkdir(exist_ok=True, parents=True)
    np.save(PROFILE, profile)
    print(f"Saved {PROFILE}")
