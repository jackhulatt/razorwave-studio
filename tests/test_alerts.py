"""Alerts on stream: reading the events, the wording, the queue, and the app around them."""

import json
import re
from pathlib import Path

import pytest

from chaos.chat import ALERT_EVENTS, StreamerBotClient
from live.alerts import FOLLOWS, GAP, KINDS, READING, SAMPLES, TAKE, Alerts, clean_message, read_alert
from live.layout import SCENES, scene_sources
from tests.test_live import make_app, profile  # noqa: F401 - fixtures
from tests.test_supporters import kofi, twitch

ROOT = Path(__file__).parent.parent


def youtube(kind, **data):
    return {"event": {"source": "YouTube", "type": kind},
            "data": {"user": {"id": "1", "name": "Bea"}, **data}}


def follow(name="Ann"):
    return {"event": {"source": "Twitch", "type": "Follow"},
            "data": {"targetUser": {"id": name, "name": name}}}


def words(msg):
    c = read_alert(msg)
    return c["before"] + c["name"] + c["after"]


@pytest.mark.parametrize("msg, said", [
    (follow(), "Thank you Ann for following! No returns."),
    (twitch(), "Thank you Ann for subscribing!"),
    (twitch("ReSub", cumulativeMonths=1), "Thank you Ann for subscribing!"),
    (twitch("ReSub", cumulativeMonths=7), "Thank you Ann for subscribing for 7 months!"),
    (twitch("GiftSub", recipient={"name": "Bob"}), "Thank you Ann for gifting a sub to Bob!"),
    (twitch("GiftBomb", total=5), "Thank you Ann for gifting 5 subs!"),
    (twitch("GiftBomb", total=5, isAnonymous=True), "Thank you whoever you are for gifting 5 subs!"),
    (twitch("Cheer", bits=1500), "Thank you Ann for the 1,500 bits!"),
    (twitch("Cheer", bits=1, anonymous=True), "Thank you whoever you are for the 1 bit!"),
    (twitch("Raid", raider={"name": "Cat"}, viewers=42),
     "Thank you Cat for raiding with 42 people! Welcome in."),
    (twitch("Raid", raider={"name": "Cat"}, viewers=1), "Thank you Cat for raiding! Welcome in."),
    (youtube("NewSponsor"), "Thank you Bea for becoming a member!"),
    (youtube("MemberMileStone", months=3), "Thank you Bea for being a member for 3 months!"),
    (youtube("MembershipGift", count=5), "Thank you Bea for gifting 5 memberships!"),
    (youtube("MembershipGift", count=1), "Thank you Bea for gifting a membership!"),
    (youtube("SuperChat", amount="£5.00", message="hello"), "Thank you Bea for the Super Chat!"),
    (youtube("SuperSticker"), "Thank you Bea for the Super Sticker!"),
])
def test_the_wording(msg, said):
    assert words(msg) == said


def test_only_a_resubs_message_is_shown():
    assert read_alert(twitch("ReSub", cumulativeMonths=7, text="  still\n bad "))["message"] == "still bad"
    for other in (twitch("Cheer", bits=5, text="hi"), youtube("SuperChat", message="hi", amount="£5.00"),
                  twitch("ReSub", text="see spam.com"), twitch("ReSub", text=None), twitch("ReSub")):
        card = read_alert(other)
        assert card["message"] is None and "£" not in json.dumps(card)
    assert len(clean_message("x" * 500)) == 160 and clean_message({"a": 1}) is None


def test_what_isnt_an_alert():
    for other in (kofi(), twitch("ChatMessage"), youtube("Message"), follow(""), {},
                  twitch("Cheer", bits=5, isFromSharedChatGuest=True), twitch("GiftSub", communityGiftId="g"),
                  {"event": {"source": "Twitch", "type": "Raid"}, "data": "?"}):
        assert read_alert(other) is None


@pytest.fixture
def alerts():
    now = [1000.0]
    a = Alerts(clock=lambda: now[0])
    a.now = now
    return a


def shown(a, n):
    """The next n cards' names, letting each run out."""
    out = []
    for _ in range(n):
        a.tick()
        out.append(a.current and a.current["name"])
        if a.current:
            a.now[0] += a.current["seconds"]
        a.tick()
        a.now[0] += GAP
    return out


def test_follows_take_turns_and_wait_for_everything_else(alerts):
    for name in ("Ann", "Bob", "ann"):                          # ann again: one card a night
        alerts.arrives(follow(name))
    alerts.tick()
    first = alerts.current
    assert first["name"] == "Ann" and first["seconds"] == 5
    alerts.arrives(twitch(user={"name": "Sub"}))
    alerts.now[0] += 4.9
    alerts.tick()
    assert alerts.current is first and alerts.state()["waiting"] == 2
    alerts.now[0] += 0.2
    alerts.tick()
    assert alerts.current is None                                # a breath between two
    alerts.now[0] += GAP
    assert shown(alerts, 3) == ["Sub", "Bob", None]


def test_a_flood_of_follows_shares_the_last_card(alerts):
    for n in range(FOLLOWS + 30):
        alerts.arrives(follow(f"bot{n}"))
    names = shown(alerts, FOLLOWS + 2)
    assert names[0] == "bot0" and names[FOLLOWS - 1] == f"bot{FOLLOWS - 1}"
    assert names[FOLLOWS:] == ["30 more people", None]


def test_the_same_event_twice_is_one_card(alerts):
    for _ in range(2):
        alerts.arrives(twitch(messageId="m"))
    assert len(alerts.queue) == 1


def test_switches(alerts):
    alerts.set({"kinds": {"follow": False}, "win_min": 300})
    alerts.arrives(follow())
    alerts.won("@Kim", 299)
    assert alerts.queue == []
    alerts.won("@Kim", 2400)
    assert shown(alerts, 1) == ["Kim"]
    alerts.arrives(twitch("ReSub", cumulativeMonths=7, text="hello"))
    alerts.tick()
    assert alerts.current["message"] == "hello" and alerts.current["seconds"] == READING
    alerts.skip()
    alerts.now[0] += GAP
    alerts.set({"messages": False})
    alerts.arrives(twitch("ReSub", cumulativeMonths=7, text="hello"))
    alerts.tick()
    assert alerts.current["message"] is None
    alerts.test("follow")                                        # a test shows even with its kind off
    assert len(alerts.queue) == 1
    alerts.set({"on": False})
    assert alerts.queue == [] and alerts.current is None
    alerts.arrives(twitch(messageId="z"))
    assert alerts.queue == []
    with pytest.raises(ValueError):
        alerts.test("follow")
    for bad in ({"on": 1}, {"win_min": 0}, {"win_min": True}, {"kinds": {"spam": True}}, {"kinds": 3}):
        with pytest.raises(ValueError):
            alerts.set(bad)
    again = Alerts(json.loads(json.dumps(alerts.to_dict())))
    assert again.to_dict() == alerts.to_dict() and not again.dirty
    assert Alerts({"on": "yes", "win_min": 50, "x": 1}).to_dict() == {**Alerts().to_dict(), "win_min": 50}


def test_one_dashboard_plays_the_sound(alerts):
    def card():
        alerts.skip()
        alerts.now[0] += GAP
        alerts.test("raid")
        alerts.tick()
        return alerts.current["id"]

    n = card()
    assert alerts.current["taken"] is False
    before = alerts.state()["current"]
    assert not alerts.take(n + 1) and not alerts.take(None)       # some other card
    assert alerts.take(n) and not alerts.take(n)                  # two dashboards open: only one plays
    assert alerts.state()["current"]["taken"] and before["taken"] is False    # so the feed sees a change
    n = card()
    alerts.now[0] += TAKE + 0.1
    assert not alerts.take(n)                                     # too late: the overlay plays it
    for off in ("here", "sound"):
        alerts.set({off: False})
        assert not alerts.take(card())
        alerts.set({off: True})
    alerts.skip()
    assert not alerts.take(n)


def test_the_overlay_waits_longer_than_a_dashboard_may_take():
    page = (ROOT / "live" / "web" / "elements.js").read_text(encoding="utf-8")
    assert float(re.search(r"ALERT_WAIT_S = ([\d.]+)", page).group(1)) >= TAKE + 0.2


def test_every_kind_has_a_sample():
    assert set(SAMPLES) == set(KINDS)


def test_the_app(make_app, tmp_path):  # noqa: F811
    app = make_app()

    def now():
        return app.feed.state("live")["alerts"]

    app.calls.put(("streamerbot", {"kind": "support", "data": follow()}))
    app.step()
    assert app.handle("alert_take", {"id": now()["current"]["id"]}) == {"play": True}
    app.step()
    assert now()["current"]["taken"]
    assert now()["current"]["name"] == "Ann" and app.supporters.people == []      # a follow isn't support
    app.calls.put(("streamerbot", {"kind": "support", "data": kofi()}))           # Ko-fi has its own box
    app.handle("alert_test", {"kind": "raid"})
    app.step()
    assert now()["waiting"] == 1
    app.handle("alert_skip", {"all": True})
    app.handle("alerts", {"sound": False})
    app.step()
    assert now()["current"] is None and now()["waiting"] == 0
    saved = (tmp_path / "live" / "alerts.json").read_text(encoding="utf-8")
    assert json.loads(saved)["sound"] is False and "Ann" not in saved


def test_it_goes_in_every_scene():
    for title in ("wows", "wot"):
        for scene in SCENES:
            assert scene_sources(scene, title)[-1]["name"] == "alerts"


class FakeSocket:
    """Streamer.bot that refuses the first few subscriptions."""

    def __init__(self, refuse):
        self.refuse, self.sent, self.replies = refuse, [], [{"info": {}}]

    def send(self, raw):
        msg = json.loads(raw)
        self.sent.append(msg["events"])
        self.replies.append({"id": msg["id"], "status": "error" if len(self.sent) <= self.refuse else "ok"})

    def recv(self, timeout=None):
        return json.dumps(self.replies.pop(0))


def test_an_older_streamerbot_still_gets_the_rest():
    for refuse in range(5):
        ws = FakeSocket(refuse)
        StreamerBotClient("ws://x", print, on_live=print)._handshake(ws)
        assert len(ws.sent) == refuse + 1
        assert ("UserBanned" in ws.sent[-1]["Twitch"]) == (refuse == 0)
        assert ("Follow" in ws.sent[-1]["Twitch"]) == (refuse < 2) == ("SuperChat" in ws.sent[-1]["YouTube"])
        assert ("Sub" in ws.sent[-1]["Twitch"]) == (refuse < 3) == ("Kofi" in ws.sent[-1])
        assert "ChatMessage" in ws.sent[-1]["Twitch"] and "Message" in ws.sent[-1]["YouTube"]


def test_the_chat_client_passes_them_on():
    heard = []
    client = StreamerBotClient("ws://x", print, on_live=lambda *a: heard.append(a))
    for source, kinds in ALERT_EVENTS.items():
        for kind in kinds:
            assert client._live_message({"event": {"source": source, "type": kind}, "data": {}})
    assert not client._live_message(youtube("Message")) and {k for k, _ in heard} == {"support"}
