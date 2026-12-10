"""OBS scene switching: the protocol against a fake OBS WebSocket server, and when the app switches."""

from __future__ import annotations

import base64
import hashlib
import json
import threading

import pytest
from websockets.sync.server import serve

from live.app import DEFAULT_SETTINGS, clean_settings
from live.obs import ObsSwitcher, scene_names

PASSWORD = "test-only"


class FakeObs:
    """Speaks obs-websocket v5: Hello (with auth), Identify, and two requests."""

    def __init__(self, password: str | None = PASSWORD, scenes=("Port", "Battle", "BRB")):
        self.password, self.scenes = password, list(scenes)
        self.current = "Port"
        self.switched: list[str] = []
        self.connections = 0
        self.sources = {"Port": {"Camera": 1, "Game": 2}, "Battle": {"Camera": 3}}
        self.transforms: dict[int, dict] = {}
        self.enabled: dict[int, bool] = {}
        self.canvas = 1920                             # OBS canvas narrower than our 2560 stage
        self.server = serve(self._handle, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _handle(self, ws):
        self.connections += 1
        salt, challenge = "salt1", "challenge1"
        hello = {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}
        if self.password is not None:
            hello["authentication"] = {"salt": salt, "challenge": challenge}
        ws.send(json.dumps({"op": 0, "d": hello}))
        ident = json.loads(ws.recv())
        if self.password is not None:
            secret = base64.b64encode(hashlib.sha256((self.password + salt).encode()).digest()).decode()
            want = base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()
            if ident["d"].get("authentication") != want:
                ws.close(4009, "Authentication failed.")
                return
        ws.send(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
        for raw in ws:
            d = json.loads(raw)["d"]
            ok, data = True, {}
            if d["requestType"] == "SetCurrentProgramScene":
                name = d["requestData"]["sceneName"]
                ok = name in self.scenes
                if ok:
                    self.current = name
                    self.switched.append(name)
            elif d["requestType"] == "GetSceneList":
                n = len(self.scenes)
                data = {"currentProgramSceneName": self.current,
                        "scenes": [{"sceneName": s, "sceneIndex": n - 1 - i}
                                   for i, s in enumerate(self.scenes)]}
            elif d["requestType"] == "GetVideoSettings":
                data = {"baseWidth": self.canvas, "baseHeight": self.canvas * 9 // 16}
            elif d["requestType"] == "GetSceneItemId":
                rq = d["requestData"]
                sid = self.sources.get(rq["sceneName"], {}).get(rq["sourceName"])
                ok, data = sid is not None, {"sceneItemId": sid}
            elif d["requestType"] == "SetSceneItemTransform":
                self.transforms[d["requestData"]["sceneItemId"]] = d["requestData"]["sceneItemTransform"]
            elif d["requestType"] == "SetSceneItemEnabled":
                self.enabled[d["requestData"]["sceneItemId"]] = d["requestData"]["sceneItemEnabled"]
            status = {"result": ok, "code": 100 if ok else 600}
            if not ok:
                status["comment"] = "No source was found by the name of `x`."
            ws.send(json.dumps({"op": 7, "d": {"requestType": d["requestType"], "requestId": d["requestId"],
                                               "requestStatus": status, "responseData": data}}))

    def close(self):
        self.server.shutdown()


@pytest.fixture
def obs():
    fake = FakeObs()
    yield fake
    fake.close()


def switcher(fake, password=PASSWORD):
    seen: list[dict] = []
    sw = ObsSwitcher(password, seen.append)
    sw.configure("127.0.0.1", fake.port)
    sw.start()
    return sw, seen


def wait(cond, seconds=3.0):
    done = threading.Event()
    for _ in range(int(seconds / 0.01)):
        if cond():
            return True
        done.wait(0.01)
    return False


def test_lists_scenes_in_obs_order_and_switches(obs):
    sw, seen = switcher(obs)
    try:
        got = sw.scenes()
        assert got == {"scenes": ["Port", "Battle", "BRB"], "current": "Port"}
        sw.switch("Battle")
        assert wait(lambda: obs.switched == ["Battle"])
        assert wait(lambda: sw.status["scene"] == "Battle" and sw.status["state"] == "ok")
        assert obs.connections == 1                     # one connection, kept open
    finally:
        sw.stop()


def test_wrong_password_and_unknown_scene_are_reported_not_raised(obs):
    sw, seen = switcher(obs, password="nope")
    try:
        sw.switch("Battle")
        assert wait(lambda: sw.status["state"] == "error")
        assert "password" in sw.status["error"]
        assert obs.switched == []
    finally:
        sw.stop()
    sw, seen = switcher(obs)
    try:
        sw.switch("Gone")
        assert wait(lambda: sw.status["state"] == "error")
        assert "Gone" in sw.status["error"]
        sw.switch("Battle")                             # the next switch still works
        assert wait(lambda: obs.switched == ["Battle"])
    finally:
        sw.stop()


def test_obs_not_running_is_a_message():
    sw = ObsSwitcher("", lambda s: None)
    sw.configure("127.0.0.1", 1)                        # nothing listens on port 1
    sw.start()
    try:
        with pytest.raises(ValueError, match="OBS"):
            sw.scenes()
    finally:
        sw.stop()


def test_no_password_needed_when_obs_has_none():
    fake = FakeObs(password=None)
    sw, _ = switcher(fake, password="")
    try:
        assert sw.scenes()["current"] == "Port"
    finally:
        sw.stop()
        fake.close()


def test_scene_list_order():
    scenes = [{"sceneName": "b", "sceneIndex": 0}, {"sceneName": "a", "sceneIndex": 1}]
    assert scene_names({"scenes": scenes}) == ["a", "b"]


def test_obs_settings_are_checked():
    raw = {"obs": {"enabled": True, "battle_scene": " Battle ", "port": "4456"}}
    out = clean_settings(raw, DEFAULT_SETTINGS)
    assert out["obs"] == {**DEFAULT_SETTINGS["obs"], "enabled": True, "battle_scene": "Battle", "port": 4456}
    assert DEFAULT_SETTINGS["obs"]["enabled"] is False
    old = clean_settings({}, {"hud": "flat"})           # settings saved before OBS switching
    assert old["obs"] == DEFAULT_SETTINGS["obs"]
    for bad in ({"obs": {"port": 0}}, {"obs": {"host": "ws://x"}}, {"obs": {"password": "x"}}, {"obs": []}):
        with pytest.raises(ValueError):
            clean_settings(bad, DEFAULT_SETTINGS)


def test_places_sources_scaled_to_the_obs_canvas(obs):
    sw, _ = switcher(obs)
    try:
        placed = sw.place("Port", [
            {"source": "Camera", "box": [24, 1096, 568, 320], "show": False, "crop": True},
            {"source": "Game", "box": [616, 24, 1920, 1080], "show": True, "crop": False}])
        assert placed == ["Camera", "Game"]
        cam, game = obs.transforms[1], obs.transforms[2]
        assert (cam["positionX"], cam["boundsWidth"], cam["boundsHeight"]) == (18, 426, 240)
        assert cam["boundsType"] == "OBS_BOUNDS_SCALE_OUTER" and cam["cropToBounds"] is True
        assert (game["positionX"], game["positionY"], game["boundsWidth"]) == (462, 18, 1440)
        assert obs.enabled == {1: False, 2: True}
        with pytest.raises(ValueError, match="no source called “Webcam”"):
            sw.place("Battle", [{"source": "Webcam", "box": [0, 0, 100, 100], "show": True, "crop": True}])
    finally:
        sw.stop()
