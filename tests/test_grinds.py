"""Grind targets and the two cards: XP from replays (on stream or not), targets that move up, and whose
turn it is in the corner."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from live.tanks.grinds import ASK_AGAIN, ASK_EVERY, Grinds, GrindThread, module_cost, module_path, read_update
from live.tanks.vehicles import Vehicles
from tests.test_live import drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_tanks import LIST, T0, game, night, replay  # noqa: F401 - fixtures

SKODA, T17, KON, END, PREMIUM = 1393, 4977, 1649, 5000, 65617


@pytest.fixture
def grinds(tmp_path):
    v = Vehicles(tmp_path / "v.json", lambda: LIST)
    v.load()
    g = Grinds(v, clock=lambda: g.time)
    g.time = 1000.0
    return g


def target(g, tank=SKODA, to=T17, xp="10,000", **more):
    g.set({"tank_id": tank, "next_id": to, "xp": xp, **more})
    return g.get(tank)


def test_a_battle_counts_once_and_only_if_it_came_after_the_typed_xp(grinds):
    target(grinds)
    assert grinds.rows()[0] | {"choices": 0} == {
        "tank_id": SKODA, "name": "Škoda T 25", "next_id": T17, "next": "Škoda T 17",
        "need": 50750, "xp": 10000, "ready": False, "researched": False,
        "in_battle": False, "auto": False, "check": False, "missing": 0, "choices": 0}
    assert grinds.count(SKODA, 500, 900, 9999) is None               # already on the tank
    first = grinds.count(SKODA, 800, 1100, 6232)                     # left early, over after he typed it
    assert first == {"next": "Škoda T 17", "before": 10000, "after": 16232, "need": 50750}
    assert grinds.count(SKODA, 800, 1100, 6232) == first             # read twice, counted once
    assert grinds.count(PREMIUM, 1200, 1300, 5000) is None
    assert grinds.rows()[0]["xp"] == 16232
    grinds.count(SKODA, 2000, 2100, 40000)
    assert grinds.rows({SKODA})[0]["ready"] and grinds.rows({SKODA})[0]["in_battle"]


def test_changing_a_target(grinds):
    target(grinds)
    grinds.count(SKODA, 1100, 1200, 500)
    grinds.set({"tank_id": SKODA, "next_id": T17, "need": "61,300"})      # XP left alone: keeps counting
    assert (grinds.rows()[0]["xp"], grinds.rows()[0]["need"]) == (10500, 61300)
    grinds.time = 1300
    grinds.set({"tank_id": SKODA, "next_id": KON, "xp": 3000})            # he spent some
    assert (grinds.rows()[0]["xp"], grinds.rows()[0]["need"]) == (3000, 57950)
    assert grinds.count(SKODA, 1100, 1200, 500) is None                   # not added again


def test_what_can_be_a_target(grinds):
    for bad in ({"tank_id": PREMIUM, "next_id": T17}, {"tank_id": 77, "next_id": T17}, {},
                {"tank_id": SKODA, "next_id": END}, {"tank_id": SKODA, "next_id": T17, "xp": "lots"},
                {"tank_id": SKODA, "next_id": T17, "xp": -5},
                {"tank_id": SKODA, "next_id": T17, "need": 0.5}):
        with pytest.raises(ValueError):
            grinds.set(bad)
    assert grinds.targets == []
    with pytest.raises(ValueError, match="doesn't lead"):
        grinds.set({"tank_id": END, "next_id": T17})


def test_playing_the_next_tank_moves_the_target_up(grinds):
    target(grinds)
    grinds.modules = {f"{T17}-{KON}": 10000}
    grinds.time = 5000
    grinds.played(SKODA, 2000)
    assert grinds.rows()[0]["tank_id"] == SKODA
    grinds.played(T17, 5000)
    row = grinds.rows()[0]                   # one way on: picked, modules included, XP from zero
    assert (row["name"], row["next"], row["need"], row["xp"]) == ("Škoda T 17", "Konštrukta", 100000, 0)
    assert len(grinds.targets) == 1 and "Škoda T 25 is finished" in grinds.undo_text()
    assert grinds.count(T17, 5010, 5900, 700)["after"] == 700
    grinds.take_back()
    assert grinds.rows()[0]["name"] == "Škoda T 25" and grinds.undo_text() is None
    grinds.played(T17, 6000)                                 # he said no: it stays
    assert [t["tank_id"] for t in grinds.targets] == [SKODA]


def test_a_choice_waits_for_jack_and_an_end_frees_the_row(grinds):
    target(grinds, T17, KON)
    grinds.played(KON, 2000)
    row = grinds.rows()[0]
    assert row["next"] is None and row["need"] is None and {c["id"] for c in row["choices"]} == {END, T17}
    assert grinds.count(KON, 2000, 2100, 400) is None and grinds.rows()[0]["xp"] == 400
    grinds.modules = {f"{KON}-{END}": 30}
    grinds.set({"tank_id": KON, "next_id": END})
    assert (grinds.rows()[0]["need"], grinds.rows()[0]["xp"]) == (31, 400)
    grinds.played(END, 3000)
    assert grinds.targets == []


def test_an_old_tank_list_never_drops_a_target(grinds):
    target(grinds)
    del grinds.vehicles.rows[T17]
    grinds.vehicles.rows[T17] = {k: v for k, v in LIST[str(T17)].items() if k != "next_tanks"}
    grinds.played(T17, 2000)
    assert grinds.get(SKODA)


def test_wargamings_count_shows_missing_replays_when_two_answers_agree(grinds):
    t = target(grinds)
    grinds.battle_counts({SKODA: 20})
    grinds.battle_counts({SKODA: 21})                        # it was still catching up when he set it
    assert t["battles0"] == 21
    grinds.time += 5000
    grinds.count(SKODA, 2000, 2100, 10)
    grinds.battle_counts({SKODA: 22})
    assert grinds.rows()[0]["missing"] == 0
    grinds.battle_counts({SKODA: 23})
    assert grinds.rows()[0]["missing"] == 0
    grinds.battle_counts({SKODA: 24})
    assert grinds.rows()[0]["missing"] == 1
    grinds.set({"tank_id": SKODA, "next_id": T17, "xp": 12000})
    assert grinds.rows()[0]["missing"] == 0


def test_targets_survive_a_restart(grinds):
    target(grinds)
    grinds.count(SKODA, 1100, 1200, 500)
    saved = json.loads(json.dumps(grinds.to_dict()))
    assert Grinds(grinds.vehicles, saved).rows() == grinds.rows()
    for bad in (None, [], {"version": 99}, {"version": 1, "targets": [{"tank_id": "x"}, 3]}):
        assert Grinds(grinds.vehicles, bad).targets == []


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
    target(grinds)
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
    target(grinds)
    grinds.count(SKODA, 1100, 1200, 6000)
    grinds.count(SKODA, 1300, 1400, 1000)
    grinds.update(said(1201, 17000))
    assert grinds.rows()[0]["xp"] == 18000                       # the later battle stays on top


def test_a_module_in_the_target_comes_off_what_is_needed(grinds):
    grinds.module_paths({f"{SKODA}-{T17}": {2: 5500, 3: 5050}})
    target(grinds, need=61300)
    grinds.update(said(1100, 4500, [2, 77]))
    assert (grinds.rows()[0]["xp"], grinds.rows()[0]["need"]) == (4500, 55800)
    grinds.set({"tank_id": SKODA, "next_id": T17, "need": 55800})     # saved as shown: nothing changes
    assert grinds.rows()[0]["need"] == 55800
    grinds.update(said(1200, None, [3]))
    assert grinds.rows()[0]["need"] == 50750                     # the tank itself
    target(grinds, need=50750)                                   # a target without the modules stays put
    grinds.update(said(1300, 100, [2]))
    assert grinds.rows()[0]["need"] == 50750 and not grinds.rows()[0]["researched"]
    grinds.update(said(1400, 50, [T17]))
    row = grinds.rows()[0]
    assert row["researched"] and not row["ready"] and row["need"] == 50750
    grinds.played(T17, 1500)
    assert grinds.rows()[0]["name"] == "Škoda T 17" and not grinds.rows()[0]["researched"]


def test_an_exact_number_settles_missing_battles(grinds):
    target(grinds)
    grinds.time = 5000
    for n in (10, 12, 12):
        grinds.battle_counts({SKODA: n})
    assert grinds.rows()[0]["missing"] == 2
    grinds.update(said(5001, 15000))
    grinds.battle_counts({SKODA: 12})
    assert grinds.rows()[0]["missing"] == 0 and grinds.rows()[0]["xp"] == 15000


def test_the_thread_reads_the_log_once_and_again_when_targets_change(game):  # noqa: F811
    wanted = {"changes": 1, "since": T0, "log_since": T0, "tanks": [SKODA], "again": False, "modules": []}
    got = []
    log = game.root / "game.log"
    log.write_bytes(log_line(T0 - 99, "{'vehTypeXP': {1393: 1}}")
                    + log_line(T0 + 5, "{'vehTypeXP': {1393: 2}}"))
    th = GrindThread(lambda: wanted, lambda: game.root, lambda k, d: got.append((k, d)), lambda: None)
    xp = lambda: [u["xp"][SKODA] for k, d in got if k == "log" for u in d["updates"]]  # noqa: E731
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


def test_the_thread_catches_up_and_asks_wargaming(game):  # noqa: F811
    game.save("old.wotreplay", replay(T0 - 900, SKODA))
    game.now += 600
    game.save("b.wotreplay", replay(T0 + 300, T17, xp=700))
    game.save("a.wotreplay", replay(T0, SKODA))
    game.save("a-copy.wotreplay", replay(T0, SKODA))
    game.save("open.wotreplay", replay(T0 + 400, SKODA, results=False))
    wanted = {"changes": 1, "since": T0 + 10, "tanks": [SKODA], "again": False, "modules": [(SKODA, T17)]}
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
    drive(night.app, "grind_set", {"tank_id": SKODA, "next_id": T17, "xp": 10000})
    return night


def rows(n):
    return {r["name"]: r for r in n.app.state()["grinds"]["rows"]}


def finish(n, name, at, tank, **mine):
    n.game.save(name, replay(at, tank, **mine))
    n.run(3)


def test_overlapping_battles_each_move_their_own_target(grind_night):
    n = grind_night
    drive(n.app, "grind_set", {"tank_id": KON, "next_id": END, "xp": 0, "need": 1000})
    a = n.battle(tank=SKODA)
    n.leave()
    b = n.battle(tank=KON)
    assert rows(n)["Škoda T 25"]["in_battle"] and rows(n)["Konštrukta"]["in_battle"]
    finish(n, "a.wotreplay", a, SKODA, xp=2140)              # arrives during the second battle
    assert rows(n)["Škoda T 25"]["xp"] == 12140 and not rows(n)["Škoda T 25"]["in_battle"]
    assert n.app.state()["grinds"]["last"] == []             # the corner is off screen: its turn comes after
    n.leave()
    finish(n, "b.wotreplay", b, KON, xp=300)
    g = n.app.state()["grinds"]
    assert [(x["ship"]["name"], x["xp_total"]) for x in g["last"]] == \
        [("Škoda T 25", 2140), ("Konštrukta", 300)]
    assert g["last"][1]["at"] - g["last"][0]["at"] == g["seconds"]
    assert g["last"][0]["grind"] == {"next": "Škoda T 17", "before": 10000, "after": 12140, "need": 50750}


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
    last = n.app.state()["grinds"]["last"]
    assert [x["xp_total"] for x in last] == [13689 + 3525, 13689 + 2350]
    assert last[0]["grind"]["after"] == 27214 == rows(n)["Škoda T 25"]["xp"]
    assert last[1]["grind"] is None


def test_a_tank_without_a_target_still_gets_its_last_battle(grind_night):
    n = grind_night
    at = n.battle(tank=PREMIUM)
    n.leave()
    finish(n, "p.wotreplay", at, PREMIUM)
    last = n.app.state()["grinds"]["last"][-1]
    assert last["grind"] is None and last["xp_total"] == 6232 and last["map"] == "Outpost"
    assert rows(n)["Škoda T 25"]["xp"] == 10000


def test_off_stream_battles_move_the_bar_but_are_not_the_last_battle(grind_night):
    n = grind_night
    at = n.game.now
    drive(n.app, "grinds_battles", {"battles": [
        {"tank_id": SKODA, "at": at, "saved_at": at + 500, "xp": 6000},
        {"tank_id": T17, "at": at + 600, "saved_at": at + 900, "xp": 700}]})
    st = n.app.state()
    assert st["battles"] == [] and st["grinds"]["last"] == []
    assert list(rows(n)) == ["Škoda T 17"] and rows(n)["Škoda T 17"]["xp"] == 700
    drive(n.app, "grind_undo", {})
    assert rows(n)["Škoda T 25"]["xp"] == 16000


def test_entering_the_next_tank_moves_the_target_up_and_it_is_saved(grind_night):
    n = grind_night
    n.battle(tank=T17)
    assert list(rows(n)) == ["Škoda T 17"] and not rows(n)["Škoda T 17"]["check"]
    saved = json.loads(n.app.grinds_path.read_text(encoding="utf-8"))
    assert saved["targets"][0]["tank_id"] == T17


def test_a_tank_he_had_played_before_asks_for_its_xp(grind_night):
    n = grind_night
    n.game.save("before.wotreplay", replay(T0 - 90000, T17))
    n.battle(tank=T17)
    assert rows(n)["Škoda T 17"]["check"]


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
    row = page[page.index("function grindRow"):page.index("function lastCard")]
    script = ("const esc = x => x, num = x => String(x), share = () => 50;" + row +
              "for (const r of [{researched: true, xp: 281, need: 900}, {ready: true, xp: 900, need: 900},"
              "{xp: 1, need: 900}]) "
              "console.log(grindRow({name: 'A', next: 'B', ...r}).replace(/\\s+/g, ' '));")
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8",
                         check=True)
    done, ready, going = out.stdout.splitlines()
    assert ">Researched<" in done and "width:100" in done and ">Ready to research<" in ready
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
