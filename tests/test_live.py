"""Stream app (live) tests: content, store, session loop, app commands, server routes, feed, preview.
No hooks, no network beyond localhost, temp data folders."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import types
import urllib.error
import urllib.request

import pytest

from chaos.config import load_profile
from live.app import LIVE_HOTKEYS, LOOK_CHOICES, LiveApp, live_hotkeys, summarise_game
from live.content import CONTENT_DIR, POOLS, ContentError, chaos_effect_info, load_content
from live.feed import Feed
from live.server import WEB_DIR, start_server
from live.session import Session, SessionError
from live.store import StateStore

VK_F1, VK_F12, VK_S = 0x70, 0x7B, 0x53
VK_LCTRL, VK_LALT = 0xA2, 0xA4


@pytest.fixture(scope="module")
def profile():
    return load_profile("wows")


@pytest.fixture(scope="module")
def effects(profile):
    return chaos_effect_info(profile)


@pytest.fixture
def make_app(tmp_path, profile):
    apps = []

    def make(selector_factory=None, data_dir=None, tank_selector_factory=None):
        app = LiveApp(profile, data_dir=data_dir or tmp_path / "live", headless=True,
                      chaos_settings_path=None, regions={}, selector_factory=selector_factory,
                      tank_selector_factory=tank_selector_factory,
                      content_dirs=(CONTENT_DIR, None))
        apps.append(app)
        return app

    yield make
    for a in apps:
        a.selector.stop()
        a.broadcast.close()
        a.log.close()


def test_operator_marker_keys_never_publish_to_viewers(make_app):
    app = make_app()
    with pytest.raises(ValueError):
        app.handle("settings", {"marker_keys":{"Highlight":"ctrl+shift+f1","Note":"ctrl+shift+f1"}})
    app.handle("settings", {"marker_keys":{"Highlight":"ctrl+shift+f1"}, "marker_back":30})
    assert "marker/Highlight" not in app.filt.hotkeys
    app.handle("broadcast/start", {"title":"Test"})
    app.step()
    assert "marker/Highlight" in app.filt.hotkeys
    app.on_hotkey("marker/Highlight")
    app.on_hotkey("marker/Highlight")
    app.step()
    assert app.broadcast.summary.totals["markers"] == 1
    assert app.session.game["marks"] == []
    assert not any("Highlight" in str(e) for e in app.feed._events)
    app.handle("broadcast/end", {})
    app.step()
    assert "marker/Highlight" not in app.filt.hotkeys


def test_broadcast_preview(make_app):
    from chaos.chat import ChatMessage

    app = make_app()
    app.handle("broadcast/start", {"title": "Test"})
    app.handle("battle_start", {})
    app.session.attach_replay({"replay_file": "private-path"})
    app.handle("mark", {"note": "private-note"})
    app.chat_in(ChatMessage("youtube", "private-id", "private-name", "private-message"))
    app.engine.emit("vote_cast", platform="youtube", user="private-name")
    app.handle("battle_end", {})
    app.session.attach_results("private-path", {"damage": 4321, "outcome": "win"})
    app.handle("result", {"outcome": "win"})
    app.handle("broadcast/end", {})
    b = app.broadcast
    assert b.preview and not b.enabled and not b.error
    raw = "".join(row[0] for row in b.db.execute("SELECT event FROM journal"))
    assert "private-" not in raw
    for fragment in ("battle_start", "moment_marked", "chat", "vote_cast", "4321", "battle_result"):
        assert fragment in raw


# ---- content -----------------------------------------------------------------------------------

def test_shipped_content_loads_with_a_full_card_per_pool(effects):
    content = load_content(override=None, chaos_effects=effects)
    for pool in POOLS:
        assert len(content.pool(pool)) >= 25, pool
    assert len(content.handicaps) >= 25
    assert "freeplay" in content.modes


def test_broken_content_lists_every_problem(tmp_path, effects):
    base = tmp_path / "content"
    shutil.copytree(CONTENT_DIR, base, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    obj = base / "objectives.toml"
    obj.write_text(obj.read_text() + '\n[[objective]]\nid = "Bad Id"\nname = ""\n'
                   'difficulty = { dd = "impossible" }\n', encoding="utf-8")
    hc = base / "handicaps.toml"
    hc.write_text(hc.read_text() + '\n[[handicap]]\nid = "drive_aground"\nname = "Beach it"\n'
                  'description = "x"\ndifficulty = 1\nduration = "battle"\nenforcement = "honour"\n'
                  'team_safe = false\n', encoding="utf-8")
    with pytest.raises(ContentError) as err:
        load_content(base=base, override=None, chaos_effects=effects)
    text = "\n".join(err.value.problems)
    assert "lower_snake_case" in text
    assert "impossible" in text
    assert "team_safe" in text
    assert len(err.value.problems) >= 3


# ---- store -------------------------------------------------------------------------------------

def test_store_saves_atomically_and_reads_back(tmp_path):
    store = StateStore(tmp_path)
    assert store.load() == (None, None)
    assert store.save({"a": 1}) is True
    assert store.load() == ({"a": 1}, None)
    assert not list(tmp_path.glob("*.tmp"))


def test_store_moves_a_corrupt_file_aside(tmp_path):
    store = StateStore(tmp_path)
    store.path.write_text("{not json", encoding="utf-8")
    data, problem = store.load()
    assert data is None and problem
    assert not store.path.exists()
    assert list(tmp_path.glob("state.corrupt-*.json"))


def test_store_save_error_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    store = StateStore(blocker / "sub")          # parent is a file: every save fails
    assert store.save({"a": 1}) is False
    assert store.last_error


# ---- session -----------------------------------------------------------------------------------

def test_session_battle_loop_and_finish():
    events: list[dict] = []
    s = Session(events.append, {"freeplay": {}})
    s.new_game("freeplay", {"battles": 2}, archive=False)
    s.start_battle({"name": "Gearing"})
    with pytest.raises(SessionError):
        s.start_battle()
    s.end_battle()
    s.save_result({"outcome": "win", "survived": True})
    s.start_battle()
    s.end_battle()
    s.save_result({"outcome": "loss", "survived": False, "note": "torped"})
    snap = s.snapshot()
    assert snap["phase"] == "finished"
    assert snap["summary"]["wins"] == 1 and snap["summary"]["losses"] == 1
    assert [b["outcome"] for b in snap["battles"]] == ["win", "loss"]
    assert any(e.get("type") == "battle_result" for e in events)


def test_session_restores_from_its_own_dict():
    s = Session(lambda e: None, {"freeplay": {}})
    s.start_battle()
    s.end_battle()
    s.save_result({"outcome": "draw"})
    s.start_battle()
    data = json.loads(json.dumps(s.to_dict()))
    t = Session(lambda e: None, {"freeplay": {}})
    t.restore(data)
    assert t.snapshot()["phase"] == "battle"
    assert len(t.snapshot()["battles"]) == 1


def test_session_refuses_a_new_game_mid_battle():
    s = Session(lambda e: None, {"freeplay": {}})
    s.start_battle()
    with pytest.raises(SessionError):
        s.new_game("freeplay", {})


# ---- app ---------------------------------------------------------------------------------------

def drive(app, cmd, payload=None):
    """Run one command through the main-loop queue, as the HTTP thread would."""
    out: dict = {}

    def worker():
        try:
            out["reply"] = app.call(cmd, payload, timeout=2)
        except Exception as exc:                   # noqa: BLE001 - handed back to the test
            out["error"] = exc
    t = threading.Thread(target=worker)
    t.start()
    for _ in range(100):
        app.step()
        if not t.is_alive():
            break
        time.sleep(0.005)
    t.join(1)
    if "error" in out:
        raise out["error"]
    return out.get("reply")


def test_app_battle_loop_saves_and_survives_restart(make_app, tmp_path):
    app = make_app()
    drive(app, "battle_start")
    drive(app, "battle_end")
    drive(app, "result", {"outcome": "win", "survived": True})
    drive(app, "battle_start")
    app.chaos_command("start")
    app.step()
    assert app.ctrl.state()["run_state"] == "running"
    app.shutdown()

    again = make_app()
    st = again.state()
    assert st["phase"] == "battle"                       # the game came back
    assert len(st["battles"]) == 1
    assert again.ctrl.state()["run_state"] == "killed"   # chaos never comes back running
    assert not again.engine.active
    assert any("battle" in n for n in st["notices"])


def test_app_new_game_archives_the_old_one(make_app):
    app = make_app()
    drive(app, "battle_start")
    drive(app, "battle_end")
    drive(app, "result", {"outcome": "loss"})
    drive(app, "new_game", {"mode": "freeplay", "options": {"battles": 5}})
    assert app.state()["battle_limit"] == 5
    assert len(app.store.history()) == 1


def test_last_stream_appears_once_a_game_is_archived(make_app):
    app = make_app()
    assert app.state()["last_stream"] is None
    for outcome in ("win", "loss", "win"):
        drive(app, "battle_start")
        drive(app, "battle_end")
        drive(app, "result", {"outcome": outcome})
    drive(app, "new_game", {"mode": "freeplay", "options": {}})
    last = app.state()["last_stream"]
    assert (last["played"], last["wins"], last["outcomes"]) == (3, 2, ["win", "loss", "win"])


def test_summarise_game_skips_games_without_results():
    games = [
        {"battles": [{"n": 1}]},                                   # newest, but nothing finished
        {"ended": "2026-12-09T22:00:00", "mode_name": "Free play", "battles": [
            {"outcome": "win", "ship": {"name": "Bayard"}},
            {"outcome": "loss", "ship": {"name": "Smolensk"}},
            {"outcome": "win", "ship": {"name": "Smolensk"}},
            {"n": 4}]},                                              # not saved yet: left out
    ]
    s = summarise_game(games)
    assert s["date"] == "2026-12-09T22:00:00"
    assert (s["played"], s["wins"], s["most_played"], s["most_played_count"]) == (3, 2, "Smolensk", 2)
    assert summarise_game([]) is None


def test_app_rejects_bad_commands(make_app):
    app = make_app()
    with pytest.raises(SessionError):
        drive(app, "battle_end")
    with pytest.raises((LookupError, ValueError)):
        drive(app, "no_such_command")


def test_app_settings_are_checked_and_saved(make_app):
    app = make_app()
    drive(app, "settings", {"hud": "synthwave", "topic": {"mode": "text", "text": "Ranked grind"}})
    saved = json.loads(app.store.settings_path.read_text())
    assert saved["hud"] == "synthwave" and saved["topic"]["text"] == "Ranked grind"
    assert app.state()["sources"][0]["name"] == "background"
    with pytest.raises(ValueError):
        drive(app, "settings", {"layout": {}})                # placed in OBS now
    with pytest.raises(ValueError):
        drive(app, "settings", {"hud": "neon"})
    with pytest.raises(ValueError):
        drive(app, "settings", {"widget": {"x": 1}})          # the old shape is refused


def test_battle_widget_options_are_checked_and_saved(make_app):
    app = make_app()
    assert app.settings["battle_widget"]["footer"] == "auto"
    drive(app, "settings", {"battle_widget": {"type": False, "text": "  One\n more "}})
    for footer in ("topic", "selection", "objective", "hidden", "results", "grind", "auto", "custom"):
        drive(app, "settings", {"battle_widget": {"footer": footer}})
        assert app.state()["settings"]["battle_widget"]["footer"] == footer
    saved = make_app().settings["battle_widget"]
    assert saved["text"] == "One more" and saved["footer"] == "custom"
    assert not saved["type"] and saved["map"]
    for bad in ({"footer": "bad"}, {"map": "false"}, {"extra": True}, {"text": "x" * 61}, {"text": True}, []):
        with pytest.raises(ValueError):
            drive(app, "settings", {"battle_widget": bad})


def test_bottom_bar_text_is_checked(make_app):
    app = make_app()
    assert app.settings["topic"] == {"mode": "activity", "text": "",
                                     "youtube": "@RazorwaveTV", "twitch": "@RazorwaveTV",
                                     "kofi": "ko-fi.com/razorwavetv"}
    drive(app, "settings", {"topic": {"mode": "text", "text": "  Ranked\n grind "}})
    assert app.settings["topic"]["text"] == "Ranked grind"
    drive(app, "settings", {"topic": {"twitch": " @Razor waveTV ", "youtube": ""}})
    assert (app.settings["topic"]["twitch"], app.settings["topic"]["youtube"]) == ("@RazorwaveTV", "")
    for bad in ({"mode": "ticker"}, {"text": "x" * 61}, {"colour": 1}, "Ranked"):
        with pytest.raises(ValueError):
            drive(app, "settings", {"topic": bad})


def test_look_is_checked_and_merged(make_app):
    app = make_app()
    assert app.settings["look"] == {"style": "combined", "font": "montserrat", "backdrop": "charcoal"}
    drive(app, "settings", {"look": {"font": "nunito"}})
    assert app.settings["look"] == {"style": "combined", "font": "nunito", "backdrop": "charcoal"}
    old = {"style": "flat", "font": "fredoka", "backdrop": "slate"}
    drive(app, "settings", {"look": old})
    assert app.settings["look"] == old
    for bad in ({"font": "comic"}, {"colour": "red"}, {"style": "dusk"}, {"backdrop": "night"}, "soft"):
        with pytest.raises(ValueError):
            drive(app, "settings", {"look": bad})


def test_nightfall_is_a_choice_and_combined_stays_the_default(make_app):
    app = make_app()
    assert app.settings["look"]["style"] == "combined"
    night = {"style": "nightfall", "font": "montserrat", "backdrop": "nightfall"}
    drive(app, "settings", {"look": night})
    assert app.state()["settings"]["look"] == night
    assert make_app().settings["look"] == night          # still there after a restart
    drive(app, "settings", {"look": {"style": "combined", "backdrop": "charcoal"}})
    assert make_app().settings["look"] == {"style": "combined", "font": "montserrat", "backdrop": "charcoal"}


def test_the_pages_know_every_look_the_app_accepts():
    """The choices are in live/app.py, look.js and /preview. One missing from a page would draw as Flat."""
    js, page = ((WEB_DIR / name).read_text(encoding="utf-8") for name in ("look.js", "preview.html"))

    def keys(name):
        return set(re.findall(r"(\w+): [\[\"{]", re.search(rf"const {name} = {{(.*?)}};\n", js, re.S)[1]))
    assert keys("CLASSES") == set(LOOK_CHOICES["style"])
    assert keys("BACKDROPS") == set(LOOK_CHOICES["backdrop"])
    for key, picker in (("style", "lookStyle"), ("backdrop", "lookBg")):
        buttons = re.search(rf'id="{picker}">(.*?)</div>', page)[1]
        assert set(re.findall(r'data-v="(\w+)"', buttons)) == set(LOOK_CHOICES[key])


def test_the_overlay_page_loads_the_card_scenes_first():
    """elements.js uses scene.js on every card, in every look, and scene.js uses look.js."""
    page = (WEB_DIR / "element.html").read_text(encoding="utf-8")
    order = [page.index(f'src="/live/web/{name}.js"') for name in ("look", "scene", "elements")]
    assert order == sorted(order)


def test_selector_that_exits_does_not_take_the_app_down(make_app):
    def factory(**kw):
        raise SystemExit("No Wargaming account yet")
    app = make_app(selector_factory=factory)
    app.selector.start()
    app.selector.join(2)
    info = app.state()["selector"]
    assert info["status"] == "unavailable"
    assert "account" in info["error"]
    with pytest.raises(ValueError):
        app.selector_command("spin", {})
    drive(app, "battle_start")                    # everything else still works
    assert app.state()["phase"] == "battle"


class FakeSelector:
    """Stands in for SelectorApp: records commands; only the "any" and "dd" pools exist."""
    made: list = []

    def __init__(self, **kw):
        self.lock = threading.Lock()
        self.ctl = types.SimpleNamespace(state="idle", tick=lambda: None)
        self.calls: list = []
        FakeSelector.made.append(self)

    def refresh(self, fetch=True, snapshot=False):
        return {}

    def publish_state(self):
        pass

    def on_hotkey(self, action):
        self.calls.append(("hotkey", action))

    def command(self, cmd, payload):
        if cmd == "preset" and payload.get("name") not in ("any", "dd"):
            raise ValueError(f"No preset {payload.get('name')!r}")
        self.calls.append((cmd, payload))
        return {}


def ready_selector(make_app):
    FakeSelector.made.clear()
    app = make_app(selector_factory=FakeSelector)
    app.selector.start()
    for _ in range(200):
        if app.selector.status == "ready":
            break
        time.sleep(0.005)
    return app, FakeSelector.made[0]


LOCKED = {"ship_id": 1, "name": "Shimakaze", "tier": 10, "tier_roman": "X", "class_short": "DD",
          "nation_label": "Japan"}


def play(app, **result):
    drive(app, "battle_start")
    drive(app, "battle_end")
    drive(app, "result", result or {"outcome": "win"})


def test_spin_every_battle_sets_the_pool_and_clears_when_the_battle_ends(make_app):
    app, fake = ready_selector(make_app)
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "spin", "preset": "dd"}})
    assert ("preset", {"name": "dd"}) in fake.calls
    app.feed.set_state("selector", {"locked": LOCKED})
    drive(app, "battle_start")
    assert app.state()["current"]["ship"]["name"] == "Shimakaze"   # the banner keeps its ship in battle
    assert ("clear", {}) not in fake.calls
    drive(app, "battle_end")
    assert fake.calls[-1] == ("clear", {})
    fake.calls.clear()                                   # Jack spins the next ship before saving
    drive(app, "result", {"outcome": "win"})
    assert fake.calls == []                              # ... and saving leaves it alone
    assert app.state()["battles"][0]["ship"]["tier_roman"] == "X"


def test_keep_the_ship_never_clears_it(make_app):
    app, fake = ready_selector(make_app)
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "keep"}})
    app.feed.set_state("selector", {"locked": LOCKED})
    play(app)
    play(app)
    assert [c for c in fake.calls if c[0] == "clear"] == []
    assert [b["ship"]["name"] for b in app.state()["battles"]] == ["Shimakaze", "Shimakaze"]


def test_widget_keeps_the_locked_selection_for_the_battle(make_app):
    app, _ = ready_selector(make_app)
    app.feed.set_state("selector", {"locked": LOCKED, "locked_meta": {"challenge": "Survive"}})
    drive(app, "battle_start")
    app.feed.set_state("selector", {})
    ship = app.state()["current"]["ship"]
    assert ship["selection"] == "Ship spin" and ship["objective"] == "Survive"


def test_my_pick_ignores_the_selector_and_takes_a_typed_ship(make_app):
    app, fake = ready_selector(make_app)
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick", "preset": "dd"}})
    assert app.state()["ships"] == {"rule": "pick", "preset": None}
    assert ("clear", {}) in fake.calls and not any(c[0] == "preset" for c in fake.calls)
    app.feed.set_state("selector", {"locked": LOCKED})
    drive(app, "battle_start")
    assert app.state()["current"]["ship"] is None
    drive(app, "battle_end")
    drive(app, "result", {"outcome": "loss", "ship_name": "  Yamato  "})
    drive(app, "edit_result", {"n": 1, "ship_name": "Musashi"})
    assert app.state()["battles"][0]["ship"] == {"name": "Musashi"}
    drive(app, "edit_result", {"n": 1, "ship_name": ""})
    assert app.state()["battles"][0]["ship"] is None


def test_a_missing_pool_or_selector_never_stops_the_game(make_app):
    app, fake = ready_selector(make_app)
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "spin", "preset": "gone"}})
    assert app.state()["phase"] == "intermission"
    assert any("pool" in n for n in app.state()["notices"])
    plain = make_app()                                   # no selector at all
    drive(plain, "new_game", {"mode": "freeplay", "ships": {"rule": "spin", "preset": "dd"}})
    play(plain)
    assert plain.state()["battles"][0]["outcome"] == "win"
    with pytest.raises(ValueError):
        drive(plain, "new_game", {"mode": "freeplay", "ships": {"rule": "sometimes"}})


def test_ship_rule_survives_a_restart_and_old_saves_get_the_default(make_app, tmp_path):
    app = make_app()
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "keep", "preset": "dd"}})
    app.shutdown()
    assert make_app().state()["ships"] == {"rule": "keep", "preset": "dd"}
    path = tmp_path / "live" / "state.json"
    data = json.loads(path.read_text())
    del data["game"]["ships"]
    path.write_text(json.dumps(data))
    assert make_app().state()["ships"] == {"rule": "spin", "preset": None}


# ---- hotkeys -----------------------------------------------------------------------------------

def test_live_hotkeys_are_merged_without_clashes(profile):
    keys = live_hotkeys(profile)
    for name in LIVE_HOTKEYS:
        assert name in keys
    assert "kill" in keys
    texts = [k.text for k in keys.values()]
    assert len(texts) == len(set(texts))


def test_battle_hotkey_goes_through_the_main_loop(make_app):
    app = make_app()
    app.filt.on_key(VK_LCTRL, True)
    app.filt.on_key(VK_LALT, True)
    assert app.filt.on_key(VK_F1, True) is True      # kept away from the game
    app.step()
    assert app.state()["phase"] == "battle"


def test_kill_switch_still_clears_instantly(make_app):
    app = make_app()
    app.filt.publish(frozenset({VK_S}), frozenset({"wheel"}), enabled=True)
    app.filt.on_key(VK_LCTRL, True)
    app.filt.on_key(VK_LALT, True)
    assert app.filt.on_key(VK_F12, True) is True
    assert app.filt.on_key(VK_S, True) is False      # unblocked before the main loop runs
    assert app.filt.on_mouse("wheel", None) is False


# ---- feed --------------------------------------------------------------------------------------

def test_feed_sends_changed_states_and_filters_events():
    feed = Feed({"chaos": {"effect_start"}})
    feed.set_state("live", {"a": 1})
    events, last_e, last_s, changed = feed.wait(feed.latest_seq(), {}, timeout=0.1)
    assert changed == {"live": {"a": 1}}
    feed.set_state("live", {"a": 1})                 # unchanged: nothing new
    feed.publish("chaos", {"type": "tick"})          # not pushed
    feed.publish("chaos", {"type": "effect_start"})
    events, last_e, last_s, changed = feed.wait(last_e, last_s, timeout=0.1)
    assert changed == {}
    assert events == [("chaos", {"type": "effect_start"})]


# ---- server ------------------------------------------------------------------------------------

@pytest.fixture
def served(make_app, tmp_path):
    app = make_app()
    server = start_server(app, port=0, preview_dir=tmp_path / "preview")
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            app.step()
            time.sleep(0.01)
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield app, base
    stop.set()
    server.shutdown()
    server.server_close()


def test_pages_can_ask_whether_the_app_is_back(served):
    """bus.js asks this before it reopens the feed, so no WebSocket fails while the app is closed."""
    with urllib.request.urlopen(served[1] + "/live/ping", timeout=5) as r:
        assert r.status == 204 and r.read() == b""


def get(url, **kw):
    with urllib.request.urlopen(url, timeout=5, **kw) as r:
        return r.status, r.headers, r.read()


def post(url, body=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except ValueError:
            return e.code, {"error": raw.decode()}


def test_mic_dashboard_guards(served, monkeypatch):
    app, base = served
    url = base + "/api/live/microphone"
    headers = {"X-Live": "1"}
    assert post(url, {"action": "start"})[0] == 403
    assert post(url, {"action": "start"}, headers)[0] == 400
    monkeypatch.setattr(app, "headless", False)
    monkeypatch.setattr(app.engine, "dry_run", False)
    assert post(url, {"action": "status"}, headers)[1]["active"] is False
    assert post(url, {"action": "bad"}, headers)[0] == 400


def test_pages_and_redirects(served):
    app, base = served
    for path in ("/", "/overlay", "/intermission", "/preview", "/el/battle-chat", "/live/web/bus.js",
                 "/flat.css", "/fonts/InterVariable.ttf", "/fonts/MontserratVariable.ttf",
                 "/live/state", "/chaos/state"):
        status, _, _ = get(base + path)
        assert status == 200, path
    for path, page in (("/chaos/overlay", "chaos"), ("/masks", "chaos"), ("/banner", "selector")):
        _, _, body = get(base + path)
        assert f'src="/live/web/bus.js" data-feed="{page}"'.encode() in body, path
        if path == "/chaos/overlay":
            # OBS can paint the source before the first feed message arrives.
            assert b'<div id="stage" hidden>' in body
        assert (b"chaos.css" in body) is (path == "/chaos/overlay"), path

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    for path, target in (("/control", "/#effects"), ("/selector", "/#ships")):
        with pytest.raises(urllib.error.HTTPError) as err:
            opener.open(base + path, timeout=5)
        assert err.value.code in (301, 302, 303, 307) and err.value.headers["Location"] == target


def test_posts_need_the_header(served):
    app, base = served
    status, _ = post(base + "/api/live/battle_start")
    assert status == 403
    status, reply = post(base + "/api/live/battle_start", headers={"X-Live": "1"})
    assert status == 200 and reply.get("ok") is not False
    assert app.state()["phase"] == "battle"
    status, reply = post(base + "/api/live/battle_start", headers={"X-Live": "1"})
    assert status == 400 and reply["error"]


def test_feed_serves_many_pages_at_once(served):
    app, base = served
    conns = [urllib.request.urlopen(base + "/feed", timeout=5) for _ in range(8)]
    try:
        for c in conns:
            first = c.readline().decode()
            assert first.startswith("event: st")
    finally:
        for c in conns:
            c.close()


def test_feed_websocket_serves_every_overlay_source(served):
    """One OBS source per overlay element: a dozen pages on the WebSocket feed at once, each getting
    the current state first and then what changes."""
    from websockets.sync.client import connect
    app, base = served
    url = base.replace("http://", "ws://") + "/feed"
    from contextlib import ExitStack
    with ExitStack() as stack:
        conns = [stack.enter_context(connect(url, open_timeout=5)) for _ in range(12)]
        boots = set()
        for c in conns:
            hello = json.loads(c.recv(timeout=5))         # which run of the app this is
            assert hello["k"] == "hi"
            boots.add(hello["boot"])
            first = json.loads(c.recv(timeout=5))
            assert first["k"] == "st" and first["m"] in ("live", "chaos", "selector", "chat")
        assert len(boots) == 1
        app.call("battle_start", {})
        for c in conns:
            while True:
                msg = json.loads(c.recv(timeout=5))
                if msg["k"] == "st" and msg["m"] == "live" and msg["s"]["phase"] == "battle":
                    break


def test_preview_leaves_the_real_game_alone(served, tmp_path):
    app, base = served
    before = json.dumps(app.state()["battles"])
    files_before = sorted(p.name for p in app.data_dir.rglob("*") if p.is_file() and p.suffix == ".json")
    for sid in ("fresh", "in_battle", "result", "vote", "finished"):
        _, _, body = get(f"{base}/preview/scenario?id={sid}")
        sc = json.loads(body)
        assert sc["states"]["live"]["preview"] is True
    _, _, body = get(base + "/preview/simulate?battles=3")
    sim = json.loads(body)
    assert sim["frames"][-1]["states"]["live"]["phase"] == "finished"
    assert json.dumps(app.state()["battles"]) == before
    assert app.state()["phase"] == "intermission"
    files_after = sorted(p.name for p in app.data_dir.rglob("*") if p.is_file() and p.suffix == ".json")
    assert files_after == files_before
    assert not app.engine.active


def test_a_mispressed_hotkey_does_not_break_the_tick(make_app):
    app = make_app()
    app.on_hotkey("battle_end")                      # Ctrl+Alt+F2 between battles
    app.step()                                       # must not raise
    assert app.state()["phase"] == "intermission"
    app.on_hotkey("battle_start")
    app.step()
    assert app.state()["phase"] == "battle"


def test_dashboard_kill_switch_reaches_chaos(served):
    app, base = served
    status, _ = post(base + "/api/chaos/kill", headers={"X-Live": "1"})
    assert status == 200


class FakeObsSwitcher:
    """Stands in for live.obs.ObsSwitcher: records the scenes asked for."""

    def __init__(self):
        self.switched, self.status, self.password = [], {"state": "idle"}, ""

    def configure(self, host, port):
        pass

    def switch(self, scene):
        self.switched.append(scene)

    def stop(self):
        pass


def test_obs_scene_follows_the_battle_only_when_switched_on(make_app):
    app = make_app()
    fake = app.obs = FakeObsSwitcher()
    play(app)
    assert fake.switched == []                                  # off by default
    drive(app, "settings", {"obs": {"enabled": True, "battle_scene": "Battle", "between_scene": "Port"}})
    drive(app, "battle_start")
    assert fake.switched == ["Battle"]
    drive(app, "battle_end")
    assert fake.switched == ["Battle", "Port"]
    drive(app, "result", {"outcome": "win"})
    drive(app, "battle_start")
    drive(app, "battle_cancel")
    assert fake.switched == ["Battle", "Port", "Battle", "Port"]
    with pytest.raises(ValueError):                             # a refused start switches nothing
        drive(app, "battle_end")
    assert len(fake.switched) == 4
    drive(app, "obs_scene", {"which": "battle_scene"})
    assert fake.switched[-1] == "Battle"


def test_an_obs_failure_is_one_notice(make_app):
    app = make_app()
    for scene in ("Battle", "Port", "Battle"):
        app._obs_status({"state": "error", "error": f"Couldn't switch to {scene!r}: OBS isn't reachable"})
    obs_notices = [n for n in app.notices if n.startswith("OBS")]
    assert obs_notices == ["OBS: Couldn't switch to 'Battle': OBS isn't reachable"]


def test_between_battles_option_changes_now_and_carries_over(make_app):
    app = make_app()
    assert app.state()["between"] == "panels"
    drive(app, "between", {"value": "selector"})
    assert app.state()["between"] == "selector"
    play(app)
    drive(app, "new_game", {"mode": "freeplay"})
    assert app.state()["between"] == "selector"                # carried over
    drive(app, "new_game", {"mode": "freeplay", "between": "nothing"})
    assert app.state()["between"] == "nothing"
    with pytest.raises(ValueError):
        drive(app, "between", {"value": "everything"})
    restored = make_app(data_dir=app.data_dir)
    assert restored.state()["between"] == "nothing"


def test_settings_saved_by_the_layout_editor_still_load(make_app):
    first = make_app()
    old = {"hud": "synthwave", "layout": {"battle": {}}, "widget": {"x": 1},
           "obs": {"enabled": True, "battle_scene": "WOWS Stream", "camera_source": "",
                   "game_source": "WOWS"}}
    first.store.settings_path.write_text(json.dumps(old))
    app = make_app()
    assert not any("ignored" in n for n in app.notices)
    assert app.settings["hud"] == "synthwave" and "layout" not in app.settings
    assert app.settings["obs"]["battle_scene"] == "WOWS Stream" and "game_source" not in app.settings["obs"]


def test_banner_survives_a_console_without_unicode(make_app, monkeypatch):
    import io

    from live.app import _banner

    app = make_app()
    app.notices.append("OBS: no scene called “Gone” → check the name")
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252")   # what a Windows console gives
    monkeypatch.setattr("sys.stdout", console)
    _banner(app, 8765)
    console.flush()
    assert b"no scene called" in raw.getvalue()


def test_dashboard_control_pages_get_the_quiet_look():
    from live.server import CHAOS_WEB, SELECTOR_WEB, wrap_page

    for page, module in ((CHAOS_WEB / "control.html", "chaos"), (SELECTOR_WEB / "control.html", "selector")):
        html = wrap_page(page, module, quiet=True).decode("utf-8")
        assert html.index("bus.js") < html.index("<style") < html.index("embed.css") < html.index("</head>")
    # the chaos display gets the stream's look: Nightfall's styles win over its own
    html = wrap_page(CHAOS_WEB / "overlay.html", "chaos", look=True).decode("utf-8")
    assert html.index("bus.js") < html.index("look.js") < html.index("<style") < html.index("chaos.css") \
        < html.index("chaos.js") < html.index("</head>")
    # stream pages keep their own look
    assert "embed.css" not in wrap_page(SELECTOR_WEB / "card.html", "selector").decode("utf-8")


def test_chat_lines_reach_the_feed_and_are_capped(make_app):
    app = make_app()
    from chaos.chat import ChatMessage
    assert app.feed.state("chat") == {"lines": []}          # nobody chatting: an empty panel
    for i in range(50):
        app.chat_in(ChatMessage("twitch", str(i), f"viewer{i}", f"hello {i}"))
    app.chat_in(ChatMessage("youtube", "x", "blank", "   "))  # empty messages are skipped
    lines = app.feed.state("chat")["lines"]
    assert len(lines) == 40 and lines[-1]["text"] == "hello 49" and lines[0]["name"] == "viewer10"
