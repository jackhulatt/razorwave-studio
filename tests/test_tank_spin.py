"""The tank spin: Jack's garage, his numbers, the pictures, and the locked tank in a battle."""

from __future__ import annotations

import json
import random
import time
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from live.feed import Feed, SharedModule
from live.tanks.pictures import Pictures
from live.tanks.spin import TANK_WORDS, TankSelector, add_goals, build
from live.tanks.vehicles import Vehicles
from selector import owned
from selector.core import candidates
from tests.test_live import FakeSelector, drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_tanks import LIST, game, night, opening  # noqa: F401 - fixtures
from wows.client import WGClient

ACCOUNT = 7
GARAGE = [65617, 289]                    # the Stuart has never been played; the Škoda was sold
STATS = [{"tank_id": 65617, "random": {"battles": 10, "wins": 6, "damage_dealt": 25000, "frags": 12,
                                       "survived_battles": 3}},
         {"tank_id": 1393, "random": {"battles": 4, "wins": 0, "damage_dealt": 2000, "frags": 1,
                                      "survived_battles": 0}}]


class Wargaming:
    def __init__(self):
        self.down, self.asked = False, []

    def __call__(self, url):
        if self.down:
            raise OSError("no network")
        parts = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(parts.query))
        method = parts.path.split("/wot/")[1].strip("/")
        self.asked.append(method)
        data = {"account/list": [{"nickname": "RazorwaveTV", "account_id": ACCOUNT}],
                "tanks/stats": {str(ACCOUNT): STATS},
                "account/info": {str(ACCOUNT): {"private": {"garage": GARAGE} if q.get("access_token") == "t"
                                                else None}}}[method]
        return {"status": "ok", "data": data}


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.delenv("WOT_NICKNAME", raising=False)
    monkeypatch.setenv("WG_APPLICATION_ID", "app")
    api = Wargaming()

    def make():
        feed = Feed()
        hub = SharedModule(feed, "selector", "wot").source("wot")
        s = TankSelector(8765, lambda e: None, hub, Vehicles(tmp_path / "v.json", lambda: LIST),
                         lambda: None, seed=1, data_dir=tmp_path / "wot", token_path=tmp_path / "token.json",
                         client=WGClient("app", "https://x/wot/", fetch=api, min_interval=0, retries=0,
                                         sleep=lambda s: None))
        s.feed = feed
        return s
    make.api = api
    make.sign_in = lambda: owned.save_token(
        tmp_path / "token.json", owned.Token("t", ACCOUNT, "RazorwaveTV", int(time.time() + 13 * 86400)))
    return make


def test_signed_in_the_spin_only_offers_tanks_in_the_garage(make):
    make.sign_in()
    s = make()
    s.refresh()
    st = s.feed.state("selector")
    assert st["owned"]["source"] == "token" and st["owned_classes"] == {"LT": 1, "HT": 1}
    assert sorted(st["pool_preview"]) == ["FV4602 Victorious", "M3 Stuart"]
    s.ctl.rng = random.Random(3)
    for name in s.ctl.presets:                       # whatever the pool, never the one he sold
        s.ctl.select_preset(name)
        assert {t.ship_id for t in candidates(s.ctl.preset, s.ctl.owned)} <= set(GARAGE)


def test_without_a_sign_in_it_uses_the_tanks_he_has_played_and_says_so(make):
    s = make()
    s.refresh()
    own = s.feed.state("selector")["owned"]
    assert own["source"] == "public" and own["count"] == 2 and "sold tanks" in own["note"]
    assert "ship" not in json.dumps(own)
    assert "asia" in s.login_url() and "localhost%3A8765" in s.login_url()


def test_signing_in_as_someone_else_is_refused(make):
    s = make()
    s.refresh()
    reply = "status=ok&access_token=t&nickname=Other&account_id=99&expires_at=9999999999"
    ok, message = s.auth_callback(reply)
    assert not ok and "Other" in message and not s.store.token_path.exists()
    ok, message = s.auth_callback(reply.replace("99&", f"{ACCOUNT}&", 1))
    assert ok and "exact garage (2 tanks" in message


def test_wargaming_being_down_falls_back_to_what_was_saved(make):
    make.sign_in()
    make().refresh()
    make.api.down = True
    s = make()
    event = s.refresh()
    assert event["owned_source"] == "cache" and event["owned_count"] == 2 and "stored stats" in event["note"]


def test_down_on_the_first_run_is_an_error_not_an_empty_spin(make):
    make.api.down = True
    with pytest.raises(OSError):
        make().refresh()


def test_the_card_speaks_tank():
    rows = {int(k): v for k, v in LIST.items()}
    rows[5] = {**rows[1393], "tank_id": 5, "tier": 11, "type": "AT-SPG", "nation": "sweden"}
    tanks = build(rows, STATS, {"Cz08_T_25": datetime(2026, 12, 23)})
    card = tanks[65617].to_card()
    assert (card["tier_roman"], card["class_label"], card["class_short"]) == ("X", "heavy tank", "HT")
    assert card["win_rate"] == 60 and card["avg_damage"] == 2500 and card["fourth"] == ["Avg kills", "1.2"]
    assert card["image"] == "/live/tank-picture/65617.png" and card["nation_label"] == "UK"
    eleven = tanks[5].to_card()
    assert eleven["tier_roman"] == "XI" and eleven["class_label"] == "tank destroyer"
    assert eleven["fourth"] == ["Avg kills", "–"] and tanks[289].kind == "premium"
    assert tanks[1393].last_battle and tanks[289].last_battle is None


def fits(s, *goals):
    s.ctl.update_preset({"filters": {"goals": list(goals)}, "no_repeat": False})
    return {t.ship_id for t in s.ctl.candidates()}


def test_the_goals_say_what_is_left_to_do_in_each_tank():
    def t(i, *leads, premium=False):
        return {"tank_id": i, "name": f"T{i}", "tier": 5, "type": "heavyTank", "nation": "uk", "tag": f"t{i}",
                "is_premium": premium, "next_tanks": {str(n): 1000 for n in leads} or None}
    rows = {r["tank_id"]: r for r in (t(1, 2, 3), t(2, 4), t(3, 99), t(4), t(5, premium=True))}
    stats = [{"tank_id": 1, "mark_of_mastery": 4, "random": {"battles": 4, "wins": 1}},
             {"tank_id": 2, "mark_of_mastery": 1, "random": {"battles": 4, "wins": 2}},
             {"tank_id": 5, "random": {"battles": 1, "wins": 1}}]   # saved before mastery was asked for
    none = {"targets": frozenset(), "played": frozenset(), "aces": frozenset()}

    def goals(owned_ids, **facts):
        out = add_goals(build(rows, stats, {}), rows, owned_ids, stats, {**none, **facts})
        return {i: set(x.goals) for i, x in out.items()}
    g = goals({1, 2, 5})
    assert g[1] == {"grinding", "under_50"}                      # has 2, but not 3 yet
    assert g[2] == {"grinding", "no_ace"} and g[5] == set()
    assert g[3] == {"unplayed", "no_ace"}                        # leads only to a tank the list doesn't know
    assert "grinding" not in goals({1, 3})[1]                    # 2 was sold, but he has had it
    g = goals({1, 2, 5}, played=frozenset({3, 4}), aces=frozenset({2}), targets=frozenset({2}))
    assert g[1] == {"under_50"} and g[2] == {"targets"} and g[3] == {"no_ace"}


def test_the_spin_follows_the_grind_targets_and_battles(make):
    make.sign_in()
    s = make()
    facts = {"targets": frozenset(), "played": frozenset(), "aces": frozenset()}
    s.facts = lambda: facts
    s.refresh()
    assert fits(s, "targets") == set() and fits(s, "unplayed") == {289}
    assert fits(s) == set(GARAGE)
    fits(s, "targets")
    facts = {**facts, "targets": frozenset({289})}
    s.sync()
    assert s.feed.state("selector")["pool_size"] == 1      # the page follows by itself
    assert fits(s, "targets", "unplayed") == {289}
    facts = {**facts, "played": frozenset({289})}
    s.sync()
    assert fits(s, "targets", "unplayed") == set()
    seq = s.feed.latest_seq()
    s.sync()                                         # nothing new: nothing sent
    assert s.feed.latest_seq() == seq
    with pytest.raises(ValueError, match="Unknown goal"):
        fits(s, "shiny")


def test_the_app_tells_the_spin_what_was_played(night):  # noqa: F811
    night.battle(tank=1393)
    assert 1393 in night.app.tank_facts["played"]


def test_pools_that_need_dates_are_not_offered(make):
    s = make()
    s.refresh()
    st = s.feed.state("selector")
    assert "stale" not in st["pool_help"] and "replays" in st["pool_help"]["recent"]
    assert st["words"]["classes"][3] == ["AT-SPG", "TD"] and "dusty" not in st["presets"]
    assert not any("SHIP" in label for label in st["presets"].values())
    assert TANK_WORDS.page()["place"] == "garage"


def test_pictures_come_from_the_games_own_packages(tmp_path):
    packages = tmp_path / "res" / "packages"
    packages.mkdir(parents=True)
    with zipfile.ZipFile(packages / "gui-part1.pkg", "w") as z:
        z.writestr("gui/maps/icons/vehicle/x380x304/cz08_t_25.png", b"smaller")
        z.writestr("gui/maps/icons/vehicle/x380x304/a03_m3_stuart.png", b"stuart")
    with zipfile.ZipFile(packages / "gui-part2.pkg", "w") as z:
        z.writestr("gui/maps/shop/vehicles/600x450/Cz08_T_25.png", b"large")
    pics = Pictures(lambda: tmp_path)
    assert pics.get("Cz08_T_25") == b"large" and pics.get("A03_M3_Stuart") == b"stuart"
    assert pics.get("../secret") is None and Pictures(lambda: None).get("Cz08_T_25") is None
    Path(packages / "gui-part2.pkg").write_bytes(b"half an update")
    assert pics.get("Cz08_T_25") is None


# ---- in the app -----------------------------------------------------------------------------------

LOCKED = {"ship_id": 65617, "name": "FV4602 Victorious", "tier": 10, "tier_roman": "X", "class_short": "HT",
          "nation_label": "UK"}


def unnamed(night):  # noqa: F811
    """A battle is under way, but the game's files don't say which tank it's in yet."""
    night.game.enter("128_last_frontier_v")
    for size in (50, 100):
        night.game.temp.write_bytes(opening(65617)[:size])
        night.run()


def lock(app, tank=LOCKED, **meta):
    app.selector_feed.source("wot").set_state({"locked": tank, "locked_meta": meta})


@pytest.fixture
def spin_night(night):  # noqa: F811
    drive(night.app, "new_game", {"mode": "freeplay", "ships": {"rule": "spin"}})
    return night


def test_the_locked_tank_is_on_the_overlay_and_stays_with_the_battle(spin_night):
    n = spin_night
    lock(n.app, challenge="Survive")
    unnamed(n)
    current = n.app.state()["current"]["ship"]
    assert current["name"] == "FV4602 Victorious" and current["selection"] == "Tank spin"
    n.game.temp.write_bytes(opening(65617))
    n.run(5)
    assert n.app.session.game["current"]["ship"]["ship_id"] == 65617
    lock(n.app, None)
    assert n.app.state()["current"]["ship"]["objective"] == "Survive" and n.app.state()["notices"] == []


def test_playing_a_different_tank_wins_over_the_locked_one(spin_night):
    n = spin_night
    lock(n.app)
    n.battle(tank=1393)
    st = n.app.state()
    assert st["current"]["ship"]["name"] == "Škoda T 25" and "selection" not in st["current"]["ship"]
    assert [x for x in st["notices"] if x == "Locked FV4602 Victorious, but you're in Škoda T 25"]
    n.leave()
    lock(n.app)
    n.battle()
    assert not n.app.state()["notices"]


def test_my_pick_ignores_a_locked_tank(night):  # noqa: F811
    drive(night.app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    lock(night.app)
    unnamed(night)
    assert night.app.state()["current"]["ship"] is None


def test_each_game_has_its_own_spin(make_app):  # noqa: F811
    FakeSelector.made.clear()
    app = make_app(selector_factory=FakeSelector, tank_selector_factory=lambda **kw: FakeSelector(**kw))
    for worker in app.selectors.values():
        worker.start()
        while worker.status != "ready":
            time.sleep(0.005)
    ships, tanks = app.selectors["wows"].app, app.selectors["wot"].app
    app.selector_feed.source("wows").set_state({"state": "spinning"})
    app.selector_feed.source("wot").set_state({"state": "idle", "for": "tanks"})
    assert app.feed.state("selector") == {"state": "spinning"}
    before = app.feed.latest_seq()
    drive(app, "title", {"title": "wot"})
    assert app.feed.state("selector")["for"] == "tanks"
    events = [e["type"] for m, e in app.feed.wait(before, {}, 0)[0] if m == "selector"]
    assert events == ["ship_cleared"]                # a ship spin on screen goes with its game
    app.selector_feed.source("wows").set_state({"state": "result"})
    assert app.feed.state("selector")["for"] == "tanks"
    drive(app, "ship_spin")
    assert ("hotkey", "spin") in tanks.calls and ships.calls == []
    assert [r["label"] for r in app.state()["ship_rules"]] == [
        "My pick", "Spin every battle", "Spin once, keep the tank"]
    drive(app, "title", {"title": "wows"})
    assert app.feed.state("selector") == {"state": "result"}
