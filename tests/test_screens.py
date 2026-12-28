"""Starting soon, Be right back and Stream ending: their countdowns, words, pages and OBS sources."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime

import pytest

from live.layout import scene_sources
from live.obs import OLD_FILES, old_file
from live.screens import SCREENS, Screens, target
from live.server import start_server
from tests.test_live import make_app, profile  # noqa: F401
from tests.test_obs import FakeObs, switcher
from tests.test_titles import app, show  # noqa: F401

EIGHT = datetime(2026, 12, 26, 20, 0).timestamp()


class Clock:
    def __init__(self, t=EIGHT):
        self.t = t

    def __call__(self):
        return self.t


def do(s, action, screen="starting", **more):
    s.command({"screen": screen, "action": action, **more})


def left(s, name="starting"):
    return s.left(s.screens[name])


def test_countdown_buttons():
    clock = Clock()
    s = Screens(now=clock)
    assert left(s) == 600 and s.screens["starting"]["end"] is None        # waits for the scene
    do(s, "live")
    clock.t += 60
    assert left(s) == 540
    do(s, "pause")
    clock.t += 500
    assert left(s) == 540
    do(s, "add", seconds=-40)
    assert left(s) == 500 and s.screens["starting"]["end"] is None        # still paused
    do(s, "resume")
    do(s, "resume")
    clock.t += 1000
    assert left(s) == 0
    do(s, "add", seconds=60)                                             # more time after zero
    assert left(s) == 60
    do(s, "set", seconds=900)
    clock.t += 5
    do(s, "restart")
    assert left(s) == 900
    assert left(s, "break") == 300                                       # each screen has its own


def test_going_live_only_restarts_when_asked_to():
    clock = Clock()
    s = Screens(now=clock)
    do(s, "live")
    do(s, "save", auto=False)
    clock.t += 100
    s.dirty = False
    do(s, "live")
    assert left(s) == 500 and not s.dirty
    do(s, "live", "ending")                                              # no countdown on this one
    assert s.screens["ending"]["end"] is None


def test_counting_down_to_a_time():
    assert target("20:30", EIGHT) == EIGHT + 1800
    assert target("19:30", EIGHT) == EIGHT - 1800                        # late, not tomorrow
    assert datetime.fromtimestamp(target("9:05", EIGHT)).day == 27
    clock = Clock()
    s = Screens(now=clock)
    do(s, "until", time="20:30")
    clock.t += 600
    do(s, "live")
    assert left(s) == 1200                                               # not 30 minutes again
    do(s, "set", seconds=60)
    assert s.screens["starting"]["until"] == ""


@pytest.mark.parametrize("bad", [
    {"action": "restart", "screen": "intro"}, {"action": "explode"}, {"action": "until", "time": "25:00"},
    {"action": "until"}, {"action": "set", "seconds": 0}, {"action": "set", "seconds": "10"},
    {"action": "set", "seconds": float("nan")}, {"action": "add", "seconds": 10**9},
    {"action": "save", "title": " "}, {"action": "save", "line": "x" * 81}, {"action": "save", "timer": 1}])
def test_bad_commands_change_nothing(bad):
    s = Screens(now=Clock())
    before = s.to_dict()
    with pytest.raises(ValueError):
        s.command({"screen": "starting", **bad})
    assert s.to_dict() == before and not s.dirty


def test_a_restart_of_the_app_keeps_the_countdown():
    clock = Clock()
    s = Screens(now=clock)
    do(s, "save", title="  BACK   AT EIGHT ", line="tea.")
    do(s, "live")
    saved = json.loads(json.dumps(s.to_dict()))
    clock.t += 30
    again = Screens(saved, clock)
    assert left(again) == 570 and again.screens["starting"]["title"] == "BACK AT EIGHT"
    clock.t += 86400                                                     # the next stream starts afresh
    assert left(Screens(saved, clock)) == 600
    do(s, "until", time="19:00")                                         # nearly a day away, then paused
    do(s, "pause")
    assert left(Screens(s.to_dict(), clock)) == left(s) > 12 * 3600
    for broken in ([], {"starting": 3}, {"starting": {"seconds": "x", "until": "99:99", "end": "soon"}}):
        assert left(Screens(broken, clock)) == 600


def test_the_app_saves_and_shows_the_screens(make_app):  # noqa: F811
    live = make_app()
    live.handle("screen", {"screen": "break", "action": "set", "seconds": 120})
    live.step()
    shown = live.feed.state("live")["screens"]["break"]
    assert shown["seconds"] == 120 and shown["end"] and shown["label"] == "Be right back"
    assert json.loads(live.screens_path.read_text(encoding="utf-8"))["break"]["seconds"] == 120
    live.screens_path.write_text("{", encoding="utf-8")
    again = make_app()
    assert again.screens.screens["break"]["seconds"] == 300 and "countdowns" in again.notices[-1]


def test_screen_pages_are_served(make_app):  # noqa: F811
    server = start_server(make_app(), 0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for name in SCREENS:
            assert b'id="clock"' in urllib.request.urlopen(f"{base}/screen/{name}").read()
        assert urllib.request.urlopen(f"{base}/fonts/Michroma-Regular.woff2").read(4) == b"wOF2"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/screen/intro")
    finally:
        server.shutdown()
        server.server_close()


def test_each_screen_goes_into_its_own_obs_scene(make_app):  # noqa: F811
    live, asked = make_app(), []
    live.obs.add_sources = lambda *a: asked.append(a) or {"added": [], "hidden": []}
    live.handle("settings", {"obs": {"starting_scene": "Soon", "break_scene": "BRB"}})
    live.obs_sources({})
    assert [a[:2] for a in asked] == [("Soon", "starting"), ("BRB", "break")]
    assert [s["url"] for s in scene_sources("break")] == ["/screen/break", "/el/alerts"]
    switched = []
    live.obs.switch = switched.append
    live.handle("obs_scene", {"which": "starting_scene"})
    assert switched == ["Soon"]


def test_the_page_goes_under_the_camera_and_hides_the_old_file():
    obs = FakeObs()
    obs.inputs["Cam"] = ("dshow_input", "")
    obs.inputs["Old"] = ("browser_source", "file:///D:/Channel%20Assets/Be%20right%20back.html")
    obs.items["BRB"] = [obs._item(5, "Old"), obs._item(6, "Cam")]
    sw, _ = switcher(obs)
    try:
        done = sw.add_sources("BRB", "break", "http://localhost:8765")
        assert done == {"added": ["Screen: be right back", "Overlay: alerts"], "hidden": ["Old"]}
        assert obs.names("BRB") == ["Screen: be right back", "Old", "Cam", "Overlay: alerts"]
        assert [i["sceneItemEnabled"] for i in obs.items["BRB"]] == [True, False, True, True]
    finally:
        sw.stop()
        obs.close()


def test_old_files_are_known_either_way_obs_has_them():
    assert old_file({"is_local_file": True, "local_file": "D:/Channel Assets/Starting soon.html"})
    assert old_file({"url": "file:///D:/x/starting-soon-timer.html"})
    assert not old_file({"url": "http://localhost:8765/screen/break"}) and not old_file({})
    assert not old_file({"is_local_file": False, "local_file": f"D:/{OLD_FILES[0]}", "url": "https://x.test"})


def test_back_to_the_game_from_a_screen(make_app):  # noqa: F811
    live, switched = make_app(), []
    live.obs.switch = switched.append
    with pytest.raises(ValueError, match="Warships scenes"):
        live.handle("obs_scene", {"which": "game"})
    live.handle("settings", {"obs": {"battle_scene": "Ships", "between_scene": "Port",
                                    "wot_battle_scene": "Tanks", "wot_between_scene": "Garage"}})
    for title, between, battle in (("wows", "Port", "Ships"), ("wot", "Garage", "Tanks")):
        live.handle("title", {"title": title})
        assert live.title_id == title
        live.handle("obs_scene", {"which": "game"})
        live.handle("battle_start", {})
        live.handle("obs_scene", {"which": "game"})
        assert switched[-2:] == [between, battle]
        live.handle("battle_cancel", {})


@pytest.mark.parametrize("title", ["wows", "wot"])
def test_a_screen_stays_up_until_switched_back(app, title):  # noqa: F811
    app.handle("settings", {"obs": {"break_scene": "BRB"}})
    app.handle("title", {"title": title})
    app.handle("battle_start", {})
    show(app, "BRB")
    app.obs.switched.clear()
    app.handle("battle_end", {})
    app.handle("result", {"outcome": "win"})
    app.handle("battle_start", {})
    assert app.obs.switched == [] and app.title_id == title
    app.handle("obs_scene", {"which": "game"})
    battle, between = (("WOWS Stream", "WOWS Stream Port") if title == "wows"
                       else ("WOT Stream", "WOT Stream Garage"))
    assert app.obs.switched == [battle]
    show(app, battle)
    app.handle("battle_end", {})                                         # automatic again
    assert app.obs.switched == [battle, between]


def test_a_scene_that_is_also_a_game_scene_never_holds(app):  # noqa: F811
    app.handle("settings", {"obs": {"break_scene": "WOWS Stream Port", "wot_battle_scene": "",
                                    "wot_between_scene": ""}})
    assert app._screen_scenes() == set() and app._scene_address() is None
    app.handle("settings", {"obs": {"break_scene": "BRB"}})              # one game's scenes are enough
    assert app._scene_address()
