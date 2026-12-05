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

def test_wows_profile_has_the_six_prototype_effects(profile):
    assert set(profile.effects) == {"no_zoom", "no_reverse", "no_consumables", "no_minimap",
                                    "no_crosshair", "blackouts"}
    assert profile.effects["no_zoom"].keys == parse_keys(["shift"])
    assert profile.effects["no_zoom"].mouse == {"wheel"}
    assert profile.effects["no_consumables"].keys == {ord("R"), ord("T"), ord("Y")}
    assert profile.hotkeys["kill"] == parse_hotkey("ctrl+alt+f12")
    assert "worldofwarships64.exe" in profile.processes


def _raw():
    from chaos.config import PROFILE_DIR
    return tomllib.loads((PROFILE_DIR / "wows.toml").read_text())


def test_profile_rejects_blocking_a_kill_switch_key():
    raw = _raw()
    raw["effects"]["no_reverse"]["keys"] = ["ctrl"]
    with pytest.raises(ProfileError, match="kill"):
        parse_profile(raw)


def test_profile_caps_durations_and_validates_regions():
    raw = _raw()
    raw["effects"]["no_reverse"]["duration"] = 9999
    assert parse_profile(raw).effects["no_reverse"].duration == 300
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
    engine.activate("no_reverse", "test")
    assert "no_reverse" in engine.active
    clock.advance(59.9)
    engine.tick()
    assert "no_reverse" in engine.active
    clock.advance(0.2)
    engine.tick()
    assert "no_reverse" not in engine.active
    assert engine.events[-1]["type"] == "effect_end" and engine.events[-1]["reason"] == "expired"


def test_stacking_limit_duplicates_and_cooldown(engine, clock):
    assert engine.activate("no_reverse", "t")
    assert engine.activate("no_reverse", "t") is None            # already active
    assert engine.activate("no_zoom", "t")
    assert engine.activate("no_minimap", "t") is None            # max_concurrent = 2
    engine.end("no_reverse", "manual")
    assert engine.activate("no_reverse", "t") is None            # cooling down
    clock.advance(61)
    engine.tick()
    assert engine.activate("no_reverse", "t")
    reasons = [e["reason"] for e in engine.events if e["type"] == "effect_skipped"]
    assert reasons == ["already active", "too many active effects", "cooling down"]


def test_kill_switch_clears_everything(engine):
    engine.activate("no_reverse", "t")
    engine.activate("no_minimap", "t")
    cleared = engine.kill()
    assert engine.active == {}
    assert sorted(cleared) == ["no_minimap", "no_reverse"]
    assert engine.block_sets() == (frozenset(), frozenset())
    assert engine.events[-1]["type"] == "kill_switch"


def test_block_sets_and_masks(engine, clock):
    engine.activate("no_zoom", "t")
    engine.activate("no_minimap", "t")
    keys, mouse = engine.block_sets()
    assert keys == parse_keys(["shift"]) and mouse == {"wheel"}
    assert engine.visible_masks() == ["minimap"]


def test_enforcing_needs_focus_and_no_dry_run(engine):
    assert not engine.enforcing
    engine.focused = True
    assert engine.enforcing
    engine.dry_run = True
    assert not engine.enforcing


def test_blackout_pulses_are_three_seconds_within_the_effect(engine, clock):
    active = engine.activate("blackouts", "t")
    assert active.pulses
    for a, b in active.pulses:
        assert active.started <= a < b <= active.ends
        assert b - a <= 3.0 + 1e-9
    first_start, first_end = active.pulses[0]
    clock.t = first_start + 0.5
    assert engine.visible_masks() == ["fullscreen"]
    clock.t = first_end + 0.01
    assert engine.visible_masks() == []


def test_snapshot_shape(engine, clock):
    engine.activate("no_reverse", "wheel")
    clock.advance(10)
    snap = engine.snapshot()
    assert snap["active"][0]["remaining"] == pytest.approx(50)
    assert snap["active"][0]["source"] == "wheel"


# ---- triggers -------------------------------------------------------------------------------

def test_timer_fires_only_when_focused(engine, clock):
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
    engine.activate("no_reverse", "t")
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
    assert result in engine.active and engine.active[result].source == "wheel"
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
    assert counts["blackouts"] < counts["no_reverse"]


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
    engine.activate("no_reverse", "t")
    assert engine.kill() == ["no_reverse"]


# ---- controller + server (no Windows) ---------------------------------------------------------

from chaos.controller import Controller  # noqa: E402
from chaos.server import OverlayHub, start_server  # noqa: E402


@pytest.fixture
def ctrl(engine, profile, clock):
    fg = {"name": "explorer.exe"}
    filt = InputFilter(profile.hotkeys, lambda n: None, clock=clock)
    c = Controller(engine, RandomTimer(engine, 90, 240), Wheel(engine, 4), filt,
                   lambda: fg["name"], resolve_regions(profile, 1920, 1080), (1920, 1080))
    c.fg, c.filt_ = fg, filt
    return c


def test_controller_pauses_enforcement_when_game_not_focused(ctrl, clock):
    ctrl.command("effect/no_reverse")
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
    ctrl.command("effect/no_reverse")
    ctrl.step()
    assert ctrl.engine.dry_run and "no_reverse" in ctrl.engine.active
    assert ctrl.filt_.on_key(VK_S, True) is False


def test_controller_kill_cancels_spin_and_clears(ctrl, clock):
    ctrl.fg["name"] = "worldofwarships64.exe"
    ctrl.command("effect/no_minimap")
    ctrl.command("spin")
    ctrl.step()
    assert ctrl.mask_labels() == {"minimap": "NO MINIMAP"}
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
    kinds = types(ctrl.engine)
    starts = [e for e in ctrl.engine.events if e["type"] == "effect_start"]
    assert kinds.count("spin_result") == 6
    assert sum(e["source"] == "timer" for e in starts) >= 10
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
        assert b"CHAOS CONTROL" in urllib.request.urlopen(base + "/control").read()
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
