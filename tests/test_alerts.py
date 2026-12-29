"""Alerts on stream: reading the events, the wording, the queue, and the app around them."""

import json
import re
from pathlib import Path

import pytest

from chaos.chat import ALERT_EVENTS, StreamerBotClient
from live.alerts import (
    CHAOS_MOST,
    FOLLOWS,
    GAP,
    KINDS,
    PAST,
    READING,
    RUSH,
    SAMPLES,
    SKY,
    TAKE,
    Alerts,
    clean_message,
    read_alert,
)
from live.app import REEL_SECONDS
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
    return f"{c['label']} | {c['name']} | {c['line']}"


@pytest.mark.parametrize("msg, said", [
    (follow(), "New follower | Ann | Thank you. No returns."),
    (twitch(), "New sub | Ann | Thank you for the sub."),
    (twitch("ReSub", cumulativeMonths=1), "New sub | Ann | Thank you for the sub."),
    (twitch("ReSub", cumulativeMonths=7), "Resubscribed | Ann | 7 months. Thank you."),
    (twitch("GiftSub", recipient={"name": "Bob"}), "Gift sub | Ann | Gifted Bob a sub. Thank you."),
    (twitch("GiftBomb", total=5), "Gift subs | Ann | Gifted 5 subs. Thank you."),
    (twitch("GiftBomb", total=5, isAnonymous=True),
     "Gift subs | Whoever you are | Gifted 5 subs. Thank you."),
    (twitch("Cheer", bits=1500), "Bits | Ann | 1,500 bits. Thank you."),
    (twitch("Cheer", bits=1, anonymous=True), "Bits | Whoever you are | 1 bit. Thank you."),
    (twitch("Raid", raider={"name": "Cat"}, viewers=42),
     "Raid | Cat | 42 people. Welcome in."),
    (twitch("Raid", raider={"name": "Cat"}, viewers=1), "Raid | Cat | Thank you. Welcome in."),
    (youtube("NewSponsor"), "New member | Bea | Thank you for joining."),
    (youtube("MemberMileStone", months=3), "Member | Bea | 3 months. Thank you."),
    (youtube("MembershipGift", count=5), "Gifted | Bea | 5 memberships. Thank you."),
    (youtube("MembershipGift", count=1), "Gifted | Bea | A membership. Thank you."),
    (youtube("SuperChat", amount="£5.00", decimalAmount=5.0, currencyCode="GBP", message="hello"),
     "Super Chat | Bea | £5. Thank you very much."),
    (youtube("SuperChat", amount="NT$75.00", decimalAmount=75, currencyCode="TWD"),
     "Super Chat | Bea | NT$75. Thank you very much."),
    (youtube("SuperChat", amount="€1.99", decimalAmount=1.99, currencyCode=None),
     "Super Chat | Bea | €1.99. Thank you very much."),
    (youtube("SuperChat", amount=None, decimalAmount=0), "Super Chat | Bea | Thank you very much."),
    (youtube("SuperSticker", amount="$2.00", decimalAmount=2.0, currencyCode="USD"),
     "Super Sticker | Bea | $2. Thank you very much."),
    (youtube("SuperSticker"), "Super Sticker | Bea | Thank you very much."),
    (kofi(), "Ko-fi tip | Sam | £5. Repair bill sorted. Thanks."),
    (kofi(isPublic=False), "Ko-fi tip | Whoever you are | £5. Repair bill sorted. Thanks."),
    (kofi("Subscription"), "Ko-fi monthly | Sam | £5 every month. Thank you."),
    (kofi("Resubscription"), "Ko-fi monthly | Sam | £5, another month. Thanks."),
    (kofi("ShopOrder"), "Ko-fi shop | Sam | Thank you for the order."),
    (kofi("Commission"), "Commission | Sam | Thank you very much."),
])
def test_the_wording(msg, said):
    assert words(msg) == said


@pytest.mark.parametrize("amount, currency, shown", [
    ("5.00", "GBP", "£5"), (4.5, "USD", "$4.50"), (10, "eur", "€10"), ("1,250.00", "GBP", "£1,250"),
    ("20", "PLN", "20 PLN"), ("3.00", "AUD", "A$3"),
    ("5,00", "EUR", None), ("0", "GBP", None), (None, "GBP", None), ("5.00", None, None), (True, "GBP", None),
    ("-5", "GBP", None), ("lots", "GBP", None), (float("nan"), "GBP", None), ("5.00", "<b>", None),
])
def test_a_tips_amount(amount, currency, shown):
    line = read_alert(kofi(amount=amount, currency=currency))["line"]
    assert line == (f"{shown}. Repair bill sorted. Thanks." if shown else "Repair bill sorted. Thank you.")
    assert "£" not in read_alert(kofi("ShopOrder"))["line"] + read_alert(kofi("Commission"))["line"]


def test_which_messages_are_shown():
    assert read_alert(twitch("ReSub", cumulativeMonths=7, text="  still\n bad "))["message"] == "still bad"
    for other in (twitch("Cheer", bits=5), youtube("SuperChat", amount="£5.00"),
                  twitch("ReSub", text="see spam.com"), twitch("ReSub", text=None), twitch("ReSub")):
        card = read_alert(other)
        assert card["message"] is None
    for tip in (kofi(), kofi("Subscription")):                  # a tip's message, when the payment is public
        assert read_alert(tip)["message"] == "secret words"
    for other in (kofi(isPublic=False), kofi(isPublic=None), kofi(message="see spam.com"), kofi(message=None),
                  kofi("Resubscription"), kofi("ShopOrder"), kofi("Commission")):
        assert read_alert(other)["message"] is None
    assert len(clean_message("x" * 500)) == 160 and clean_message({"a": 1}) is None


def test_what_isnt_an_alert():
    for other in (kofi("Nothing"), twitch("ChatMessage"), youtube("Message"), follow(""), {},
                  twitch("Cheer", bits=5, isFromSharedChatGuest=True), twitch("GiftSub", communityGiftId="g"),
                  {"event": {"source": "Twitch", "type": "Raid"}, "data": "?"}):
        assert read_alert(other) is None


@pytest.fixture
def alerts():
    now = [1000.0]
    a = Alerts({"ask": False}, clock=lambda: now[0])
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
    assert first["name"] == "Ann" and first["seconds"] == 5.5
    alerts.arrives(twitch(user={"name": "Sub"}))
    alerts.now[0] += 5.4
    alerts.tick()
    assert alerts.current is first and alerts.state()["waiting"] == 2
    alerts.now[0] += 0.2
    alerts.tick()
    assert alerts.current is None                                # a breath between two
    alerts.now[0] += GAP
    assert shown(alerts, 3) == ["Sub", "Bob", None]


def test_a_flood_of_follows_stops_after_the_first_few(alerts):
    for n in range(FOLLOWS + 30):
        alerts.arrives(follow(f"bot{n}"))
    assert shown(alerts, FOLLOWS + 1) == [f"bot{n}" for n in range(FOLLOWS)] + [None]
    assert not alerts.state()["rush"]
    alerts.arrives(follow("Ann"))                                # quiet again
    assert shown(alerts, 1) == ["Ann"]


def test_a_rush_of_subs_is_thanked_one_by_one_without_follows(alerts):
    alerts.arrives(follow("Early"))
    for n in range(RUSH - 1):
        alerts.arrives(twitch(user={"name": f"sub{n}"}))
    alerts.arrives(follow("Bob"))
    assert not alerts.state()["rush"] and alerts.state()["waiting"] == RUSH + 1
    for n in range(RUSH - 1, 80):
        alerts.arrives(twitch(user={"name": f"sub{n}"}))
    alerts.arrives(follow("Late"))
    assert alerts.state()["rush"] and alerts.state()["waiting"] == 80
    assert shown(alerts, 40) == [f"sub{n}" for n in range(40)]
    alerts.arrives(follow("Later"))                              # still going
    assert shown(alerts, 41) == [f"sub{n}" for n in range(40, 80)] + [None]
    alerts.arrives(follow("Quiet"))
    assert shown(alerts, 1) == ["Quiet"]


def sub(name, **more):
    return twitch("ReSub", cumulativeMonths=7, user={"name": name}, **more)


def names(rows):
    return [r["name"] for r in rows]


def number(a, name, where="queue"):
    return next(r["id"] for r in a.state()[where] if r["name"] == name)


def test_jack_changes_the_order(alerts):
    for name in ("Fay", "Gus"):
        alerts.arrives(follow(name))
    for name in ("Ann", "Bob"):
        alerts.arrives(sub(name))
    assert names(alerts.state()["queue"]) == ["Ann", "Bob", "Fay", "Gus"]      # follows go last
    alerts.change("next", number(alerts, "Gus"))
    alerts.arrives(sub("Cat"))                                   # ahead of Fay, not of the one he moved
    alerts.change("remove", number(alerts, "Bob"))
    assert names(alerts.state()["queue"]) == ["Gus", "Ann", "Cat", "Fay"]
    for n in range(RUSH):
        alerts.arrives(sub(f"sub{n}"))
    left = names(alerts.state()["queue"])
    assert left[0] == "Gus" and "Fay" not in left                # a rush keeps the one he picked
    assert [(r["name"], r["how"]) for r in alerts.state()["past"]] == [("Fay", "missed"), ("Bob", "removed")]
    gone = number(alerts, "Ann")
    alerts.change("remove", gone)
    for do in ("next", "remove", "quiet", "again", "dance", None):
        with pytest.raises(ValueError):
            alerts.change(do, gone if do != "again" else 999, True)


def test_pausing(alerts):
    alerts.arrives(sub("Ann"))
    alerts.tick()
    alerts.change("pause", on=True)
    for name in ("Bob", "Cat", "Dee"):
        alerts.arrives(sub(name))
    assert alerts.current["name"] == "Ann" and shown(alerts, 2) == ["Ann", None]    # hers finishes
    for name in ("Dee", "Cat"):                                  # let through, in the order he asked
        alerts.change("next", number(alerts, name))
    assert shown(alerts, 3) == ["Dee", "Cat", None]
    alerts.test("raid")                                          # a test shows, paused or not
    assert shown(alerts, 2) == ["TestViewer", None]
    alerts.change("pause", on=False)
    assert shown(alerts, 2) == ["Bob", None]
    with pytest.raises(ValueError):
        alerts.change("pause", on="yes")
    alerts.change("pause", on=True)
    assert "paused" not in alerts.to_dict()                      # a restart always shows alerts


def test_hiding_one_message(alerts):
    for name in ("Ann", "Bob"):
        alerts.arrives(sub(name, text="hello"))
    before = alerts.state()["takes"]
    alerts.change("quiet", number(alerts, "Ann"), True)
    assert alerts.state()["queue"][0]["message"] == "hello" and alerts.state()["takes"] < before
    alerts.tick()
    assert alerts.current["message"] is None
    assert shown(alerts, 1) == ["Ann"]
    alerts.change("again", number(alerts, "Ann", "past"))
    alerts.tick()
    assert alerts.current["name"] == "Ann" and alerts.current["message"] is None    # still hidden
    assert shown(alerts, 1) == ["Ann"]
    alerts.tick()
    assert alerts.current["name"] == "Bob" and alerts.current["message"] == "hello"


def test_showing_one_again(alerts):
    for name in ("Ann", "Bob", "Cat"):
        alerts.arrives(sub(name))
    assert shown(alerts, 1) == ["Ann"]
    alerts.tick()
    bob = alerts.current["id"]
    alerts.skip(bob - 1)                                         # a click meant for the one before
    assert alerts.current["id"] == bob
    alerts.skip(bob)
    alerts.clear()
    how = [(r["name"], r["how"]) for r in alerts.state()["past"]]
    assert how == [("Cat", "removed"), ("Bob", "skipped"), ("Ann", "shown")]
    alerts.now[0] += GAP
    old = number(alerts, "Ann", "past")
    alerts.change("again", old)
    assert "Ann" not in names(alerts.state()["past"])            # back in the queue, so only listed there
    alerts.tick()
    assert alerts.current["name"] == "Ann" and alerts.current["id"] != old      # new, so it's drawn afresh
    alerts.test("sub")
    alerts.clear()
    assert "TestViewer" not in names(alerts.state()["past"])
    alerts.set({"on": False})
    with pytest.raises(ValueError):
        alerts.change("again", number(alerts, "Cat", "past"))


def test_a_flood_of_follows_doesnt_push_out_the_rest(alerts):
    alerts.arrives(sub("Ann"))
    assert shown(alerts, 1) == ["Ann"]
    for n in range(FOLLOWS + PAST + 50):
        alerts.arrives(follow(f"bot{n}"))
    past = alerts.state()["past"]
    assert len(past) == PAST and past[-1]["name"] == "Ann" and past[0]["how"] == "missed"


def outcome(id="a", users=12, **more):
    return {"id": id, "title": "Win", "users": users, **more}


def top(*rows):
    return [{"user_name": n, "channel_points_won": won, "channel_points_used": used} for n, won, used in rows]


def twitch_win(alerts, data, uid=""):
    had = alerts.twitch_won(data, uid)
    alerts.tick()
    c = alerts.current
    alerts.clear()
    alerts.now[0] += GAP
    return had, c and f"{c['platform']} | {c['name']} | {c['line']}"


def test_who_won_on_twitch(alerts):
    named = outcome(top_predictors=top(("Kim", 900, 600), ("Ann", 3000, 1000)))
    lost = outcome("b", 90, top_predictors=top(("Bob", 0, 9000)))
    ann = ("name", "twitch | Ann | Called it. Won 2,000 points.")
    assert twitch_win(alerts, {"winning_outcome_id": "a", "outcomes": [lost, named]}) == ann
    camel = {"Id": "a", "TopPredictors": [
        {"UserName": "Ann", "ChannelPointsWon": 3000, "ChannelPointsUsed": 1000}]}
    assert twitch_win(alerts, {"prediction": {"winningOutcomeId": "a", "outcomes": [lost, camel]}}) == ann
    small = outcome(top_predictors=top(("Kim", 300, 200)))       # under the points a winner needs
    assert twitch_win(alerts, {"winning_outcome_id": "a", "outcomes": [small]}) == ("name", None)


def test_twitch_without_names_says_how_many(alerts):
    many = ("count", "twitch | 12 people | Called it on Twitch.")
    assert twitch_win(alerts, {"winningOutcome": outcome()}, "p1") == many
    assert twitch_win(alerts, {"winningOutcome": outcome()}, "p1") == ("count", None)       # sent twice
    one = twitch_win(alerts, {"winningOutcome": outcome(users=1)})
    assert one == ("count", "twitch | One person | Called it on Twitch.")
    for nothing in (None, {}, {"outcomes": "?"}, {"winningOutcome": outcome(users=0)},
                    {"outcomes": [outcome()]},
                    {"winningOutcome": {"id": "a", "topPredictors": [3, {"user": 4}]}}):
        assert twitch_win(alerts, nothing) == ("nothing", None)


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
    wait = float(re.search(r"ALERT_WAIT_S = ([\d.]+)", page).group(1))
    assert wait >= TAKE + 0.2
    sound = (ROOT / "live" / "web" / "alertsound.js").read_text(encoding="utf-8")
    lead, cut = (float(re.search(rf"\b{name} = ([\d.]+)", sound).group(1)) for name in ("LEAD", "CUT"))
    assert wait <= lead + cut - 0.15                             # and is settled before the card is cut
    css = (ROOT / "live" / "web" / "elements.css").read_text(encoding="utf-8")
    # the white line and the blade together
    assert f"al-flash .45s calc({cut:.2f}s".replace("0.", ".") in css


def test_every_kind_has_a_sample():
    assert set(SAMPLES) == set(KINDS)


def test_every_sky_has_its_own_sound():
    sound = (ROOT / "live" / "web" / "alertsound.js").read_text(encoding="utf-8")
    assert set(re.findall(r"^    (\w+)\(k, t\) \{", sound, re.M)) == set(SKY.values())


def test_the_page_draws_every_sky():
    page = (ROOT / "live" / "web" / "alertcard.js").read_text(encoding="utf-8")
    drawn = set(re.findall(r"^    (\w+): \[\"#", page, re.M))
    assert drawn == set(SKY.values()) == {c["sky"] for c in SAMPLES.values()}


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
    app.calls.put(("streamerbot", {"kind": "support", "data": kofi()}))
    app.handle("alert_test", {"kind": "raid"})
    app.step()
    assert now()["waiting"] == 2 and [p["name"] for p in app.supporters.people] == ["Sam"]
    app.handle("alert_skip", {"all": True})
    app.calls.put(("streamerbot", {"kind": "prediction", "data": {
        "event": "PredictionCompleted", "id": "jacks-own", "data": {"winningOutcome": outcome()}}}))
    app.step()
    assert now()["waiting"] + bool(now()["current"]) == 1
    app.handle("alert_queue", {"do": "pause", "on": True})
    app.handle("alert_skip", {"all": True})
    app.handle("alert_queue", {"do": "again", "id": number(app.alerts, "Ann", "past")})
    app.step()
    assert now()["paused"] and names(now()["queue"]) == ["Ann"]
    app.handle("alert_skip", {"all": True})
    app.handle("alerts", {"sound": False})
    app.step()
    assert now()["current"] is None and now()["waiting"] == 0
    saved = (tmp_path / "live" / "alerts.json").read_text(encoding="utf-8")
    assert json.loads(saved)["sound"] is False and "Ann" not in saved and "Sam" not in saved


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


# -- waiting for chaos -----------------------------------------------------------------------------
def test_an_alert_waits_for_a_chaos_vote_or_roll(alerts):
    alerts.arrives(follow("Up"))
    alerts.tick()
    alerts.chaos = True
    alerts.arrives(follow())
    alerts.tick()
    assert alerts.current["name"] == "Up" and not alerts.state()["chaos"]    # one that's up is never cut off
    alerts.now[0] += 5.5
    alerts.tick()                                # and it still comes down on time
    alerts.now[0] += GAP
    alerts.tick()
    assert alerts.current is None and alerts.state()["chaos"] and alerts.state()["waiting"] == 1
    alerts.now[0] += 25
    alerts.chaos = False
    alerts.tick()
    assert alerts.current["name"] == "Ann" and not alerts.state()["chaos"]


def test_no_alert_waits_more_than_a_minute_for_chaos(alerts):
    alerts.chaos = True
    alerts.arrives(follow("Ann"))
    alerts.tick()
    alerts.now[0] += 40
    alerts.arrives(follow("Bob"))
    alerts.tick()
    alerts.now[0] += CHAOS_MOST - 40 - 0.1
    alerts.tick()
    assert alerts.current is None
    alerts.now[0] += 0.2
    alerts.tick()
    assert alerts.current["name"] == "Ann"
    alerts.now[0] += 5.5
    alerts.tick()
    alerts.now[0] += GAP
    alerts.tick()
    assert alerts.current is None                                # Bob hasn't waited a minute yet
    alerts.now[0] += 40
    alerts.tick()
    assert alerts.current["name"] == "Bob"


def test_the_wait_starts_again_with_each_vote(alerts):
    alerts.chaos = True
    alerts.arrives(follow("Ann"))
    alerts.arrives(follow("Bob"))
    alerts.tick()
    alerts.now[0] += 50
    alerts.chaos = False
    alerts.tick()
    alerts.now[0] += 5.5
    alerts.chaos = True
    alerts.tick()
    alerts.now[0] += 20
    alerts.tick()
    assert alerts.current is None                                # Bob: 20 seconds of this one, not 70
    alerts.change("remove", alerts.queue[0]["id"])
    assert not alerts.state()["chaos"]


@pytest.fixture
def chaos_app(make_app):  # noqa: F811
    app, now = make_app(), [1000.0]
    app.clock_ = now
    app.engine.clock = app.alerts.clock = lambda: now[0]
    app.ctrl.timer.schedule()
    app.ctrl.command("start")
    app.step()

    def after(seconds):
        now[0] += seconds
        app.step()
        return app.alerts.current and app.alerts.current["name"]
    app.after = after
    return app


def test_alerts_wait_until_the_result_has_been_read(chaos_app):
    app = chaos_app
    app.ctrl.mode = "chat"
    app.handle("alerts", {"ask": False})
    assert app.ctrl.roll("timer") and app.ctrl.vote
    app.handle("alert_test", {"kind": "follow"})
    seconds = app.ctrl.chat_settings.vote_seconds
    assert app.after(seconds - 1) is None and app.alerts.state()["chaos"]
    assert app.after(1.1) is None and app.ctrl.wheel.pending     # the reel spins
    assert app.after(app.ctrl.wheel.spin_seconds) is None and not app.ctrl.wheel.pending
    assert app.after(REEL_SECONDS - 0.5) is None                 # the result is up
    assert app.after(0.6) == "TestViewer"


def test_a_paused_vote_and_a_cleared_one_dont_hold_alerts(chaos_app):
    app = chaos_app
    app.ctrl.mode = "chat"
    app.ctrl.roll("timer")
    app.handle("alert_test", {"kind": "follow"})
    assert app.after(1) is None
    app.ctrl.command("pause")
    assert app.after(0.1) == "TestViewer"
    app.alerts.clear()
    app.ctrl.command("pause")
    app.handle("alert_test", {"kind": "follow"})
    assert app.after(1) is None and app.ctrl.vote
    app.ctrl.command("kill")
    assert app.after(0.1) == "TestViewer"


def test_chaos_only_holds_alerts_where_viewers_can_see_it(chaos_app):
    app = chaos_app
    app.handle("settings", {"obs": {**app.settings["obs"], "battle_scene": "Game", "between_scene": "Port",
                                    "break_scene": "BRB"}})
    app.ctrl.mode = "chat"
    app.ctrl.roll("timer")
    for scene, held in (("Port", False), ("BRB", False), ("Game", True), ("Another", True), (None, True)):
        app.follower.scene = scene
        assert app._chaos_in_the_way() is held, scene


def test_the_random_timer_waits_for_an_alert_but_jack_doesnt(chaos_app):
    app = chaos_app
    app.handle("alert_test", {"kind": "follow"})
    assert app.after(0.1) == "TestViewer"
    app.ctrl.timer.next_at = app.clock_[0]
    assert app.after(3) == "TestViewer" and not app.ctrl.wheel.pending
    app.after(3)                                                 # it's gone: the timer goes
    app.after(0.05)
    assert app.alerts.current is None and app.ctrl.wheel.pending
    app.after(app.ctrl.wheel.spin_seconds)
    app.handle("alert_test", {"kind": "follow"})
    assert app.after(REEL_SECONDS + 0.1) == "TestViewer"
    app.ctrl.command("spin")
    assert app.after(0.05) == "TestViewer" and app.ctrl.wheel.pending
