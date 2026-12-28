"""Chat commands: what they answer, how often, and that an answer only goes where it was asked."""

from __future__ import annotations

import json

import pytest

from chaos.chat import ChatMessage, StreamerBotClient
from live.commands import STARTER, TEXT_MAX, Commands, command_name
from live.titles import TITLES
from tests.test_live import make_app, profile  # noqa: F401 - fixtures

T25 = {"ship_id": 1, "name": "Škoda T 25", "tier_roman": "VI", "class_short": "MT"}


def facts(title="wot", current=None, battles=(), locked=None, grinds=(), topic="", rule="pick",
          mode="freeplay", mode_name="Free play", about="", builds=None):
    return {"live": {"title": title, "words": TITLES[title].words, "current": current,
                     "battles": list(battles), "mode": mode, "mode_name": mode_name, "ships": {"rule": rule}},
            "locked": locked, "grinds": list(grinds), "topic": topic, "about": about,
            "builds": builds or {}}


def battle(outcome="win", damage=2410, kills=3, **more):
    return {"outcome": outcome, "ship": T25, "map": "Outpost",
            "replay": {"damage": damage, "kills": kills}, **more}


def grind(**more):
    return {"tank_id": 1, "name": "Škoda T 25", "next": "Škoda T 50", "need": 100_000, "xp": 30_536,
            "ready": False, "researched": False, **more}


def test_what_counts_as_a_command():
    assert command_name(" !Ship please") == "ship"
    for text in ("nice !ship", "!!!", "!", "! ship", "!1", "hello", "!ship?"):
        assert command_name(text) is None, text


def test_ship():
    say = lambda **f: Commands().answer("ship", facts(**f))  # noqa: E731
    assert say() == "No tank picked yet."
    assert say(title="wows") == "No ship picked yet."
    assert say(current={"ship": T25}) == "Škoda T 25, tier VI medium tank."
    assert say(current={"ship": {**T25, "selection": "Tank spin"}}).endswith("Picked by the tank spin.")
    assert say(current={"ship": {"name": "Typed"}}) == "Typed."
    assert say(current={"ship": None}, battles=[battle()]) == "No tank picked yet."     # not the last one
    assert say(locked=T25, battles=[battle()]).startswith("Next up: Škoda T 25")
    assert say(battles=[battle()]).startswith("Last played: Škoda T 25")
    assert Commands().answer("tank", facts(current={"ship": T25})) == say(current={"ship": T25})


def test_tonight_and_last():
    c = Commands()
    assert c.answer("tonight", facts()) == c.answer("last", facts()) == "No battles finished yet."
    night = [battle(), battle("loss", 3120, 1), battle(None, 0, 0, replay=None)]
    assert c.answer("tonight", facts(battles=night)) == "2 battles: 1 win, 1 loss. Best damage: 3,120."
    assert c.answer("tonight", facts(battles=[battle("draw", None)])) == "1 battle: 0 wins, 0 losses, 1 draw."
    assert c.answer("last", facts(battles=night[:2])) == (
        "Loss on Outpost in the Škoda T 25: 3,120 damage, 1 kill.")
    assert c.answer("last", facts(battles=night)) == "Result still to come on Outpost in the Škoda T 25."
    assert c.answer("last", facts(battles=[{"outcome": "win"}])) == "Win."


def test_grind():
    say = lambda *rows, **f: Commands().answer("grind", facts(grinds=rows, **f))  # noqa: E731
    assert say() == "No grind being tracked right now."
    assert say(grind()) == "Škoda T 25 to Škoda T 50: 30,536 of 100,000 XP, 69,464 to go"
    assert say(grind(next=None, need=None)) == "Škoda T 25: 30,536 XP so far"
    assert say(grind(known=False)) == "Škoda T 25 to Škoda T 50: 30,536 XP earned lately"
    assert say(grind(ready=True)).endswith("enough XP to research it")
    assert say(grind(researched=True)).endswith("researched")
    other = grind(tank_id=2, name="Chi-Nu")
    assert say(grind(), other, current={"ship": {"ship_id": 2}}).startswith("Chi-Nu")   # the one being played
    long = say(*[grind(tank_id=i) for i in range(6)])
    assert len(long) <= TEXT_MAX and long.endswith("to go")                             # whole ones only


def test_challenge():
    say = lambda **f: Commands().answer("challenge", facts(**f))  # noqa: E731
    assert say() == "No challenge right now."
    assert say(topic="Ranked grind") == "Playing: Ranked grind."
    assert say(rule="spin", locked={**T25, "objective": "no zoom"}) == (
        "Challenge: no zoom. A spin picks the tank for every battle.")
    assert say(mode="bingo", mode_name="Bingo", about="Complete a line.") == "Bingo: Complete a line."


def test_build():
    c = Commands()
    build = {"equipment": ["Improved Rammer", "Vents"], "skills": ["Brothers in Arms", "Repairs"]}
    say = lambda **f: c.answer("build", facts(**{"builds": {1: build}, **f}))  # noqa: E731
    assert say(current={"ship": T25}) == (
        "Škoda T 25: Improved Rammer, Vents. Crew: Brothers in Arms, Repairs.")
    assert say(locked=T25) == say(battles=[battle()]) == say(current={"ship": T25})
    assert say() == "No tank picked yet."
    assert say(current={"ship": {**T25, "ship_id": 2}}) == "No build saved for the Škoda T 25 yet."
    assert say(locked=T25, builds={1: {"equipment": [], "skills": []}}) == "Škoda T 25: no equipment."
    long = facts(locked=T25, builds={1: {**build, "skills": [f"Skill number {n}" for n in range(40)]}})
    assert c.answer("build", long, "youtube") == "Škoda T 25: Improved Rammer, Vents"      # then the skills
    rest = c.rest("youtube", "build", long)
    assert rest.startswith("Škoda T 25 crew: Skill number 0, ") and len(rest) <= TEXT_MAX
    assert rest.split(", ")[-1].startswith("Skill number ")              # whole names only
    assert c.rest("youtube", "build", facts(locked=T25, builds={1: build})) is None
    assert c.rest("youtube", "ship", long) is None
    assert say(locked=T25, builds={}) is None                            # no game mod: quiet, and not listed
    assert say(title="wows", locked=T25) == (
        "Škoda T 25: Improved Rammer, Vents. Captain: Brothers in Arms, Repairs.")
    assert "!build" in c.answer("commands", facts(builds={1: build}))
    assert "!build" not in c.answer("commands", facts())


def test_builds_from_the_game_mod_reach_the_command(make_app):  # noqa: F811
    app, build = make_app(), {"equipment": ["Vents"], "skills": []}
    app._grinds_found("garage", {"at": 5.0, "xp": {1: 5}, "unlocks": [1], "builds": {1: build}})
    app._grinds_found("garage", {"at": 6.0, "xp": {1: 5}, "unlocks": [1]})       # an older mod: kept
    assert app.builds["wot"] == {1: build} and app._chat_facts()["builds"] == {}      # the app's on Warships


def test_replies_stay_off_until_they_have_words():
    c = Commands()
    assert [r["name"] for r in c.replies] == list(STARTER)
    assert all(c.answer(n, facts()) is None for n in STARTER)
    assert c.answer("commands", facts()) == "Commands: !tank !tonight !last !grind !challenge"
    c.set({"replies": [{"name": "!Discord", "text": " Join:  https://example.com "}, {"name": "pc"},
                       {"name": "mods", "text": "None", "on": False}]})
    assert c.answer("discord", facts()) == "Join: https://example.com"
    assert c.answer("mods", facts()) is None and c.answer("nothere", facts()) is None
    assert c.answer("commands", facts(title="wows")) == "Commands: !ship !tonight !last !challenge !discord"
    c.set({"game": dict.fromkeys(c.game, False)})
    assert c.answer("ship", facts()) is None and c.answer("commands", facts()) is None


def test_a_reply_for_each_game():
    c = Commands()
    c.set({"replies": [{"name": "mods", "text": "A", "title": "wows"},
                       {"name": "mods", "text": "B", "title": "wot"}]})
    assert (c.answer("mods", facts("wows")), c.answer("mods", facts("wot"))) == ("A", "B")


@pytest.mark.parametrize("bad", [
    {"on": "yes"}, {"cooldown": 1}, {"cooldown": True}, {"game": {"nope": True}}, {"replies": "x"},
    {"replies": [{"name": "ship", "text": "x"}]}, {"replies": [{"name": "vote", "text": "x"}]},
    {"replies": [{"name": "a b", "text": "x"}]}, {"replies": [{"name": "", "text": "x"}]},
    {"replies": [{"name": "pc", "text": "x" * 201}]}, {"replies": [{"name": "pc", "text": "!ship"}]},
    {"replies": [{"name": "pc", "text": "/ban x"}]}, {"replies": [{"name": "pc", "title": "chess"}]},
    {"replies": [{"name": "pc"}, {"name": "pc", "title": "wot"}]}, {"replies": [{"name": "pc"}] * 41},
])
def test_bad_settings_change_nothing(bad):
    c = Commands()
    before = c.to_dict()
    with pytest.raises(ValueError):
        c.set({"on": False, **bad})
    assert c.to_dict() == before and not c.dirty


def test_the_wait_is_per_command_and_platform():
    now = [0.0]
    c = Commands(clock=lambda: now[0])
    ask = lambda p, n: c.ask(p, n, facts)  # noqa: E731
    assert ask("twitch", "ship") and not ask("twitch", "tank")          # the same command
    assert ask("youtube", "ship") and ask("twitch", "last")
    now[0] = 20
    assert ask("twitch", "ship")
    c.set({"on": False})
    now[0] = 100
    assert ask("twitch", "ship") is None


def test_a_flood_is_capped_per_platform():
    now = [0.0]
    c = Commands(clock=lambda: now[0])
    c.set({"replies": [{"name": f"x{i}", "text": "y"} for i in range(8)]})
    assert sum(c.ask("twitch", f"x{i}", facts) is not None for i in range(8)) == 5
    assert c.ask("youtube", "x7", facts)
    now[0] = 20
    assert c.ask("twitch", "x7", facts)


def test_a_command_is_answered_where_it_was_asked(make_app, tmp_path):  # noqa: F811
    app, sent = make_app(), []
    app.post_chat = lambda text, platform: sent.append((platform, text))
    app.chat_in(ChatMessage("youtube", "1", "Ann", "!ship"))
    app.step()
    assert sent == []                                                   # a dry run never posts
    app.engine.dry_run = False
    app.chat_in(ChatMessage("youtube", "1", "Ann", "!ship"))
    app.chat_in(ChatMessage("twitch", "2", "Bob", "!nothere"))
    app.step()
    assert sent == [("youtube", "No ship picked yet.")]
    app.chat_in(ChatMessage("youtube", "9", "Bot", sent[0][1]))         # our own answer coming back
    app.chat_in(ChatMessage("twitch", "2", "Bob", "hello"))
    assert [x["text"] for x in app.feed.state("chat")["lines"]] == ["hello"]


def test_the_dashboard_saves_and_tests(make_app, tmp_path):  # noqa: F811
    app = make_app()
    app.post_chat = lambda *a: pytest.fail("the test box posted")
    app.engine.dry_run = False
    for _ in range(2):                                                  # no waiting in the test box
        assert app.handle("command_test", {"text": "!ship"}) == {"reply": "No ship picked yet."}
    assert app.handle("command_test", {"text": "!discord"}) == {"reply": None}
    with pytest.raises(ValueError):
        app.handle("command_test", {"text": "ship"})
    app.handle("commands", {"replies": [{"name": "discord", "text": "Hi"}], "cooldown": 30})
    app.step()
    assert json.loads(app.commands_path.read_text(encoding="utf-8"))["cooldown"] == 30
    again = make_app()
    assert again.commands.cooldown == 30 and [r["text"] for r in again.commands.replies] == ["Hi"]
    for name in ("tonight", "last", "grind", "challenge", "commands"):
        assert app.handle("command_test", {"text": f"!{name}"})["reply"]


def test_a_hand_edited_file_keeps_what_is_sound():
    c = Commands({"on": False, "cooldown": "soon", "replies": 3})
    assert c.on is False and c.cooldown == 20 and len(c.replies) == len(STARTER)


def test_posting_to_one_platform():
    sent = []
    chat = StreamerBotClient("ws://x", print)
    chat._ws, chat.can_post = type("Ws", (), {"send": lambda self, m: sent.append(json.loads(m))})(), True
    assert chat.post("hi", ("youtube",)) and chat.post("all")
    assert [(m["platform"], m["message"]) for m in sent] == [
        ("youtube", "hi"), ("twitch", "all"), ("youtube", "all")]
    sent.clear()
    chat.post("x" * 600)
    assert [(m["platform"], len(m["message"])) for m in sent] == [("twitch", 500), ("youtube", 200)]


DONATE = [{"name": "donate", "text": "Tips: here"}]


def test_the_donate_link_goes_out_now_and_then():
    now = [0.0]
    c = Commands({"replies": DONATE, "remind_lines": []}, clock=lambda: now[0])

    def at(minute, chat=False):
        now[0] = minute * 60.0
        if chat:
            c.seen("youtube")
        return c.reminder("youtube", "wows", 1800.0)

    assert at(500) is None                                              # nobody has written
    assert at(501, chat=True) is None                                   # never greets the first viewer
    assert at(540, chat=True) is None
    assert at(561) == "Tips: here"
    assert at(562, chat=True) is None                                   # once, then the full wait
    assert at(621) is None                                              # chat has gone quiet
    assert at(621.5, chat=True) == "Tips: here"                         # and picks up again
    now[0] = 650 * 60.0
    c.seen("youtube")
    c.ask("youtube", "donate", lambda: {"live": {"title": "wows"}})     # a viewer asked for it
    assert at(682, chat=True) is None and at(710) == "Tips: here"
    assert at(3000, chat=True) is None                                  # the next stream
    c.set({"remind_minutes": 15})
    assert at(3015) == "Tips: here"
    c.set({"remind": False})
    assert at(3031, chat=True) is None
    c.set({"remind": True})
    assert at(3032, chat=True) is None and at(3046) == "Tips: here"
    c.set({"replies": [{"name": "donate", "text": ""}]})
    assert at(3062, chat=True) is None                                  # no reply written, nothing to post
    for bad in ({"remind": 1}, {"remind_minutes": 5}, {"remind_minutes": "60"}):
        with pytest.raises(ValueError):
            c.set(bad)
    assert Commands(c.to_dict()).remind_minutes == 15


def test_the_donate_link_is_posted_where_people_are_chatting(make_app):  # noqa: F811
    app, sent, now = make_app(), [], [0.0]
    app.commands = Commands({"replies": DONATE, "remind_lines": []}, clock=lambda: now[0])
    app.post_chat = lambda text, platform: sent.append((platform, text))
    app.engine.dry_run = False
    app.chat_in(ChatMessage("twitch", "9", "bot", "CHAOS ROLL: Fog (30s). x."))
    app.step()
    assert app.commands.seen_at == {}                                   # the bot's own posts don't count
    app.chat_in(ChatMessage("twitch", "2", "Bob", "hello"))
    app.step()
    now[0] = 3500.0
    app.chat_in(ChatMessage("twitch", "2", "Bob", "hello"))
    app.step()
    now[0] = 3700.0
    app.step()
    assert sent == [("twitch", "Tips: here")]                           # Twitch only: nobody is on YouTube
    sent.clear()
    app.commands.set({"remind_in": {"twitch": False}})
    app.chat_in(ChatMessage("youtube", "1", "Ann", "hello"))
    app.step()
    now[0] += 3000
    app.chat_in(ChatMessage("youtube", "1", "Ann", "hello"))
    app.step()
    now[0] += 700
    app.engine.dry_run = True
    app.step()
    assert sent == []                                                   # a dry run never posts
    app.engine.dry_run = False
    app.step()
    app.step()
    assert sent == [("youtube", "Tips: here")]


def test_tip_and_kofi_answer_like_donate():
    now = [100.0]
    c = Commands({"replies": DONATE}, clock=lambda: now[0])
    facts = {"live": {"title": "wows"}}
    assert c.ask("twitch", "tip", lambda: facts) == "Tips: here"
    assert c.ask("twitch", "kofi", lambda: facts) is None               # the same command, just answered
    assert c.ask("youtube", "kofi", lambda: facts) == "Tips: here"
    c.set({"replies": [*DONATE, {"name": "tip", "text": "Aim ahead."}]})
    assert c.answer("tip", facts) == "Aim ahead." and c.answer("kofi", facts) == "Tips: here"
    c.set({"replies": [{"name": "donate", "text": ""}]})
    assert c.answer("tip", facts) is None


def test_the_prime_reminder_is_second_on_twitch_and_never_on_youtube():
    now = [0.0]
    c = Commands({"replies": DONATE}, clock=lambda: now[0])
    said = {"youtube": [], "twitch": []}
    for minute in range(0, 310, 10):
        now[0] = minute * 60.0
        for platform in said:
            c.seen(platform)
            if text := c.reminder(platform, "wot", 1800.0):
                said[platform].append(text)
    assert said["twitch"][0] == "Tips: here" and said["twitch"][1].startswith("💜 Got Prime?")
    assert said["twitch"][1].endswith("https://www.twitch.tv/subs/razorwavetv")
    assert len(said["youtube"]) == 5 and not any("Prime" in line for line in said["youtube"])
    c.set({"remind_lines": c.remind_lines, "remind_twitch": [*c.remind_twitch, "x" * 500]})
    assert Commands(c.to_dict()).remind_twitch == c.remind_twitch
    with pytest.raises(ValueError):
        c.set({"remind_twitch": ["x" * 501]})


def test_a_reply_for_one_chat():
    c, long = Commands(), "Prime " + "x" * 300
    c.set({"replies": [{"name": "prime", "text": long, "chat": "twitch"}, {"name": "pc", "text": "Fast"}]})
    f = facts("wows")
    assert c.ask("twitch", "prime", lambda: f) == long                   # whole: Twitch takes 500 characters
    assert c.is_echo("twitch", long)
    assert c.ask("youtube", "prime", lambda: f) is None
    assert "!prime" in c.ask("twitch", "commands", lambda: f)
    listed = c.ask("youtube", "commands", lambda: f)
    assert "!pc" in listed and "!prime" not in listed
    assert c.answer("prime", f) == long                                  # the dashboard's test box
    a, b = {"name": "sub", "text": "A", "chat": "twitch"}, {"name": "sub", "text": "B", "chat": "youtube"}
    c.set({"replies": [a, b]})
    assert (c.answer("sub", f, "twitch"), c.answer("sub", f, "youtube")) == ("A", "B")
    for bad in ([{**a, "text": long, "chat": ""}], [{**a, "chat": "kick"}], [{**a, "text": "x" * 501}],
                [a, {**b, "chat": ""}]):
        with pytest.raises(ValueError):
            c.set({"replies": bad})


def test_the_reminders_take_turns_on_each_platform():
    now = [0.0]
    c = Commands({"replies": DONATE, "remind_lines": ["Two", " ", "Three"],
                  "remind_twitch": []}, clock=lambda: now[0])
    said = {"youtube": [], "twitch": []}
    for minute in range(0, 260, 10):
        now[0] = minute * 60.0
        for platform in said if minute >= 60 else ("youtube",):
            c.seen(platform)
            if text := c.reminder(platform, "wows", 1800.0):
                said[platform].append(text)
    assert said == {"youtube": ["Tips: here", "Two", "Three", "Tips: here"],
                    "twitch": ["Tips: here", "Two", "Three"]}
    for bad in ({"remind_lines": "x"}, {"remind_lines": ["!donate"]}, {"remind_lines": ["x" * 201]},
                {"remind_lines": ["x"] * 6}, {"remind_in": {"kick": True}}, {"remind_in": {"twitch": 1}}):
        with pytest.raises(ValueError):
            c.set(bad)
    c.set({"remind_in": {"twitch": False}})
    again = Commands(c.to_dict())
    assert again.remind_in == {"youtube": True, "twitch": False} and again.remind_lines == ["Two", "Three"]
