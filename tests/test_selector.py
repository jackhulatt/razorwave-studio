"""Ship selector tests (brief 08): no network, temp files, a fake clock and seeded randomness."""

from __future__ import annotations

import json
import random
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from selector import owned as own
from selector.controller import SelectorController, career, class_counts, filters_from_form, load_presets
from selector.core import Filters, Preset, apply_filters, candidates, pick, pool_ships, weights
from selector.data import IMAGES_SCHEMA
from selector.server import start_server
from selector.ships import Ship, find_by_name, load_records, rate
from streamui.hub import OverlayHub
from wows.client import WGClient
from wows.db import connect as wg_connect

NOW = datetime(2026, 12, 6, 12, 0)
PKG = Path(__file__).resolve().parent.parent / "selector"


def mk(sid, name, tier=8, type_="Cruiser", nation="usa", battles=10, wins=5, dmg=500_000, days=10,
       premium=False, special=False):
    return Ship(sid, name, tier, nation, type_, premium, special, battles, wins, dmg, battles, battles // 2,
                NOW - timedelta(days=days) if days is not None else None)


@pytest.fixture
def fleet() -> dict[int, Ship]:
    ships = [
        mk(1, "Good Cruiser", wins=8, dmg=900_000),
        mk(2, "Bad Cruiser", wins=2, dmg=300_000),
        mk(3, "Okay Cruiser", wins=5, dmg=600_000),
        mk(4, "Never Played", battles=0, wins=0, dmg=0, days=None),
        mk(5, "Dusty DD", type_="Destroyer", tier=6, battles=3, wins=0, dmg=60_000, days=400, nation="japan"),
        mk(6, "Premium BB", type_="Battleship", tier=10, battles=6, wins=3, dmg=800_000, premium=True),
        mk(7, "[Test BB]", type_="Battleship", tier=10, battles=0, wins=0, dmg=0, special=True),
        mk(8, "Zaō", tier=10, battles=1, wins=1, dmg=90_000, days=2, nation="japan"),
    ]
    return rate({s.ship_id: s for s in ships})


# --- ratings, filters, pools, weighting --------------------------------------------------------

def test_scores_are_relative_to_jacks_own_class_and_tier(fleet):
    assert fleet[1].score > 1 > fleet[2].score
    assert fleet[4].score is None and fleet[5].score is None        # under 5 battles: unrated
    # Premium BB is the only rated tier X battleship: compared with itself (high band), so exactly 1.0
    assert fleet[6].score == pytest.approx(1.0)


def test_filters(fleet):
    ships = list(fleet.values())
    names = lambda f: {s.name for s in apply_filters(ships, f)}  # noqa: E731
    assert "[Test BB]" not in names(Filters())
    assert "[Test BB]" in names(Filters(include_test_ships=True))
    assert names(Filters(classes=["Destroyer"])) == {"Dusty DD"}
    assert names(Filters(tier_min=10, tier_max=10)) == {"Premium BB", "Zaō"}
    assert names(Filters(kinds=["premium"])) == {"Premium BB"}
    assert names(Filters(nations=["japan"])) == {"Dusty DD", "Zaō"}
    assert names(Filters(min_battles=6, max_battles=9)) == {"Premium BB"}
    with pytest.raises(ValueError):
        Filters.from_dict({"classes": ["Frigate"]})
    with pytest.raises(ValueError):
        Filters.from_dict({"tier_min": 9, "tier_max": 3})
    with pytest.raises(ValueError):
        Filters.from_dict({"colour": "red"})


def test_pools(fleet):
    ships = apply_filters(fleet.values(), Filters())
    names = lambda kind, n=15: [s.name for s in pool_ships(kind, ships, n, NOW)]  # noqa: E731
    assert names("worst", 1) == ["Bad Cruiser"]
    assert names("comfort", 1) == ["Good Cruiser"]
    assert names("least_played", 2) == ["Never Played", "Zaō"]
    assert set(names("stale")) == {"Never Played", "Dusty DD"}
    assert set(names("never_won")) == {"Never Played", "Dusty DD"}
    assert set(names("recent")) == {"Good Cruiser", "Bad Cruiser", "Okay Cruiser", "Premium BB", "Zaō"}
    with pytest.raises(ValueError):
        pool_ships("best_vibes", ships)


def test_weighting_leans_the_right_way_and_never_zeroes(fleet):
    ships = [fleet[1], fleet[2], fleet[3]]
    w = weights(ships, "worse")
    assert w[1] > w[2] > w[0] > 0
    w = weights([fleet[4], fleet[1]], "fewer_battles")
    assert w[0] > w[1] > 0
    w = weights([fleet[5], fleet[8]], "older", NOW)
    assert w[0] > w[1] > 0
    assert weights(ships, "uniform") == [1.0, 1.0, 1.0]
    rng = random.Random(1)
    counts = Counter(pick(ships, "worse", rng).name for _ in range(3000))
    assert counts["Bad Cruiser"] > counts["Okay Cruiser"] > counts["Good Cruiser"] > 0
    with pytest.raises(LookupError):
        pick([], "uniform")


def test_candidates_no_repeat_and_stable_order(fleet):
    p = Preset("x", "X", pool="all", no_repeat=True)
    all_ids = [s.ship_id for s in candidates(p, fleet.values(), now=NOW)]
    assert all_ids == sorted(all_ids) and 7 not in all_ids
    assert 2 not in {s.ship_id for s in candidates(p, fleet.values(), exclude={2}, now=NOW)}
    p.no_repeat = False
    assert 2 in {s.ship_id for s in candidates(p, fleet.values(), exclude={2}, now=NOW)}


def test_presets_file_loads_and_user_presets_override(tmp_path):
    presets = load_presets(PKG / "presets.toml")
    expected = {"any", "worst", "comfort", "least_played", "dusty", "never_won", "recent", "tier_x"}
    assert expected <= set(presets)
    assert presets["tier_x"].filters.tier_min == 10
    user = tmp_path / "presets.json"
    user.write_text(json.dumps({"worst": {"label": "BIN FIRE", "pool": "worst", "count": 5}}))
    assert load_presets(PKG / "presets.toml", user)["worst"].label == "BIN FIRE"
    with pytest.raises(ValueError):
        Preset.from_dict("bad", {"pool": "nope"})
    with pytest.raises(ValueError):
        Preset.from_dict("bad", {"weighting": "vibes"})
    with pytest.raises(ValueError):
        Preset.from_dict("bad", {"surprise": 1})


# --- controller ----------------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def controller(fleet, tmp_path, presets=None):
    events, clock = [], Clock()
    presets = presets or {"any": Preset("any", "ANY SHIP"), "worst": Preset("worst", "WORST", pool="worst",
                                                                           count=2, joke="good luck")}
    ctl = SelectorController(presets, events.append, user_presets_path=tmp_path / "p.json",
                             rng=random.Random(3), clock=clock, now=lambda: NOW, spin_seconds=6)
    ctl.set_data(fleet, set(fleet), {"source": "public"}, {})
    return ctl, events, clock


def test_spin_result_lock_flow(fleet, tmp_path):
    ctl, events, clock = controller(fleet, tmp_path)
    assert ctl.lock() is False                                     # nothing to lock yet
    assert ctl.spin("Jack (hotkey)")
    start = events[-1]
    assert start["type"] == "ship_spin_start" and start["mode"] == "wheel"
    assert start["source"] == "Jack (hotkey)"
    assert not ctl.spin()                                          # can't spin while spinning
    ctl.tick()
    assert ctl.state == "spinning"                                 # animation still running
    clock.t += 6
    ctl.tick()
    result = events[-1]
    assert ctl.state == "result" and result["type"] == "ship_spin_result"
    assert start["names"][start["winner_index"]] == result["ship"] == ctl.result.name
    assert result["card"]["name"] == result["ship"]
    assert ctl.lock() and ctl.state == "locked" and events[-1]["type"] == "ship_locked"
    assert ctl.history[-1]["locked"] is True
    snap = ctl.snapshot()
    assert snap["locked"]["name"] == result["ship"] and snap["state"] == "locked"
    ctl.clear()
    assert ctl.state == "idle" and ctl.snapshot()["locked"] is None


def test_reroll_is_flagged_and_no_repeat_holds_until_new_session(fleet, tmp_path):
    ctl, events, clock = controller(fleet, tmp_path)
    seen = []
    for i in range(7):                                              # 7 eligible ships (test ship excluded)
        assert ctl.spin()
        assert events[-1]["reroll"] is (i > 0)
        clock.t += 6
        ctl.tick()
        seen.append(ctl.result.ship_id)
    assert len(set(seen)) == 7                                      # never the same ship twice
    assert not ctl.spin() and events[-1]["type"] == "ship_error"    # pool used up
    ctl.new_session()
    assert ctl.spin()


def test_big_pools_use_the_reel_ending_on_the_winner(tmp_path):
    big = rate({i: mk(i, f"Ship {i}") for i in range(1, 30)})
    ctl, events, clock = controller(big, tmp_path)
    ctl.spin()
    ev = events[-1]
    assert ev["mode"] == "reel" and ev["winner_index"] == len(ev["names"]) - 1 and len(ev["names"]) > 20
    clock.t += 6
    ctl.tick()
    assert events[-1]["ship"] == ev["names"][-1]


def test_preset_select_edit_and_save(fleet, tmp_path):
    ctl, events, _ = controller(fleet, tmp_path)
    ctl.select_preset("worst")
    assert ctl.preset.pool == "worst"
    assert events[-1] == {"type": "ship_preset", "name": "worst", "label": "WORST"}
    ctl.update_preset({"count": 1, "filters": filters_from_form({"classes": ["Cruiser"], "min_battles": ""})})
    assert [s.name for s in ctl.candidates()] == ["Bad Cruiser"]
    assert ctl.presets["worst"].count == 2                          # edits don't touch the saved preset
    ctl.save_preset("My Worst!", "MY WORST")
    saved = json.loads((tmp_path / "p.json").read_text())
    assert saved["my_worst"]["count"] == 1 and saved["my_worst"]["label"] == "MY WORST"
    assert ctl.preset.name == "my_worst"
    with pytest.raises(ValueError):
        ctl.select_preset("nope")
    with pytest.raises(ValueError):
        ctl.save_preset("  ")
    with pytest.raises(ValueError):
        filters_from_form({"tier_min": 12})


# --- owned ships -------------------------------------------------------------------------------

class FakeWG:
    """Answers ships/stats like Wargaming: in_garage needs a valid token."""

    def __init__(self, port_ids, valid_tokens=("good",)):
        self.port_ids, self.valid, self.calls = port_ids, set(valid_tokens), []

    def __call__(self, url: str) -> dict:
        self.calls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if q.get("access_token") not in self.valid:
            return {"status": "error", "error": {"code": 407, "message": "INVALID_ACCESS_TOKEN"}}
        return {"status": "ok", "data": {q["account_id"]: [{"ship_id": i} for i in self.port_ids]}}



def store(tmp_path, post=None, clock=lambda: 1_800_000_000.0):
    return own.OwnedStore(tmp_path / "secrets" / "wg_token.json", tmp_path / "cache.json",
                          tmp_path / "owned.toml", "app", "eu", 42, post=post or (lambda u, d: {}),
                          clock=clock)


def test_owned_public_fallback_and_overrides(fleet, tmp_path):
    st = store(tmp_path)
    st.ensure_overrides_file()
    assert "add = []" in (tmp_path / "owned.toml").read_text()
    (tmp_path / "owned.toml").write_text('add = ["zao"]\nremove = ["bad cruiser", "Cruiser", "Yamato"]\n')
    res = st.resolve(fleet, {1, 2, 3}, client=None)
    assert res.source == "public" and res.ids == {1, 3, 8}     # Zaō added (accents ignored), Bad removed
    assert any("more than one" in p for p in res.problems) and any("Yamato" in p for p in res.problems)


def test_owned_token_cache_and_renewal(fleet, tmp_path):
    now = 1_800_000_000.0
    posted = []

    def post(url, data):
        posted.append((url, data))
        if data["access_token"] != "good":
            return {"status": "error", "error": {"code": 407, "message": "INVALID_ACCESS_TOKEN"}}
        return {"status": "ok", "data": {"access_token": "good", "account_id": 42,
                                         "expires_at": int(now + 14 * 86400)}}

    st = store(tmp_path, post=post, clock=lambda: now)
    own.save_token(st.token_path, own.Token("good", 42, "Razorwave", int(now + 3 * 86400)))   # 3 days left
    wg = FakeWG({1, 4, 6})
    client = WGClient("app", "https://api.worldofwarships.eu/wows/", fetch=wg, sleep=lambda s: None)
    res = st.resolve(fleet, {1, 2, 3}, client)
    assert res.source == "token" and res.ids == {1, 4, 6}             # includes never-played ship 4
    assert posted and posted[0][0] == "https://api.worldoftanks.eu/wot/auth/prolongate/"
    assert own.load_token(st.token_path).days_left(now) == pytest.approx(14)
    assert "in_garage=1" in wg.calls[0] and "access_token=good" in wg.calls[0]

    # token goes bad: use the cached port list, then the public list once the cache is too old
    own.save_token(st.token_path, own.Token("revoked", 42, "Razorwave", int(now + 10 * 86400)))
    res = st.resolve(fleet, {1, 2, 3}, client)
    assert res.source == "cache" and res.ids == {1, 4, 6} and "sign in again" in res.note
    st.clock = lambda: now + 40 * 86400
    assert st.resolve(fleet, {1, 2, 3}, client).source == "public"


def test_owned_without_fetch_uses_cache_note(fleet, tmp_path):
    st = store(tmp_path)
    st.cache_path.write_text(json.dumps({"fetched_at": 1_800_000_000.0 - 86400, "ids": [1, 2]}))
    own.save_token(st.token_path, own.Token("good", 42, "R", 1_800_000_000 + 9 * 86400))
    res = st.resolve(fleet, {3}, client=None, fetch=False)
    assert res.source == "cache" and "Refresh" in res.note


def test_login_url_and_callback():
    url = own.login_url("app", "eu", "http://127.0.0.1:8766/auth/callback", now=1000)
    assert url.startswith("https://api.worldoftanks.eu/wot/auth/login/?")
    assert "redirect_uri=http%3A%2F%2F127.0.0.1%3A8766%2Fauth%2Fcallback" in url
    assert f"expires_at={1000 + 14 * 86400}" in url
    tok = own.token_from_callback(
        "status=ok&access_token=abc&nickname=Razorwave&account_id=42&expires_at=99", 42)
    assert tok == own.Token("abc", 42, "Razorwave", 99)
    with pytest.raises(ValueError, match="didn't complete"):
        own.token_from_callback("status=error&message=AUTH_CANCEL")
    with pytest.raises(ValueError, match="not the channel"):
        own.token_from_callback("status=ok&access_token=abc&nickname=Alt&account_id=7&expires_at=99", 42)
    with pytest.raises(ValueError, match="missing"):
        own.token_from_callback("status=ok&nickname=Alt")


# --- database ----------------------------------------------------------------------------------

def test_ship_cards_use_largest_available_image(tmp_path):
    db = tmp_path / "ships.duckdb"
    with wg_connect(db) as con:
        con.execute(IMAGES_SCHEMA)
        con.execute("INSERT INTO wg_ships (ship_id, name, tier, nation, type) "
                    "SELECT id, 'Ship ' || id, 10, 'usa', 'Cruiser' FROM range(1, 5) AS ships(id)")
        con.execute("INSERT INTO wg_ship_images (ship_id, large, medium, small) VALUES "
                    "(1, 'large', 'medium', 'small'), (2, NULL, 'medium', 'small'), "
                    "(3, ' ', '', 'small'), (4, NULL, NULL, NULL)")
    ships, _ = load_records(db, 42)
    assert [ships[i].to_card()["image"] for i in range(1, 5)] == ["large", "medium", "small", None]


def test_load_records_from_duckdb(tmp_path):
    db = tmp_path / "t.duckdb"
    con = wg_connect(db)
    con.execute("INSERT INTO wg_ships (ship_id, name, tier, nation, type, is_premium, is_special) VALUES "
                "(1, 'Salem', 10, 'usa', 'Cruiser', false, true), (2, 'Thor', 10, 'europe', 'Battleship', "
                "false, false)")
    con.execute("INSERT INTO wg_snapshots VALUES ('2026-12-01', 42, 'daily', NULL, 10), "
                "('2026-12-05', 42, 'session-end', NULL, 12)")
    con.execute("INSERT INTO wg_account_ship_stats_snapshots (snapshot_at, account_id, ship_id, battles, "
                "wins, damage_dealt, frags, survived_battles, last_battle_time) VALUES "
                "('2026-12-01', 42, 1, 10, 5, 1000, 3, 2, NULL), ('2026-12-05', 42, 1, 12, 6, 1200, 4, 3, "
                "'2026-12-05 03:04:35')")
    con.close()
    ships, info = load_records(db, 42)
    assert ships[1].battles == 12 and ships[1].kind == "special" and ships[2].battles == 0
    assert info["stats_ship_ids"] == {1} and info["snapshot_kind"] == "session-end"
    assert find_by_name(ships, "THOR")[0].ship_id == 2
    card = ships[1].to_card()
    assert card["tier_roman"] == "X" and card["class_label"] == "cruiser" and card["win_rate"] == 50.0
    duckdb.connect(str(db)).close()


# --- server ------------------------------------------------------------------------------------

def test_server_pages_commands_auth_and_shared_assets(tmp_path):
    hub = OverlayHub({"ship_spin_start"})
    hub.set_state({"state": "idle"})
    received, tokens = [], []

    def command(cmd, payload):
        if cmd == "boom":
            raise ValueError("no ships")
        received.append((cmd, payload))
        return {"message": "done"}

    def callback(query):
        tokens.append(query)
        return True, "Signed in as Razorwave."

    server = start_server(hub, command, lambda: "https://api.worldoftanks.eu/wot/auth/login/?x=1",
                          callback, port=0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for page in ("/selector", "/spin", "/card", "/banner"):
            assert b"/theme.css" in urllib.request.urlopen(base + page).read()
        assert urllib.request.urlopen(base + "/theme.css").headers["Content-Type"].startswith("text/css")
        assert len(urllib.request.urlopen(base + "/fonts/Anton-Regular.ttf").read()) > 100_000
        assert b"ChaosSound" in urllib.request.urlopen(base + "/sounds.js").read()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/fonts/..%2F..%2Fstatic.py")
        assert json.load(urllib.request.urlopen(base + "/state")) == {"state": "idle"}

        def post(cmd, body, header=True):
            req = urllib.request.Request(base + "/api/" + cmd, data=json.dumps(body).encode(),
                                         headers={"X-Selector": "1"} if header else {})
            return urllib.request.urlopen(req)

        assert json.load(post("spin", {"source": "x"})) == {"ok": True, "message": "done"}
        assert received == [("spin", {"source": "x"})]
        with pytest.raises(urllib.error.HTTPError) as err:
            post("spin", {}, header=False)
        assert err.value.code == 403 and len(received) == 1
        with pytest.raises(urllib.error.HTTPError) as err:
            post("boom", {})
        assert err.value.code == 400 and json.load(err.value)["error"] == "no ships"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        with pytest.raises(urllib.error.HTTPError) as err:
            opener.open(base + "/auth/login")
        assert err.value.code == 302 and err.value.headers["Location"].startswith("https://api.worldoftanks.eu")
        page = urllib.request.urlopen(base + "/auth/callback?status=ok&access_token=t").read()
        assert b"SIGNED IN" in page and tokens == ["status=ok&access_token=t"]
    finally:
        server.shutdown()


def test_hub_only_pushes_listed_events():
    hub = OverlayHub({"ship_spin_start"})
    hub.publish_event({"type": "ship_auth"})
    hub.publish_event({"type": "ship_spin_start"})
    events, *_ = hub.wait(0, 0, timeout=0)
    assert [e["type"] for _, e in events] == ["ship_spin_start"]
    done = threading.Event()
    threading.Thread(target=lambda: (hub.wait(1, 0, timeout=5), done.set())).start()
    hub.set_state({"x": 1})
    assert done.wait(2)


def test_class_counts_in_fixed_order_without_empty_classes():
    from selector.ships import Ship
    ships = [Ship(1, "A", 8, "usa", "Battleship"), Ship(2, "B", 8, "usa", "Destroyer"),
             Ship(3, "C", 8, "usa", "Destroyer")]
    assert list(class_counts(ships).items()) == [("DD", 2), ("BB", 1)]


def test_career_totals_and_most_played():
    from selector.ships import Ship
    played = [Ship(1, "A", 8, "usa", "Destroyer", battles=100, wins=60),
              Ship(2, "B", 8, "usa", "Cruiser", battles=50, wins=20),
              Ship(3, "C", 8, "usa", "Cruiser")]
    c = career(played, played[:2])
    assert (c["battles"], c["wins"], c["win_rate"], c["ships_owned"]) == (150, 80, 53.3, 2)
    assert [m["name"] for m in c["most_played"]] == ["A", "B"]
    assert career([], [])["win_rate"] is None
