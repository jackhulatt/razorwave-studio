import copy
import threading
from types import SimpleNamespace

import numpy as np
import pytest

import audio_light
import audio_obs as lab
from audio_lab import health


def test_successful_but_partial_mkv_decode_retries(monkeypatch):
    durations = iter([20.736, 22.5, 23.893])

    def decode(*args, **kwargs):
        data = np.zeros(round(next(durations) * lab.RATE), dtype="<f4")
        return SimpleNamespace(returncode=0, stdout=data.tobytes())

    monkeypatch.setattr(lab, "ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(lab.subprocess, "run", decode)
    monkeypatch.setattr(lab.time, "sleep", lambda seconds: None)
    result = lab.decode("test.mkv", minimum_seconds=23.25)
    assert len(result) == round(23.893 * lab.RATE)


class Obs:
    def __init__(self):
        self.chain = [
            dict(filterName=k, filterKind=k, filterEnabled=True, filterSettings={}) for k in lab.PRESET
        ]
        self.chain[0]["filterKind"] += "_v2"
        self.chain[1], self.chain[2] = self.chain[2], self.chain[1]
        self.chain[1]["filterSettings"] = {"threshold": -30, "ratio": 8}
        self.active = False
        self.fail = False
        self.calls = []

    def request(self, name, data=None):
        self.calls.append(name)
        if name in ("GetStreamStatus", "GetRecordStatus"):
            return {"outputActive": self.active if name == "GetRecordStatus" else False, "outputDuration": 0}
        if name == "GetSceneCollectionList":
            return {"currentSceneCollectionName": "Test"}
        if name == "GetInputSettings":
            return {"inputSettings": {"device_id": "test"}}
        if name == "GetSourceFilterList":
            return {"filters": [dict(copy.deepcopy(f), filterIndex=i) for i, f in enumerate(self.chain)]}
        if name == "GetInputAudioTracks":
            return {"inputAudioTracks": {"2": True}}
        if name == "GetInputMute":
            return {"inputMuted": False}
        if name == "GetProfileParameter":
            return {"parameterValue": {"Mode": "Advanced", "RecTracks": "14"}[data["parameterName"]]}
        if name == "StartRecord":
            self.active = True
            return {}
        if name == "StopRecord":
            self.active = False
            return {"outputPath": "test.mkv"}
        f = next(f for f in self.chain if f["filterName"] == data["filterName"])
        if name == "SetSourceFilterSettings":
            assert not data["overlay"]
            f["filterSettings"] = data["filterSettings"]
        elif name == "SetSourceFilterIndex":
            if self.fail:
                self.fail = False
                raise RuntimeError("simulated failure")
            self.chain.remove(f)
            self.chain.insert(data["filterIndex"], f)
        elif name == "SetSourceFilterEnabled":
            f["filterEnabled"] = data["filterEnabled"]
        else:
            raise AssertionError(name)


def test_trials_and_restore(tmp_path):
    obs = Obs()
    earlier = copy.deepcopy(obs.chain)
    lab.change(obs, "clean", tmp_path)
    assert obs.chain[2]["filterSettings"]["ratio"] == 2
    lab.change(obs, "gentle", tmp_path)
    assert not obs.chain[0]["filterEnabled"]
    lab.change(obs, "speex", tmp_path)
    assert obs.chain[0]["filterEnabled"]
    assert obs.chain[0]["filterSettings"] == {"method": "speex", "suppress_level": -9}
    lab.change(obs, "gentle", tmp_path)
    assert not obs.chain[0]["filterEnabled"]
    lab.change(obs, "restore", tmp_path)
    assert obs.chain == earlier


@pytest.mark.parametrize("studio", [True, False])
def test_light_route_and_restore(tmp_path, studio):
    class Routed(Obs):
        device = "test"

        def request(self, name, data=None):
            if name == "GetInputSettings":
                return {"inputSettings": {"device_id": self.device}}
            if name == "SetInputSettings":
                self.device = data["inputSettings"]["device_id"]
                return {}
            if name == "GetInputPropertiesListPropertyItems":
                return {
                    "propertyItems": [
                        dict(itemEnabled=True, itemValue=value, itemName=label)
                        for label, value in [
                            (audio_light.CABLE, "vb"),
                            ("Microphone (Scarlett Solo USB)", "test"),
                        ]
                    ]
                }
            return super().request(name, data)

    obs = Routed()
    obs.chain[2]["filterEnabled"] = False
    path = tmp_path / "route.json"
    before = lab.snapshot(obs)
    audio_light.route(obs, path, studio=studio)
    assert obs.device == "vb" and not obs.chain[0]["filterEnabled"]
    assert [item["filterEnabled"] for item in obs.chain] == [False, not studio, False, not studio]
    assert path.is_file()
    obs.active = True
    with pytest.raises(RuntimeError, match="streaming or recording"):
        audio_light.restore(obs, path)
    assert path.is_file() and obs.device == "vb"
    obs.active = False
    audio_light.restore(obs, path)
    assert lab.snapshot(obs) == before
    assert not path.exists()


def test_bridge_buffers_and_duplicates_mono():
    b = audio_light.Buffer()
    out = np.ones((480, 2))
    b.output(out, 480, None, None)
    assert not out.any()
    b.pending.append(np.full(480 * 11, 0.5))
    b.output(out, 480, None, None)
    assert np.all(out == 0.5)
    assert b.gaps == 0


def test_audio_worker_releases_com_after_device_error(monkeypatch):
    events = []
    ole = SimpleNamespace(
        CoInitializeEx=lambda ptr, mode: events.append(("init", mode)) or 0,
        CoUninitialize=lambda: events.append("release"),
    )
    monkeypatch.setattr(audio_light, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(audio_light, "ctypes", SimpleNamespace(windll=SimpleNamespace(ole32=ole)))

    def fail():
        events.append("start")
        raise RuntimeError("Error starting stream", -9999)

    device = SimpleNamespace(start=fail, close=lambda: events.append("close"))

    def run_filter(sd):
        with audio_light.local_device("VB-CABLE", lambda: device):
            pytest.fail("Device failed to open")

    bridge = audio_light.Bridge()
    monkeypatch.setattr(bridge, "run_filter", run_filter)
    bridge.run(None)
    assert events == [("init", 0), "start", "close", "release"]
    assert "VB-CABLE" in bridge.error and "-9999" in bridge.error and "stream" not in bridge.error
    assert bridge.stop.is_set()


def test_rollback(tmp_path):
    obs = Obs()
    obs.fail = True
    earlier = copy.deepcopy(obs.chain)
    with pytest.raises(RuntimeError, match="simulated"):
        lab.change(obs, "clean", tmp_path)
    assert obs.chain == earlier


def test_existing_recording_untouched(tmp_path):
    obs = Obs()
    obs.active = True
    with pytest.raises(RuntimeError):
        lab.change(obs, "clean", tmp_path)
    with pytest.raises(RuntimeError):
        lab.record_pair(obs, None, 1, threading.Event(), print)
    assert set(obs.calls) == {"GetStreamStatus", "GetRecordStatus"}


def test_cancel_stops_only_test():
    obs = Obs()
    cancel = threading.Event()

    class Stream:
        def __init__(self, **kwargs):
            self.callback = kwargs["callback"]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    stream = None

    class Device:
        def InputStream(self, **kwargs):
            nonlocal stream
            stream = Stream(**kwargs)
            return stream

    def notify(msg):
        cancel.set()
        stream.callback(np.zeros((4800, 1)), 4800, None, False)

    assert lab.record_pair(obs, Device(), 1, cancel, notify) is None
    assert obs.calls.count("StopRecord") == 1
    assert not obs.active


def test_live_levels():
    assert "clipping" in health([0], [-30])
    assert "drop" in health([-29] * 20, [-55] * 20)
    assert not health([-65] * 20, [-110] * 20)
    assert not health([-29] * 20, [-32] * 20)


def test_typing_excludes_speech_and_corrects_latency():
    x = np.zeros(24 * lab.RATE)
    x[15 * lab.RATE : 16 * lab.RATE] = 1
    x[17 * lab.RATE + lab.RATE // 2] = 1
    x[16 * lab.RATE] = 0.1
    y = np.r_[np.zeros(lab.RATE), x * 0.5]
    result = lab.typing_levels(x, y, {"offset_ms": 1000, "speech_gain_dB": 3})
    assert result["raw_typing_peak_dBFS"] == pytest.approx(-20)
    assert result["typing_peak_reduction_dB"] == pytest.approx(9.02, abs=0.01)


def test_delay_and_gain_compensation():
    rng = np.random.default_rng(2)
    x = rng.normal(size=lab.RATE * 24) * 0.001
    x[5 * lab.RATE :] *= np.repeat(rng.uniform(10, 60, 1900), 480)
    y = x.copy() * 2
    y[: 5 * lab.RATE] *= 0.1
    result, clip = lab.compare(x, np.r_[np.zeros(4800), y])
    assert result["offset_ms"] == 100
    assert result["room_reduction_dB"] == pytest.approx(20)
    assert result["quieter_speech_percent"] == 0
    assert len(clip) == 2 * len(x) + lab.RATE
    with pytest.raises(ValueError):
        lab.compare(x, x * 0)


class NativeObs(Obs):
    def request(self, name, data=None):
        if name == "GetProfileParameter":
            return {
                "parameterValue": {"SampleRate": "48000", "ChannelSetup": "Stereo"}[data["parameterName"]]
            }
        if name == "GetInputPropertiesListPropertyItems":
            return {
                "propertyItems": [
                    dict(itemValue="test", itemEnabled=True, itemName="Microphone (Scarlett Solo USB)")
                ]
            }
        if name == "CreateSourceFilter":
            self.chain.append(
                dict(
                    filterName=data["filterName"],
                    filterKind=data["filterKind"],
                    filterEnabled=True,
                    filterSettings=data["filterSettings"],
                )
            )
            return {}
        if name == "RemoveSourceFilter":
            self.chain = [item for item in self.chain if item["filterName"] != data["filterName"]]
            return {}
        return super().request(name, data)


def test_native_mic_presets(tmp_path):
    from live.native_mic import BLENDS, DEESS, GATE, KEYS, ORDER, SPEECH, change, current

    obs = NativeObs()
    path = tmp_path / "before.json"
    original = current(obs)
    for preset in ("basic", "gentle", *BLENDS, "studio"):
        state = change(obs, preset, path)
        assert not state["filters"]["noise_suppress_filter"]["enabled"]
        if preset != "basic":
            assert state["filters"][KEYS]["settings"]["strength"] == 100
            assert state["filters"][DEESS]["settings"]["strength"] == (50 if preset == "typing" else 100)
            assert list(state["filters"]) == [
                k for k in ORDER if (preset in BLENDS or k != SPEECH) and (preset == "typing" or k != GATE)
            ]
        if preset == "typing":
            assert state["filters"][DEESS]["enabled"]
            assert state["filters"][SPEECH]["enabled"]
            assert state["filters"][SPEECH]["settings"]["mix"] == 30
            assert state["filters"][SPEECH]["settings"]["threshold"] == 45
            assert state["filters"][GATE]["settings"] == dict(
                open_threshold=-24, close_threshold=-44, attack_time=2, hold_time=200, release_time=180
            )
            assert state["filters"][GATE]["enabled"]
        if preset in BLENDS:
            speech = state["filters"][SPEECH]["settings"]
            assert speech["mix"] == BLENDS[preset]
            assert (speech["hold"], speech["fade"]) == ((120, 180) if preset == "typing" else (50, 100))
        assert state["filters"]["expander_filter"]["settings"]["threshold"] == -44.0
        assert state["filters"]["compressor_filter"]["settings"]["ratio"] == (3 if preset == "studio" else 2)
    obs.active = True
    with pytest.raises(RuntimeError, match="streaming or recording"):
        change(obs, "restore", path)
    obs.active = False
    assert change(obs, "restore", path) == original
    assert current(obs) == original
    assert not {"StartRecord", "StartStream", "SetInputSettings"} & set(obs.calls)


def test_native_mic_partial_install(tmp_path, monkeypatch):
    from live.native_mic import DEESS, change, current

    obs = NativeObs()
    original = current(obs)
    request = obs.request

    def missing(name, data=None):
        if name == "CreateSourceFilter" and data["filterKind"] == DEESS:
            raise RuntimeError("plug-in missing")
        return request(name, data)

    monkeypatch.setattr(obs, "request", missing)
    with pytest.raises(RuntimeError, match="plug-in missing"):
        change(obs, "gentle", tmp_path / "backup.json")
    assert current(obs) == original
