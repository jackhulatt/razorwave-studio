"""Win or loss predictions: points, which battle they belong to, and what Twitch is asked to do."""

from __future__ import annotations

import json
import threading
import time
import types

import pytest

from chaos.chat import ChatMessage, StreamerBotClient
from live.averages import SOURCES, Averages, nice
from live.commands import Commands
from live.predictions import ACTIONS, FORGET, LATE, ON_FOR, TWITCH_WAIT, WINDOW, Predictions
from tests.test_live import drive, make_app, profile  # noqa: F401 - fixtures
from tests.test_tanks import game, night, replay  # noqa: F401 - fixtures


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def preds():
    p = Predictions(clock=Clock())
    p.set({"on": True})
    p.open("wows", "g", 1, 1)
    return p


# ---- points -------------------------------------------------------------------------------------

def test_a_right_answer_doubles_the_bet(preds):
    assert preds.bet("a", "Ann", "win 100") == (
        "You're in: 100 points on a win, 400 left. If you're right, you get 200 back.")
    assert preds.bet("b", "@Bob", "1,00 LOSS").startswith("You're in: 100 points on a loss, 400 left.")
    preds.settle("win")
    assert preds.state()["top"] == [["Ann", 600], ["Bob", 400]]
    assert preds.result() == "It's a win. Called it: Ann +100."
    assert preds.current is None


def test_a_new_bet_replaces_the_old_one(preds):
    preds.bet("a", "Ann", "win 100")
    assert preds.bet("a", "Ann", "loss all") .startswith("You're in: 500 points on a loss, 0 left.")
    assert preds.balance("a", "Ann") == "0 points, and 500 on a loss. Chatting earns more."
    assert preds.bet("a", "Ann", "win 501") == "You have 500 points."
    preds.settle("loss")
    assert preds.people["a"]["points"] == 1000


@pytest.mark.parametrize("outcome", ["draw", None])
def test_no_winner_gives_the_points_back(preds, outcome):
    preds.bet("a", "Ann", "win 100")
    preds.settle(outcome)
    assert preds.people["a"]["points"] == 500 and "points back" in preds.result()


@pytest.mark.parametrize("text", ["", "100", "win -5", "win 1.5", "win ²", "win " + "9" * 12,
                                  "maybe 100"])
def test_a_bet_that_makes_no_sense_costs_nothing(preds, text):
    assert preds.bet("a", "Ann", text).startswith("Type win or loss to bet 100 points")
    assert preds.people == {}


def test_bets_that_come_too_late_or_too_small(preds):
    assert preds.bet("a", "Ann", "win 0") == "Bet at least 1 point."
    preds.bet("a", "Ann", "win all")
    preds.settle("loss")
    assert "no prediction open" in preds.bet("a", "Ann", "win 1")
    preds.open("wows", "g", 2, 2)
    assert "out of points" in preds.bet("a", "Ann", "win all")
    preds.clock.t += WINDOW
    assert "closed" in preds.bet("a", "Ann", "win 1") and not preds.betting


def test_one_word_is_enough(preds):
    assert preds.reads("win") and preds.bet("a", "Ann", "win").startswith("You're in: 100 points on a win")
    assert preds.reads(" Loss 1,000! ") and preds.reads("LOSE all") and preds.reads("ｗｉｎ")
    preds.bet("a", "Ann", "win 460")
    assert preds.bet("a", "Ann", "Loss.").startswith("You're in: 100 points on a loss, 400 left")
    preds.people["b"] = {**preds.people["a"], "name": "Bob", "points": 40}
    assert preds.bet("b", "Bob", "win").startswith("You're in: 40 points on a win, 0 left")   # what's left
    for chat in ("w", "win?", "what a win", "win win", "over", "won", "loss 5 more", "", "100"):
        assert preds.reads(chat) is None, chat


def test_a_word_just_too_late_is_answered_and_later_its_only_chat(preds):
    preds.clock.t += WINDOW + 6
    assert preds.reads("loss") and preds.bet("a", "Ann", "loss") == (
        "Betting has closed for this battle. The next one opens when the next battle starts.")
    preds.clock.t += LATE
    assert preds.reads("loss") is None


def test_battles_left_early_wait_together(preds):
    preds.bet("a", "Ann", "win")
    first = preds.current
    preds.open("wows", "g", 2, 2)
    assert preds.current["n"] == 2 and preds.going() == [first, preds.current]
    preds.bet("a", "Ann", "loss 50")
    assert preds.balance("a", "Ann") == (
        "350 points, and 50 on a loss, and 100 waiting for an earlier battle. Chatting earns more.")
    again = Predictions(json.loads(json.dumps(preds.to_dict())), clock=preds.clock)
    assert [c["n"] for c in again.going()] == [1, 2]
    preds.settle("win", which=first)
    assert preds.result() == "Battle 1 was a win. Called it: Ann +100."
    assert preds.current["n"] == 2 and preds.people["a"]["points"] == 550
    preds.settle("loss")
    assert preds.result() == "It's a loss. Called it: Ann +50." and preds.people["a"]["points"] == 650


def test_chatting_earns_points_slowly_and_only_for_players(preds):
    preds.chatted("stranger")
    assert preds.people == {}                                   # nobody is saved for just chatting
    preds.balance("a", "Ann")
    preds.chatted("a")
    assert preds.people["a"]["points"] == 500
    for _ in range(60):
        preds.clock.t += 60
        preds.chatted("a")
        preds.chatted("a")
    assert preds.people["a"]["points"] == 800                    # the day's limit


def test_results_read_well(preds):
    for i, name in enumerate(["Ann", "Bob", "Cat", "Dan"]):
        preds.bet(name, name, f"win {100 - i}")
    preds.settle("win")
    assert preds.result() == "It's a win. Called it: Ann +100, Bob +99, Cat +98 and 1 more."
    preds.open("wows", "g", 2, 2)
    preds.bet("a", "Ann", "win 1")
    preds.settle("loss")
    assert preds.result() == "It's a loss. Nobody called it."


def test_the_longest_lines_fit_youtube(preds):
    for i in range(6):
        preds.bet(str(i), "N" * 60, "win 500")
    opening = preds.opening()
    preds.settle("win")
    c = Commands()
    assert all(len(c.say("youtube", t)) <= 200 for t in (preds.result(), preds.top()))
    preds.open("wows", "g", 2, 2, line=105000, vehicle={"name": "V" * 50, "ship_id": 1})
    assert len(opening) <= 200 and len(preds.opening()) <= 200


def test_it_survives_a_restart_and_forgets_people(preds):
    preds.bet("a", "Ann", "win 100")
    saved = json.loads(json.dumps(preds.to_dict()))
    again = Predictions(saved, clock=preds.clock)
    assert again.on and again.betting
    again.settle("win")
    assert again.people["a"]["points"] == 600
    preds.clock.t += ON_FOR
    assert not preds.on                                         # tonight only
    preds.clock.t += FORGET
    assert Predictions(saved, clock=preds.clock).people == {}
    for broken in ({"people": 3}, {"people": {"a": {}}}, {"current": {"n": 1}}, {"on_until": "x"}, []):
        assert Predictions(broken).current is None


def test_viewer_ids_stay_out_of_the_pages(preds):
    preds.bet("UC-secret", "Ann", "win 100")
    assert "UC-secret" not in json.dumps(preds.state())


# ---- the app ------------------------------------------------------------------------------------

class Stream:
    """The app with a pretend chat and a pretend Streamer.bot."""

    def __init__(self, app):
        self.app, self.said, self.actions = app, [], []
        app.engine.dry_run = False
        app.post_chat = lambda text, platform: self.said.append((platform, text))
        app.run_action = lambda name, args: self.actions.append((name, args)) or True
        self.bot("actions", list(ACTIONS.values()))
        drive(app, "predictions", {"on": True})

    def bot(self, kind, data):
        self.app.calls.put(("streamerbot", {"kind": kind, "data": data}))
        self.app.step()

    def chat(self, text, platform="youtube", name="Ann"):
        self.app.chat_in(ChatMessage(platform, name, name, text))
        self.app.step()

    def twitch(self, event, id_="abc"):
        self.bot("prediction", {"event": event, "id": id_})

    def close_betting(self):
        self.app.predictions.current["closes"] = 0

    @property
    def p(self):
        return self.app.predictions


@pytest.fixture
def stream(make_app):  # noqa: F811
    return Stream(make_app())


def test_a_battle_on_both_platforms(stream):
    stream.chat("hello")
    drive(stream.app, "battle_start")
    assert stream.actions == [(ACTIONS["open"], {})] and stream.p.twitch["state"] == "asked"
    assert [p for p, _ in stream.said] == ["youtube"] and "Type win or loss to bet 100" in stream.said[0][1]
    stream.twitch("PredictionCreated")
    stream.chat("win", "twitch")                                   # Twitch has Channel Points instead
    assert stream.p.people == {}
    stream.chat("Win")
    assert stream.said[-1] == (
        "youtube", "@Ann You're in: 100 points on a win, 400 left. If you're right, you get 200 back.")
    stream.twitch("PredictionLocked")
    drive(stream.app, "battle_end")
    assert stream.p.current                                       # the form is still open
    drive(stream.app, "result", {"outcome": "win"})
    assert stream.actions[1:] == [(ACTIONS["settle"], {"winner": 0})]
    assert stream.said[-1] == ("youtube", "It's a win. Called it: Ann +100.")
    stream.twitch("PredictionCompleted")
    assert stream.p.twitch["state"] == "settled" and stream.p.people["Ann"]["points"] == 600
    stream.app.step()
    assert len(stream.actions) == 2
    lines = [x["text"] for x in stream.app.feed.state("chat")["lines"]]
    for _, text in stream.said:                                   # the bot's lines coming back
        stream.app.chat_in(ChatMessage("youtube", "bot", "Bot", text))
    assert [x["text"] for x in stream.app.feed.state("chat")["lines"]] == lines == ["hello", "win"]


def test_a_loss_and_a_draw_on_twitch(stream):
    for outcome, asked in (("loss", (ACTIONS["settle"], {"winner": 1})), ("draw", (ACTIONS["cancel"], {}))):
        drive(stream.app, "battle_start")
        stream.twitch("PredictionCreated")
        drive(stream.app, "battle_end")
        drive(stream.app, "result", {"outcome": outcome})
        assert stream.actions[-1] == (asked[0], {**asked[1], **({"id": "abc"} if outcome == "draw" else {})})
        stream.twitch("PredictionCompleted" if outcome == "loss" else "PredictionCanceled")


def test_nobody_watching_means_no_posts(stream):
    drive(stream.app, "battle_start")
    drive(stream.app, "battle_end")
    drive(stream.app, "result", {"outcome": "win"})
    assert stream.said == []


def test_a_cancelled_battle_and_a_forgotten_form_give_points_back(stream):
    drive(stream.app, "battle_start")
    stream.twitch("PredictionCreated")
    stream.chat("!bet win 100")
    drive(stream.app, "battle_cancel")
    assert stream.p.current is None and stream.p.people["Ann"]["points"] == 500
    assert stream.actions[-1] == (ACTIONS["cancel"], {"id": "abc"})
    drive(stream.app, "battle_start")
    drive(stream.app, "battle_end")
    drive(stream.app, "battle_start")                              # never said how that one went
    assert stream.p.last["why"] == "its result wasn't saved"
    assert stream.p.current["n"] == stream.app.session.game["current"]["n"]


def test_twitch_is_only_settled_when_it_confirmed_ours(stream):
    drive(stream.app, "battle_start")
    drive(stream.app, "battle_end")
    drive(stream.app, "result", {"outcome": "win"})
    assert [a for a, _ in stream.actions] == [ACTIONS["open"]]     # Jack may have his own running
    stream.twitch("PredictionCreated")                  # ours after all, too late
    assert stream.actions[-1] == (ACTIONS["cancel"], {"id": "abc"})


def test_twitch_gets_the_next_one_only_when_the_last_is_over(stream):
    """27 December: a cancel and an open went out together, and Twitch refused every one after that."""
    app, now = stream.app, Clock()
    stream.p.clock = now
    drive(app, "predictions", {"on": True})
    drive(app, "battle_start")
    stream.twitch("PredictionCreated")
    stream.twitch("PredictionLocked")
    drive(app, "battle_cancel")
    drive(app, "battle_start")
    cancel = (ACTIONS["cancel"], {"id": "abc"})
    assert stream.actions == [(ACTIONS["open"], {}), cancel] and stream.p.current["youtube"]
    stream.twitch("PredictionCanceled", "somebody else's")
    assert stream.p.twitch["state"] == "settling"
    stream.twitch("PredictionCanceled")
    app.step()
    assert stream.actions[2:] == [(ACTIONS["open"], {})]


def test_a_prediction_stuck_on_twitch_is_said_and_tried_again(stream):
    app, now = stream.app, Clock()
    stream.p.clock = now
    drive(app, "predictions", {"on": True})
    drive(app, "battle_start")
    stream.twitch("PredictionCreated")
    drive(app, "battle_cancel")
    for _ in range(5):
        now.t += TWITCH_WAIT + 1
        app.step()
    cancel = (ACTIONS["cancel"], {"id": "abc"})
    assert stream.actions[1:] == [cancel] * 3 and stream.p.twitch["state"] == "not settled"
    del stream.actions[:]
    drive(app, "battle_start")                                     # once more, then try the new one anyway
    assert stream.actions == [cancel]
    now.t += TWITCH_WAIT + 1
    app.step()
    app.step()
    assert stream.actions == [cancel, (ACTIONS["open"], {})]
    now.t += TWITCH_WAIT + 1
    app.step()
    assert stream.p.twitch["state"] == "not settled"               # still stuck, and still said so
    stream.twitch("PredictionCanceled")                            # Jack ended it on Twitch
    assert stream.p.twitch["state"] == "cancelled"
    drive(app, "battle_cancel")
    drive(app, "battle_start")
    assert stream.actions[-1] == (ACTIONS["open"], {})


def test_a_battle_waiting_for_its_result_keeps_its_twitch_prediction(stream):
    app = stream.app
    drive(app, "battle_start")
    stream.twitch("PredictionCreated")
    first = app.session.game["current"]
    first["waits"] = {"ship": 1, "before": None}                   # left early: Wargaming will say
    drive(app, "battle_end")
    drive(app, "battle_start")
    assert len(stream.p.going()) == 2 and len(stream.actions) == 1
    app.session.game["current"]["t0"] -= 61
    app.step()                                                     # too far into the second one by now
    app.session.fill(first, {"outcome": "win"})
    app.step()
    assert stream.actions[1:] == [(ACTIONS["settle"], {"winner": 0})]
    stream.twitch("PredictionCompleted")
    app.step()
    assert len(stream.actions) == 2 and stream.p.current["n"] == 2


def test_jacks_own_twitch_prediction_is_left_alone(stream):
    drive(stream.app, "predictions", {"twitch": False})
    stream.twitch("PredictionCreated")
    drive(stream.app, "battle_start")
    drive(stream.app, "battle_end")
    drive(stream.app, "result", {"outcome": "win"})
    assert stream.actions == [] and stream.p.twitch["state"] == "idle"


def test_missing_or_failing_actions_are_reported(stream):
    stream.bot("actions", [ACTIONS["open"]])
    drive(stream.app, "battle_start")
    assert stream.actions == [] and stream.p.state()["twitch"] == "not opened"
    assert stream.p.state()["missing"] == [ACTIONS["settle"], ACTIONS["cancel"]]
    stream.bot("actions", list(ACTIONS.values()))
    drive(stream.app, "battle_cancel")
    drive(stream.app, "battle_start")
    stream.bot("action_failed", ACTIONS["open"])
    assert stream.p.twitch["state"] == "not opened"


def test_off_late_or_dry_opens_nothing(stream):
    app = stream.app
    drive(app, "predictions", {"on": False})
    drive(app, "battle_start")
    stream.chat("!points")
    assert stream.p.current is None and stream.said == [] and stream.p.people == {}
    app.session.game["current"]["t0"] -= 120
    drive(app, "predictions", {"on": True})
    assert stream.p.current is None                                # too far into the battle
    drive(app, "battle_cancel")
    app.engine.dry_run = True
    drive(app, "battle_start")
    assert stream.p.current is None


def test_the_dashboard_buttons(stream):
    with pytest.raises(ValueError):
        drive(stream.app, "prediction_result", {"outcome": "win"})
    drive(stream.app, "battle_start")
    with pytest.raises(ValueError, match="still open"):
        drive(stream.app, "prediction_result", {"outcome": "win"})
    stream.close_betting()
    drive(stream.app, "prediction_result", {"outcome": "win"})
    for _ in range(3):
        stream.app.step()
    assert stream.p.current is None                                # not opened again for the same battle


def test_point_commands_are_for_youtube(stream):
    stream.chat("!points", "twitch")
    assert stream.said == []
    stream.chat("!points")
    stream.chat("!points")                                         # the same person waits
    stream.chat("!points", name="Bob")
    stream.chat("!commands")
    assert [t.split()[0] for _, t in stream.said] == ["@Ann", "@Bob", "Commands:"]
    assert stream.said[-1][1].endswith("!bet !points !top")


def test_a_bet_counts_even_when_the_bot_is_quiet(stream):
    drive(stream.app, "battle_start")
    for i in range(9):
        stream.chat("!bet win 10", name=f"v{i}")
    assert len(stream.p.current["bets"]) == 9 and len(stream.said) < 9


def test_leaving_a_tanks_battle_early_waits_for_its_result(night):  # noqa: F811
    s = Stream(night.app)
    s.p.clock = lambda: night.game.now
    drive(night.app, "predictions", {"on": True})
    first = night.battle(65617)
    s.chat("!bet win 100")
    night.leave()
    night.run(60)
    night.battle(1393, "08_ruinberg")
    assert [c["n"] for c in s.p.going()] == [1, 2]                 # the first isn't over
    night.game.save("first.wotreplay", replay(first))
    night.run(3)
    assert s.p.last["no"] == 1 and s.p.last["outcome"] == "win" and s.p.people["Ann"]["points"] >= 600


def test_points_are_saved(stream, tmp_path):
    stream.chat("!points")
    saved = json.loads(stream.app.predictions_path.read_text(encoding="utf-8"))
    assert saved["people"]["Ann"]["points"] == 500


def test_a_custom_command_the_app_has_taken_costs_only_itself():
    c = Commands({"replies": [{"name": "top", "text": "x"}, {"name": "discord", "text": "Hi"}]})
    assert [r["name"] for r in c.replies] == ["discord"]


# ---- over or under a damage number --------------------------------------------------------------

def mine(battles, damage, tier=9, kind="Cruiser"):
    return types.SimpleNamespace(battles=battles, damage=damage, tier=tier, type=kind)


@pytest.fixture
def averages(tmp_path):
    def download(url):
        if url == SOURCES["wows"]:
            return {"data": {"1": {"average_damage_dealt": 80000.0}, "2": {"average_damage_dealt": 40000.0},
                             "3": []}}
        return {"data": [{"IDNum": 65617, "expDamage": 700.0}]}
    a = Averages(tmp_path / "damage.json", download)
    a.refresh()
    return a


def test_the_number_follows_jacks_average(averages):
    assert averages.line("wows", 1, {}) == 80000                             # never played, nothing known
    assert averages.line("wows", 1, {1: mine(1000, 100_000_000)}) == 100000
    assert averages.line("wows", 1, {1: mine(1, 300_000)}) == 100000          # one great battle isn't a habit
    half_again = {2: mine(100, 6_000_000)}
    assert averages.line("wows", 1, half_again) == 120000                    # he does 1.5 times the usual
    assert averages.line("wot", 65617, {}) == 700


def test_no_fair_number(averages):
    assert averages.line("wows", 3, {}) is None
    assert averages.line("wows", 3, {3: mine(4, 400_000)}) is None
    assert averages.line("wows", 3, {3: mine(5, 500_000)}) == 100000


def test_a_vehicle_too_new_for_the_list_follows_its_class(averages):
    ships = {1: mine(0, 0), 2: mine(0, 0, tier=8), 3: mine(0, 0)}
    assert averages.line("wows", 3, ships) == 80000


def test_numbers_read_well():
    numbers = (97_400, 97_600, 12_345, 1_449, 468, 12)
    assert [nice(n) for n in numbers] == [95000, 100000, 12000, 1400, 450, 50]


def test_the_lists_are_kept_when_they_cannot_be_fetched(averages):
    def gone(url):
        raise OSError("offline")
    saved = json.loads(averages.path.read_text(encoding="utf-8"))
    for title in saved:
        saved[title]["at"] = 0
    averages.path.write_text(json.dumps(saved), encoding="utf-8")
    again = Averages(averages.path, gone)
    again.refresh()
    assert Averages(averages.path, gone).line("wows", 1, {}) == 80000
    averages.path.write_text("[]", encoding="utf-8")
    assert Averages(averages.path, gone).line("wows", 1, {}) is None


SHIP = {"ship_id": 1, "name": "Conqueror"}


@pytest.fixture
def damage(stream, averages):
    app = stream.app
    app.averages = averages
    app.selectors["wows"].app = types.SimpleNamespace(
        lock=threading.Lock(), ctl=types.SimpleNamespace(ships={1: mine(1000, 95_000_000)}))
    drive(app, "predictions", {"ask": "damage"})
    stream.battle = lambda ship=SHIP: (app.session.start_battle(ship and dict(ship)), app.step())
    stream.replay = lambda **r: (app.session.game["current"] or app.session.battles[-1]).update(replay=r)
    return stream


@pytest.mark.parametrize("dealt, side, winner", [(95_000, "over", 0), (94_999, "under", 1)])
def test_a_damage_battle(damage, dealt, side, winner):
    damage.chat("hi")
    damage.battle()
    assert damage.actions == [(ACTIONS["damage"], {"title": "Over or under 95,000 damage this battle?"})]
    assert len(damage.actions[0][1]["title"]) <= 45                          # Twitch's limit
    assert damage.said[-1][1].startswith("95,000 damage or more in the Conqueror? Type over or under to bet")
    damage.twitch("PredictionCreated")
    damage.chat("!bet win 100")
    assert "Type over or under to bet 100 points" in damage.said[-1][1]
    damage.chat(f"!bet {side} 100")
    assert damage.said[-1][1].startswith(f"@Ann You're in: 100 points on {side}, 400 left.")
    drive(damage.app, "battle_end")
    drive(damage.app, "result", {"outcome": "loss"})
    assert damage.p.current                                                  # it waits for the replay
    damage.replay(damage=dealt)
    damage.app.step()
    assert damage.actions[-1] == (ACTIONS["settle"], {"winner": winner})
    assert damage.said[-1][1] == f"{dealt:,} damage, {side} 95,000. Called it: Ann +100."


def test_no_damage_figure_gives_points_back(damage):
    damage.battle()
    damage.chat("!bet over 100")
    damage.replay(damage=None)
    damage.app.step()
    assert damage.p.people["Ann"]["points"] == 500 and "No damage figure" in damage.said[-1][1]
    drive(damage.app, "battle_end")
    damage.battle()
    damage.chat("!bet over 100")
    drive(damage.app, "battle_end")
    damage.battle()                                                          # that replay was never read
    assert damage.p.last["why"] == "its damage couldn't be read"


def test_a_different_ship_than_expected_gives_points_back(damage):
    damage.battle()
    damage.chat("!bet over 100")
    damage.app.session.game["current"]["ship"] = {"ship_id": 2, "name": "Other"}
    damage.app.step()
    assert "Conqueror" in damage.p.last["why"] and damage.p.people["Ann"]["points"] == 500
    assert damage.p.current is None                                          # one for each battle, still


def test_it_waits_for_the_ship_then_asks_win_or_loss(damage):
    damage.battle(None)
    assert damage.p.current is None
    damage.app.session.game["current"]["t0"] -= 31
    damage.app.step()
    assert damage.p.current["kind"] == "result" and damage.actions == [(ACTIONS["open"], {})]


def test_no_number_or_no_replays_asks_win_or_loss(damage):
    damage.battle({"ship_id": 3, "name": "New"})
    assert damage.p.current["kind"] == "result"
    drive(damage.app, "battle_cancel")
    damage.app.settings["replays"] = {**damage.app.settings["replays"], "enabled": False}
    damage.battle()
    assert damage.p.current["kind"] == "result"


def test_taking_turns(damage):
    drive(damage.app, "predictions", {"ask": "turns"})
    kinds = []
    for _ in range(4):
        damage.battle()
        kinds.append(damage.p.current["kind"])
        drive(damage.app, "battle_cancel")
    assert kinds == ["result", "damage", "result", "damage"]
    with pytest.raises(ValueError):
        drive(damage.app, "predictions", {"ask": "kills"})


def test_settling_damage_by_hand(damage):
    damage.battle()
    damage.chat("!bet over 100")
    damage.close_betting()
    with pytest.raises(ValueError, match="Over, under"):
        drive(damage.app, "prediction_result", {"outcome": "win"})
    drive(damage.app, "prediction_result", {"outcome": "over"})
    assert damage.said[-1][1] == "It was over 95,000 damage. Called it: Ann +100."


def test_damage_settles_from_a_warships_replay(damage):
    damage.battle()
    damage.chat("!bet over 100")
    damage.app.session.game["current"]["replay_file"] = "a.wowsreplay"
    drive(damage.app, "battle_end")
    drive(damage.app, "result", {"outcome": "win"})
    damage.app.calls.put(("replay_results", {"replay_file": "a.wowsreplay", "results": {"damage": 120_000}}))
    damage.app.step()
    assert damage.p.last["damage"] == 120_000 and damage.p.last["outcome"] == "over"


def test_damage_settles_from_a_tanks_replay(night, averages):  # noqa: F811
    s = Stream(night.app)
    s.p.clock = lambda: night.game.now
    night.app.averages = averages
    drive(night.app, "predictions", {"on": True, "ask": "damage"})
    first = night.battle(65617)
    assert s.p.current["line"] == 700
    night.leave()
    night.game.save("first.wotreplay", replay(first))
    night.run(3)
    dealt = night.rows[0]["replay"]["damage"]
    assert s.p.last["damage"] == dealt and s.p.last["outcome"] == ("over" if dealt >= 700 else "under")


def test_only_twitch_needs_the_damage_action(damage):
    damage.bot("actions", [a for a in ACTIONS.values() if a != ACTIONS["damage"]])
    assert damage.p.state()["missing"] == [ACTIONS["damage"]]
    damage.battle()
    assert damage.actions == [] and damage.p.current["kind"] == "damage"
    assert damage.p.twitch["state"] == "not opened"
    drive(damage.app, "predictions", {"ask": "result"})
    assert damage.p.state()["missing"] == []


# ---- Streamer.bot -------------------------------------------------------------------------------

@pytest.mark.parametrize("modern", [True, False])
def test_the_client_asks_for_prediction_events_and_falls_back(modern):
    import socket
    import threading

    from websockets.sync.server import serve

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    asked, heard = [], []

    def handler(ws):
        ws.send(json.dumps({"request": "Hello"}))
        try:
            while True:
                r = json.loads(ws.recv(timeout=5))
                asked.append(r)
                ok = {"id": r["id"], "status": "ok"}
                if r["request"] == "Subscribe" and len(r["events"]["Twitch"]) > 1 and not modern:
                    ok["status"] = "error"
                if r["request"] == "GetActions":
                    ok["actions"] = [{"name": "A", "enabled": True}, {"name": "B", "enabled": False}]
                if r["request"] == "DoAction":
                    ok["status"] = "error"
                ws.send(json.dumps(ok))
                if r["request"] == "GetActions":
                    for source, kind in (("Twitch", "PredictionCreated"), ("Twitch", "ChatMessage")):
                        ws.send(json.dumps({
                            "event": {"source": source, "type": kind},
                            "data": {"id": "p1", "text": "hi", "user": {"id": "1", "name": "Ann"}}}))
        except Exception:
            pass

    server = serve(handler, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    chats = []
    client = StreamerBotClient(f"ws://127.0.0.1:{port}/", chats.append, on_live=lambda *a: heard.append(a))
    client.start()
    try:
        def until(check):
            end = time.time() + 5
            while not check() and time.time() < end:
                time.sleep(0.02)
            assert check()
        until(lambda: chats)
        assert heard == [("actions", ["A"]), ("prediction", {"event": "PredictionCreated", "id": "p1"})]
        assert sum(r["request"] == "Subscribe" for r in asked) == (1 if modern else 5)
        assert client.run_action("X", {"winner": 1})
        until(lambda: len(heard) == 3)
        assert asked[-1]["action"] == {"name": "X"} and asked[-1]["args"] == {"winner": 1}
        assert heard[-1] == ("action_failed", "X")
    finally:
        client.stop()
        server.shutdown()
