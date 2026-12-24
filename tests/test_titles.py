"""Warships / Tanks: one app, one game each, and the OBS scene that picks between them."""

from __future__ import annotations

import json
import time

import pytest

from live.archive import archived
from live.games import GameWatcher, open_titles, title_to_pick
from live.scenes import OWN_SECONDS, SETTLE, SceneFollower, SceneWatcher
from live.titles import DEFAULT_TITLE, SCENE_KEYS, TITLES, scene_for, scene_roles
from tests.test_live import FakeObsSwitcher, drive, make_app, play, profile  # noqa: F401 - fixtures
from tests.test_obs import PASSWORD, FakeObs
from tests.test_replay_results import header

SCENES = {"battle_scene": "WOWS Stream", "between_scene": "WOWS Stream Port",
          "wot_battle_scene": "WOT Stream", "wot_between_scene": "WOT Stream Garage"}


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def app(make_app):  # noqa: F811
    app = make_app()
    app.obs = FakeObsSwitcher()
    app.follower = SceneFollower(Clock())
    drive(app, "settings", {"obs": {"enabled": True, **SCENES}})
    show(app, "WOWS Stream Port")
    return app


def show(app, scene, seconds=SETTLE):
    """OBS is on this scene, and stays there."""
    for wait in (0, seconds):
        app.follower.clock.now += wait
        app.calls.put(("obs_live_scene", {"scene": scene}))
        app.step()


# ---- the follower ------------------------------------------------------------------------------

def test_a_scene_counts_once_after_it_settles():
    f = SceneFollower(clock := Clock())
    assert f.see("A") is None
    clock.now += SETTLE - 0.1
    assert f.see("A") is None
    clock.now += 0.1
    assert f.see("A") == "A" and f.see("A") is None
    f.see("B")                                       # passing through B
    clock.now += SETTLE / 2
    assert f.see("A") is None
    clock.now += SETTLE / 2
    assert f.see("A") is None and f.see(None) is None


def test_the_apps_own_switch_never_counts_but_a_later_one_by_hand_does():
    f = SceneFollower(clock := Clock())
    f.switching("B")
    f.see("B")
    clock.now += SETTLE
    assert f.see("B") is None
    f.switching("C")                                 # never arrived; Jack goes there much later
    clock.now += OWN_SECONDS + 1
    f.see("C")
    clock.now += SETTLE
    assert f.see("C") == "C"


class LiveObs(FakeObs):
    def _request(self, kind, rq):
        if kind == "GetCurrentProgramScene":
            return True, {"currentProgramSceneName": self.current}
        return super()._request(kind, rq)


def test_the_watcher_reads_the_live_scene_and_changes_nothing():
    obs, seen = LiveObs(), []
    watcher = SceneWatcher(lambda: ("127.0.0.1", obs.port), PASSWORD, seen.append)
    watcher.start()
    deadline = time.monotonic() + 10
    while "Port" not in seen and time.monotonic() < deadline:
        time.sleep(0.02)
    obs.current = "Battle"
    while "Battle" not in seen and time.monotonic() < deadline:
        time.sleep(0.02)
    watcher.stop()
    watcher.join(5)
    obs.server.shutdown()
    assert seen[0] == "Port" and seen[-1] == "Battle" and obs.switched == [] and not watcher.is_alive()


def test_a_scene_both_games_use_says_nothing_about_the_game():
    roles = scene_roles({**SCENES, "wot_battle_scene": "WOWS Stream"})
    assert roles["WOWS Stream"] == (None, "battle") and roles["WOT Stream Garage"] == ("wot", "between")
    assert scene_for({**dict.fromkeys(SCENE_KEYS, ""), "battle_scene": "B"}, TITLES["wot"], "battle") == "B"


# ---- the switch --------------------------------------------------------------------------------

def test_warships_is_the_default_and_old_saves_belong_to_it(make_app, tmp_path):  # noqa: F811
    app = make_app()
    play(app)
    state = app.state()
    assert state["title"] == "wows" and state["words"]["vehicle"] == "ship" and all(state["can"].values())
    app.shutdown()
    path = tmp_path / "live" / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["game"]["title"]                        # saved before the switch existed
    path.write_text(json.dumps(data), encoding="utf-8")
    again = make_app()
    assert again.state()["title"] == "wows" and len(again.state()["battles"]) == 1


def test_each_game_keeps_its_own_session_and_the_choice_survives_a_restart(make_app):  # noqa: F811
    app = make_app()
    play(app)
    drive(app, "title", {"title": "wot"})
    state = app.state()
    assert state["battles"] == [] and state["title"] == "wot" and state["game"].endswith("-wot")
    assert state["ships"]["rule"] == "pick" and [r["value"] for r in state["ship_rules"]] == ["pick"]
    drive(app, "battle_start")
    drive(app, "battle_end")
    drive(app, "result", {"outcome": "loss", "ship_name": "T 25"})
    drive(app, "settings", {"sounds": False})        # saving other settings keeps the choice
    app.shutdown()
    app = make_app()
    assert app.state()["title"] == "wot" and app.state()["battles"][0]["ship"] == {"name": "T 25"}
    drive(app, "title", {"title": "wows"})
    assert [b["outcome"] for b in app.state()["battles"]] == ["win"]
    with pytest.raises(ValueError):
        drive(app, "title", {"title": "war_thunder"})
    with pytest.raises(ValueError):
        drive(app, "settings", {"title": "wot"})


def test_an_unplayed_game_starts_when_jack_comes_to_it(make_app):  # noqa: F811
    app = make_app()
    app.sessions["wot"].game.update(id="20200101-000000-wot", started="2020-01-01T00:00:00+00:00")
    drive(app, "title", {"title": "wot"})
    assert not app.state()["game"].startswith("2020") and not app.state()["started"].startswith("2020")


def test_history_and_last_stream_keep_the_games_apart(make_app):  # noqa: F811
    app = make_app()
    play(app)
    drive(app, "end_game")
    assert app.last_stream()["played"] == 1
    drive(app, "title", {"title": "wot"})
    assert app.last_stream() is None
    play(app, outcome="loss")
    drive(app, "end_game")
    assert app.last_stream()["wins"] == 0
    assert sorted(g["title"] for g in app.store.history()) == ["wot", "wows"]
    drive(app, "title", {"title": "wows"})
    assert app.last_stream()["wins"] == 1
    tanks = next(g for g in app.store.history() if g["title"] == "wot")
    assert all(e["data"].get("game", "-wot").endswith("-wot") for e in archived(tanks))


def test_a_change_mid_battle_waits_for_the_result(make_app):  # noqa: F811
    app = make_app()
    drive(app, "battle_start")
    assert drive(app, "title", {"title": "wot"}) == {"title": "wows", "pending": True}
    drive(app, "battle_end")
    assert app.state()["title"] == "wows" and app.state()["pending_title"] == "wot"
    drive(app, "result", {"outcome": "win"})
    app.step()
    assert app.state()["title"] == "wot" and app.state()["pending_title"] is None
    assert len(app.sessions["wows"].battles) == 1
    drive(app, "battle_start")                       # choosing the current game again takes it back
    drive(app, "title", {"title": "wows"})
    drive(app, "title", {"title": "wot"})
    drive(app, "battle_cancel")
    app.step()
    assert app.state()["title"] == "wot"


# ---- OBS scenes --------------------------------------------------------------------------------

def test_the_scene_picks_the_game(app):
    show(app, "WOT Stream Garage", SETTLE / 2)
    assert app.title_id == "wows"                    # a wrong click doesn't count
    show(app, "WOWS Stream Port")
    assert app.title_id == "wows"
    show(app, "WOT Stream Garage")
    assert app.title_id == "wot" and app.obs.switched == []      # Jack is where he wants to be
    show(app, "Break")
    assert app.title_id == "wot"
    drive(app, "battle_start")
    drive(app, "battle_end")
    assert app.obs.switched == ["WOT Stream", "WOT Stream Garage"]
    drive(app, "battle_cancel")
    show(app, "WOWS Stream Port")
    assert app.title_id == "wows"


def test_the_dashboard_moves_obs_and_isnt_undone_by_the_old_scene(app):
    show(app, "WOWS Stream", 0)                      # just arrived, not settled
    drive(app, "title", {"title": "wot"})
    assert app.obs.switched == ["WOT Stream Garage"]
    show(app, "WOWS Stream")                         # OBS hasn't moved yet
    assert app.title_id == "wot"
    show(app, "WOT Stream Garage")
    assert app.title_id == "wot"


def test_going_to_the_other_game_mid_battle_isnt_dragged_back(app):
    drive(app, "battle_start")
    show(app, "WOWS Stream")
    show(app, "WOT Stream Garage")
    assert app.state()["pending_title"] == "wot"
    drive(app, "battle_end")
    assert app.obs.switched == ["WOWS Stream"]       # no switch to the port
    drive(app, "result", {"outcome": "win"})
    app.step()
    assert app.title_id == "wot" and app.obs.switched == ["WOWS Stream"]
    show(app, "WOWS Stream Port")
    drive(app, "battle_start")
    show(app, "WOT Stream")
    show(app, "WOWS Stream")                         # changed his mind
    assert app.state()["pending_title"] is None


def test_scenes_only_decide_when_they_can_tell_the_games_apart(app):
    assert app._scene_address() == ("localhost", 4455)
    drive(app, "settings", {"obs": {"wot_battle_scene": "", "wot_between_scene": ""}})
    assert app._scene_address() is None
    drive(app, "title", {"title": "wot"})            # Tanks borrows the Warships scenes until it has its own
    show(app, "WOWS Stream")
    assert app.title_id == "wot" and app.obs.switched == ["WOWS Stream Port"]
    drive(app, "settings", {"obs": {**SCENES, "enabled": False}})
    assert app._scene_address() is None


# ---- the game that's open ----------------------------------------------------------------------

def opened(app, *titles):
    app.calls.put(("open_games", {"titles": titles}))
    app.step()


def test_the_open_game_is_picked_when_it_opens_or_closes():
    none, ships, tanks, both = (frozenset(x) for x in ((), ("wows",), ("wot",), ("wows", "wot")))
    for before, now, pick in ((none, tanks, "wot"), (none, ships, "wows"), (ships, both, "wot"),
                              (both, ships, "wows"), (none, both, None), (tanks, none, None),
                              (tanks, tanks, None), (ships, tanks, "wot")):
        assert title_to_pick(before, now) == pick
    assert open_titles({"worldoftanks.exe", "obs64.exe"}) == tanks
    assert open_titles({"wgc.exe", "worldofwarships64.exe"}) == ships


def test_the_watcher_only_speaks_up_on_a_change():
    said, programs = [], [{"a.exe"}, {"worldoftanks.exe"}, {"worldoftanks.exe"}, OSError(), set()]

    def running():
        got = programs.pop(0)
        if isinstance(got, OSError):
            raise got
        return got
    w = GameWatcher(said.append, running)
    for _ in range(5):
        w.tick()
    assert said == [{"wot"}, set()]


def test_opening_a_game_picks_it_and_leaves_the_other_games_scene(app):
    opened(app, "wot")
    assert app.title_id == "wot" and app.obs.switched == ["WOT Stream Garage"]
    show(app, "WOT Stream Garage")
    show(app, "Break")
    opened(app, "wot", "wows")
    assert app.title_id == "wows" and app.obs.switched == ["WOT Stream Garage"]        # Break stays up


def test_a_scene_or_the_dashboard_still_wins_afterwards(app):
    opened(app, "wot")
    show(app, "WOWS Stream Port")
    show(app, "WOT Stream Garage")
    show(app, "WOWS Stream Port")
    assert app.title_id == "wows"
    drive(app, "title", {"title": "wot"})
    opened(app, "wot")                               # nothing opened or closed
    drive(app, "title", {"title": "wows"})
    opened(app, "wot")
    assert app.title_id == "wows"


def test_opening_the_other_game_waits_for_the_battle(app):
    drive(app, "battle_start")
    opened(app, "wot")
    assert app.title_id == "wows" and app.state()["pending_title"] == "wot"
    drive(app, "battle_end")
    drive(app, "result", {"outcome": "win"})
    app.step()
    assert app.title_id == "wot"


def test_the_open_game_beats_the_scene_left_up_from_last_time(make_app):  # noqa: F811
    app = make_app()
    app.obs = FakeObsSwitcher()
    app.follower = SceneFollower(Clock())
    drive(app, "settings", {"obs": {"enabled": True, **SCENES}})
    opened(app, "wot")
    show(app, "WOWS Stream Port")
    assert app.title_id == "wot" and app.obs.switched == ["WOT Stream Garage"]
    show(app, "WOT Stream Garage")
    show(app, "WOWS Stream Port")                    # now it's Jack's own choice
    assert app.title_id == "wows"


def test_sources_go_into_every_picked_scene_once(app):
    asked = []

    def add(scene, which, base, title):
        asked.append((scene, which, title))
        return {"added": [], "hidden": []}
    app.obs.add_sources = add
    app.obs_sources({})
    assert asked == [("WOWS Stream", "battle", "wows"), ("WOWS Stream Port", "between", "wows"),
                     ("WOT Stream", "battle", "wot"), ("WOT Stream Garage", "between", "wot")]
    drive(app, "settings", {"obs": {**dict.fromkeys(SCENE_KEYS, ""), "battle_scene": "One",
                                    "between_scene": "One", "wot_battle_scene": "One"}})
    asked.clear()
    app.obs_sources({})
    assert asked == [("One", "battle", "wows"), ("One", "between", "wows")]


# ---- what Tanks doesn't have yet ---------------------------------------------------------------

def test_warships_replays_are_not_counted_in_tanks(app):
    from live.replays.header import clean
    app._read_results = lambda *a: None
    first = {**clean(header()), "replay_file": "first.wowsreplay", "replay_path": "x"}
    play(app)                                        # started by hand: its replay is still to come
    drive(app, "title", {"title": "wot"})
    for kind in ("start", "end", "replay"):
        app.calls.put((f"replay_{kind}", {**first, "replay_file": "other.wowsreplay"}))
    app.step()
    assert app.session.phase == "intermission" and app.session.battles == []
    assert app.sessions[DEFAULT_TITLE].phase == "intermission"
    assert app.sessions[DEFAULT_TITLE].battles[0].get("replay_file") is None    # not that battle's
    assert "not counted" in app.state()["replays"]["note"] and app.state()["replay_stats"] is None


def test_a_late_warships_replay_still_finds_its_battle(app):
    from live.replays.header import clean
    app._read_results = lambda *a: None
    play(app)
    drive(app, "title", {"title": "wot"})
    app.calls.put(("replay_replay", {**clean(header()), "replay_file": "late.wowsreplay"}))
    app.calls.put(("replay_results", {"replay_file": "late.wowsreplay", "results": {"damage": 5}}))
    app.step()
    battle = app.sessions["wows"].battles[0]
    assert battle["replay_file"] == "late.wowsreplay" and battle["replay"]["damage"] == 5


def test_chaos_and_the_spin_are_off_in_tanks(make_app):  # noqa: F811
    app = make_app()
    app.chaos_command("start")
    app.step()
    assert app.ctrl.run_state == "running"
    app.feed.set_state("selector", {"locked": {"name": "Yamato"}})
    drive(app, "title", {"title": "wot"})
    app.step()
    assert app.ctrl.run_state == "killed" and not app.engine.active
    app.on_hotkey("session")                         # the chaos start hotkey
    app.step()
    assert app.ctrl.run_state == "killed"
    app.chaos_command("kill")                        # always works
    for refused in (lambda: app.chaos_command("start"), lambda: app.selector_command("spin", {}),
                    lambda: drive(app, "ship_spin")):
        with pytest.raises(ValueError):
            refused()
    drive(app, "battle_start")
    assert app.state()["current"]["ship"] is None
