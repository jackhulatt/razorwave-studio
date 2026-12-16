import numpy as np
import pytest

from audio_profiles import RATE, learn, power_db, reduce_noise, transient_check


def test_sparse_events_use_the_original_timing():
    room = np.full(RATE, 0.0004)
    x = room.copy()
    assert transient_check(x, x, room)["active_reduction_dB"] is None
    x[500] = 0.02
    result = transient_check(x, x / 10, room)
    assert result["active_ms"] == 10
    assert result["active_reduction_dB"] == pytest.approx(20)


def test_profile_ignores_first_click_and_reserved_audio():
    rng = np.random.default_rng(123)
    samples = rng.normal(0, 0.004, RATE * 8).astype(np.float32)
    room = samples[:RATE] * 0.01
    ref, test = learn(samples, room)
    changed = samples.copy()
    changed[: RATE // 2] = 1
    changed[6 * RATE :] = 0.1
    second, other = learn(changed, room)
    np.testing.assert_array_equal(ref, second)
    assert not np.array_equal(test, other)
    before = samples.copy()
    filtered = reduce_noise(test, ref, 3)
    assert filtered.shape == test.shape
    assert power_db(filtered) < power_db(test) - 3
    np.testing.assert_array_equal(samples, before)


def test_profiles_reject_silence():
    with pytest.raises(ValueError, match="activity"):
        learn(np.zeros(8 * RATE), np.zeros(RATE))


def test_loud_tone_preserved_over_noise():
    rng = np.random.default_rng(123)
    samples = rng.normal(0, 0.001, RATE * 8).astype(np.float32)
    ref, test = learn(samples, samples[:RATE] * 0.01)
    voice = 0.05 * np.sin(2 * np.pi * 220 * np.arange(len(test)) / RATE)
    result = reduce_noise(test + voice, ref, 10)
    assert abs(power_db(result) - power_db(voice)) < 0.5
    assert np.corrcoef(result, voice)[0, 1] > 0.99
