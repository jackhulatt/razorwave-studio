"""Bans, timeouts and deleted messages come off the stream's chat too."""

import json
import socket
import threading
import time

import pytest

from chaos.chat import ChatMessage, Removal, StreamerBotClient, parse_chat, parse_removal
from tests.test_live import make_app, profile  # noqa: F401


def event(source, kind, **data):
    return {"event": {"source": source, "type": kind}, "data": data}


GONE = Removal("twitch", "77")
SPAMMER = {"id": "77", "login": "spammer", "name": "Spammer", "type": "twitch"}
MOD = {"id": "1", "login": "mod", "name": "Mod", "type": "twitch"}


@pytest.mark.parametrize("msg, removal", [
    (event("Twitch", "UserBanned", targetUser=SPAMMER, moderator=MOD), GONE),
    (event("Twitch", "UserTimedOut", targetUser=SPAMMER, moderator=MOD, duration=60), GONE),
    (event("Twitch", "UserBanned", target_user_id="77", created_by_user_id="1"), GONE),
    (event("Twitch", "UserBanned", targetUser={"login": "spammer"}), Removal("twitch", name="spammer")),
    (event("Twitch", "ChatMessageDeleted", targetUser=SPAMMER, messageId="m1"),
     Removal("twitch", message_id="m1")),
    (event("Twitch", "ChatCleared", moderator=MOD), Removal("twitch")),
    (event("YouTube", "UserBanned", targetUser={"id": "UC7"}, eventId="e"), Removal("youtube", "UC7")),
    (event("YouTube", "UserTimedout", targetUser={"id": "UC7"}, duration=60), Removal("youtube", "UC7")),
    (event("YouTube", "MessageDeleted", eventId="y1"), Removal("youtube", message_id="y1")),
    (event("Twitch", "UserBanned", targetUser=None, moderator=MOD), None),     # nobody named: nothing goes
    (event("Twitch", "ChatMessageDeleted", targetUser=SPAMMER, messageId=None), None),
    (event("YouTube", "MessageDeleted"), None),
    (event("Twitch", "UserUnbanned", targetUser=SPAMMER), None),
    (event("Twitch", "ChatMessage", text="hello"), None),
])
def test_reading_what_a_moderator_took_down(msg, removal):
    assert parse_removal(msg) == removal


def test_messages_keep_their_id():
    user = {"id": "7", "name": "Ann"}
    assert parse_chat(event("Twitch", "ChatMessage", user=user, text="hi", messageId="m1")).message_id == "m1"
    older = {"message": "hi", "userId": "7", "msgId": "m2"}
    assert parse_chat(event("Twitch", "ChatMessage", message=older)).message_id == "m2"
    assert parse_chat(event("YouTube", "Message", user=user, message="hi", eventId="y1")).message_id == "y1"
    assert parse_chat(event("YouTube", "Message", user=user, message="hi")).message_id == ""


def chatting(app):
    for platform, uid, name, text, mid in (
            ("twitch", "5", "Bob", "merry Christmas", "m0"),
            ("twitch", "77", "Spammer", "cheap viewers", "m1"),
            ("youtube", "77", "Ann", "hello", "y0"), ("twitch", "77", "Spammer", "cheap viewers again", "m2"),
            ("youtube", "8", "Spammer", "same name, other person", "")):
        app.chat_in(ChatMessage(platform, uid, name, text, mid))


def shown(app):
    return [line["text"] for line in app.feed.state("chat")["lines"]]


@pytest.mark.parametrize("removal, left", [
    (Removal("twitch", "77"), ["merry Christmas", "hello", "same name, other person"]),
    (Removal("twitch", name="spammer"), ["merry Christmas", "hello", "same name, other person"]),
    (Removal("twitch", message_id="m1"),
     ["merry Christmas", "hello", "cheap viewers again", "same name, other person"]),
    (Removal("twitch"), ["hello", "same name, other person"]),
    (Removal("youtube", message_id="other"),
     ["merry Christmas", "cheap viewers", "hello", "cheap viewers again", "same name, other person"]),
])
def test_it_comes_off_the_stream(make_app, removal, left):  # noqa: F811
    app = make_app()
    chatting(app)
    app.calls.put(("streamerbot", {"kind": "removed", "data": removal}))
    app.step()
    assert shown(app) == left
    app.chat_in(ChatMessage("twitch", "5", "Bob", "next", "m9"))             # and it stays off
    assert shown(app) == [*left, "next"]


def test_clearing_by_hand_and_no_ids_on_the_page(make_app):  # noqa: F811
    app = make_app()
    chatting(app)
    assert all(set(line) == {"platform", "name", "text", "at"} for line in app.feed.state("chat")["lines"])
    app.handle("chat_clear", {})
    assert shown(app) == []


@pytest.mark.parametrize("old", [False, True])
def test_a_ban_through_the_real_client(make_app, old):  # noqa: F811
    """A pretend Streamer.bot; an old one refuses the new events and chat still works."""
    from websockets.sync.server import serve

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    asked, ban = [], threading.Event()

    def bot(ws):
        ws.send(json.dumps({"request": "Hello"}))
        for raw in ws:
            r = json.loads(raw)
            if r["request"] != "Subscribe":
                continue
            asked.append(r["events"])
            refused = old and "UserBanned" in r["events"]["Twitch"]
            ws.send(json.dumps({"id": r["id"], "status": "error" if refused else "ok"}))
            if not refused:
                ws.send(json.dumps(event("Twitch", "ChatMessage", user=SPAMMER, text="cheap viewers")))
                ban.wait(5)
                ws.send(json.dumps(event("Twitch", "UserBanned", targetUser=SPAMMER, moderator=MOD)))

    def until(done):
        end = time.monotonic() + 5
        while not done() and time.monotonic() < end:
            app.step()
            time.sleep(0.01)
        return done()

    app, server = make_app(), serve(bot, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    def on_live(kind, data):
        app.calls.put(("streamerbot", {"kind": kind, "data": data}))
    client = StreamerBotClient(f"ws://127.0.0.1:{port}/", app.chat_in, on_live=on_live)
    client.start()
    try:
        assert until(lambda: shown(app) == ["cheap viewers"])
        ban.set()
        assert until(lambda: shown(app) == [])
        assert "UserTimedout" in asked[0]["YouTube"] and "Follow" in asked[-1]["Twitch"]
        assert len(asked) == (2 if old else 1)
    finally:
        ban.set()
        client.stop()
        server.shutdown()
