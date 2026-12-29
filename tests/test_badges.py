"""Warships efficiency badges, from Wargaming's list of the best one in each ship (live/replays/badges.py)."""

from __future__ import annotations

import pytest

from live.app import RESULT_DUE, STATS_AGAIN
from live.replays import badges
from tests.test_late_results import GONE, T0, Night, battle, counts
from tests.test_live import make_app, profile  # noqa: F401 - fixtures

DONE = {"outcome": "win", "survived": True, "damage": 90_000, "kills": 2}


def fight(start, before=None, ended=True):
    return {**battle(start), "ended": ended, "badge_waits": {"ship": 1, "before": before}}


def reading(battles, last, badge):
    return {**counts(battles, last=T0 + last), "badge": badge}


def was(battles, badge):
    return {"battles": battles, "badge": badge}


# ---- which battle earned it -----------------------------------------------------------------------

@pytest.mark.parametrize("before, after, new", [
    (0, 4, True), (4, 3, True), (3, 1, True),           # his first in the ship, then better ones
    (3, 3, False), (2, 4, False), (0, 0, False)])
def test_only_a_better_badge_than_before_counts(before, after, new):
    b = fight(0, was(5, before))
    assert badges.settle([b], reading(6, 30, after)) == ([(b, after)] if new else [])
    assert ("badge_waits" in b) is not new              # it may still come


def test_it_reads_the_badge_to_beat_before_the_battle_and_can_come_after_the_counts():
    b = fight(0, ended=False)
    assert badges.settle([b], reading(5, -900, 3)) == [] and b["badge_waits"]["before"] == was(5, 3)
    b["ended"] = True
    assert badges.settle([b], reading(5, -900, 3)) == []                             # not counted yet
    assert badges.settle([b], reading(6, 30, 3)) == []                               # counted, no badge yet
    assert badges.settle([b], reading(6, 30, 2)) == [(b, 2)]


def test_there_is_nothing_to_wait_for_after_an_expert_badge_or_a_late_first_reading():
    b = fight(0, ended=False)
    assert badges.settle([b], reading(5, -900, 1)) == [] and "badge_waits" not in b
    for ended in (True, False):
        b = fight(0, ended=ended)
        assert badges.settle([b], reading(6, 30, 2)) == [] and "badge_waits" not in b


def test_a_badge_that_comes_during_the_next_battle_belongs_to_the_one_before():
    a, b = fight(0, was(5, 4)), fight(900, was(6, 4), ended=False)
    assert badges.settle([b, a], reading(6, 30, 2)) == [(a, 2)]
    b["ended"] = True
    assert badges.settle([b], reading(7, 930, 2)) == []                              # not b's as well
    assert badges.settle([b], reading(7, 930, 1)) == [(b, 1)]


def test_two_battles_since_the_last_reading_cannot_be_told_apart():
    a, b = fight(0, was(5, 4)), fight(900, was(5, 4))
    assert badges.settle([b, a], reading(7, 930, 2)) == []
    assert "badge_waits" not in a and "badge_waits" not in b


def test_no_answer_changes_nothing():
    b = fight(0, was(5, 4))
    assert badges.settle([b], reading(6, 30, None)) == [] == badges.settle([b], counts(6, last=T0 + 30))
    assert b["badge_waits"]["before"] == was(5, 4)
    b = fight(0, ended=False)
    assert badges.settle([b], reading(5, -900, None)) == [] and "badge_waits" not in b  # nothing to beat


def test_reading_wargamings_list():
    class Client:
        def __init__(self, rows):
            self.rows = rows

        def get(self, method, **params):
            assert method == "ships/badges" and params["ship_id"] == 7
            return {"9": self.rows}
    assert badges.fetch(Client([{"ship_id": 7, "top_grade_class": 1}]), 9, 7) == badges.EXPERT
    assert badges.fetch(Client([]), 9, 7) == badges.NONE
    assert badges.fetch(Client(None), 9, 7) is None                                  # a hidden profile


# ---- the app ---------------------------------------------------------------------------------------

class BadgeNight(Night):
    def __init__(self, app):
        super().__init__(app)
        self.badge = 3

    def wargaming(self, ship_id):
        return {**super().wargaming(ship_id), "badge": self.badge}

    def last_card(self):
        return next((t for t in self.app.state()["corner"]["turns"] if t["kind"] == "last"), None)


@pytest.fixture
def night(make_app):  # noqa: F811
    return BadgeNight(make_app())


def test_the_badge_fills_in_on_the_last_battle_card(night):
    first = night.t
    night.start("a")
    night.step(700)
    night.leave(DONE)
    night.over("win", first, survived=1)
    night.step(1)
    assert night.results() == [("win", True)] and night.last_card()["badge"] is None
    night.badge = 1
    night.step(STATS_AGAIN + 1)
    assert night.last_card()["badge"] == 1 and "badge_waits" not in night.s.battles[0]
    asked = night.asked
    night.step(STATS_AGAIN + 1)
    assert night.asked == asked


def test_no_better_badge_stops_asking_in_the_end(night):
    first = night.t
    night.start("a")
    night.step(700)
    night.leave(DONE)
    night.over("win", first, survived=1)
    night.step(STATS_AGAIN + 1)
    assert "badge_waits" in night.s.battles[0]
    night.step(RESULT_DUE)
    asked = night.asked
    night.step(STATS_AGAIN + 1)
    assert night.asked == asked and not {"badge", "badge_waits"} & set(night.s.battles[0])


def test_a_battle_left_early_gets_its_result_and_its_badge(night):
    first = night.t
    night.start("a")
    night.step(400)
    night.leave(GONE)
    night.over("win", first)
    night.badge = 2
    night.step(STATS_AGAIN + 1)
    assert night.results() == [("win", False)] and night.s.battles[0]["badge"] == 2


def test_the_badges_being_down_does_not_hold_up_the_result(night, monkeypatch):
    class Client:
        def get(self, method, **params):
            if method == "ships/badges":
                raise OSError("offline")
            return {"9": []}

    class Selector:
        client, account_id = Client(), 9
    monkeypatch.setattr(night.app.selectors["wows"], "app", Selector())
    assert night.app._ship_stats(7) == {**counts(), "badge": None}
    monkeypatch.setattr(night.app.selectors["wows"], "app", None)
