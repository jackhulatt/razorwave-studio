"""Wargaming module tests: fake API responses, in-memory DuckDB, no network."""

from __future__ import annotations

import urllib.parse

import pandas as pd
import pytest

from wows import report, sync
from wows.client import WGClient, WGError
from wows.db import connect

ACCOUNT = 504728957
THOR, SALEM, NEW = 1001, 1002, 1003


def ok(data, meta=None):
    return {"status": "ok", "meta": meta or {"count": len(data or {})}, "data": data}


def ship(ship_id, name, tier=10, type_="Battleship", nation="europe", profile=None):
    return {"ship_id": ship_id, "name": name, "tier": tier, "type": type_, "nation": nation,
            "is_premium": False, "is_special": False, "price_credit": 21_000_000, "price_gold": 0,
            "description": f"{name} description.", "default_profile": profile or {}}


THOR_PROFILE = {
    "battle_level_range_min": 10, "battle_level_range_max": 11,
    "hull": {"health": 72700},
    "mobility": {"max_speed": 33.0, "turning_radius": 840, "rudder_time": 16.2},
    "concealment": {"detect_distance_by_ship": 15.6, "detect_distance_by_plane": 10.0},
    "artillery": {"slots": {"0": {"name": "406 mm/48", "barrels": 3, "guns": 3}},
                  "shells": {"HE": {"damage": 5700, "burn_probability": 36.0, "bullet_speed": 900},
                             "AP": {"damage": 13650, "bullet_speed": 900}},
                  "gun_rate": 2.4, "shot_delay": 25.0, "rotation_time": 40.0, "distance": 21.7},
    "torpedoes": {"slots": {"0": {"name": "533 mm Quad", "barrels": 4, "guns": 4}}, "reload_time": 115,
                  "max_damage": 17500, "torpedo_speed": 70, "distance": 15.0, "visibility_dist": 1.5},
    "atbas": {"distance": 7.3, "slots": {"0": {"name": "120 mm HE"}}},
    "anti_aircraft": {"defense": 96},
}


def pvp(battles, wins, damage, frags, survived, xp=0):
    return {"battles": battles, "wins": wins, "losses": battles - wins, "draws": 0,
            "damage_dealt": damage, "frags": frags, "survived_battles": survived, "xp": xp,
            "main_battery": {"shots": 10 * battles, "hits": 3 * battles},
            "torpedoes": {"shots": 0, "hits": 0}, "max_damage_dealt": 150_000, "max_frags_battle": 4}


class FakeAPI:
    """Routes requests by method path. `stats` can be swapped between snapshots."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.ships = {str(THOR): ship(THOR, "Thor", profile=THOR_PROFILE),
                      str(SALEM): ship(SALEM, "Salem", type_="Cruiser", nation="usa"),
                      str(NEW): ship(NEW, "Göteborg", tier=9, type_="Destroyer")}
        self.stats = [{"account_id": ACCOUNT, "ship_id": THOR, "pvp": pvp(10, 5, 800_000, 8, 4),
                       "last_battle_time": 1_786_000_000},
                      {"account_id": ACCOUNT, "ship_id": SALEM, "pvp": pvp(20, 8, 1_200_000, 16, 4)}]

    def __call__(self, url: str) -> dict:
        parsed = urllib.parse.urlparse(url)
        method = parsed.path.split("/wows/", 1)[1].strip("/")
        params = dict(urllib.parse.parse_qsl(parsed.query))
        self.calls.append((method, params))
        if method == "encyclopedia/info":
            return ok({"game_version": "15.11.0"})
        if method == "encyclopedia/ships":
            items = sorted(self.ships.items())
            limit, page = int(params["limit"]), int(params["page_no"])
            chunk = dict(items[(page - 1) * limit: page * limit])
            return ok(chunk, {"count": len(chunk), "page_total": -(-len(items) // limit), "page": page})
        if method == "account/list":
            return ok([{"account_id": ACCOUNT, "nickname": "Razorwave"}])
        if method == "account/info":
            return ok({str(ACCOUNT): {"hidden_profile": False, "stats_updated_at": 1_786_000_100,
                                      "created_at": 1_400_000_000}})
        if method == "ships/stats":
            return ok({str(ACCOUNT): self.stats})
        return {"status": "error", "error": {"code": 404, "message": "METHOD_NOT_FOUND"}}


@pytest.fixture
def api():
    return FakeAPI()


@pytest.fixture
def client(api):
    return WGClient("test-app", "https://api.example/wows/", fetch=api, min_interval=0, sleep=lambda s: None)


@pytest.fixture
def con():
    c = connect(":memory:")
    yield c
    c.close()


# --- client -------------------------------------------------------------------------------------

def test_client_sends_application_id_and_joins_lists(api, client):
    client.get("account/info", account_id=[1, 2], fields=None)
    method, params = api.calls[-1]
    assert params == {"application_id": "test-app", "account_id": "1,2"}


def test_paginate_walks_every_page(api, client):
    pages = list(client.paginate("encyclopedia/ships", limit=2))
    assert len(pages) == 2
    assert {k for p in pages for k in p} == set(api.ships)
    assert [c[1]["limit"] for c in api.calls] == ["2", "2"]


def test_client_retries_rate_limit_then_succeeds():
    responses = [{"status": "error", "error": {"code": 407, "message": "REQUEST_LIMIT_EXCEEDED"}},
                 ok({"x": 1})]
    sleeps = []
    c = WGClient("a", "https://api.example/wows/", fetch=lambda url: responses.pop(0),
                 min_interval=0, sleep=sleeps.append)
    assert c.get("encyclopedia/info") == {"x": 1}
    assert sleeps == [1.0]


def test_client_raises_on_other_errors(client):
    with pytest.raises(WGError, match="METHOD_NOT_FOUND"):
        client.get("encyclopedia/nonexistent")


def test_client_requires_application_id():
    with pytest.raises(ValueError, match="WG_APPLICATION_ID"):
        WGClient("", "https://api.example/wows/")


# --- encyclopedia & account -----------------------------------------------------------------------

def test_sync_encyclopedia_flattens_profiles(con, client):
    assert sync.sync_encyclopedia(con, client) == 3
    row = con.execute("SELECT * FROM wg_ship_profiles WHERE ship_id = ?", [THOR]).df().iloc[0]
    assert row["health"] == 72700 and row["main_reload_s"] == 25.0
    assert row["main_battery"] == "3x3 406 mm/48" and row["torp_launchers"] == "4x4 533 mm Quad"
    assert row["secondary_range_km"] == 7.3 and row["detect_ship_km"] == 15.6
    assert con.execute("SELECT game_version FROM wg_ships LIMIT 1").fetchall() == [("15.11.0",)]
    # Re-syncing replaces rather than duplicates
    sync.sync_encyclopedia(con, client)
    assert con.execute("SELECT COUNT(*) FROM wg_ships").fetchall() == [(3,)]


def test_ensure_account_looks_up_once(con, client, api):
    assert sync.ensure_account(con, client, "Razorwave", "eu") == ACCOUNT
    n = len(api.calls)
    assert sync.ensure_account(con, client, "razorwave", "eu") == ACCOUNT
    assert len(api.calls) == n


# --- sessions ------------------------------------------------------------------------------------

def test_session_diff_end_to_end(con, client, api):
    sync.sync_encyclopedia(con, client)
    sid = sync.session_start(con, client, ACCOUNT, label="no-zoom challenge")
    # Play: 2 Thor battles (1 win, 200k dmg, 3 kills, survived once) and a first Göteborg battle
    api.stats = [{"account_id": ACCOUNT, "ship_id": THOR, "pvp": pvp(12, 6, 1_000_000, 11, 5)},
                 api.stats[1],
                 {"account_id": ACCOUNT, "ship_id": NEW, "pvp": pvp(1, 0, 30_000, 0, 0)}]
    assert sync.session_end(con, client, ACCOUNT) == sid
    diff, totals, info = sync.load_session_diff(con, sid)

    assert list(diff["name"]) == ["Thor", "Göteborg"]  # Salem unplayed, so left out
    thor = diff.iloc[0]
    assert thor["battles"] == 2 and thor["sess_dmg"] == 100_000 and thor["life_dmg"] == 80_000
    assert thor["sess_wr"] == 50 and thor["sess_kills"] == 1.5 and thor["life_kills"] == 0.8
    assert pd.isna(diff.iloc[1]["life_dmg"])  # first battles in a ship: no lifetime baseline

    assert totals["battles"] == 3 and totals["sess_dmg"] == pytest.approx(230_000 / 3)
    assert totals["life_dmg"] == 80_000  # only ships with history count towards the expectation

    text = report.session_report(diff, totals, info)
    assert "no-zoom challenge" in text and "100,000 vs 80,000" in text and "(new)" in text


def test_session_end_can_be_rerun_when_wargaming_lags(con, client, api):
    sync.sync_encyclopedia(con, client)
    sid = sync.session_start(con, client, ACCOUNT)
    sync.session_end(con, client, ACCOUNT)
    diff, totals, info = sync.load_session_diff(con, sid)
    assert diff.empty and "No new random battles" in report.session_report(diff, totals, info)
    api.stats = [{"account_id": ACCOUNT, "ship_id": THOR, "pvp": pvp(11, 6, 900_000, 9, 5)}, api.stats[1]]
    sync.session_end(con, client, ACCOUNT, sid)
    diff, _, _ = sync.load_session_diff(con, sid)
    assert list(diff["battles"]) == [1]


def test_unended_session_is_reported(con, client):
    sid = sync.session_start(con, client, ACCOUNT)
    with pytest.raises(LookupError, match="hasn't ended"):
        sync.load_session_diff(con, sid)


# --- ship card -----------------------------------------------------------------------------------

def test_ship_card_and_accent_insensitive_search(con, client):
    sync.sync_encyclopedia(con, client)
    sync.snapshot_account(con, client, sync.ensure_account(con, client, "Razorwave", "eu"))
    hits = report.find_ships(con, "thor")
    assert list(hits["name"]) == ["Thor"]
    mine = con.execute("SELECT * FROM wg_account_ship_stats_snapshots WHERE ship_id = ?", [THOR]).df()
    card = report.ship_card(hits.iloc[0], mine.iloc[0])
    assert "THOR  ·  Tier X European Battleship" in card
    assert "HP 72,700" in card and "Reload 25 s" in card and "Torpedoes".upper() in card
    assert "10 battles · 50.0% WR · 80,000 avg dmg" in card
    assert list(report.find_ships(con, "goteborg")["name"]) == ["Göteborg"]
    assert report.find_ships(con, "zzz").empty
