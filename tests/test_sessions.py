"""The session manager: view, delete, restore and continue sessions."""

from __future__ import annotations

import pytest

from tests.test_live import make_app, profile  # noqa: F401
from tests.test_titles import drive, play


def game(app, ident, battles=1, title="wows", outcome="win"):
    """A session with an id of its own: the real ones are named after the second they start."""
    s = app.sessions[title]
    s.game["id"] = ident
    for _ in range(battles):
        play(app, outcome=outcome)
    return ident


@pytest.fixture
def app(make_app):  # noqa: F811
    app = make_app()
    game(app, "20260101-100000", 2)
    drive(app, "new_game")
    game(app, "20260102-100000", 1, outcome="loss")
    return app


def listed(app, key="sessions"):
    with pytest.MonkeyPatch.context() as patch:      # nothing runs the main loop here
        patch.setattr(app, "call", lambda cmd: app.handle(cmd, {}))
        return [g["id"] for g in app.session_list()[key]]


def test_the_list_has_the_current_session_and_the_past_ones_once_each(app):
    assert listed(app) == ["20260102-100000", "20260101-100000"]
    drive(app, "end_game")                           # now in History too, and still the current one
    assert listed(app) == ["20260102-100000", "20260101-100000"]


def test_a_deleted_session_leaves_the_stream_and_comes_back(app):
    assert app.last_stream()["played"] == 2
    drive(app, "session_delete", {"id": "20260101-100000"})
    assert app.last_stream() is None
    assert listed(app) == ["20260102-100000"] and listed(app, "deleted") == ["20260101-100000"]
    drive(app, "session_restore", {"id": "20260101-100000"})
    assert app.last_stream()["played"] == 2 and not listed(app, "deleted")


def test_deleting_the_current_session_starts_a_fresh_one(app):
    drive(app, "session_delete", {"id": "20260102-100000"})
    assert app.session.battles == [] and app.session.phase == "intermission"
    assert listed(app) == ["20260101-100000"] and listed(app, "deleted") == ["20260102-100000"]
    assert not app.store.load("wows")[0]["game"]["battles"]            # also after a restart


def test_nothing_changes_during_a_battle(app):
    drive(app, "battle_start")
    for cmd, ident in (("session_delete", "20260102-100000"), ("session_continue", "20260101-100000")):
        with pytest.raises(ValueError, match="Finish the current"):
            drive(app, cmd, {"id": ident})
    assert len(app.session.battles) == 1 and app.session.phase == "battle"
    drive(app, "session_delete", {"id": "20260101-100000"})            # a past one is no problem


def test_continuing_a_session_swaps_it_with_the_current_one(app):
    drive(app, "session_continue", {"id": "20260101-100000"})
    assert app.session.game["id"] == "20260101-100000" and len(app.session.battles) == 2
    assert listed(app) == ["20260102-100000", "20260101-100000"]
    play(app)
    assert [b["n"] for b in app.session.battles] == [1, 2, 3]
    drive(app, "new_game")
    assert len(app.store.past_game("20260101-100000")["battles"]) == 3


def test_a_session_that_reached_its_limit_goes_on_without_one(make_app):  # noqa: F811
    app = make_app()
    drive(app, "new_game", {"mode": "freeplay", "options": {"battles": 1}})
    game(app, "20260101-100000")
    assert app.session.phase == "finished"
    drive(app, "session_continue", {"id": "20260101-100000"})
    play(app)
    play(app)
    assert len(app.session.battles) == 3 and app.session.phase == "intermission"


def test_a_tanks_session_leaves_warships_alone(app):
    drive(app, "title", {"title": "wot"})
    game(app, "20260103-100000-wot", title="wot")
    drive(app, "new_game")
    drive(app, "title", {"title": "wows"})
    drive(app, "session_continue", {"id": "20260103-100000-wot"})
    assert app.title_id == "wows" and app.session.game["id"] == "20260102-100000"
    assert len(app.sessions["wot"].battles) == 1


@pytest.mark.parametrize("ident", ["", "nope", "../settings", "..\\settings"])
def test_only_sessions_can_be_deleted(app, ident):
    drive(app, "settings", {"sounds": True})
    for cmd in ("session_delete", "session_restore", "session_continue"):
        with pytest.raises(ValueError):
            drive(app, cmd, {"id": ident})
    assert app.store.settings_path.exists()


def test_a_deleted_battle_leaves_no_gap_and_its_number_is_not_used_again(app):
    play(app)
    drive(app, "battle_delete", {"id": "20260102-100000", "n": 1})
    assert app.state()["summary"]["losses"] == 0
    play(app)
    assert [(b["n"], b["no"]) for b in app.state()["battles"]] == [(2, 1), (3, 2)]
    drive(app, "battle_restore", {"id": "20260102-100000", "n": 1})
    assert [(b["n"], b["no"]) for b in app.state()["battles"]] == [(1, 1), (2, 2), (3, 3)]
    drive(app, "battle_delete", {"n": 3})                              # the current session, unnamed
    drive(app, "battle_start")
    assert app.state()["current"]["n"] == 4 and app.state()["current"]["no"] == 3


def test_a_battle_of_a_past_session_can_go_too(app):
    drive(app, "battle_delete", {"id": "20260101-100000", "n": 1})
    assert app.last_stream()["played"] == 1
    assert app.store.past_game("20260101-100000")["summary"]["battles"] == 1
    drive(app, "battle_restore", {"id": "20260101-100000", "n": 1})
    assert app.last_stream()["played"] == 2
    with pytest.raises(ValueError, match="isn't there"):
        drive(app, "battle_delete", {"id": "20260101-100000", "n": 9})


def test_a_finished_session_is_saved_again_without_the_battle(app):
    drive(app, "end_game")
    drive(app, "battle_delete", {"id": "20260102-100000", "n": 1})
    assert app.store.past_game("20260102-100000")["battles"] == []


def test_a_session_whose_only_battle_is_deleted_is_kept(app):
    drive(app, "battle_delete", {"n": 1})
    drive(app, "new_game")
    assert app.store.past_game("20260102-100000")["deleted"][0]["n"] == 1


def test_a_spin_with_my_pick_is_over_when_its_tanks_battle_is(make_app):  # noqa: F811
    app = make_app()
    sent = []
    app._selector_quiet = lambda cmd, payload=None: sent.append(cmd)
    for title, cleared in (("wows", []), ("wot", ["clear"])):
        drive(app, "title", {"title": title})
        drive(app, "new_game", {"ships": {"rule": "pick"}})
        sent.clear()
        play(app)
        assert sent == cleared
