import numpy as np
import pytest

from audio_lab import save_wav
from audio_studio import BATCH, RATE, Studio, Window, learn
from live.microphone import Microphone


@pytest.mark.parametrize("size", [768, 960])
def test_continuity(size):
    window = Window(size, lambda z, freq: np.zeros_like(z.real))
    x = np.random.default_rng(4).normal(size=(12, BATCH)).astype("f4")
    y = np.concatenate([window.process(block) for block in x])
    np.testing.assert_allclose(y[window.pad :], x.ravel()[: -window.pad], atol=1e-6)


def test_clicks_and_voice(tmp_path):
    keys = np.random.default_rng(1).normal(0, 0.001, RATE * 2)
    path = tmp_path / "keys.wav"
    save_wav(path, keys)
    profile = tmp_path / "profile.npy"
    np.save(profile, learn(path, 0, 2))
    studio = Studio(profile=profile)
    quiet = np.concatenate([studio.before.process(b) for b in keys.reshape(-1, BATCH)])
    assert np.std(quiet) < 0.4 * np.std(keys)
    tone = np.sin(2 * np.pi * 400 * np.arange(BATCH * 10) / RATE) * 0.08
    clear = np.concatenate([studio.before.process(b) for b in tone.reshape(-1, BATCH)])
    assert np.std(clear[-BATCH:]) == pytest.approx(np.std(tone), rel=0.02)
    assert "ratio=2" in Studio(True, profile).filters
    assert "ratio=3" in studio.filters


def test_native_meter_and_shutdown(monkeypatch):
    mic = Microphone()
    mic.mode = "gentle"
    monkeypatch.setattr("live.microphone.time.monotonic", lambda: 100.0)
    mic.sample([[0.2, 0.99, 0.99]], 99.0)
    mic.sample([[0.1, 0.5, 0.5]], 100.0)
    assert mic.status()["peak"] == -0.1
    assert mic.status()["gaps"] == 1
    assert "clipping" in mic.status()["warning"]
    with pytest.raises(ValueError):
        mic.change("start")
    mic.shutdown()
    assert mic.stop.is_set()


def test_speech_gate_binary():
    import ctypes
    import sys
    from pathlib import Path

    binary = Path("data/audio-lab/speech-test.dll").resolve()
    if sys.platform != "win32" or not binary.exists():
        pytest.skip("Build the optional native speech gate first")
    dll = ctypes.CDLL(str(binary))
    render = dll.render_gate
    render.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    render.restype = ctypes.c_int
    x = np.random.default_rng(4).normal(0, 0.01, RATE).astype("f4")

    def apply(blend, threshold, lookahead, batch):
        settings = np.array([blend, threshold, lookahead, 50, 100, -100], dtype="i4")
        samples = np.pad(x, (0, RATE // 8))
        delay = render(samples.ctypes.data, len(samples), settings.ctypes.data, batch)
        assert delay == (lookahead + 10) * 48
        assert np.isfinite(samples).all()
        return samples[delay : delay + len(x)]

    for lookahead in (10, 30, 50):
        np.testing.assert_array_equal(apply(0, 0, lookahead, 1024), x)
    wet = apply(100, 0, 30, 480)
    np.testing.assert_allclose(apply(30, 0, 30, 1024), 0.7 * x + 0.3 * wet, atol=1e-7)
    np.testing.assert_array_equal(apply(30, 45, 30, 480), apply(30, 45, 30, 1024))
