"""Warships battles left early: the result comes from Wargaming's stats (live/replays/late.py)."""

from __future__ import annotations

import time
from datetime import datetime

import pytest

from live.app import RESULT_DUE, STATS_AGAIN
from live.replays import late
from live.replays.header import clean
from tests.test_live import drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_replays import header

T0 = datetime(2026, 12, 27, 21, 0).timestamp()
GONE = {"outcome": None, "survived": False, "damage": 40_000, "kills": 1}


def counts(wins=0, losses=0, draws=0, survived=0, last=0.0):
    return {"battles": wins + losses + draws, "wins": wins, "losses": losses, "draws": draws,
            "survived": survived, "last": int(last)}


def battle(start, before=None, outcome=None):
    return {"started": datetime.fromtimestamp(T0 + start).astimezone().isoformat(timespec="seconds"),
            "outcome": outcome, "survived": None, "waits": {"ship": 1, "before": before}}


def outcomes(done):
    return [(r["outcome"], r["survived"]) for _, r in done]


# ---- which battle, and how it went --------------------------------------------------------------

def test_one_battle():
    b = battle(0)
    assert late.settle([b], counts(3, 2, survived=1, last=T0 - 900)) == []        # as it starts
    assert late.settle([b], counts(3, 2, survived=1, last=T0 - 900)) == []        # not over yet
    assert outcomes(late.settle([b], counts(3, 3, survived=1, last=T0 + 30))) == [("loss", False)]
    assert "waits" not in b


def test_two_in_the_same_ship_whichever_ends_first():
    old = counts(5, 5, last=T0 - 900)
    a, b = battle(0, old), battle(700, old)
    assert late.settle([a, b], counts(5, 6, last=T0 + 730))[0][0] is b            # the newer one first
    done = late.settle([a], counts(6, 6, survived=1, last=T0 + 730))
    assert done[0][0] is a and outcomes(done) == [("win", True)]


def test_two_at_once_only_when_it_is_certain():
    old = counts(5, 5, last=T0 - 900)
    a, b = battle(0, old), battle(700, old)
    assert outcomes(late.settle([a, b], counts(7, 5, survived=1, last=T0 + 730))) == [("win", None)] * 2
    a, b = battle(0, old), battle(700, old)
    assert outcomes(late.settle([a, b], counts(6, 6, last=T0 + 730))) == [(None, False)] * 2   # which won?
    a, b = battle(0, old), battle(700, old, outcome="loss")                       # Jack said how one went
    assert outcomes(late.settle([a, b], counts(6, 6, last=T0 + 730))) == [("win", False), (None, False)]


def test_a_battle_that_is_not_ours_changes_nothing():
    b = battle(0, counts(5, 5, last=T0 - 900))
    assert late.settle([b], counts(6, 5, last=T0 - 400)) == [] and b["waits"]["before"]["wins"] == 6
    assert outcomes(late.settle([b], counts(6, 6, last=T0 + 30))) == [("loss", False)]


def test_half_updated_or_too_late_readings():
    old = counts(5, 5, last=T0 - 900)
    b = battle(0, old)
    assert late.settle([b], {**old, "battles": 11}) == [] and b["waits"]["before"] == old
    b = battle(0)                                                            # first read after it was over
    assert late.settle([b], counts(5, 6, last=T0 + 30)) == [] and "waits" not in b


def test_reading_wargamings_answer():
    class Client:
        def __init__(self, rows):
            self.rows = rows

        def get(self, method, **params):
            assert method == "ships/stats" and params["ship_id"] == 7 and "access_token" not in params
            return {"9": self.rows}
    row = {"ship_id": 7, "last_battle_time": 50, "pvp": {"battles": 3, "wins": 2, "losses": 1, "draws": 0,
                                                         "survived_battles": 1}}
    assert late.fetch(Client([row]), 9, 7) == counts(2, 1, survived=1, last=50)
    assert late.fetch(Client(None), 9, 7) == counts()                            # a brand new ship


# ---- the app ------------------------------------------------------------------------------------

class Night:
    """Battles from the replays folder, with a pretend Wargaming and a pretend clock."""

    def __init__(self, app):
        self.app, self.t, self.asked, self.stats = app, T0, 0, {}
        for s in app.sessions.values():
            s.clock, s.now = lambda: self.t, lambda: datetime.fromtimestamp(self.t).astimezone()
        self.s = app.sessions["wows"]
        app.ship_stats = self.wargaming
        app._read_results = lambda *a: None

    def wargaming(self, ship_id):
        self.asked += 1
        return dict(self.stats.get(ship_id) or counts())

    def step(self, seconds=0.0):
        self.t += seconds
        self.app.step()
        time.sleep(0.05)                               # the reading comes back from its own thread
        self.app.step()

    def start(self, name, ship=1, group="pvp"):
        self.h = {**clean(header()), "ship_id": ship, "match_group": group, "replay_file": name}
        self.app.calls.put(("replay_start", dict(self.h)))
        self.step()

    def leave(self, results=GONE):
        self.app.calls.put(("replay_end", dict(self.h)))
        self.app.calls.put(("replay_results", {"replay_file": self.h["replay_file"], "results": results}))
        self.step()

    def over(self, outcome, start, ship=1, survived=0):
        now = self.stats.get(ship) or counts()
        self.stats[ship] = counts(now["wins"] + (outcome == "win"), now["losses"] + (outcome == "loss"),
                                  now["draws"], now["survived"] + survived, start + 30)

    def results(self):
        return [(b["outcome"], b["survived"]) for b in self.s.battles]


@pytest.fixture
def night(make_app):  # noqa: F811
    app = make_app()
    app.settings["replays"] = {**app.settings["replays"], "types": ["pvp", "ranked"]}
    return Night(app)


def test_the_result_arrives_during_the_next_battle(night):
    first = night.t
    night.start("a")
    night.step(400)
    night.leave()
    assert night.s.phase == "result" and night.s.game["current"]["survived"] is False
    night.step(40)
    night.start("b", ship=2)
    assert night.results() == [(None, False)] and night.s.phase == "battle"
    night.over("win", first)
    night.step(STATS_AGAIN + 1)
    assert night.results() == [("win", False)] and night.s.phase == "battle"
    asked = night.asked
    night.step(STATS_AGAIN + 1)
    assert night.asked == asked                                     # nothing left to ask about


def test_it_saves_itself_when_no_battle_follows(night):
    first = night.t
    night.start("a")
    night.step(400)
    night.leave({**GONE, "survived": True})                         # left afloat: it may have sunk since
    assert night.s.game["current"]["survived"] is None
    night.over("loss", first)
    night.step(STATS_AGAIN + 1)
    assert night.s.phase == "intermission" and night.results() == [("loss", False)]


def test_what_jack_says_stays(night):
    first = night.t
    night.start("a")
    night.step(400)
    night.leave()
    drive(night.app, "result", {"outcome": "loss"})
    night.over("win", first)
    night.step(STATS_AGAIN + 1)
    assert night.results() == [("loss", False)]


def test_other_battle_types_and_no_answer_are_left_to_jack(night):
    night.start("a", group="ranked")
    assert "waits" not in night.s.game["current"] and night.asked == 0
    drive(night.app, "battle_cancel")
    night.start("b")
    night.step(400)
    night.leave()
    night.step(RESULT_DUE)
    assert night.s.phase == "result" and "waits" not in night.s.game["current"]


def test_wargaming_being_down_is_asked_again(night):
    ask, first = night.wargaming, night.t

    def down(ship_id):
        raise OSError("offline")
    night.app.ship_stats = down
    night.start("a")
    night.app.ship_stats = ask
    night.step(STATS_AGAIN + 1)
    assert night.s.game["current"]["waits"]["before"] == counts()
    night.step(400)
    night.leave()
    night.over("win", first)
    night.step(STATS_AGAIN + 1)
    assert night.results() == [("win", False)]
