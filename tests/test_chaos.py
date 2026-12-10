"""Chaos engine tests: fake clock + seeded RNG, no real input hooks or windows."""

from __future__ import annotations

import json
import random
import tomllib
from datetime import datetime, timedelta, timezone

import pytest

from chaos.config import (
    ProfileError,
    load_calibration,
    load_profile,
    parse_profile,
    resolve_regions,
    save_calibration,
)
from chaos.engine import Engine
from chaos.eventlog import EventLog
from chaos.inputs import InputFilter
from chaos.keys import parse_hotkey, parse_keys
from chaos.triggers import RandomTimer, Wheel

VK_S, VK_R, VK_F12, VK_F9 = 0x53, 0x52, 0x7B, 0x78
VK_LCTRL, VK_LALT, VK_LSHIFT = 0xA2, 0xA4, 0xA0


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


@pytest.fixture
def profile():
    return load_profile("wows")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(profile, clock):
    eng = Engine(profile, clock=clock, rng=random.Random(42))
    eng.events = []
    eng.add_listener(eng.events.append)
    return eng


def types(engine):
    return [e["type"] for e in engine.events]


# ---- profile --------------------------------------------------------------------------------

def test_wows_profile_effects(profile):
    assert set(profile.effects) == {
        "no_brakes", "cruise_control", "right_turns_only", "left_turns_only", "no_zoom", "ammo_lock",
        "no_torpedoes", "no_target_lock", "no_free_cam", "hold_fire", "no_consumables", "no_minimap",
        "no_crosshair", "tunnel_vision", "letterbox", "half_blind", "no_scoreboard", "no_hud", "blackouts"}
    fx = profile.effects
    assert fx["no_zoom"].keys == parse_keys(["shift"]) and fx["no_zoom"].mouse == {"wheel"}
    assert fx["no_consumables"].keys == {ord(c) for c in "RTYUI"}
    assert fx["no_brakes"].name == "NO BRAKES" and fx["no_brakes"].keys == {ord("S")}
    assert fx["right_turns_only"].keys == {ord("A"), ord("Q")}
    assert fx["hold_fire"].mouse == {"left"} and fx["hold_fire"].duration <= 15
    assert fx["half_blind"].regions == ("left_half", "right_half")
    assert set(fx["blackouts"].gags) == {"standby", "buffering", "blink", "splash"}


def test_minimap_cover_also_blocks_the_map_and_resize_keys(profile):
    keys = profile.effects["no_minimap"].keys
    assert ord("M") in keys and 0xBB in keys and 0xBD in keys and 0x6B in keys and 0x6D in keys


def test_exclusions_are_symmetric(profile):
    assert "left_turns_only" in profile.effects["right_turns_only"].excludes
    assert "right_turns_only" in profile.effects["left_turns_only"].excludes
    assert "no_brakes" in profile.effects["cruise_control"].excludes
    assert profile.hotkeys["kill"] == parse_hotkey("ctrl+alt+f12")
    assert "worldofwarships64.exe" in profile.processes


def _raw():
    from chaos.config import PROFILE_DIR
    return tomllib.loads((PROFILE_DIR / "wows.toml").read_text())


def test_profile_rejects_blocking_a_kill_switch_key():
    raw = _raw()
    raw["effects"]["no_brakes"]["keys"] = ["ctrl"]
    with pytest.raises(ProfileError, match="kill"):
        parse_profile(raw)


def test_profile_caps_durations_and_validates_regions():
    raw = _raw()
    raw["effects"]["no_brakes"]["duration"] = 9999
    assert parse_profile(raw).effects["no_brakes"].duration == 300
    raw["effects"]["no_minimap"]["region"] = "nowhere"
    with pytest.raises(ProfileError, match="region"):
        parse_profile(raw)


def test_hotkey_parsing():
    hk = parse_hotkey("Ctrl+Alt+F12")
    assert hk.key == VK_F12 and hk.modifiers == {"ctrl", "alt"}
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+alt")
    with pytest.raises(ValueError):
        parse_hotkey("hyper+x")


def test_regions_fraction_defaults_and_calibration_override(profile, tmp_path):
    regions = resolve_regions(profile, 1920, 1080)
    assert regions["fullscreen"] == (0, 0, 1920, 1080)
    path = tmp_path / "regions.json"
    save_calibration("minimap", (1500, 700, 400, 380), path)
    regions = resolve_regions(profile, 1920, 1080, load_calibration(path))
    assert regions["minimap"] == (1500, 700, 400, 380)


# ---- engine ---------------------------------------------------------------------------------

def test_effect_auto_expires(engine, clock):
    engine.activate("no_brakes", "test")
    assert "no_brakes" in engine.active
    clock.advance(engine.effects["no_brakes"].duration - 0.1)
    engine.tick()
    assert "no_brakes" in engine.active
    clock.advance(0.2)
    engine.tick()
    assert "no_brakes" not in engine.active
    assert engine.events[-1]["type"] == "effect_end" and engine.events[-1]["reason"] == "expired"


def test_stacking_limit_duplicates_and_cooldown(engine, clock):
    assert engine.activate("no_brakes", "t")
    assert engine.activate("no_brakes", "t") is None            # already active
    assert engine.activate("no_zoom", "t")
    assert engine.activate("no_minimap", "t") is None            # max_concurrent = 2
    engine.end("no_brakes", "manual")
    assert engine.activate("no_brakes", "t") is None            # cooling down
    clock.advance(engine.effects["no_brakes"].cooldown + 1)
    engine.tick()
    assert engine.activate("no_brakes", "t")
    reasons = [e["reason"] for e in engine.events if e["type"] == "effect_skipped"]
    assert reasons == ["already active", "too many active effects", "cooling down"]


def test_kill_switch_clears_everything(engine):
    engine.activate("no_brakes", "t")
    engine.activate("no_minimap", "t")
    cleared = engine.kill()
    assert engine.active == {}
    assert sorted(cleared) == ["no_brakes", "no_minimap"]
    assert engine.block_sets() == (frozenset(), frozenset())
    assert engine.events[-1]["type"] == "kill_switch"


def test_block_sets_and_masks(engine, clock):
    engine.activate("no_zoom", "t")
    engine.activate("no_minimap", "t")
    keys, mouse = engine.block_sets()
    assert keys == parse_keys(["shift", "m", "=", "-", "numplus", "numminus"]) and mouse == {"wheel"}
    assert engine.visible_masks() == ["minimap"]
    assert engine.mask_styles() == {"minimap": "solid"}


def test_enforcing_needs_focus_and_no_dry_run(engine):
    assert not engine.enforcing
    engine.focused = True
    assert engine.enforcing
    engine.dry_run = True
    assert not engine.enforcing


def test_blackout_pulses_are_three_seconds_within_the_effect(engine, clock):
    active = engine.activate("blackouts", "t")
    assert active.pulses
    for a, b, gag in active.pulses:
        assert active.started <= a < b <= active.ends
        assert b - a <= 3.0 + 1e-9
        assert gag in {"standby", "buffering", "blink", "splash"}
    gags = [g for _, _, g in active.pulses]
    assert all(x != y for x, y in zip(gags, gags[1:], strict=False))     # never the same gag twice in a row
    first_start, first_end, first_gag = active.pulses[0]
    clock.t = first_start + 0.5
    assert engine.visible_masks() == ["fullscreen"]
    assert engine.mask_styles() == {"fullscreen": first_gag}
    clock.t = first_end + 0.01
    assert engine.visible_masks() == []


def test_snapshot_shape(engine, clock):
    engine.activate("no_brakes", "wheel")
    clock.advance(10)
    snap = engine.snapshot()
    assert snap["active"][0]["remaining"] == pytest.approx(engine.effects["no_brakes"].duration - 10)
    assert snap["active"][0]["source"] == "wheel"


# ---- triggers -------------------------------------------------------------------------------

def test_timer_fires_only_when_focused(profile, clock):
    from dataclasses import replace as _replace
    engine = Engine(_replace(profile, rolls_when_unfocused=False), clock=clock, rng=random.Random(42))
    engine.events = []
    engine.add_listener(engine.events.append)
    timer = RandomTimer(engine, 90, 240)
    assert 90 <= timer.remaining() <= 240
    clock.advance(241)
    timer.tick()
    assert engine.active == {}                    # not focused: waits
    engine.focused = True
    timer.tick()
    assert len(engine.active) == 1
    assert next(e for e in engine.events if e["type"] == "trigger")["source"] == "timer"
    assert 90 <= timer.remaining() <= 240


def test_timer_retries_when_nothing_eligible(engine, clock):
    engine.focused = True
    engine.activate("no_brakes", "t")
    engine.activate("no_zoom", "t")                # at max_concurrent
    timer = RandomTimer(engine, 90, 240)
    clock.advance(241)
    timer.tick()
    assert timer.remaining() == pytest.approx(10)


def test_timer_disabled_never_fires(engine, clock):
    engine.focused = True
    timer = RandomTimer(engine, 90, 240, enabled=False)
    clock.advance(1000)
    timer.tick()
    assert engine.active == {}
    assert timer.remaining() is None


def test_wheel_spins_then_applies_result(engine, clock):
    wheel = Wheel(engine, spin_seconds=4)
    result = wheel.spin()
    start = engine.events[-1]
    assert start["type"] == "spin_start" and start["options"][start["result_index"]]["id"] == result
    assert wheel.spin() is None                    # one spin at a time
    clock.advance(3.9)
    wheel.tick()
    assert engine.active == {}
    clock.advance(0.2)
    wheel.tick()
    assert result in engine.active and engine.active[result].source == "wheel_hotkey"
    assert "spin_result" in types(engine)


def test_wheel_cancel_on_kill(engine, clock):
    wheel = Wheel(engine, spin_seconds=4)
    wheel.spin()
    wheel.cancel()
    clock.advance(5)
    wheel.tick()
    assert engine.active == {}


def test_wheel_weights_respected(profile, clock):
    eng = Engine(profile, clock=clock, rng=random.Random(1))
    counts: dict[str, int] = {}
    for _ in range(3000):
        e = eng.pick()
        counts[e.id] = counts.get(e.id, 0) + 1
    assert counts["blackouts"] < counts["no_brakes"]


# ---- input filter (hook decisions) ------------------------------------------------------------

@pytest.fixture
def filt(profile, clock):
    fired: list[str] = []
    f = InputFilter(profile.hotkeys, fired.append, clock=clock)
    f.fired = fired
    return f


def test_filter_blocks_only_when_enabled(filt):
    filt.publish(frozenset({VK_S}), frozenset(), enabled=False)
    assert filt.on_key(VK_S, True) is False
    assert filt.on_key(VK_S, False) is False
    filt.publish(frozenset({VK_S}), frozenset(), enabled=True)
    assert filt.on_key(VK_S, True) is True
    assert filt.on_key(VK_S, False) is True        # its key-up is swallowed too
    assert filt.on_key(VK_R, True) is False


def test_filter_never_leaves_a_stuck_key(filt):
    assert filt.on_key(VK_S, True) is False        # S held before the effect starts
    filt.publish(frozenset({VK_S}), frozenset(), enabled=True)
    assert filt.on_key(VK_S, True) is True         # auto-repeat blocked
    assert filt.on_key(VK_S, False) is False       # but the release reaches the game


def test_filter_watchdog_lapses_if_main_loop_stalls(filt, clock):
    filt.publish(frozenset({VK_S}), frozenset({"wheel"}), enabled=True)
    assert filt.on_mouse("wheel", None) is True
    clock.advance(1.5)                              # main loop stopped refreshing
    assert filt.on_mouse("wheel", None) is False
    assert filt.on_key(VK_S, True) is False


def test_kill_switch_detected_and_clears_instantly(filt):
    filt.publish(frozenset({VK_S}), frozenset({"wheel"}), enabled=True)
    filt.on_key(VK_LCTRL, True)
    filt.on_key(VK_LALT, True)
    assert filt.on_key(VK_F12, True) is True        # kept away from the game
    assert filt.fired == ["kill"]
    assert filt.on_key(VK_S, True) is False         # unblocked before the main loop reacts
    assert filt.on_mouse("wheel", None) is False


def test_kill_switch_works_even_while_shift_is_blocked(filt):
    filt.publish(frozenset({VK_LSHIFT, 0x10, 0xA1}), frozenset(), enabled=True)
    filt.on_key(VK_LCTRL, True)
    filt.on_key(VK_LALT, True)
    filt.on_key(VK_F12, True)
    assert filt.fired == ["kill"]


def test_hotkeys_need_exact_modifiers_and_ignore_injected(filt):
    assert filt.on_key(VK_F9, True) is False        # F9 alone is just F9
    filt.on_key(VK_LCTRL, True)
    filt.on_key(VK_LALT, True)
    filt.on_key(VK_F9, True, injected=True)
    assert filt.fired == []
    filt.on_key(VK_F9, True)
    assert filt.fired == ["spin"]


def test_mouse_buttons(filt):
    filt.publish(frozenset(), frozenset({"right"}), enabled=True)
    assert filt.on_mouse("right", True) is True
    assert filt.on_mouse("right", False) is True
    assert filt.on_mouse("left", True) is False


# ---- event log ------------------------------------------------------------------------------

def test_event_log_jsonl(tmp_path, clock):
    tz = timezone(timedelta(hours=8))
    log = EventLog(tmp_path / "e.jsonl", clock=clock, now=lambda: datetime(2026, 12, 5, 20, 0, tzinfo=tz))
    clock.advance(12.3456)
    log({"type": "effect_start", "effect": "no_zoom"})
    log.close()
    rec = json.loads((tmp_path / "e.jsonl").read_text().strip())
    assert rec == {"ts": "2026-12-05T20:00:00.000+08:00", "t": 12.346, "type": "effect_start",
                   "effect": "no_zoom"}


def test_broken_listener_does_not_break_engine(engine):
    def boom(_event):
        raise RuntimeError("nope")
    engine.add_listener(boom)
    engine.activate("no_brakes", "t")
    assert engine.kill() == ["no_brakes"]


# ---- controller + server (no Windows) ---------------------------------------------------------

from chaos.controller import Controller  # noqa: E402
from chaos.server import OverlayHub, start_server  # noqa: E402


@pytest.fixture
def ctrl(engine, profile, clock):
    fg = {"name": "explorer.exe"}
    filt = InputFilter(profile.hotkeys, lambda n: None, clock=clock)
    c = Controller(engine, RandomTimer(engine, 90, 240), Wheel(engine, 4), filt,
                   lambda: fg["name"], resolve_regions(profile, 1920, 1080), (1920, 1080), start=True)
    c.fg, c.filt_ = fg, filt
    return c


def test_controller_pauses_enforcement_when_game_not_focused(ctrl, clock):
    ctrl.command("effect/no_brakes")
    ctrl.step()
    assert ctrl.filt_.on_key(VK_S, True) is False          # explorer focused: not enforced
    ctrl.fg["name"] = "worldofwarships64.exe"
    clock.advance(0.25)
    state = ctrl.step()
    assert state["focused"] is True
    assert ctrl.filt_.on_key(VK_S, True) is True
    focus_events = [e for e in ctrl.engine.events if e["type"] == "focus_change"]
    assert focus_events[-1] == {"type": "focus_change", "focused": True, "process": "worldofwarships64.exe"}


def test_controller_dry_run_never_blocks(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("dry-run")
    ctrl.command("effect/no_brakes")
    ctrl.step()
    assert ctrl.engine.dry_run and "no_brakes" in ctrl.engine.active
    assert ctrl.filt_.on_key(VK_S, True) is False


def test_controller_kill_cancels_spin_and_clears(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("effect/no_minimap")
    ctrl.command("spin")
    ctrl.step()
    assert ctrl.mask_labels() == {"minimap": ("NO MINIMAP", "solid", "vibes only.")}
    ctrl.command("kill")
    ctrl.step()
    clock.advance(5)
    state = ctrl.step()
    assert state["active"] == [] and not state["spinning"] and ctrl.mask_labels() == {}


def test_full_solo_session_with_timer_and_wheel(ctrl, clock):
    """An hour with zero chatters: timer + a wheel spin every ~10 minutes. Nothing outlives its cap."""
    ctrl.fg["name"] = "worldofwarships64.exe"
    for i in range(36000):                                   # 1 hour at 100 ms steps
        if i % 6000 == 0:
            ctrl.command("spin")
        clock.advance(0.1)
        state = ctrl.step()
        for a in ctrl.engine.active.values():
            assert a.ends - a.started <= ctrl.engine.profile.max_duration
        assert len(state["active"]) <= ctrl.engine.profile.max_concurrent
    spins = [e for e in ctrl.engine.events if e["type"] == "spin_start"]
    starts = [e for e in ctrl.engine.events if e["type"] == "effect_start"]
    assert sum(e["source"] == "wheel_hotkey" for e in spins) >= 5      # a hotkey press mid-roll is ignored
    assert sum(e["source"] == "timer" for e in spins) >= 10
    assert sum(e["source"] == "timer" for e in starts) >= 10           # the timer rolls the reel too
    assert all(e["type"] != "effect_end" or e["reason"] == "expired" for e in ctrl.engine.events)


def test_overlay_server_state_events_and_commands():
    import socket
    import urllib.error
    import urllib.request

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    hub, received = OverlayHub(), []
    server = start_server(hub, received.append, port)
    try:
        hub.set_state({"active": [], "focused": False})
        base = f"http://127.0.0.1:{port}"
        assert json.loads(urllib.request.urlopen(base + "/state").read()) == {"active": [], "focused": False}
        assert b"Chaos HUD" in urllib.request.urlopen(base + "/").read()
        assert b"<title>Chaos control</title>" in urllib.request.urlopen(base + "/control").read()
        font = urllib.request.urlopen(base + "/fonts/Anton-Regular.ttf")
        assert font.headers["Content-Type"] == "font/ttf" and len(font.read()) > 100_000
        with pytest.raises(urllib.error.HTTPError):           # only bundled font files are served
            urllib.request.urlopen(base + "/fonts/..%2F..%2Fserver.py")
        with pytest.raises(urllib.error.HTTPError):           # no X-Chaos header → refused
            urllib.request.urlopen(urllib.request.Request(base + "/api/kill", method="POST"))
        req = urllib.request.Request(base + "/api/kill", method="POST", headers={"X-Chaos": "1"})
        urllib.request.urlopen(req)
        assert received == ["kill"]

        resp = urllib.request.urlopen(base + "/events", timeout=5)
        first = b""
        while b"\n\n" not in first:
            first += resp.read1(4096)
        assert b"event: state" in first
        hub.publish_event({"type": "spin_start", "result_index": 0, "options": []})
        more = b""
        while b"spin_start" not in more:
            more += resp.read1(4096)
        resp.close()
    finally:
        server.shutdown()


# ---- new effects, exclusions, regions ---------------------------------------------------------

def test_exclusive_effects_never_overlap(engine):
    assert engine.activate("right_turns_only", "t")
    assert engine.activate("left_turns_only", "t") is None
    assert engine.events[-1]["reason"] == "conflicts with right_turns_only"
    assert "left_turns_only" not in {e.id for e in engine.eligible()}


def test_half_blind_picks_a_side(profile, clock):
    sides = set()
    for seed in range(20):
        eng = Engine(profile, clock=clock, rng=random.Random(seed))
        sides.add(eng.activate("half_blind", "t").region)
    assert sides == {"left_half", "right_half"}


def test_tunnel_and_letterbox_styles(engine):
    engine.activate("tunnel_vision", "t")
    engine.activate("letterbox", "t")
    assert engine.mask_styles() == {"tunnel": "tunnel", "letterbox": "letterbox"}


def test_pick_options_are_distinct_and_never_conflict(profile, clock):
    for seed in range(50):
        eng = Engine(profile, clock=clock, rng=random.Random(seed))
        opts = [o.id for o in eng.pick_options(3)]
        assert len(opts) == len(set(opts)) == 3
        assert not {"right_turns_only", "left_turns_only"} <= set(opts)


# ---- votes ------------------------------------------------------------------------------------

from chaos.chat import ChatMessage, auth_string, parse_chat  # noqa: E402
from chaos.vote import Vote  # noqa: E402


def _vote(profile, min_voters=3):
    fx = profile.effects
    return Vote([fx["no_zoom"], fx["hold_fire"], fx["letterbox"]], ends_at=0, min_voters=min_voters)


def test_ballot_parsing_and_one_vote_per_person(profile):
    v = _vote(profile)
    assert v.cast("twitch:1", "2") == 1
    assert v.cast("twitch:1", "!vote 3") == 2           # changing your mind replaces the vote
    assert v.cast("youtube:9", " #1 ") == 0
    assert v.cast("twitch:2", "4") is None              # only 3 options
    assert v.cast("twitch:3", "gg 2") is None            # not a ballot
    assert v.counts() == [1, 0, 1] and v.voters == 2


def test_vote_odds_are_proportional_once_enough_people_vote(profile):
    v = _vote(profile)
    for i in range(6):
        v.cast(f"u{i}", "1")
    for i in range(6, 10):
        v.cast(f"u{i}", "3")
    assert v.chat_decides and v.odds() == [0.6, 0.0, 0.4]
    wins = [v.decide(random.Random(s))[0] for s in range(2000)]
    assert 0.55 < wins.count(0) / 2000 < 0.65 and wins.count(1) == 0
    assert v.decide(random.Random(1))[1] == "chat"


def test_vote_below_threshold_falls_back_to_random(profile):
    v = _vote(profile)
    v.cast("a", "2")
    v.cast("b", "2")
    assert not v.chat_decides
    assert v.decide(random.Random(0))[1] == "random"
    weights = [o.weight for o in v.options]
    assert v.odds() == pytest.approx([w / sum(weights) for w in weights])


# ---- chat parsing + auth ----------------------------------------------------------------------

def test_parse_twitch_and_youtube_messages():
    tw = {"event": {"source": "Twitch", "type": "ChatMessage"},
          "data": {"text": "2", "user": {"id": "123", "login": "bob", "name": "Bob"}}}
    yt = {"event": {"source": "YouTube", "type": "Message"},
          "data": {"message": "!vote 1", "user": {"id": "UCx", "name": "Ann"}}}
    legacy = {"event": {"source": "Twitch", "type": "ChatMessage"},
              "data": {"message": {"userId": "77", "displayName": "Old", "message": "3"}}}
    assert parse_chat(tw) == ChatMessage("twitch", "123", "Bob", "2")
    assert parse_chat(yt) == ChatMessage("youtube", "UCx", "Ann", "!vote 1")
    assert parse_chat(legacy) == ChatMessage("twitch", "77", "Old", "3")
    assert parse_chat({"event": {"source": "OBS", "type": "SceneChanged"}, "data": {}}) is None


def test_auth_string_matches_documented_algorithm():
    import base64
    import hashlib
    secret = base64.b64encode(hashlib.sha256(b"pw" + b"salt").digest()).decode()
    expected = base64.b64encode(hashlib.sha256((secret + "chal").encode()).digest()).decode()
    assert auth_string("pw", "salt", "chal") == expected


# ---- chat mode in the controller --------------------------------------------------------------

def test_chat_mode_vote_steers_the_roll(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("mode")
    ctrl.command("spin")
    state = ctrl.step()
    assert state["mode"] == "chat" and state["vote"] and len(state["vote"]["options"]) == 3
    target = state["vote"]["options"][1]["id"]
    for i in range(5):
        ctrl.chat_message(ChatMessage("twitch", str(i), f"v{i}", "2"))
    state = ctrl.step()
    assert state["vote"]["counts"] == [0, 5, 0] and state["vote"]["odds"][1] == 1.0
    clock.advance(20.1)
    ctrl.step()
    end = next(e for e in ctrl.engine.events if e["type"] == "vote_end")
    assert end["decided_by"] == "chat" and end["result"] == target
    spin = next(e for e in ctrl.engine.events if e["type"] == "spin_start")
    assert spin["source"] == "chat_vote" and len(spin["options"]) == 3
    clock.advance(4.1)
    ctrl.step()
    assert target in ctrl.engine.active
    assert sum(e["type"] == "vote_cast" for e in ctrl.engine.events) == 5


def test_chat_mode_with_no_chatters_still_rolls(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("mode")
    ctrl.command("spin")
    ctrl.step()
    clock.advance(20.1)
    ctrl.step()
    clock.advance(4.1)
    ctrl.step()
    end = next(e for e in ctrl.engine.events if e["type"] == "vote_end")
    assert end["decided_by"] == "random" and end["voters"] == 0
    assert end["result"] in ctrl.engine.active


def test_kill_turns_chaos_off_until_start(ctrl, clock):
    ctrl.command("effect/no_minimap")
    ctrl.command("kill")
    state = ctrl.step()
    assert state["run_state"] == "killed" and state["active"] == [] and state["timer_remaining"] is None
    ctrl.command("spin")                                 # nothing rolls while killed
    clock.advance(5)
    assert ctrl.step()["active"] == []
    ctrl.command("pause")                                # pause does nothing while killed
    assert ctrl.step()["run_state"] == "killed"
    ctrl.command("start")
    state = ctrl.step()
    assert state["run_state"] == "running" and state["timer_remaining"] is not None


def test_kill_cancels_an_open_vote(ctrl, clock):
    ctrl.command("mode")
    ctrl.command("spin")
    ctrl.step()
    ctrl.command("kill")
    state = ctrl.step()
    assert state["vote"] is None and "vote_cancelled" in types(ctrl.engine)


def test_streamerbot_client_against_a_fake_server():
    """Hello with auth → Authenticate → Subscribe → chat events reach the callback."""
    import json as _json
    import socket
    import threading
    import time as _time

    from websockets.sync.server import serve

    from chaos.chat import StreamerBotClient

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    seen_requests = []

    def handler(ws):
        ws.send(_json.dumps({"request": "Hello", "info": {"name": "fake"},
                             "authentication": {"salt": "c2FsdA==", "challenge": "Y2hhbA=="}}))
        auth = _json.loads(ws.recv())
        seen_requests.append(auth)
        ok = auth["authentication"] == auth_string("secret", "c2FsdA==", "Y2hhbA==")
        ws.send(_json.dumps({"id": auth["id"], "status": "ok" if ok else "error"}))
        sub = _json.loads(ws.recv())
        seen_requests.append(sub)
        ws.send(_json.dumps({"id": sub["id"], "status": "ok", "events": sub["events"]}))
        ws.send(_json.dumps({"timeStamp": "x", "event": {"source": "Twitch", "type": "ChatMessage"},
                             "data": {"text": "1", "user": {"id": "42", "name": "Tess"}}}))
        try:
            while True:
                req = _json.loads(ws.recv(timeout=2))
                seen_requests.append(req)
                ws.send(_json.dumps({"id": req["id"], "status": "ok"}))
        except Exception:
            pass

    server = serve(handler, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    got, statuses = [], []
    client = StreamerBotClient(f"ws://127.0.0.1:{port}/", got.append, statuses.append, password="secret")
    client.start()
    try:
        deadline = _time.time() + 5
        while not got and _time.time() < deadline:
            _time.sleep(0.05)
        assert got == [ChatMessage("twitch", "42", "Tess", "1")]
        assert "connected" in statuses
        assert seen_requests[0]["request"] == "Authenticate"
        assert seen_requests[1]["events"] == {"Twitch": ["ChatMessage"], "YouTube": ["Message"]}
        assert client.can_post and client.post("CHAOS ROLL: NO BRAKES (60s). Throttle can only go up.")
        deadline = _time.time() + 3
        while len(seen_requests) < 4 and _time.time() < deadline:
            _time.sleep(0.05)
        sends = [r for r in seen_requests if r["request"] == "SendMessage"]
        assert [r["platform"] for r in sends] == ["twitch", "youtube"]
        assert sends[0]["message"].startswith("CHAOS ROLL: NO BRAKES") and sends[0]["bot"] is True
    finally:
        client.stop()
        server.shutdown()


def test_streamerbot_without_auth_reads_chat_but_never_posts():
    import json as _json
    import socket
    import threading
    import time as _time

    from websockets.sync.server import serve

    from chaos.chat import READ_ONLY, StreamerBotClient

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def handler(ws):
        ws.send(_json.dumps({"request": "Hello", "info": {"name": "fake"}}))    # no authentication
        sub = _json.loads(ws.recv())
        ws.send(_json.dumps({"id": sub["id"], "status": "ok"}))
        _time.sleep(1.5)

    server = serve(handler, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    statuses = []
    client = StreamerBotClient(f"ws://127.0.0.1:{port}/", lambda m: None, statuses.append)
    client.start()
    try:
        deadline = _time.time() + 5
        while READ_ONLY not in statuses and _time.time() < deadline:
            _time.sleep(0.05)
        assert READ_ONLY in statuses
        assert not client.can_post and client.post("hello") is False
    finally:
        client.stop()
        server.shutdown()


# ---- chat announcements -----------------------------------------------------------------------

from chaos.chat import roll_message, vote_message  # noqa: E402


def test_announcement_wording():
    assert roll_message("NO BRAKES", "Throttle can only go up, no slowing down", 60) == \
        "CHAOS ROLL: NO BRAKES (60s). Throttle can only go up, no slowing down."
    assert vote_message(["NO ZOOM", "HOLD FIRE", "LETTERBOX"], 20, 3) == (
        "CHAOS VOTE (20s): type 1 for NO ZOOM, 2 for HOLD FIRE or 3 for LETTERBOX. "
        "Needs 3+ voters, otherwise it's a random pick.")
    assert len(vote_message(["TECHNICAL DIFFICULTIES", "RIGHT TURNS ONLY", "NO CONSUMABLES"], 20, 3)) <= 200


def test_every_effect_has_a_plain_description(profile):
    for e in profile.effects.values():
        assert e.description and len(roll_message(e.name, e.description, e.duration)) <= 200


def test_rolled_effects_and_votes_are_posted(ctrl, clock):
    posted = []
    ctrl.post = posted.append
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("spin")
    ctrl.step()
    clock.advance(4.1)
    ctrl.step()
    assert len(posted) == 1 and posted[0].startswith("CHAOS ROLL: ")
    ctrl.command("effect/no_zoom")                       # manual fires from the control page aren't announced
    ctrl.step()
    assert len(posted) == 1
    ctrl.command("kill")                                 # free the two slots so a vote can open
    ctrl.command("start")                                # a kill turns chaos off until Start
    ctrl.command("mode")
    clock.advance(1)
    ctrl.command("spin")
    ctrl.step()
    assert posted[-1].startswith("CHAOS VOTE (20s): type 1 for ")


def test_nothing_is_posted_in_dry_run(ctrl, clock):
    posted = []
    ctrl.post = posted.append
    ctrl.command("dry-run")
    ctrl.command("spin")
    ctrl.step()
    clock.advance(4.1)
    ctrl.step()
    assert posted == [] and ctrl.engine.active


# ---- manual fires (control page) ----------------------------------------------------------------

def test_manual_fire_ignores_limit_and_cooldown(ctrl, clock):
    eng = ctrl.engine
    eng.activate("no_zoom", "t")
    eng.activate("no_hud", "t")                          # at max_concurrent
    ctrl.command("kill")                                  # puts both on cooldown
    ctrl.step()
    ctrl.command("effect/no_zoom")                        # cooling down, but manual
    ctrl.command("effect/no_minimap")
    ctrl.command("effect/letterbox")                      # a third one: over the limit, but manual
    ctrl.step()
    assert {"no_zoom", "no_minimap", "letterbox"} <= eng.active.keys()
    assert "effect_skipped" not in types(eng)


def test_manual_fire_restarts_and_replaces_conflicts(ctrl, clock):
    eng = ctrl.engine
    ctrl.command("effect/right_turns_only")
    ctrl.step()
    clock.advance(30)
    ctrl.command("effect/right_turns_only")               # restart: full duration again
    ctrl.command("effect/left_turns_only")                # replaces right turns
    ctrl.step()
    assert "left_turns_only" in eng.active and "right_turns_only" not in eng.active
    reasons = [e["reason"] for e in eng.events if e["type"] == "effect_end"]
    assert reasons == ["restarted", "replaced by left_turns_only"]


def test_rolls_still_respect_limits(engine):
    engine.activate("no_zoom", "t")
    engine.activate("no_hud", "t")
    assert engine.activate("letterbox", "timer") is None


def test_timer_keeps_rolling_when_tabbed_out_if_enabled(profile, clock):
    from dataclasses import replace as _replace
    assert profile.rolls_when_unfocused and profile.covers_when_unfocused     # the WoWS profile's choice
    eng = Engine(profile, clock=clock, rng=random.Random(2))
    timer = RandomTimer(eng, 90, 240)
    clock.advance(241)
    timer.tick()                                  # not focused, still fires
    assert len(eng.active) == 1
    strict = Engine(_replace(profile, rolls_when_unfocused=False), clock=clock, rng=random.Random(2))
    timer = RandomTimer(strict, 90, 240)
    clock.advance(241)
    timer.tick()
    assert strict.active == {}


def test_keys_are_never_blocked_while_tabbed_out(ctrl, clock):
    ctrl.command("effect/no_brakes")
    state = ctrl.step()                           # explorer.exe focused
    assert state["active"] and state["covers_when_unfocused"]
    assert ctrl.filt_.on_key(VK_S, True) is False



# ---- session controls + live settings ---------------------------------------------------------

def test_app_opens_killed_and_nothing_rolls_until_start(profile, clock):
    eng = Engine(profile, clock=clock, rng=random.Random(5))
    eng.events = []
    eng.add_listener(eng.events.append)
    filt = InputFilter(profile.hotkeys, lambda n: None)
    c = Controller(eng, RandomTimer(eng, 90, 240), Wheel(eng, 4), filt,
                   lambda: "worldofwarships64.exe", {}, (1920, 1080))
    assert c.step()["run_state"] == "killed"                # off and hidden until Start
    c.command("spin")
    clock.advance(300)
    state = c.step()
    assert state["active"] == [] and state["timer_remaining"] is None
    assert eng.events[-1]["reason"] == "not started: press Start"
    c.command("session")                                  # Ctrl+Alt+F7
    state = c.step()
    assert state["run_state"] == "running" and 90 <= state["timer_remaining"] <= 240


def test_pause_freezes_everything_and_resume_carries_on(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("effect/no_brakes")
    ctrl.step()
    clock.advance(10)
    before = ctrl.step()
    left = before["active"][0]["remaining"]
    timer_left = before["timer_remaining"]
    ctrl.command("pause")
    ctrl.step()
    assert ctrl.filt_.on_key(VK_S, True) is False        # not enforced while paused
    clock.advance(500)                                     # long break: would have expired
    paused = ctrl.step()
    assert paused["run_state"] == "paused"
    assert paused["active"][0]["remaining"] == pytest.approx(left, abs=0.1)
    assert paused["timer_remaining"] == pytest.approx(timer_left, abs=0.1)
    ctrl.command("effect/no_zoom")                         # can't fire while paused
    ctrl.command("pause")                                  # toggles back: resume
    resumed = ctrl.step()
    assert resumed["run_state"] == "running" and "no_zoom" not in ctrl.engine.active
    assert resumed["active"][0]["remaining"] == pytest.approx(left, abs=0.1)
    assert ctrl.filt_.on_key(VK_S, True) is True
    clock.advance(left + 0.1)
    assert ctrl.step()["active"] == []


def test_pause_freezes_an_open_vote(ctrl, clock):
    ctrl.command("mode")
    ctrl.command("spin")
    ctrl.step()
    clock.advance(10)
    ctrl.command("pause")
    ctrl.step()
    clock.advance(100)
    assert ctrl.step()["vote"]["remaining"] == pytest.approx(10, abs=0.1)
    ctrl.command("pause")
    ctrl.step()
    clock.advance(9.9)
    assert ctrl.step()["vote"] is not None
    clock.advance(0.2)
    assert ctrl.step()["vote"] is None


def test_stop_and_reset(ctrl, clock):
    ctrl.command("effect/no_brakes")
    ctrl.command("effect/no_zoom")
    ctrl.step()
    ctrl.command("reset")
    state = ctrl.step()
    assert state["active"] == [] and state["run_state"] == "running"
    assert ctrl.engine.cooldown_until == {}               # reset clears cooldowns, unlike the kill switch
    ctrl.command("effect/no_brakes")
    ctrl.command("stop")
    state = ctrl.step()
    assert state["active"] == [] and state["run_state"] == "stopped" and state["timer_remaining"] is None


def test_live_settings_validate_apply_and_persist(ctrl, clock, tmp_path):
    from chaos import settings as sm
    ctrl.settings_path = tmp_path / "settings.json"
    ctrl.update_settings({"timer": {"min_interval": 30, "max_interval": 45}, "spin_seconds": 2,
                          "max_concurrent": 3, "cooldown": 10, "chat": {"vote_seconds": 15, "min_voters": 2},
                          "effects": {"hold_fire": {"enabled": False},
                                      "no_zoom": {"duration": 20, "weight": 3}}})
    state = ctrl.step()
    eng = ctrl.engine
    assert eng.profile.max_concurrent == 3 and ctrl.wheel.spin_seconds == 2
    assert ctrl.timer.min_interval == 30 and state["timer_remaining"] <= 45   # long old interval cut short
    assert eng.effects["hold_fire"].weight == 0 and "hold_fire" not in {e.id for e in eng.eligible()}
    assert eng.effects["no_zoom"].duration == 20 and eng.effects["no_zoom"].weight == 3
    assert ctrl.chat_settings.vote_seconds == 15 and ctrl.chat_settings.min_voters == 2
    fx = {e["id"]: e for e in state["settings"]["effects"]}
    assert fx["hold_fire"]["enabled"] is False and fx["hold_fire"]["weight"] == 0.5   # odds kept
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["effects"]["no_zoom"] == {"duration": 20, "weight": 3}
    ctrl.command("effect/hold_fire")                       # disabled effects can still be fired by hand
    ctrl.step()
    assert "hold_fire" in eng.active
    with pytest.raises(sm.SettingsError):
        ctrl.update_settings({"timer": {"min_interval": 200, "max_interval": 100}})
    with pytest.raises(sm.SettingsError):
        ctrl.update_settings({"effects": {"no_zoom": {"duration": 9999}}})
    ctrl.command("settings-reset")
    ctrl.step()
    assert eng.effects["no_zoom"].duration == ctrl.base_profile.effects["no_zoom"].duration
    assert ctrl.settings == {}


def test_saved_settings_load_on_start(profile, clock):
    eng = Engine(profile, clock=clock)
    Controller(eng, RandomTimer(eng, 90, 240), Wheel(eng, 4), InputFilter(profile.hotkeys, lambda n: None),
               lambda: "", {}, (1920, 1080), settings={"effects": {"letterbox": {"duration": 15}}})
    assert eng.effects["letterbox"].duration == 15


def test_settings_endpoint():
    import socket
    import urllib.error
    import urllib.request

    from chaos.settings import SettingsError

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    got = []

    def handle(d):
        if d.get("bad"):
            raise SettingsError("nope")
        got.append(d)

    server = start_server(OverlayHub(), lambda c: None, port, settings=handle)
    try:
        def post(body):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/settings", data=json.dumps(body).encode(), method="POST",
                headers={"X-Chaos": "1", "Content-Type": "application/json"})
            return urllib.request.urlopen(req)
        post({"spin_seconds": 3})
        assert got == [{"spin_seconds": 3}]
        with pytest.raises(urllib.error.HTTPError) as err:
            post({"bad": True})
        assert json.loads(err.value.read())["error"] == "nope"
    finally:
        server.shutdown()



def test_pace_presets(ctrl, clock):
    from chaos import settings as sm
    base = ctrl.base_profile.effects["no_free_cam"].duration
    ctrl.command("preset/chaotic")
    state = ctrl.step()
    assert ctrl.timer.min_interval == 60 and ctrl.timer.max_interval == 120
    assert ctrl.engine.effects["no_free_cam"].duration == round(base * 0.75)
    assert state["settings"]["preset"] == "chaotic"
    row = next(e for e in state["settings"]["effects"] if e["id"] == "no_free_cam")
    assert row["base_duration"] == base                    # the table edits the unscaled value
    ctrl.command("preset/light")
    state = ctrl.step()
    assert ctrl.engine.profile.max_concurrent == 1 and ctrl.engine.effects["no_free_cam"].duration == base
    assert state["settings"]["preset"] == "light"
    ctrl.command("preset/steady")
    assert ctrl.step()["settings"]["preset"] == "steady"
    assert sm.PRESETS["steady"]["timer"] == {"min_interval": ctrl.base_profile.timer_min,
                                             "max_interval": ctrl.base_profile.timer_max}


def test_harsh_effects_are_short_and_rare(profile):
    fx = profile.effects
    for harsh in ("hold_fire", "no_consumables", "no_crosshair", "half_blind", "tunnel_vision"):
        assert fx[harsh].duration <= 45 and fx[harsh].weight < 1
    for mild in ("no_scoreboard", "no_free_cam", "letterbox", "no_target_lock"):
        assert fx[mild].weight > 1


def test_every_cover_has_a_caption(profile):
    for e in profile.effects.values():
        if e.kind == "mask":
            assert e.caption and e.caption == e.caption.strip()


def test_sound_settings(ctrl):
    from chaos import settings as sm
    assert ctrl.step()["settings"]["sound"] == {"theme": "synth", "volume": 0.6}
    ctrl.update_settings({"sound": {"theme": "arcade", "volume": 0.3}})
    assert ctrl.step()["settings"]["sound"] == {"theme": "arcade", "volume": 0.3}
    with pytest.raises(sm.SettingsError):
        ctrl.update_settings({"sound": {"theme": "dubstep"}})
    with pytest.raises(sm.SettingsError):
        ctrl.update_settings({"sound": {"volume": 2}})
