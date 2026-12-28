"""Votes from the dashboard: reading answers, both chats adding up, the wording, and the app around them."""

import json
import socket
import threading
import time

import pytest

from chaos.chat import ChatMessage, StreamerBotClient
from live.commands import TEXT_MAX
from live.votes import LONGEST, Votes, asking, read_vote
from tests.test_live import make_app, profile  # noqa: F401 - fixtures

ASK = {"question": "Which tank next?", "options": ["KV-1", "Churchill I", "T-150"], "seconds": 120}


@pytest.fixture
def votes():
    now = [1000.0]
    v = Votes(clock=lambda: now[0])
    v.now = now
    return v


def counts(result):
    return [o["votes"] for o in result["options"]]


def test_the_wording(votes):
    assert votes.open(ASK) == ("Vote: Which tank next? Type 1 for KV-1, 2 for Churchill I or 3 for T-150. "
                               "2 minutes.")
    votes.now[0] += 13
    assert votes.again().endswith("or 3 for T-150. 2 minutes left.")
    votes.now[0] += 62
    assert votes.again().endswith("45 seconds left.")
    assert asking(read_vote({"question": "Next tank", "options": ["a", " ", "b"]}), 0) == (
        "Vote: Next tank. Type 1 for a or 2 for b.")


def test_what_counts_as_an_answer(votes):
    assert votes.reads("1") is None                              # nothing open
    votes.open(ASK)
    for text, option in (("1", 0), (" 2 ", 1), ("#3", 2), ("!vote 2", 1), ("!3", 2), ("1.", 0), ("2!", 1),
                         ("kv-1", 0), ("churchill  i.", 1), ("!vote T-150", 2), ("１", 0)):
        assert votes.reads(text) == option, text
    for text in ("4", "0", "11", "1 2", "I have 2 kills", "gg", "", "!vote", "!ship", "kv-1 is bad"):
        assert votes.reads(text) is None, text


def test_both_chats_add_up_and_a_second_answer_replaces_the_first(votes):
    votes.open(ASK)
    assert votes.cast("youtube", "a", "1")
    assert votes.cast("twitch", "a", "2")                        # the same ID elsewhere is someone else
    assert votes.cast("twitch", "b", "kv-1")
    assert not votes.cast("twitch", "b", "2")                    # changed their mind: still one vote
    now = votes.state()["current"]
    assert counts(now) == [1, 2, 0] and now["voters"] == 3 and now["leading"] == [1]
    assert now["by"] == {"youtube": 1, "twitch": 2}
    assert votes.close() == "Vote result: Churchill I, with 2 of 3 votes."
    assert votes.state()["current"] is None and counts(votes.last) == [1, 2, 0]
    assert not votes.cast("youtube", "c", "1")                   # closed
    votes.open(ASK)
    assert votes.state()["current"]["voters"] == 0


def test_endings(votes):
    votes.open(ASK)
    assert votes.close() is None and votes.last["leading"] == []             # nobody: nothing to post
    votes.open(ASK)
    votes.cast("youtube", "a", "1")
    votes.cast("twitch", "b", "3")
    assert votes.close() == "Vote result: a tie between KV-1 and T-150, 1 vote each."
    kept = votes.last
    votes.open(ASK)
    votes.cancel()
    assert votes.current is None and votes.last is kept
    for nothing_open in (votes.close, votes.cancel, votes.again):
        with pytest.raises(ValueError):
            nothing_open()


def test_time_runs_out(votes):
    votes.open(ASK)
    votes.now[0] += 119
    assert not votes.due()
    votes.now[0] += 1
    assert votes.due()
    votes.close()
    votes.open({**ASK, "seconds": 0})
    assert "minute" not in votes.again() and votes.current["ends"] is None
    votes.now[0] += LONGEST                                      # forgotten about
    assert votes.due()


@pytest.mark.parametrize("change", [
    {"question": " "}, {"question": "x" * 121}, {"options": ["one"]}, {"options": "KV-1"},
    {"options": [1, 2]},
    {"options": [str(n) + "x" for n in range(10)]}, {"options": ["KV-1", "kv-1 "]},
    {"options": ["x" * 41, "b"]},
    {"options": ["3 kills", "2"]}, {"options": ["x" * 40, "y" * 40, "z" * 40, "w" * 40, "v" * 40]},
    {"seconds": 5}, {"seconds": LONGEST + 1}, {"seconds": True}, {"seconds": 60.0}, {"seconds": None},
])
def test_refused(votes, change):
    with pytest.raises(ValueError):
        votes.open({**ASK, **change})
    assert votes.current is None


def test_numbers_as_options_are_fine_when_they_cant_be_mixed_up(votes):
    votes.open({**ASK, "options": ["5", "10", "15"]})
    assert [votes.reads(t) for t in ("1", "5", "10", "15")] == [0, 0, 1, 2]


# -- the app ---------------------------------------------------------------------------------------
def say(app, platform, uid, text):
    app.chat_in(ChatMessage(platform, uid, f"Name {uid}", text))
    app.step()


@pytest.fixture
def app(make_app):  # noqa: F811
    a = make_app()
    a.engine.dry_run = False
    a.posts = []
    a.post_chat = lambda text, platform: a.posts.append((platform, text)) or platform == "youtube"
    return a


def test_a_vote_from_question_to_result(app):
    app.handle("commands", {"on": False})                        # only stops the answers to commands
    assert app.handle("vote_preview", ASK)["text"].startswith("Vote: ") and app.posts == []
    app.handle("vote_open", ASK)
    assert [p for p, _ in app.posts] == ["youtube", "twitch"] and len({t for _, t in app.posts}) == 1
    assert app.votes.current["sent"] == {"youtube": True, "twitch": False}
    say(app, "youtube", "bot", app.posts[0][1])                  # our own line coming back
    say(app, "youtube", "1", "2")
    say(app, "twitch", "1", "!vote 2")
    say(app, "twitch", "2", "nice shot")
    state = app.state()["votes"]["current"]
    assert counts(state) == [0, 2, 0] and state["by"] == {"youtube": 1, "twitch": 1}
    assert "Name 1" not in json.dumps(app.state()["votes"])
    assert [line["text"] for line in app.chat_lines] == ["nice shot"]        # answers stay off the stream
    with pytest.raises(ValueError):
        app.handle("vote_open", ASK)
    app.posts.clear()
    app.votes.current["ends"] = 0
    app.step()
    assert app.posts == [(p, "Vote result: Churchill I, with 2 of 2 votes.") for p in ("youtube", "twitch")]
    say(app, "twitch", "3", "1")                                 # an ordinary message again
    assert app.chat_lines[-1]["text"] == "1" and counts(app.votes.last) == [0, 2, 0]


def test_nothing_is_posted_in_a_dry_run_or_when_nobody_votes(app):
    app.handle("vote_open", ASK)
    app.posts.clear()
    app.handle("vote_close", {})
    assert app.posts == [] and app.votes.last["voters"] == 0
    app.engine.dry_run = True
    app.handle("vote_open", ASK)
    say(app, "youtube", "1", "1")
    app.handle("vote_close", {})
    assert app.posts == [] and counts(app.votes.last) == [1, 0, 0]


def test_chaos_votes_and_jacks_never_share_the_chat(app):
    app.ctrl.mode, app.ctrl.run_state = "chat", "running"
    assert app.ctrl.roll("spin") and app.ctrl.vote
    with pytest.raises(ValueError, match="chaos vote"):
        app.handle("vote_open", ASK)
    app.ctrl.vote = None
    app.handle("vote_open", ASK)
    assert app.ctrl.roll("spin") and app.ctrl.vote is None       # rolled without asking chat
    app.handle("vote_cancel", {})
    app.step()
    assert app.ctrl.chat_busy is False


def test_tracked_streams_count_voters_without_names(app):
    kept = []
    app.broadcast.capture = lambda kind, **values: kept.append((kind, values))
    app.handle("vote_open", ASK)
    for text in ("1", "2"):
        say(app, "youtube", "1", text)
    assert [k for k in kept if k[0] == "vote_cast"] == [("vote_cast", {"platform": "youtube"})]


def test_through_streamer_bot(app):
    """The real client against a pretend Streamer.bot: the question goes out, answers come back."""
    from websockets.sync.server import serve

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    sent = []

    def answer(ws, source, kind, field, uid, text):
        ws.send(json.dumps({"event": {"source": source, "type": kind},
                            "data": {field: text, "user": {"id": uid, "name": uid}}}))

    def handler(ws):
        ws.send(json.dumps({"request": "Hello",
                            "authentication": {"salt": "c2FsdA==", "challenge": "Y2hhbA=="}}))
        try:
            while True:
                r = json.loads(ws.recv(timeout=5))
                ws.send(json.dumps({"id": r["id"], "status": "ok"}))
                if r["request"] == "SendMessage":
                    sent.append(r)
                    if r["message"].startswith("Vote: "):
                        if r["platform"] == "twitch":
                            answer(ws, "Twitch", "ChatMessage", "text", "t1", "1")
                            answer(ws, "Twitch", "ChatMessage", "text", "t2", "3")
                        else:
                            answer(ws, "YouTube", "Message", "message", "y1", r["message"])
                            answer(ws, "YouTube", "Message", "message", "y1", "1")
        except Exception:
            pass

    server = serve(handler, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = StreamerBotClient(f"ws://127.0.0.1:{port}/", app.chat_in, password="x",
                               on_live=lambda kind, data: None)
    app.post_chat = lambda text, platform: client.post(text, (platform,))

    def until(check):
        end = time.time() + 5
        while not check() and time.time() < end:
            app.step()
            time.sleep(0.02)
        assert check()

    client.start()
    try:
        until(lambda: client.status == "connected")
        app.handle("vote_open", ASK)
        assert app.votes.current["sent"] == {"youtube": True, "twitch": True}
        until(lambda: len(app.votes.ballots) == 3)
        assert app.votes.state()["current"]["by"] == {"youtube": 1, "twitch": 2}
        app.handle("vote_close", {})
        until(lambda: len(sent) == 4)
        assert {(r["platform"], r["message"]) for r in sent[2:]} == {
            (p, "Vote result: KV-1, with 2 of 3 votes.") for p in ("youtube", "twitch")}
        assert all(len(r["message"]) <= TEXT_MAX for r in sent)
    finally:
        client.stop()
        server.shutdown()
