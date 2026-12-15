import numpy as np
import pytest

from audio_lab import BLOCK, RATE, advice, db, measure, obs_peaks, preview, spectrum


def test_tone_and_spectrum():
    x = 0.1 * np.sin(2 * np.pi * 6000 * np.arange(RATE) / RATE)
    assert measure(x)["median"] == pytest.approx(-23.01, abs=0.01)
    assert spectrum(x)["4000-12000 Hz"] == pytest.approx(-23.01, abs=0.01)
    assert spectrum(x)["20-100 Hz"] < -100


def test_expander_attenuates_quiet_parts():
    x = np.repeat([0.01, 0.2], RATE * 2)
    heavy = preview(x, -30, 8, 200)
    gentle = preview(x, -50, 2, 250)
    assert db(heavy[RATE]) < -100
    assert gentle[RATE] == pytest.approx(0.01)
    assert heavy[-1] == pytest.approx(0.2)


def test_advice():
    stats = {"Room": measure(np.zeros(BLOCK))}
    assert "Digital silence" in advice(stats)
    stats["Room"] = measure(np.full(BLOCK, 0.001))
    stats["Movement"] = measure(np.full(BLOCK, 0.05))
    assert "-54 dB" in advice(stats)
    stats["Excited"] = measure(np.ones(BLOCK))
    assert "headroom" in advice(stats)


def test_mono_downmix_clipping_before_room_test():
    t = np.arange(RATE) / RATE
    clean = 0.5 * np.sin(2 * np.pi * 100 * t)
    assert not measure(clean)["likely_mono_clip"]
    clipped = np.clip(clean * 1.5, -0.5, 0.5) + 0.0002 * np.sin(2 * np.pi * 1300 * t)
    assert "Likely clipping" in advice({"Excited": measure(clipped)})


def test_peak_uses_louder_channel():
    inputs = [{"inputName": "Mic/Aux", "inputLevelsMul": [[0, 0, 0], [0.2, 0.5, 0.7]]}]
    assert obs_peaks(inputs)["Mic/Aux"] == pytest.approx(-6.02, abs=0.01)
