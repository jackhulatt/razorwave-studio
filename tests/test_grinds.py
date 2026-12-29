"""Grind targets and the two cards: XP from replays (on stream or not), targets that move up, and whose
turn it is in the corner."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from live.tanks.grinds import (
    ASK_AGAIN,
    ASK_EVERY,
    MOD_FILE,
    STALE,
    Grinds,
    GrindThread,
    module_cost,
    module_path,
    read_garage,
    read_update,
)
from live.tanks.vehicles import Vehicles
from tests.test_live import drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_tanks import LIST, T0, game, night, replay  # noqa: F401 - fixtures

SKODA, T17, KON, END, PREMIUM = 1393, 4977, 1649, 5000, 65617


@pytest.fixture
def grinds(tmp_path):
    v = Vehicles(tmp_path / "v.json", lambda: LIST)
    v.load()
    now = SimpleNamespace(time=1000.0)
    g = Grinds(v, clock=lambda: now.time)
    g.now = now
    return g


def target(g, tank=SKODA, to=T17, xp="10,000", **more):
    g.set({"tank_id": tank, "next_id": to, "xp": xp, **more})
    return g.get(tank)


def row(g, tank=SKODA, **more):
    return next((r for r in g.rows(**more) if r["tank_id"] == tank), None)


def names(g):
    return [r["name"] for r in g.rows()]


def test_a_battle_counts_once_and_only_if_it_came_after_the_typed_xp(grinds):
    target(grinds, pin=True)
    assert grinds.rows()[0] | {"choices": 0} == {
        "tank_id": SKODA, "name": "Škoda T 25", "next_id": T17, "next": "Škoda T 17",
        "need": 50750, "xp": 10000, "known": True, "ready": False, "researched": False,
        "in_battle": False, "pinned": True, "auto": True, "missing": 0, "modules": 0, "price": 50750,
        "exact_at": None, "added": 0, "choices": 0}
    assert grinds.count(SKODA, 500, 900, 9999) is None               # already on the tank
    first = grinds.count(SKODA, 800, 1100, 6232)                     # left early, over after he typed it
    assert first == {"next": "Škoda T 17", "before": 10000, "after": 16232, "need": 50750}
    assert grinds.count(SKODA, 800, 1100, 6232) == first             # read twice, counted once
    assert grinds.count(PREMIUM, 1200, 1300, 5000) is None           # leads nowhere: no bar
    assert row(grinds)["xp"] == 16232 and row(grinds)["added"] == 1
    grinds.count(SKODA, 2000, 2100, 40000)
    assert row(grinds, waiting={SKODA})["ready"] and row(grinds, waiting={SKODA})["in_battle"]


def test_whatever_he_plays_shows_up_by_itself(grinds):
    grinds.played(SKODA, 2000)
    grinds.count(SKODA, 2000, 2500, 6000)
    r = row(grinds)
    assert not r["known"] and r["xp"] == 6000 and r["next"] is None and not r["ready"]    # no guessing
    grinds.update(said(2504, 18000))                                 # the game says what's on it
    r = row(grinds)
    assert r["known"] and r["xp"] == 18000 and r["exact_at"] == 2504 and r["added"] == 0
    assert {c["id"] for c in r["choices"]} == {T17, KON}
    grinds.battle_counts({KON: 12})                                  # he has played one of them before
    assert row(grinds)["next"] == "Škoda T 17"
    assert grinds.count(SKODA, 3000, 3500, 1000)["after"] == 19000
    grinds.played(PREMIUM, 4000)                                     # leads nowhere: kept, not on stream
    grinds.count(PREMIUM, 4000, 4500, 70)
    assert names(grinds) == ["Škoda T 25"]
    assert [(o["name"], o["xp"], o["can_pin"]) for o in grinds.others()] == [("FV4602 Victorious", 70, False)]


def line(grinds, n):
    """`n` more tanks that lead somewhere, 100 upwards."""
    for i in range(100, 100 + n):
        grinds.vehicles.rows[i] = {"next_tanks": {str(END): 500}, "name": f"Tank {i}", "tier": 5}
        grinds.vehicles.tanks[i] = {"name": f"Tank {i}"}


def test_the_last_four_he_played_are_on_stream_and_pins_stay(grinds):
    line(grinds, 6)
    for i in range(100, 105):
        grinds.played(i, 1000 + i)
    assert names(grinds) == ["Tank 104", "Tank 103", "Tank 102", "Tank 101"]
    grinds.pin(100)
    assert names(grinds) == ["Tank 100", "Tank 104", "Tank 103", "Tank 102"]
    grinds.pin(100, False)
    grinds.hide(104)
    assert names(grinds) == ["Tank 103", "Tank 102", "Tank 101", "Tank 100"]
    grinds.played(104, 5000)                                         # hidden until he says otherwise
    grinds.count(104, 5000, 5100, 60)
    assert "Tank 104" not in names(grinds)
    assert [(o["name"], o["hidden"], o["xp"]) for o in grinds.others()] == [("Tank 104", True, 60)]
    grinds.hide(104, False)
    assert names(grinds)[0] == "Tank 104"
    grinds.pin(100)
    grinds.played(105, 5000 + STALE)                                 # a week later: only what he pinned stays
    assert names(grinds) == ["Tank 100", "Tank 105"]
    for i in (101, 102, 103):
        grinds.pin(i)
    with pytest.raises(ValueError, match="unpin one"):
        grinds.pin(105)
    with pytest.raises(ValueError, match="hasn't seen"):
        grinds.pin(77)


def test_a_researched_tank_starts_from_zero(grinds):
    grinds.played(SKODA, 2000)
    grinds.update(said(2400, 300, [T17, 98]))                        # he researched it, and hasn't played it
    r = row(grinds)
    assert r["researched"] and r["next"] == "Škoda T 17"             # nobody had to pick
    grinds.played(T17, 3000)
    grinds.count(T17, 3000, 3500, 700)
    r = row(grinds, T17)
    assert names(grinds) == ["Škoda T 17"] and r["known"] and (r["xp"], r["next"]) == (700, "Konštrukta")


def test_the_order_things_are_read_in_doesnt_matter(grinds):
    """The app was closed: the battles come first and the log second, or the other way round."""
    battles = [(SKODA, 2000, 2400, 6000), (T17, 3000, 3400, 700), (T17, 3500, 3900, 800)]
    log = [said(2403, 57000), said(2450, 6250, [T17, 98]),
           {"at": 3404, "xp": {T17: 750}, "unlocks": [], "bonus": True}]

    def run(steps):
        g = Grinds(grinds.vehicles, clock=lambda: 1000.0)
        for s in steps:
            if isinstance(s, dict):
                g.update(s)
            else:
                g.played(s[0], s[1])
                g.count(*s)
        return g.rows(), g.others()
    first = run([*battles, *log])
    assert first == run([*log, *battles]) == run([*battles, *log, *battles, *log])
    assert (first[0][0]["name"], first[0][0]["xp"], first[0][0]["added"]) == ("Škoda T 17", 1550, 1)
    assert [(o["name"], o["xp"]) for o in first[1]] == [("Škoda T 25", 6250)]


def test_changing_a_target(grinds):
    target(grinds, pin=True)
    grinds.count(SKODA, 1100, 1200, 500)
    grinds.set({"tank_id": SKODA, "next_id": T17, "need": "61,300"})      # XP left alone: keeps counting
    assert (row(grinds)["xp"], row(grinds)["need"], row(grinds)["auto"]) == (10500, 61300, False)
    grinds.set({"tank_id": SKODA, "next_id": T17, "need": "auto"})
    assert row(grinds)["need"] == 50750 and row(grinds)["auto"]
    grinds.now.time = 1300
    grinds.set({"tank_id": SKODA, "next_id": KON, "xp": 3000})            # he spent some
    assert (row(grinds)["xp"], row(grinds)["need"]) == (3000, 57950)
    assert grinds.count(SKODA, 1100, 1200, 500) is None                   # not added again


def test_he_picks_which_tank_to_go_for_after_researching_another(grinds):
    grinds.now.time = 9000.0
    grinds.in_garage({"at": 1000, "xp": {SKODA: 100}, "unlocks": [SKODA]})
    grinds.played(SKODA, 2000)
    grinds.count(SKODA, 2000, 2100, 900)
    grinds.in_garage({"at": 3000, "xp": {SKODA: 1000}, "unlocks": [SKODA, T17]})
    r = row(grinds)
    assert r["next_id"] == T17 and r["researched"]
    assert {c["id"]: c["got"] for c in r["choices"]} == {T17: True, KON: False}
    target(grinds, to=KON, xp=None)                                  # the XP stays as it is
    r = row(grinds)
    assert (r["next_id"], r["researched"], r["xp"], r["known"]) == (KON, False, 1000, True)
    assert r["need"] == grinds.next_tanks(SKODA)[KON]
    grinds.in_garage({"at": 4000, "xp": {SKODA: 1500}, "unlocks": [SKODA, T17]})
    grinds.played(T17, 5000)                                         # playing the other one changes nothing
    grinds.played(SKODA, 6000)
    assert row(grinds)["next_id"] == KON and row(grinds)["xp"] == 1500 and not grinds.undo


def test_a_finished_tank_can_go_for_another_one(grinds):
    target(grinds, xp="60,000")
    grinds.played(SKODA, 2000)
    grinds.played(T17, 3000)
    assert row(grinds) is None and grinds.undo
    other = next(o for o in grinds.others() if o["tank_id"] == SKODA)
    assert {c["id"]: c["got"] for c in other["choices"]} == {T17: True, KON: False}
    grinds.now.time = 4000.0
    target(grinds, to=KON, xp=None)
    assert row(grinds)["next_id"] == KON and grinds.undo is None


def test_what_can_be_a_target(grinds):
    for bad in ({"tank_id": PREMIUM, "next_id": T17}, {"tank_id": 77, "next_id": T17}, {},
                {"tank_id": SKODA, "next_id": END}, {"tank_id": SKODA, "next_id": T17, "xp": "lots"},
                {"tank_id": SKODA, "next_id": T17, "xp": -5},
                {"tank_id": SKODA, "next_id": T17, "need": 0.5}):
        with pytest.raises(ValueError):
            grinds.set(bad)
    assert grinds.tanks == {}
    with pytest.raises(ValueError, match="doesn't lead"):
        grinds.set({"tank_id": END, "next_id": T17})
    grinds.set({"tank_id": SKODA, "next_id": T17, "pin": True})           # never played: pinned all the same
    assert row(grinds)["pinned"] and not row(grinds)["known"]


def test_playing_the_next_tank_moves_the_target_and_its_pin_up(grinds):
    grinds.module_paths({f"{T17}-{KON}": {8: 10000}})
    grinds.now.time = 5000
    grinds.played(SKODA, 2000)
    target(grinds, pin=True)
    grinds.played(T17, 5000)
    r = grinds.rows()[0]                     # one way on: picked, modules included, XP from zero
    assert (r["name"], r["next"], r["need"], r["xp"]) == ("Škoda T 17", "Konštrukta", 100000, 0)
    assert r["modules"] == 10000 and r["known"] and r["pinned"]
    assert names(grinds) == ["Škoda T 17"] and "Škoda T 25 is finished" in grinds.undo_text()
    assert grinds.count(T17, 5010, 5900, 700)["after"] == 700
    grinds.take_back()
    assert names(grinds) == ["Škoda T 25", "Škoda T 17"] and grinds.undo_text() is None
    assert row(grinds)["pinned"] and not row(grinds, T17)["pinned"]
    grinds.played(T17, 6000)                                 # he said no: it stays
    assert names(grinds) == ["Škoda T 25", "Škoda T 17"]


def test_going_back_to_a_finished_tank_looks_for_what_is_left(grinds):
    grinds.played(SKODA, 2000)
    grinds.update(said(2400, 300, [T17]))
    grinds.played(T17, 3000)
    assert names(grinds) == ["Škoda T 17"]
    grinds.played(SKODA, 4000)
    assert row(grinds)["next"] == "Konštrukta" and row(grinds)["xp"] == 300 and not row(grinds)["researched"]
    grinds.update(said(2400, 300, [T17]))                    # an old line again
    assert row(grinds)["next"] == "Konštrukta"
    grinds.played(KON, 5000)
    assert row(grinds) is None                               # nothing after it he doesn't have
    with pytest.raises(ValueError, match="nothing left"):
        grinds.pin(SKODA)


def test_a_finished_one_makes_room_once_he_plays_another(grinds):
    line(grinds, 1)
    grinds.played(SKODA, 2000)
    grinds.update(said(2400, 300, [T17]))
    assert names(grinds) == ["Škoda T 25"]
    grinds.played(100, 3000)
    assert names(grinds) == ["Tank 100"]


def test_an_old_tank_list_never_drops_a_target(grinds):
    target(grinds, pin=True)
    grinds.vehicles.rows[T17] = {k: v for k, v in LIST[str(T17)].items() if k != "next_tanks"}
    grinds.played(T17, 2000)
    assert row(grinds)


def test_wargamings_count_shows_missing_results_when_two_answers_agree(grinds):
    t = target(grinds, pin=True)
    grinds.battle_counts({SKODA: 20})
    grinds.battle_counts({SKODA: 21})                        # it was still catching up when he set it
    assert grinds.get(SKODA)["battles0"] == 21
    grinds.now.time += 5000
    grinds.count(SKODA, 2000, 2100, 10)
    for n, missing in ((22, 0), (23, 0), (24, 1)):
        grinds.battle_counts({SKODA: n})
        assert row(grinds)["missing"] == missing
    grinds.set({"tank_id": SKODA, "next_id": T17, "xp": 12000})
    assert row(grinds)["missing"] == 0 and t is grinds.get(SKODA)


def test_records_survive_a_restart(grinds):
    target(grinds, pin=True)
    grinds.count(SKODA, 1100, 1200, 500)
    grinds.update(said(1300, None, [2, 77]))
    grinds.scanned([{"saved_at": 9000.0}])
    saved = json.loads(json.dumps(grinds.to_dict()))
    again = Grinds(grinds.vehicles, saved)
    assert again.rows() == grinds.rows() and again.to_dict() == grinds.to_dict()
    assert again.wanted()["since"] < 9000                    # however long the app stays closed
    for bad in (None, [], {"version": 99}, {"version": 2, "tanks": [{"tank_id": "x"}, 3]},
                {"version": 1, "targets": [{"tank_id": "x"}, 3]}):
        assert Grinds(grinds.vehicles, bad).tanks == {}


def test_the_targets_he_set_before_come_along(grinds):
    old = {"next_id": T17, "need": 61300, "base": 100, "since": 500.0, "counted": {}, "battles0": 3,
           "missing": 0, "missing_now": 0, "auto": False, "check": False, "stay": False}
    v1 = {"version": 1, "targets": [
              {**old, "tank_id": T17, "next_id": KON, "need": 90000, "auto": True, "check": True,
               "counted": {f"900-{T17}": 70}, "unlocked": [SKODA, 77], "log_at": 950.0},
              {**old, "tank_id": KON, "next_id": END}],
          "undo": {"target": {**old, "tank_id": SKODA, "counted": {f"800-{SKODA}": 11}}, "new_id": T17}}
    g = Grinds(grinds.vehicles, v1, clock=lambda: 1000.0)
    assert names(g) == ["Škoda T 17", "Konštrukta"]
    assert (row(g, KON)["xp"], row(g, KON)["need"], row(g, T17)["known"]) == (100, 61300, False)
    assert g.unlocked == {77: 950.0} and g.have == {SKODA}
    assert [(o["name"], o["xp"]) for o in g.others()] == [("Škoda T 25", 111)]
    g.take_back()
    assert "Škoda T 25" in names(g)


def test_the_modules_before_a_tank():
    tree = {"1": {"is_default": True, "price_xp": 0, "next_modules": [2], "next_tanks": None},
            "2": {"is_default": False, "price_xp": 5500, "next_modules": [3], "next_tanks": None},
            "3": {"is_default": False, "price_xp": 5050, "next_modules": None, "next_tanks": [T17]},
            "4": {"is_default": False, "price_xp": 900, "next_modules": None, "next_tanks": None}}
    assert module_path(tree, T17) == {2: 5500, 3: 5050}
    assert module_cost(tree, T17) == 10550 and module_cost(tree, KON) is None and module_cost({}, 1) is None


def log_line(at, text):
    stamp = datetime.fromtimestamp(at).strftime("%Y-%m-%d %H:%M:%S")
    return f"[{stamp}.250] [INFO] [Main] [SCRIPT] [gui] onClientUpdate: diff = {text}\n".encode()


def said(at, xp=None, unlocks=(), bonus=False):
    return {"at": at, "xp": {SKODA: xp} if xp is not None else {}, "unlocks": list(unlocks), "bonus": bonus}


def test_what_the_log_says_about_xp():
    u = read_update(log_line(T0, "{'vehTypeXP': {1393: 30536}, 'applyAdditionalWoTPlusXPCount': 1}"))
    assert u == {"at": T0 + 0.25, "xp": {SKODA: 30536}, "unlocks": [], "bonus": True}
    u = read_update(log_line(T0, "{'stats': {'unlocks': set([513124, 7L]), 'vehTypeXP': {1393: None}}}"))
    assert u["xp"] == {SKODA: 0} and u["unlocks"] == [513124, 7] and not u["bonus"]
    midnight = "{'vehTypeXP': {1393: 5}, 'applyAdditionalXPCount': 0}"        # the daily count starts again
    assert not read_update(log_line(T0, midnight))["bonus"]
    assert read_update(log_line(T0, "{'stats': {'vehTypeXP': {1393: 305")) is None         # cut short
    assert read_update(b"[junk] onClientUpdate: diff = {'vehTypeXP': {1: 2}}\n") is None
    assert read_update(log_line(T0, "{'credits': 5}")) is None


def test_the_bar_takes_the_games_own_number(grinds):
    target(grinds, pin=True)
    grinds.count(SKODA, 1100, 1200, 6000)
    grinds.update(said(1225, 19500))                             # with a bonus the replay doesn't have
    assert grinds.rows()[0]["xp"] == 19500
    grinds.update(said(1225, 19500))
    grinds.update(said(1100, 3))                                 # older: read again after a restart
    assert grinds.rows()[0]["xp"] == 19500
    grinds.count(SKODA, 1300, 1400, 1000)                        # not in the log's number: added
    assert grinds.rows()[0]["xp"] == 20500
    grinds.update(said(1999, 23500))
    after = grinds.count(SKODA, 1900, 2000, 3000)                # its number came first: not added twice
    assert grinds.rows()[0]["xp"] == 23500 and (after["before"], after["after"]) == (20500, 23500)
    grinds.update(said(999, 1))                                  # before Jack typed his number
    assert Grinds(grinds.vehicles, json.loads(json.dumps(grinds.to_dict()))).rows() == grinds.rows()


def test_catching_up_in_the_wrong_order(grinds):
    target(grinds, pin=True)
    grinds.count(SKODA, 1100, 1200, 6000)
    grinds.count(SKODA, 1300, 1400, 1000)
    grinds.update(said(1201, 17000))
    assert grinds.rows()[0]["xp"] == 18000                       # the later battle stays on top


def test_a_module_in_the_target_comes_off_what_is_needed(grinds):
    grinds.module_paths({f"{SKODA}-{T17}": {2: 5500, 3: 5050}})
    target(grinds, need=61300, pin=True)
    grinds.update(said(1100, 4500, [2, 77]))
    assert (grinds.rows()[0]["xp"], grinds.rows()[0]["need"]) == (4500, 55800)
    grinds.set({"tank_id": SKODA, "next_id": T17, "need": 55800})     # saved as shown: nothing changes
    assert grinds.rows()[0]["need"] == 55800
    grinds.update(said(1200, None, [3]))
    assert grinds.rows()[0]["need"] == 50750                     # the tank itself
    target(grinds, need=50750)                                   # a target without the modules stays put
    assert grinds.rows()[0]["modules"] == 0
    grinds.update(said(1400, 50, [T17]))
    r = grinds.rows()[0]
    assert r["researched"] and not r["ready"] and r["need"] == 50750


def test_modules_are_included_unless_he_says_he_has_them(grinds):
    grinds.module_paths({f"{SKODA}-{T17}": {2: 5500, 3: 5050}})
    target(grinds, pin=True)
    assert (row(grinds)["need"], row(grinds)["modules"]) == (61300, 10550)
    grinds.update(said(1100, 4500, [2]))
    assert (row(grinds)["need"], row(grinds)["modules"]) == (55800, 5050)
    target(grinds, need=50750)                                   # he had the other one already
    grinds.update(said(1300, 100, [3]))
    assert (row(grinds)["need"], row(grinds)["modules"]) == (50750, 0)


def test_an_exact_number_settles_missing_battles(grinds):
    target(grinds, pin=True)
    grinds.now.time = 5000
    for n in (10, 12, 12):
        grinds.battle_counts({SKODA: n})
    assert grinds.rows()[0]["missing"] == 2
    grinds.update(said(5001, 15000))
    grinds.battle_counts({SKODA: 12})
    assert grinds.rows()[0]["missing"] == 0 and grinds.rows()[0]["xp"] == 15000


def test_the_thread_reads_the_log_once_and_again_when_targets_change(game):  # noqa: F811
    wanted = {"ready": False, "changes": 1, "since": T0, "log_since": T0, "tanks": [SKODA], "again": False,
              "modules": []}
    got = []
    log = game.root / "game.log"
    log.write_bytes(log_line(T0 - 99, "{'vehTypeXP': {1393: 1}}")
                    + log_line(T0 + 5, "{'vehTypeXP': {1393: 2}}"))
    th = GrindThread(lambda: wanted, lambda: game.root, lambda k, d: got.append((k, d)), lambda: None)
    xp = lambda: [u["xp"][SKODA] for k, d in got if k == "log" for u in d["updates"]]  # noqa: E731
    th.tick(0)
    assert got == []                                             # no tank list yet: nothing is lost
    wanted["ready"] = True
    th.tick(1)
    th.tick(2)
    assert xp() == [2]
    line = log_line(T0 + 9, "{'vehTypeXP': {1393: 3}}")
    for part in (line[:60], line[60:]):                          # half a line waits for the rest
        with log.open("ab") as fh:
            fh.write(part)
        th.tick(3)
    assert xp() == [2, 3]
    log.write_bytes(line.replace(b": 3}", b": 4}"))              # the game started a new log
    th.tick(4)
    assert xp() == [2, 3, 4]
    wanted["changes"] = 2
    th.tick(5)
    assert xp() == [2, 3, 4, 4]


def snap(at, xp, unlocks=(1,)):
    return {"at": at, "xp": xp, "unlocks": list(unlocks)}


def test_the_game_mod_gives_the_xp_on_every_tank(grinds):
    grinds.now.time = 9000.0
    grinds.played(SKODA, 2000)
    grinds.count(SKODA, 2000, 2100, 700)
    assert not row(grinds)["known"]
    grinds.in_garage(snap(3000, {SKODA: 12000}))                     # 700 of it from that battle
    r = row(grinds)
    assert (r["xp"], r["known"], r["exact_at"], r["added"]) == (12000, True, 3000, 0)
    grinds.count(SKODA, 3100, 3500, 800)
    assert row(grinds)["xp"] == 12800                                # the replay is quicker than the garage
    grinds.in_garage(snap(3510, {SKODA: 12800}))
    grinds.in_garage(snap(3510, {SKODA: 1}))                         # read already
    grinds.in_garage(snap(3400, {SKODA: 1}))                         # an old one
    assert row(grinds)["xp"] == 12800
    grinds.update({"at": 3600, "xp": {SKODA: 300}, "unlocks": [], "bonus": False})       # newer, in the log
    assert row(grinds)["xp"] == 300
    grinds.played(KON, 4000)                                         # never seen before, and known at once
    assert row(grinds, KON)["known"] and row(grinds, KON)["xp"] == 0
    again = Grinds(grinds.vehicles, json.loads(json.dumps(grinds.to_dict())), clock=lambda: 9000.0)
    again.in_garage(snap(3510, {SKODA: 1}))
    assert again.rows() == grinds.rows()


def test_a_battle_the_garage_hasnt_caught_up_with_isnt_lost(grinds):
    grinds.now.time = 9000.0
    grinds.played(SKODA, 2000)
    grinds.in_garage(snap(2500, {SKODA: 12000}))
    grinds.count(SKODA, 2000, 3000, 700)
    grinds.in_garage(snap(3005, {SKODA: 12000}))                     # another tank's news; this one's is late
    assert row(grinds)["xp"] == 12700
    grinds.in_garage(snap(3030, {SKODA: 12700}))
    assert row(grinds)["xp"] == 12700
    grinds.count(SKODA, 3100, 4000, 500)                             # its XP went to the crew instead
    grinds.in_garage(snap(4200, {SKODA: 12700}))
    assert row(grinds)["xp"] == 12700


def test_the_game_mod_knows_what_was_researched_long_ago(grinds):
    grinds.now.time = 9000.0
    grinds.have = {KON}
    grinds.module_paths({f"{SKODA}-{T17}": {101: 5000, 102: 3000}})
    grinds.played(SKODA, 2000)
    assert row(grinds)["need"] == 58750
    grinds.in_garage(snap(3000, {SKODA: 40000}, [SKODA, 101]))
    r = row(grinds)
    assert (r["need"], r["modules"], r["researched"]) == (53750, 3000, False)
    assert grinds.get(SKODA)["next_id"] is None                      # it worked that out; nobody picked it
    grinds.in_garage(snap(4000, {SKODA: 1000}, [SKODA, 101, 102, T17]))          # researched just now
    assert row(grinds)["researched"]
    grinds.played(T17, 5000)
    grinds.count(T17, 5000, 5100, 900)
    assert grinds.undo and grinds.total(grinds.get(T17)) == 900


def test_a_tank_with_everything_researched_makes_no_grind(grinds):
    grinds.now.time = 9000.0
    grinds.in_garage(snap(1500, {SKODA: 90000}, [SKODA, T17, KON]))
    grinds.played(SKODA, 2000)
    assert row(grinds) is None and grinds.others()[0]["xp"] == 90000


def test_reading_the_game_mods_file(tmp_path):
    path = tmp_path / MOD_FILE
    assert read_garage(tmp_path, 7) is None                          # no mod
    path.parent.mkdir(parents=True)
    good = {"format": 1, "version": "1.0.0", "account": 7, "at": 3000.5, "xp": {str(SKODA): 5},
            "unlocks": [1, 2]}
    path.write_text(json.dumps(good))
    assert read_garage(tmp_path, 7) == {"at": 3000.5, "xp": {SKODA: 5}, "unlocks": [1, 2]}
    build = {"equipment": ["Improved  Rammer"], "skills": ["Repairs", ""]}
    path.write_text(json.dumps({**good, "builds": {str(SKODA): build, "x": build, "5": {"skills": [1]}}}))
    assert read_garage(tmp_path, 7) == {
        "at": 3000.5, "xp": {SKODA: 5}, "unlocks": [1, 2],
        "builds": {SKODA: {"equipment": ["Improved Rammer"], "skills": ["Repairs"]}}}
    path.write_text(json.dumps({**good, "builds": 3}))                   # never costs him the XP
    assert read_garage(tmp_path, 7) == {"at": 3000.5, "xp": {SKODA: 5}, "unlocks": [1, 2]}
    assert read_garage(tmp_path, 8) is None and read_garage(tmp_path, None) is None
    for bad in ({**good, "format": 2}, {**good, "xp": {"1": -1}}, {**good, "unlocks": []},
                {**good, "xp": [1]}, {**good, "at": 9e12}, {**good, "at": None}, [], {}):
        path.write_text(json.dumps(bad))
        assert read_garage(tmp_path, 7) is None, bad
    path.write_text(json.dumps(good)[:40])                           # half-written
    assert read_garage(tmp_path, 7) is None


def test_the_thread_hands_over_the_game_mods_file_once(game):  # noqa: F811
    got = []
    want = {"ready": True, "changes": 0, "since": 0, "log_since": 0, "tanks": [], "again": False,
            "modules": []}
    thread = GrindThread(lambda: want, lambda: game.root, lambda k, d: got.append((k, d)), lambda: 7)
    path = game.root / MOD_FILE
    path.parent.mkdir(parents=True)
    path.write_text("{")
    thread.tick(1)
    assert "garage" not in dict(got)                                 # tried again until it can be read
    path.write_text(json.dumps({"format": 1, "account": 7, "at": 5, "xp": {str(SKODA): 5}, "unlocks": [1]}))
    thread.tick(2)
    thread.tick(3)
    assert [d["xp"] for k, d in got if k == "garage"] == [{SKODA: 5}]


def test_the_thread_catches_up_and_asks_wargaming(game):  # noqa: F811
    game.save("old.wotreplay", replay(T0 - 900, SKODA))
    game.now += 600
    game.save("b.wotreplay", replay(T0 + 300, T17, xp=700))
    game.save("a.wotreplay", replay(T0, SKODA))
    game.save("a-copy.wotreplay", replay(T0, SKODA))
    game.save("open.wotreplay", replay(T0 + 400, SKODA, results=False))
    wanted = {"ready": True, "changes": 1, "since": T0 + 10, "log_since": T0, "tanks": [SKODA],
              "again": False, "modules": [(SKODA, T17)]}
    got, asked = [], []
    th = GrindThread(lambda: wanted, lambda: game.root, lambda k, d: got.append((k, d)), lambda: 7,
                     counts=lambda tanks, account: asked.append(account) or {SKODA: 5}, trees=lambda ids: {})
    for now in (1, 2):
        th.tick(now)
    assert [(b["tank_id"], b["xp"]) for b in got[0][1]["battles"]] == [(SKODA, 6232), (T17, 700)]
    assert [k for k, _ in got] == ["battles", "modules", "counts"] and got[2][1]["counts"] == {SKODA: 5}
    game.now += 60
    game.save("open.wotreplay", replay(T0 + 400, SKODA, xp=50))      # that battle is over now
    th.tick(100)
    assert [b["xp"] for b in got[-1][1]["battles"]] == [50]
    th.tick(101)
    assert asked == [7]
    wanted["again"] = True
    th.tick(2 + ASK_AGAIN)
    wanted["again"] = False
    th.tick(3 + ASK_AGAIN)
    assert asked == [7, 7] and ASK_AGAIN < ASK_EVERY


# ---- in the app -----------------------------------------------------------------------------------

@pytest.fixture
def grind_night(night):  # noqa: F811
    drive(night.app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    night.app.grinds.clock = lambda: night.game.now
    drive(night.app, "grind_set", {"tank_id": SKODA, "next_id": T17, "xp": 10000, "pin": True})
    return night


def rows(n):
    return {r["name"]: r for r in n.app.state()["grinds"]["rows"]}


def cards(n):
    return {t["kind"]: t for t in n.app.state()["corner"]["turns"]}


def finish(n, name, at, tank, **mine):
    n.game.save(name, replay(at, tank, **mine))
    n.run(3)


def test_the_battle_widget_gets_the_grind_of_the_tank_hes_in(grind_night):
    n, now = grind_night, lambda: grind_night.app.state()["grinds"]["now"]
    assert now() is None                                             # between battles
    drive(n.app, "grind_set", {"tank_id": SKODA, "next_id": T17, "xp": 10000})
    n.battle(tank=SKODA)
    g = now()
    assert (g["next"], g["xp"], g["known"], g["researched"]) == ("Škoda T 17", 10000, True, False)
    assert g["need"] and set(g) == {"tank_id", "next", "need", "xp", "known", "ready", "researched"}
    drive(n.app, "grind_hide", {"tank_id": SKODA})
    assert now() is None                                             # he took it off the stream
    n.leave()
    n.battle(tank=PREMIUM)
    assert not (now() or {}).get("next")                             # leads nowhere


def test_overlapping_battles_each_move_their_own_target(grind_night):
    n = grind_night
    drive(n.app, "grind_set", {"tank_id": KON, "next_id": END, "xp": 0, "need": 1000, "pin": True})
    a = n.battle(tank=SKODA)
    n.leave()
    b = n.battle(tank=KON)
    assert rows(n)["Škoda T 25"]["in_battle"] and rows(n)["Konštrukta"]["in_battle"]
    finish(n, "a.wotreplay", a, SKODA, xp=2140)              # arrives during the second battle
    assert rows(n)["Škoda T 25"]["xp"] == 12140 and not rows(n)["Škoda T 25"]["in_battle"]
    assert "last" not in cards(n)                            # the corner is off screen: its turn comes after
    n.leave()
    finish(n, "b.wotreplay", b, KON, xp=300)
    first = cards(n)["last"]                                 # each has its 20 seconds, oldest first
    n.run(20)
    second = cards(n)["last"]
    assert [(x["ship"]["name"], x["xp_total"]) for x in (first, second)] == \
        [("Škoda T 25", 2140), ("Konštrukta", 300)]
    assert second["at"] - first["at"] == 20
    assert first["grind"] == {"next": "Škoda T 17", "before": 10000, "after": 12140, "need": 50750}


def test_a_bonus_on_the_results_screen_goes_on_that_battle_once(grind_night):
    n = grind_night
    won = {"xp": 13689, "subtotalXP": 1175, "additionalXPFactor10": 30, "dailyXPFactor10": 20}
    a = n.battle(tank=SKODA)
    n.leave()
    finish(n, "a.wotreplay", a, SKODA, **won)
    b = n.battle(tank=PREMIUM)
    n.leave()
    finish(n, "b.wotreplay", b, PREMIUM, **won | {"dailyXPFactor10": 10})
    bonus = [{"at": n.game.now, "xp": {SKODA: 27214}, "unlocks": [], "bonus": True},
             {"at": n.game.now, "xp": {PREMIUM: 99}, "unlocks": [], "bonus": True}]
    for _ in range(2):
        drive(n.app, "grinds_log", {"updates": bonus})
    first, last = (n.app._battle_card(b) for b in n.rows)
    assert [first["xp_total"], last["xp_total"]] == [13689 + 3525, 13689 + 2350]
    assert first["grind"]["after"] == 27214 == rows(n)["Škoda T 25"]["xp"]
    assert last["grind"] is None and cards(n)["last"]["xp_total"] == last["xp_total"]


def test_a_tank_without_a_target_still_gets_its_last_battle(grind_night):
    n = grind_night
    at = n.battle(tank=PREMIUM)
    n.leave()
    finish(n, "p.wotreplay", at, PREMIUM)
    last = cards(n)["last"]
    assert last["grind"] is None and last["xp_total"] == 6232 and last["map"] == "Outpost"
    assert rows(n)["Škoda T 25"]["xp"] == 10000


def test_off_stream_battles_move_the_bar_but_are_not_the_last_battle(grind_night):
    n = grind_night
    at = n.game.now
    drive(n.app, "grinds_battles", {"battles": [
        {"tank_id": SKODA, "at": at, "saved_at": at + 500, "xp": 6000},
        {"tank_id": T17, "at": at + 600, "saved_at": at + 900, "xp": 700}]})
    st = n.app.state()
    assert st["battles"] == [] and "last" not in cards(n)
    assert list(rows(n)) == ["Škoda T 17"] and rows(n)["Škoda T 17"]["xp"] == 700
    drive(n.app, "grind_undo", {})
    assert rows(n)["Škoda T 25"]["xp"] == 16000


def test_entering_the_next_tank_moves_the_target_up_and_it_is_saved(grind_night):
    n = grind_night
    n.battle(tank=T17)
    assert list(rows(n)) == ["Škoda T 17"] and rows(n)["Škoda T 17"]["known"]
    saved = json.loads(n.app.grinds_path.read_text(encoding="utf-8"))
    assert {t["tank_id"]: bool(t["pinned"]) for t in saved["tanks"]} == {SKODA: False, T17: True}


def test_a_tank_he_had_played_before_has_no_bar_until_its_xp_is_known(grind_night):
    n = grind_night
    n.game.save("before.wotreplay", replay(T0 - 90000, T17))
    n.battle(tank=T17)
    assert not rows(n)["Škoda T 17"]["known"]


def test_battles_while_the_app_was_closed_count_when_it_opens(night):  # noqa: F811
    """Nothing set up and the app closed: the game's own files are enough."""
    n, app = night, night.app
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    log = n.game.root / "game.log"
    at = app.grinds.start + 1000                                 # days ago
    n.game.now = at + 500
    n.game.save("a.wotreplay", replay(int(at), SKODA, xp=6000))
    n.game.now = at + 90000
    n.game.save("b.wotreplay", replay(int(at + 89000), T17, xp=700))
    with log.open("ab") as fh:
        fh.write(log_line(at + 502, "{'vehTypeXP': {1393: 51000}}")
                 + log_line(at + 600, "{'vehTypeXP': {1393: 250}, 'unlocks': set([4977, 98])}"))
    th = GrindThread(app.grinds.wanted, lambda: n.game.root,
                     lambda k, d: drive(app, f"grinds_{k}", d), lambda: None, trees=lambda ids: {})
    for i in range(3):
        th.tick(i)
    g = app.state()["grinds"]
    assert [(r["name"], r["xp"], r["known"]) for r in g["rows"]] == [("Škoda T 17", 700, True)]
    assert [(o["name"], o["xp"]) for o in g["others"]] == [("Škoda T 25", 250)]
    assert app.state()["battles"] == []


def test_the_old_file_is_kept_when_it_is_first_read(make_app, tmp_path):  # noqa: F811
    data = tmp_path / "live"
    data.mkdir(exist_ok=True)
    (data / "grinds.json").write_text('{"version": 1, "targets": []}', encoding="utf-8")
    app = make_app()
    assert app.grinds.tanks == {} and (data / "grinds-v1.json").read_text(encoding="utf-8").startswith("{")


def test_warships_has_no_grinds_but_battles_still_count(grind_night):
    n = grind_night
    drive(n.app, "title", {"title": "wows"})
    assert n.app.state()["grinds"] is None
    finish(n, "x.wotreplay", n.game.now, SKODA, xp=11)
    drive(n.app, "title", {"title": "wot"})
    assert rows(n)["Škoda T 25"]["xp"] == 10011


def test_a_broken_targets_file_is_moved_aside(grind_night, tmp_path):
    app = grind_night.app
    app.grinds_path.write_text("{oops", encoding="utf-8")
    assert app._read_saved(app.grinds_path, "the grind targets") is None and not app.grinds_path.exists()
    assert "grind targets" in app.notices[-1]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_how_a_row_reads_on_stream():
    page = (Path(__file__).parents[1] / "live/web/elements.js").read_text(encoding="utf-8")
    row = page[page.index("function grindRow"):page.index("const MEDAL")]
    script = ("const esc = x => x, num = x => String(x), share = () => 50;" + row +
              "for (const r of [{researched: true, xp: 281, need: 900}, {ready: true, xp: 900, need: 900},"
              "{xp: 1, need: 900}, {xp: 70, need: 900, known: false}]) "
              "console.log(grindRow({name: 'A', next: 'B', ...r}).replace(/\\s+/g, ' '));")
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8",
                         check=True)
    done, ready, going, unknown = out.stdout.splitlines()
    assert ">Researched<" in done and "width:100" in done and ">Ready to research<" in ready
    assert ">70 XP earned lately<" in unknown and ">to B<" in unknown and "track" not in unknown
    assert ">899 XP to go<" in going and "${" not in out.stdout


def test_the_dashboards_list_only_has_tanks_that_lead_somewhere(grind_night):
    tree = grind_night.app.grind_tanks()
    assert {t["id"] for t in tree} == {SKODA, T17, KON}
    assert tree[0]["next"][0]["xp"] and not tree[0]["garage"]


@pytest.mark.parametrize("name", ["elements.js", "bus.js"])
def test_the_page_scripts_load(name):
    """One name declared twice stops every overlay, and nothing else here would notice."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    script = Path(__file__).parent.parent / "live" / "web" / name
    subprocess.run([node, "--check", str(script)], check=True, capture_output=True, timeout=30)
