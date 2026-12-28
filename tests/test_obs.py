"""OBS scene switching: the protocol against a fake OBS WebSocket server, and when the app switches."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time

import pytest
from websockets.sync.server import serve

from live.app import DEFAULT_SETTINGS, clean_settings
from live.obs import ObsSwitcher, scene_names

PASSWORD = "test-only"


class FakeObs:
    """Speaks obs-websocket v5: Hello (with auth), Identify, and the requests the app sends."""

    def __init__(self, password: str | None = PASSWORD, scenes=("Port", "Battle", "BRB")):
        self.password, self.scenes = password, list(scenes)
        self.current = "Port"
        self.switched: list[str] = []
        self.connections = 0
        # scene → items bottom to top; inputs: name → (kind, url)
        self.inputs = {"WOWS": ("game_capture", ""),
                       "Intermission": ("browser_source", "http://localhost:8765/intermission"),
                       "Chaos Agent Masks": ("browser_source", "http://localhost:8765/masks")}
        self.items = {"Port": [self._item(1, "WOWS"), self._item(2, "Intermission")],
                      "Battle": [self._item(3, "WOWS"), self._item(4, "Chaos Agent Masks")]}
        self.next_id = 10
        self.refreshed: list[tuple[str, str]] = []
        self.transforms: dict[int, dict] = {}
        self.canvas = 1920                             # OBS canvas narrower than our 2560 stage
        self.server = serve(self._handle, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _item(self, sid: int, name: str) -> dict:
        return {"sceneItemId": sid, "sourceName": name, "inputKind": self.inputs[name][0],
                "sceneItemEnabled": True}

    def names(self, scene: str) -> list[str]:
        return [i["sourceName"] for i in self.items[scene]]

    def _request(self, kind: str, rq: dict) -> tuple[bool, dict]:
        if kind == "GetSceneItemList":
            if rq["sceneName"] not in self.items:
                return False, {}
            items = self.items[rq["sceneName"]]
            return True, {"sceneItems": [dict(i, sceneItemIndex=n) for n, i in enumerate(items)]}
        if kind == "GetInputSettings":
            return True, {"inputSettings": {"url": self.inputs[rq["inputName"]][1]}}
        if kind == "GetInputList":
            want = rq.get("inputKind")
            return True, {"inputs": [{"inputName": n} for n, (k, _) in self.inputs.items()
                                     if want in (None, k)]}
        if kind == "PressInputPropertiesButton":
            self.refreshed.append((rq["inputName"], rq["propertyName"]))
            return True, {}
        if kind in ("CreateInput", "CreateSceneItem"):
            name = rq.get("inputName") or rq["sourceName"]
            if kind == "CreateInput":
                self.inputs[name] = (rq["inputKind"], rq["inputSettings"]["url"])
            self.next_id += 1
            self.items[rq["sceneName"]].append(self._item(self.next_id, name))
            return True, {"sceneItemId": self.next_id}
        if kind == "SetSceneItemIndex":
            items = self.items[rq["sceneName"]]
            item = next(i for i in items if i["sceneItemId"] == rq["sceneItemId"])
            items.remove(item)
            items.insert(rq["sceneItemIndex"], item)
            return True, {}
        if kind == "SetSceneItemTransform":
            self.transforms[rq["sceneItemId"]] = rq["sceneItemTransform"]
            return True, {}
        if kind == "SetSceneItemEnabled":
            for items in self.items.values():
                for i in items:
                    if i["sceneItemId"] == rq["sceneItemId"]:
                        i["sceneItemEnabled"] = rq["sceneItemEnabled"]
            return True, {}
        return False, {}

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
            else:
                ok, data = self._request(d["requestType"], d.get("requestData") or {})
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


def test_adds_missing_sources_scaled_to_the_obs_canvas(obs):
    sw, _ = switcher(obs)
    try:
        done = sw.add_sources("Port", "between", "http://localhost:8765")
        assert done["hidden"] == ["Intermission"]                  # the old whole-screen page, hidden
        names = obs.names("Port")
        # the background goes under the game; everything else on top, in the order listed
        assert names[0] == "Overlay: background" and names[1:3] == ["WOWS", "Intermission"]
        assert names[3:] == done["added"][1:]
        assert obs.items["Port"][2]["sceneItemEnabled"] is False
        assert obs.inputs["Overlay: tonight"] == ("browser_source", "http://localhost:8765/el/tonight")
        tonight = next(i for i in obs.items["Port"] if i["sourceName"] == "Overlay: tonight")
        t = obs.transforms[tonight["sceneItemId"]]                 # 1816, 1011 on 2560 → 1920 wide
        assert (t["positionX"], t["positionY"], t["scaleX"]) == (1362, 846.0, 0.75)

        # battle: the masks Jack added by hand count (matched on the page), the rest are added
        done = sw.add_sources("Battle", "battle", "http://127.0.0.1:8765")
        assert done["hidden"] == []
        assert done["added"] == ["Overlay: battle widget", "Overlay: battle chat", "Overlay: chaos",
                                 "Overlay: alerts"]
        assert obs.names("Battle").count("Chaos Agent Masks") == 1

        # a second go adds nothing and moves nothing
        before = dict(obs.transforms)
        assert sw.add_sources("Port", "between", "http://localhost:8765") == {"added": [], "hidden": []}
        assert obs.transforms == before
        with pytest.raises(ValueError, match="no scene called “Gone”"):
            sw.add_sources("Gone", "battle", "http://localhost:8765")
    finally:
        sw.stop()


def test_refresh_adds_only_missing_chat_to_existing_battle_layout(obs):
    sw, _ = switcher(obs)
    try:
        obs.inputs["Widget"] = ("browser_source", "http://localhost:8765/el/widget")
        obs.items["Battle"].append(obs._item(5, "Widget"))
        for _ in range(2):
            sw.refresh_pages(8765, "Battle")
            sw.scenes()  # wait for earlier worker jobs
        assert obs.names("Battle") == ["WOWS", "Overlay: battle chat", "Chaos Agent Masks", "Widget"]
        assert len(obs.transforms) == 1
        transform = next(iter(obs.transforms.values()))
        assert (transform["positionX"], transform["positionY"]) == (6, 453)
        sw.refresh_pages(8765, "Port")
        sw.scenes()
        assert obs.names("Port") == ["WOWS", "Intermission"]
    finally:
        sw.stop()


def test_refreshes_only_our_browser_sources_on_start(obs):
    obs.inputs["Other site"] = ("browser_source", "https://example.com/alerts")
    obs.inputs["Other port"] = ("browser_source", "http://localhost:9000/el/card")
    obs.inputs["Card"] = ("browser_source", "http://127.0.0.1:8765/el/card")
    sw, _ = switcher(obs)
    sw.refresh_pages(8765)
    assert wait(lambda: len(obs.refreshed) == 3)
    sw.stop()
    assert sorted(obs.refreshed) == [("Card", "refreshnocache"), ("Chaos Agent Masks", "refreshnocache"),
                                     ("Intermission", "refreshnocache")]


def test_refresh_with_obs_closed_is_quiet():
    seen = []
    sw = ObsSwitcher("", seen.append)
    sw.configure("127.0.0.1", 1)
    sw.start()
    sw.refresh_pages(8765)
    sw.switch("")                                 # nothing queued after it; give it a moment
    time.sleep(0.3)
    sw.stop()
    assert not [s for s in seen if s.get("state") == "error"]
