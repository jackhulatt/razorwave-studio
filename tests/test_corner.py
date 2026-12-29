"""The top right corner between battles: this month's figures, what counts as a best, whose turn it is, and
reading the month in the background."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from live import corner
from live.app import clean_settings
from tests.test_grinds import KON, PREMIUM, SKODA, cards, finish, grind_night  # noqa: F401 - fixtures
from tests.test_late_results import GONE, Night
from tests.test_live import drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_tanks import game, night, replay  # noqa: F401 - fixtures

NOW = datetime(2026, 12, 29, 21, 0)
WON = {**GONE, "outcome": "win", "survived": True, "damage": 90000, "kills": 2, "spotting": 0,
       "potential": 1200000}


def fought(vehicle, damage, days=1, seen=True, **more):
    at = (NOW - timedelta(days=days)).timestamp()
    return {"files": [f"{vehicle}-{days}-{damage}"], "at": at, "vehicle": vehicle, "name": f"V{vehicle}",
            "damage": damage, "kills": 1, "seen": seen, **more}


def battle(n, damage, file=None, at=NOW):
    return {"n": n, "started": at.astimezone().isoformat(), "replay_file": file or f"{n}",
            "replay": None if damage is None else {"damage": damage}}


# ---- this month ----------------------------------------------------------------------------------
def test_top_this_month_counts_every_battle_but_averages_only_the_read_ones():
    month = [fought(1, 50000), fought(1, None, 2), fought(1, 70000, 3), fought(2, 90000), fought(2, 90000, 4)]
    assert corner.month_top(month, NOW) == {
        "vehicle": 1, "name": "V1", "label": "Top this month", "battles": 3, "average": 60000, "kills": 2,
        "best": 70000}
    unread = [fought(1, None, d, seen=False) for d in (1, 2, 3)]
    assert corner.month_top(unread, NOW) == {
        "vehicle": 1, "name": "V1", "label": "Top this month", "battles": 3}


def test_a_tie_goes_to_the_one_played_last():
    month = [fought(1, 1, d) for d in (4, 5, 6)] + [fought(2, 1, d) for d in (1, 8, 9)]
    assert corner.month_top(month, NOW)["vehicle"] == 2


def test_the_first_days_of_a_month_show_the_one_before():
    old, new = [fought(1, 5, 40 + d) for d in range(4)], [fought(2, 9, d) for d in (1, 2)]
    assert corner.month_top(old + new, NOW)["label"] == "Top in November"
    assert corner.month_top(old + new + [fought(2, 9, 3)], NOW)["label"] == "Top this month"
    assert corner.month_top(new, NOW) is None
    january = [{**b, "at": datetime(2026, 12, 31, 23, 59).timestamp()} for b in old]
    assert corner.month_top(january, datetime(2027, 1, 1, 0, 30))["label"] == "Top in December"


def test_best_performer_is_against_the_typical_figure_not_plain_damage():
    battleship = [fought(1, 80000, d) for d in range(1, 6)]
    destroyer = [fought(2, 45000, d) for d in range(1, 6)]
    typical = {1: 78000, 2: 30000}
    found = corner.month_performer(battleship + destroyer, typical, NOW)
    assert (found["vehicle"], found["versus"], found["average"]) == (2, 50, 45000)
    assert corner.month_performer(destroyer[:4], typical, NOW) is None                  # too few
    assert corner.month_performer(destroyer, {}, NOW) is None                   # nothing to compare with
    assert corner.month_performer(destroyer, {2: 45000}, NOW) is None                   # no better than usual


def test_only_what_a_card_needs_is_read():
    november = [fought(1, None, 40 + d, seen=False) for d in range(3)] + [fought(9, None, 50, seen=False)]
    december = [fought(2, None, d, seen=False) for d in (3, 1, 2)]
    assert [b["at"] for b in corner.to_read(november + december, NOW)] == \
        sorted((b["at"] for b in december), reverse=True)
    assert {b["vehicle"] for b in corner.to_read(november + december[:1], NOW)} == {1, 2}


# ---- a good battle ---------------------------------------------------------------------------------
def test_best_tonight_needs_company_and_the_first_to_do_it_keeps_it():
    one, two, three = battle(1, 50), battle(2, 80), battle(3, 80)
    assert corner.best_tonight([one]) is None and corner.best_tonight([one, battle(2, None)]) is None
    assert corner.best_tonight([one, two, three]) is two
    assert corner.how_good(two, [one, two], [], NOW) is None
    assert corner.how_good(two, [one, two, battle(3, 20)], [], NOW) == "tonight"
    assert corner.how_good(three, [one, two, three], [], NOW) is None                    # only as good
    assert corner.how_good(battle(4, None), [one, two, three], [], NOW) is None


def test_best_this_month_needs_the_month_to_have_been_read():
    last = battle(5, 90, "last")
    month = [fought(1, d, d) for d in (10, 20, 11, 12)] + [fought(1, 90, 0, files=["copy", "last"])]
    assert corner.how_good(last, [last], month, NOW) == "month"                          # not against itself
    assert corner.how_good(last, [last], month[1:], NOW) is None                         # four battles
    assert corner.how_good(last, [last], [*month, fought(1, 95)], NOW) is None
    assert corner.how_good(last, [last], [*month, fought(1, None, seen=False)], NOW) is None
    assert corner.how_good(last, [last], [*month, fought(1, None)], NOW) == "month"      # read: no damage
    # an earlier battle tonight whose replay the reader hasn't got to yet
    other = battle(4, 95, "other")
    waiting = fought(1, None, 0, seen=False, files=["other"])
    assert corner.how_good(last, [other, last], [*month, waiting], NOW) is None
    assert corner.how_good(last, [other, last], month, NOW) is None                      # not even listed yet
    # begun last month, over in this one
    late = battle(5, 90, "last", at=datetime(2026, 11, 30, 23, 55))
    assert corner.how_good(late, [late], month, NOW) is None


# ---- reading the month -----------------------------------------------------------------------------
class Reader:
    def __init__(self, folder, results):
        self.root, self.asked, self.sent, self.fighting = folder / "replays", [], [], False
        self.root.mkdir(exist_ok=True)
        self.results, self.now, self.headers = results, NOW.timestamp(), []
        self.want = {"title": "wows", "root": self.root, "types": []}
        self.r = corner.MonthReader(
            folder / "ship-results.json", lambda: self.want["title"], lambda: self.want,
            lambda: self.fighting, self.read, lambda *found: self.sent.append(found), clock=lambda: self.now)
        self.r.headers = SimpleNamespace(battles=lambda *a: [dict(h) for h in self.headers])

    def add(self, name, days=1, age=3600):
        path = self.root / name
        path.write_bytes(b"x" * 10)
        os.utime(path, (self.now - age,) * 2)
        self.headers.append({"path": path, "size": 10, "when": NOW - timedelta(days=days), "ship_id": 7,
                             "ship_name": "Belfast"})

    def read(self, path):
        self.asked.append(path.name)
        found = self.results[path.name]
        if isinstance(found, Exception):
            raise found
        return {"damage": found, "kills": 1}


def test_ships_are_read_once_and_kept(tmp_path):
    n = Reader(tmp_path, {"a": 10, "b": None, "c": ValueError("a new patch"), "new": 30})
    n.add("a", 3), n.add("b", 2), n.add("c", 1), n.add("new", 0, age=5)
    n.r.tick()
    assert n.asked == ["c", "b", "a"]                 # newest first, and not one still being written
    title, found = n.sent[0]
    assert title == "wows" and [(b["damage"], b["seen"]) for b in found] == \
        [(10, True), (None, True), (None, False), (None, False)]
    n.r.tick()
    assert len(n.asked) == 3                                # only looks every so often
    n.now += corner.SETTLED
    n.r.tick()
    assert n.asked[3:] == ["new"] and len(n.sent) == 2
    n.now += corner.LOOK_EVERY
    n.r.tick()
    assert len(n.sent) == 2                                 # nothing new to say
    n.now += corner.TRY_AGAIN
    n.r.tick()
    assert n.asked[4:] == ["c"]
    again = Reader(tmp_path, {"c": 5})                      # the next evening
    again.headers = n.headers
    again.r.tick()
    assert again.asked == ["c"] and all(b["seen"] for b in again.sent[0][1])


def test_nothing_is_read_during_a_battle(tmp_path):
    n = Reader(tmp_path, {"a": 1, "b": 2})
    n.add("a", 2), n.add("b", 1)
    n.fighting = True
    n.r.tick()
    assert n.asked == [] == n.sent
    n.fighting, plain = False, n.r.read

    def one_then_a_battle(path):
        n.fighting = True
        return plain(path)
    n.r.read = one_then_a_battle
    n.r.tick()
    assert n.asked == ["b"] and n.sent == []                # stopped part way: nothing half done is shown
    n.fighting, n.r.read = False, plain
    n.r.tick()
    assert n.asked == ["b", "a"] and len(n.sent) == 1


def test_a_broken_copy_or_a_missing_folder_does_no_harm(tmp_path):
    (tmp_path / "ship-results.json").write_text(json.dumps(["nonsense"]), encoding="utf-8")
    n = Reader(tmp_path, {})
    assert n.r.kept == {}
    n.want = None
    n.r.title = lambda: "wot"
    n.r.tick()
    n.now += 100
    n.want = {"title": "wot", "root": tmp_path / "gone", "vehicle": lambda tag: (tag, tag)}
    n.r.tick()
    assert n.sent == [("wot", [])]


def test_tanks_count_a_battle_once_and_only_random_ones(tmp_path):
    n = Reader(tmp_path, {})
    at = int(n.now) - 3600
    (n.root / "a.wotreplay").write_bytes(replay(at))
    (n.root / "replay_last_battle.wotreplay").write_bytes(replay(at))
    (n.root / "b.wotreplay").write_bytes(replay(at + 900, results=False))
    (n.root / "temp.wotreplay").write_bytes(replay(at + 1200))
    (n.root / "half.wotreplay").write_bytes(b"not yet")
    n.want = {"title": "wot", "root": tmp_path, "vehicle": lambda tag: (5, "Tank")}
    n.r.tick()
    found = n.sent[0][1]
    assert [(b["vehicle"], b["damage"], b["seen"]) for b in found] == [(5, 3058, True), (5, None, False)]
    assert found[0]["files"] == ["a.wotreplay", "replay_last_battle.wotreplay"]


# ---- whose turn it is --------------------------------------------------------------------------------
class Ships(Night):
    def finish(self, name, ship=1, **results):
        self.start(name, ship)
        self.step(600)
        self.leave({**WON, **results})
        self.step()

    @property
    def cards(self):
        return {t["kind"]: t for t in self.app.state()["corner"]["turns"]}

    def kinds(self):
        return [t["kind"] for t in self.app.state()["corner"]["turns"]]


@pytest.fixture
def ships(make_app):  # noqa: F811
    return Ships(make_app())


def month_of(n, *vehicles, damage=50000, count=6):
    at = n.t - 3600
    return {"title": n.app.title_id, "battles": [
        {"files": [f"m{v}-{i}"], "at": at - i, "vehicle": v, "name": f"V{v}", "damage": damage, "kills": 1,
         "seen": True} for v in vehicles for i in range(count + (v == vehicles[0]))]}


def test_ships_get_a_last_battle(ships):
    assert ships.kinds() == ["pool"]
    ships.finish("a")
    card = ships.cards["last"]
    assert (card["outcome"], card["survived"], card["damage"], card["potential"]) == \
        ("win", True, 90000, 1200000)
    assert ships.kinds() == ["last", "pool"] and card["good"] is None
    assert "mastery" not in card and "xp" not in card and card["xp_total"] == 0
    assert ships.app.state()["corner"]["since"] == card["at"] == ships.t


def test_best_tonight_joins_in_unless_it_was_the_last_one(ships):
    ships.finish("a", damage=100000)
    ships.finish("b", damage=40000)
    assert ships.kinds() == ["last", "best"]
    assert (ships.cards["last"]["damage"], ships.cards["best"]["damage"]) == (40000, 100000)
    ships.finish("c", damage=120000)
    assert ships.kinds() == ["last", "pool"] and ships.cards["last"]["good"] == "tonight"


def test_the_cards_go_off_screen_for_a_battle_and_come_back_with_the_new_one(ships):
    ships.finish("a")
    ships.start("b")
    ships.step(600)
    ships.app.calls.put(("replay_end", dict(ships.h)))
    ships.step()
    assert "last" not in ships.cards                        # b's own numbers aren't in yet
    ships.app.calls.put(("replay_results", {"replay_file": "b", "results": {**WON, "damage": 7}}))
    ships.step()
    assert ships.cards["last"]["damage"] == 7


def test_leaving_early_shows_the_numbers_before_the_result(ships):
    ships.start("a")
    ships.step(300)
    ships.leave({**WON, "outcome": None, "survived": False})
    ships.step()
    card = ships.cards["last"]
    assert card["outcome"] is None and card["damage"] == 90000 and card["survived"] is False


def test_an_unreadable_replay_never_shows_an_older_battle_as_the_last(ships):
    ships.finish("a")
    ships.start("b")
    ships.step(600)
    ships.app.calls.put(("replay_end", dict(ships.h)))
    ships.step()
    ships.app.calls.put(("result", {"outcome": "loss"}))
    ships.step()
    assert "last" not in ships.cards


def test_the_months_cards_and_the_ticks(ships):
    app = ships.app
    app.averages.typical["wows"] = {1: 60000.0, 2: 40000.0}
    app.calls.put(("month", month_of(ships, 1, 2)))
    app.step()
    assert ships.kinds() == ["performer", "top", "pool"]             # before the first battle
    assert [t["seconds"] for t in app.state()["corner"]["turns"]] == [5, 5, 30]
    performer, top = ships.cards["performer"], ships.cards["top"]
    assert (performer["ship"]["name"], performer["versus"]) == ("V2", 25)
    assert (top["ship"]["name"], top["label"], top["battles"]) == ("V1", "Top this month", 7)
    began = app.state()["corner"]["since"]
    ships.t += 40
    assert app.state()["corner"]["since"] == began                   # the round isn't restarted by looking
    drive(app, "settings", {"corner": {"performer": False}})
    assert ships.kinds() == ["top", "pool"] and app.state()["corner"]["since"] == ships.t
    drive(app, "settings", {"corner": {"top": False}})
    assert ships.kinds() == ["pool"]
    assert app.settings["corner"] == {"last": True, "best": True, "performer": False, "top": False}
    app.averages.typical["wows"] = {1: 25000.0}
    drive(app, "settings", {"corner": {"performer": True, "top": True}})
    assert ships.kinds() == ["performer", "pool"]                    # the same ship isn't shown twice
    ships.finish("a", damage=100000)
    assert ships.kinds() == ["last", "performer", "pool"]
    ships.finish("b", damage=40000)
    assert [(t["kind"], t["seconds"]) for t in app.state()["corner"]["turns"]] == \
        [("last", 30), ("best", 15), ("performer", 5)]               # enough about tonight: no pool


def test_a_ship_gets_its_proper_name_and_picture_once_the_port_is_loaded(ships):
    app = ships.app
    ships.finish("a", ship=7)
    assert ships.cards["last"]["ship"]["image"] is None
    card = {"ship_id": 7, "name": "Småland", "tier": 10, "tier_roman": "X", "class_short": "DD",
            "nation_label": "Europe", "image": "https://example.org/7.png", "win_rate": 61.0}
    port = SimpleNamespace(lock=threading.Lock(), ctl=SimpleNamespace(
        ships={7: SimpleNamespace(to_card=lambda: dict(card))}))
    app.selectors["wows"].app = port
    with port.lock:                                                  # busy: the page isn't held up
        assert ships.cards["last"]["ship"]["image"] is None
    card.pop("win_rate")                                             # a card about a battle has no use for it
    assert ships.cards["last"]["ship"] == card
    app.selectors["wows"].app = None


def test_bad_ticks_are_refused_and_old_settings_get_them_all():
    base = clean_settings({}, {**__import__("live.app").app.DEFAULT_SETTINGS})
    for bad in ({"corner": {"dust": True}}, {"corner": {"top": 1}}, {"corner": []}):
        with pytest.raises(ValueError):
            clean_settings(bad, base)
    base.pop("corner")
    assert clean_settings({}, base)["corner"] == dict.fromkeys(corner.KINDS, True)


def spin_up(app, ship, at):
    app.feed.set_state("selector", {"result": {"ship_id": ship}, "history": [{"at": at}]})


def test_my_pick_hands_the_corner_back_once_there_is_a_battle_to_show(ships, monkeypatch):
    app, cleared = ships.app, []
    monkeypatch.setattr(app, "_selector_quiet", lambda cmd, *a: cleared.append(cmd))
    monkeypatch.setattr(app, "_ship_rule", lambda: "pick")
    spin_up(app, 1, "20:00")
    ships.finish("a")
    assert cleared == ["clear"]
    ships.start("b")
    ships.step(600)
    app.calls.put(("replay_end", dict(ships.h)))
    ships.step()
    spin_up(app, 1, "20:30")                                         # he spins before the numbers are in
    app.calls.put(("replay_results", {"replay_file": "b", "results": WON}))
    ships.step()
    assert cleared == ["clear"]


def test_tanks_take_turns_with_the_grinds(grind_night):  # noqa: F811
    n = grind_night
    assert list(cards(n)) == ["grinds"]
    a = n.battle(tank=SKODA)
    n.leave()
    finish(n, "a.wotreplay", a, SKODA, damageDealt=900, markOfMastery=4)
    b = n.battle(tank=KON)
    n.leave()
    finish(n, "b.wotreplay", b, KON, damageDealt=300)
    assert [(k, c["seconds"]) for k, c in cards(n).items()] == [("last", 30), ("grinds", 30), ("best", 15)]
    best = cards(n)["best"]
    assert best["mastery"] == 4 and best["ship"]["image"] == f"/live/tank-picture/{SKODA}.png"
    assert best["ship"]["name"] == "Škoda T 25"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_every_page_agrees_whose_turn_it_is():
    page = (Path(__file__).parents[1] / "live/web/elements.js").read_text(encoding="utf-8")
    turn = page[page.index("function cornerTurn"):page.index("function cornerCard")]
    script = turn + """
      const all = [["last", 20], ["grinds", 20], ["best", 15], ["pool", 20]]
        .map(([kind, seconds]) => ({kind, seconds}));
      const live = {corner: {since: 1000, turns: all}, grinds: {rows: [1]}};
      const at = (l, pool, now) => (cornerTurn(l, pool, now) || {}).kind || null;
      console.log(JSON.stringify([
        [990, 1000, 1019.9, 1020, 1040, 1055, 1074.9, 1075].map(t => at(live, true, t)),
        [1000, 1020, 1035].map(t => at({...live, grinds: null}, false, t)),
        at({}, true, 5), at({corner: {since: 1, turns: [{kind: "pool", seconds: 20}]}}, false, 5)]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        ["last", "last", "last", "grinds", "best", "pool", "pool", "last"],
        ["last", "best", "last"], None, None]
