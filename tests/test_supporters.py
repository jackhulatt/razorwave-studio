"""Ko-fi tips and Twitch subs: reading them, the thank-you in chat, the list on stream."""

import json

import pytest

from chaos.chat import ChatMessage, StreamerBotClient
from live.commands import Commands
from live.supporters import KEEP, KEPT, Supporters, clean_name, read_event, thanks
from tests.test_live import make_app, profile  # noqa: F401 - fixtures


def kofi(kind="Donation", **data):
    return {"event": {"source": "Kofi", "type": kind},
            "data": {"from": "Sam", "isPublic": True, "amount": "5.00", "currency": "GBP",
                     "message": "secret words", **data}}


def twitch(kind="Sub", **data):
    return {"event": {"source": "Twitch", "type": kind},
            "data": {"user": {"id": "1", "login": "ann", "name": "Ann"}, **data}}


def test_what_the_bot_says():
    said = [thanks(read_event(m)) for m in (
        kofi(), kofi(isPublic=False), kofi("Subscription"), kofi("Resubscription"), kofi("ShopOrder"),
        kofi("Commission"), twitch(), twitch("ReSub", cumulativeMonths=7), twitch("ReSub"),
        twitch("GiftSub", recipient={"name": "Bob"}), twitch("GiftBomb", total=5),
        twitch("GiftBomb", total=5, user=None))]
    assert said == [
        "Sam just tipped on Ko-fi. Thank you!",
        "Someone just tipped on Ko-fi. Thank you!",
        "Sam is now a monthly supporter on Ko-fi. Thank you!",
        "Sam is supporting on Ko-fi for another month. Thank you!",
        "Sam just bought something from the Ko-fi shop. Thank you!",
        "Sam just commissioned something on Ko-fi. Thank you!",
        "Ann just subscribed. Thank you!",
        "Ann has now subscribed for 7 months. Thank you!",
        "Ann just subscribed. Thank you!",
        "Ann just gifted a sub to Bob. Thank you!",
        "Ann just gifted 5 subs. Thank you!",
        "Someone just gifted 5 subs. Thank you!"]


def test_reading_events():
    raw = {"event": {"source": "kofi", "type": "Donation"},          # Ko-fi's own spelling of the fields
           "data": {"from_name": "Sam", "is_public": True, "message_id": "a"}}
    assert read_event(raw) == {"source": "kofi", "kind": "tip", "id": "a", "name": "Sam"}
    assert set(read_event(kofi())) == {"source", "kind", "id", "name"}         # no amount, no message
    for private in (False, None, "false"):                           # only a plain yes counts as public
        assert read_event(kofi(isPublic=private))["name"] is None
    old = {"event": {"source": "Twitch", "type": "GiftSub"},          # an older Streamer.bot
           "data": {"displayName": "Ann", "isAnonymous": True, "recipientDisplayName": "Bob"}}
    assert read_event(old)["name"] is None and read_event(old)["to"] == "Bob"
    for other in (twitch(isFromSharedChatGuest=True), twitch("Follow"), kofi("Nothing"), {},
                  {"event": {"source": "Kofi", "type": "Donation"}, "data": "?"}):
        assert read_event(other) is None


def test_names_are_fit_for_chat_and_stream():
    assert clean_name("  @Sam\n Smith ") == "Sam Smith"
    assert clean_name("J.Smith") == "J.Smith" and clean_name("Žofie") == "Žofie"
    assert len(clean_name("x" * 80)) == 30
    for bad in ("", None, "!vote 2", "/ban bob", "https://a.b", "www.spam", "buy at spam.com", "\u202e",
                "Ko-fi Supporter", "Anonymous"):
        assert clean_name(bad) is None


def test_the_list():
    now = [1e9]
    s = Supporters(clock=lambda: now[0])
    assert s.state() == {"thank": True, "people": []}
    s.add(read_event(kofi(messageId="1")))
    assert s.add(read_event(kofi(messageId="1"))) is None                     # sent twice
    now[0] += 100
    assert s.add(read_event(kofi(messageId="1")))                             # a second test tip isn't
    s.add(read_event(kofi(isPublic=False)))
    s.add(read_event(twitch("GiftBomb", total=3)))
    assert s.add(read_event(twitch("GiftSub", communityGiftId="g"))) is None  # one of those three
    assert [(p["name"], p["note"]) for p in s.state()["people"]] == [("Ann", "3 gift subs"), ("Sam", "Ko-fi")]
    assert "secret" not in json.dumps(s.to_dict()) and "5.00" not in json.dumps(s.to_dict())
    s.set({"thank": False})
    assert s.add(read_event(twitch())) is None and len(s.people) == 2         # still listed
    again = Supporters(json.loads(json.dumps(s.to_dict())), clock=lambda: now[0])
    assert again.state() == s.state()
    now[0] += KEEP + 1
    assert s.state()["people"] == [] and s.to_dict()["people"] == []
    for n in range(KEPT + 5):
        s.add_by_hand(f"P{n}", "kofi")
    assert len(s.people) == KEPT


def test_a_damaged_file_keeps_what_it_can():
    s = Supporters({"thank": "yes", "people": [
        {"name": "Sam", "source": "kofi", "note": "Ko-fi", "at": 90}, {"name": "x"}, 3,
        {"name": "Bob", "source": "bank", "at": 90}]}, clock=lambda: 100.0)
    assert s.thank is True and [p["name"] for p in s.people] == ["Sam"]
    assert Supporters({"people": 3}).people == [] and Supporters([]).people == []


def test_the_app_thanks_and_lists(make_app, tmp_path):  # noqa: F811
    app, sent, now = make_app(), [], [0.0]
    app.commands = Commands({"replies": [{"name": "donate", "text": "Tips: here"}], "remind_lines": []},
                            clock=lambda: now[0])
    app.post_chat = lambda text, platform: sent.append((platform, text))
    app.engine.dry_run = False

    def arrives(msg):
        app.calls.put(("streamerbot", {"kind": "support", "data": msg}))
        app.step()

    app.chat_in(ChatMessage("youtube", "1", "Bea", "hello"))
    arrives(kofi())
    line = "Sam just tipped on Ko-fi. Thank you!"
    assert sorted(sent) == [("twitch", line), ("youtube", line)]
    app.chat_in(ChatMessage("twitch", "9", "bot", line))                      # our own line coming back
    app.step()
    assert [x["text"] for x in app.chat_lines] == ["hello"]
    sent.clear()
    arrives(twitch())
    assert sent == [("twitch", "Ann just subscribed. Thank you!")]
    assert [p["name"] for p in app.feed.state("live")["supporters"]["people"]] == ["Ann", "Sam"]
    saved = json.loads((tmp_path / "live" / "supporters.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in saved["people"]] == ["Sam", "Ann"]

    # nobody is asked for money just after someone gave some
    sent.clear()
    now[0] = 3000.0
    app.chat_in(ChatMessage("youtube", "1", "Bea", "hi"))
    app.step()
    arrives(kofi(**{"from": "Kim"}))
    sent.clear()
    now[0] = 3700.0
    app.step()
    assert sent == []

    app.engine.dry_run = True
    arrives(kofi(**{"from": "Lou"}))
    assert sent == [] and app.supporters.state()["people"][0]["name"] == "Lou"


def test_the_dashboard(make_app):  # noqa: F811
    app, sent = make_app(), []
    app.post_chat, app.engine.dry_run = lambda *a: sent.append(a), False
    app.handle("supporter_add", {"name": "Old Friend", "source": "kofi"})
    app.handle("supporters", {"thank": False})
    app.step()
    s = app.feed.state("live")["supporters"]
    assert not s["thank"] and s["people"][0]["name"] == "Old Friend" and sent == []
    app.handle("supporter_remove", {"name": "Old Friend", "source": "kofi"})
    assert app.supporters.people == []
    for cmd, bad in (("supporter_remove", {"name": "Old Friend", "source": "kofi"}), ("supporters", {}),
                     ("supporter_add", {"name": "spam.com", "source": "kofi"}),
                     ("supporter_add", {"name": "Sam", "source": "bank"})):
        with pytest.raises(ValueError):
            app.handle(cmd, bad)


def test_the_chat_client_passes_them_on():
    heard = []
    client = StreamerBotClient("ws://x", print, on_live=lambda *a: heard.append(a))
    for msg in (kofi(), twitch("GiftBomb")):
        assert client._live_message(msg)
    assert not client._live_message(twitch("ChatMessage"))
    assert [k for k, _ in heard] == ["support", "support"]
