"""Alerts: a card on stream for each follow, sub, gift, cheer, raid, YouTube member, Super Chat and Ko-fi tip,
and for whoever won the most points on a prediction. One at a time, each for a few seconds.

Streamer.bot sends the events (chaos/chat.py subscribes) and /el/alerts draws ``current``
(live/web/alertcard.js). Names and messages stay in memory: only the switches are saved, in
``data/live/alerts.json``. The only money shown is a Ko-fi tip's, Super Chat's or Super Sticker's
amount (Jack, 29 December 2026).

What somebody wrote can be read out too (live/voice.py). It's made while the alert waits, so the card can stay
up for as long as it takes to say. A message with a word from the list (live/aloud.py), or every message when
Jack wants to be asked first, is held until he allows it.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable

from .aloud import Words, spoken, spoken_name
from .supporters import AGAIN, LINK, _count, _first, _person, read_event

KINDS = {"follow": "Follows", "sub": "Subs and resubs", "gift": "Gift subs", "bits": "Bits", "raid": "Raids",
         "youtube": "YouTube members and Super Chats", "kofi": "Ko-fi tips", "win": "Prediction winners"}
# anything else is written out: "20 PLN"
CURRENCIES = {"GBP": "£", "USD": "$", "EUR": "€", "AUD": "A$", "CAD": "C$", "NZD": "NZ$", "TWD": "NT$"}
# the sky on the card says what happened, whichever site it's from (alertcard.js draws them)
SKY = {"follow": "dusk", "sub": "sunset", "gift": "golden", "bits": "moon", "raid": "blaze", "kofi": "aurora",
       "win": "daybreak"}
YOUTUBE = ("NewSponsor", "MemberMileStone", "MembershipGift", "SuperChat", "SuperSticker")
# how long each is up. The first half second is empty: the card comes in once it's settled who plays its sound
# (alertsound.js, LEAD)
SECONDS = {"follow": 5.5, "raid": 10.5, "gift": 10.5}
USUAL = 8.5
READING = 12.5                   # a card with somebody's message on it
GAP = 0.2                        # between two cards, besides that half second
TAKE = 0.5                       # an open dashboard may take the sound for this long, or the overlay plays it
FOLLOWS = 20                     # waiting at once; past that, or in a rush, new ones get no card
RUSH = 5                         # this many others waiting: no follow cards until everyone's had theirs
WAITING = 500                    # only so a runaway can't fill the memory
LISTED = 50                      # how many of those waiting the dashboard lists
PAST = 30                        # how many it lists once they've been
MESSAGE_MAX = 160
ASKED = 300.0                    # Jack hasn't answered by then: the card goes without its message
AHEAD = 3                        # how many of those waiting have their voice made already
VOICE_WAIT = 15.0                # a card whose voice isn't ready by then goes without it
VOICE_AT, VOICE_ALONE = 2.8, 1.2  # when it starts: after the alert's sound, or with that turned off
VOICE_AFTER = 1.0                # the card stays this long once it's finished
CHAOS_MOST = 60.0                # an alert waits this long at most for a chaos vote or roll to finish
VOLUME_MOST = 150
SHOWN = ("id", "kind", "platform", "label", "name", "line", "message", "sky")
WIN_MOST = 1_000_000


def clean_message(raw) -> str | None:
    """A viewer's message fit for the stream, or None: no links."""
    if not isinstance(raw, str):
        return None
    text = " ".join("".join(c if c.isprintable() or c == "\u200d" else " " for c in raw).split())
    if not text or LINK.search(text):
        return None
    return text if len(text) <= MESSAGE_MAX else text[:MESSAGE_MAX - 1].rstrip() + "…"


def _written(data: dict, key: str) -> str | None:
    """What somebody wrote, without emotes or "Cheer100"."""
    parts = data.get("parts")
    if isinstance(parts, list) and parts and all(isinstance(p, dict) and "text" in p for p in parts):
        return clean_message("".join(str(p["text"] or "") for p in parts
                                     if not (p.get("imageUrl") or type(p.get("bits")) is int)))
    text = data.get(key)
    if not isinstance(text, str):
        return None
    return clean_message(re.sub(r"(?<!\S)(?:cheer\d+|:[\w-]+:)(?!\S)", " ", text, flags=re.I))


def _user_id(data: dict) -> str:
    user = data.get("user")
    return str(user.get("id") or "") if isinstance(user, dict) else ""


def _card(kind: str, platform: str, label: str, name: str | None, line: str,
          message: str | None = None, sky: str | None = None) -> dict:
    return {"kind": kind, "platform": platform, "label": label, "name": name or "Whoever you are",
            "line": line, "message": message, "sky": sky or SKY[kind]}


def read_alert(msg: dict) -> dict | None:
    """A Streamer.bot event as a card, or None when it isn't one."""
    event, data = msg.get("event") or {}, msg.get("data")
    source, kind = str(event.get("source") or "").lower(), event.get("type")
    if not isinstance(data, dict) or data.get("isFromSharedChatGuest"):
        return None
    if source == "youtube" and kind in YOUTUBE:
        name, n = _person(data.get("user")), _count(data.get("count"))
        months = _count(data.get("months"))
        label, line, sky = {
            "NewSponsor": ("New member", "Thank you for joining.", "sunset"),
            "MemberMileStone": ("Member", f"{months} months. Thank you." if months > 1
                                else "Thank you for staying.", "sunset"),
            "MembershipGift": ("Gifted", f"{n} memberships. Thank you." if n > 1
                               else "A membership. Thank you.", "golden"),
            "SuperChat": ("Super Chat", "Thank you very much.", "moon"),
            "SuperSticker": ("Super Sticker", "Thank you very much.", "moon")}[kind]
        if kind in ("SuperChat", "SuperSticker") and (amount := _super_money(data)):
            line = f"{amount}. {line}"
        message = _written(data, "message") if kind in ("SuperChat", "MemberMileStone") else None
        return {**_card("youtube", source, label, name, line, message, sky),
                "id": str(data.get("eventId") or ""), "uid": _user_id(data)}
    if source == "kofi":
        return _tip(msg, data)
    if source != "twitch":
        return None
    if kind == "Follow":
        name = _person(data.get("user")) or _person(data.get("targetUser"))
        return {**_card("follow", source, "New follower", name, "Thank you. No returns."), "id": ""} \
            if name else None
    if kind == "Cheer":
        bits = _count(data.get("bits"))
        name = None if data.get("anonymous") else _person(data.get("user"))
        return {**_card("bits", source, "Bits", name, f"{bits:,} bit{'s' * (bits != 1)}. Thank you.",
                        _written(data, "text")),
                "id": str(data.get("messageId") or ""), "uid": _user_id(data), "bits": bits}
    if kind == "Raid":
        n = _count(data.get("viewers"))
        return {**_card("raid", source, "Raid", _person(data.get("raider")),
                        f"{n:,} people. Welcome in." if n > 1 else "Thank you. Welcome in."), "id": ""}
    e = read_event(msg)                            # subs and gifts, read as the supporters list reads them
    if e is None or e.get("quiet"):                # quiet: one of several gifts, on their own card already
        return None
    if e["kind"] == "gift":
        n, to = e.get("count", 1), f"{e['to']} a sub" if e.get("to") else "a sub"
        card = _card("gift", source, "Gift subs" if n > 1 else "Gift sub", e["name"],
                     f"Gifted {n} subs. Thank you." if n > 1 else f"Gifted {to}. Thank you.")
    else:
        months = e.get("months", 1)
        card = _card("sub", source, "Resubscribed" if months > 1 else "New sub", e["name"],
                     f"{months} months. Thank you." if months > 1 else "Thank you for the sub.",
                     _written(data, "text" if data.get("text") is not None else "message")
                     if e["kind"] == "resub" else None)
    return {**card, "id": e["id"], "uid": _user_id(data)}


def money(raw, currency) -> str | None:
    """An amount as "£5" or "£4.50", or None when it isn't clear: better no amount than a wrong one.
    Streamer.bot's docs call Ko-fi's a number, Ko-fi itself sends text."""
    currency = str(currency or "").strip().upper()
    text = str(raw).strip() if type(raw) in (int, float, str) else ""
    if not (re.fullmatch(r"(\d{1,7}|\d{1,3}(,\d{3})+)(\.\d+)?", text, re.A)
            and re.fullmatch("[A-Z]{3}", currency)):
        return None
    value = round(float(text.replace(",", "")), 2)
    if value <= 0:
        return None
    shown = f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
    return CURRENCIES[currency] + shown if currency in CURRENCIES else f"{shown} {currency}"


def _super_money(data: dict) -> str | None:
    """A Super Chat's or Sticker's amount. Without its currency, YouTube's own words for it ("£5.00")."""
    text = data.get("amount")
    text = " ".join(text.split()) if isinstance(text, str) else ""
    return money(data.get("decimalAmount"), data.get("currencyCode")) \
        or (text if len(text) <= 16 and re.search("[1-9]", text) else None)


def _tip(msg: dict, data: dict) -> dict | None:
    """Support on Ko-fi. The message shows only when the payment is public, and never a shop order's or a
    commission's: those can hold somebody's details. A tip's amount always shows, also without a name."""
    e = read_event(msg)
    if e is None:
        return None
    label, line = {"tip": ("Ko-fi tip", "Repair bill sorted. Thank you."),
                   "monthly": ("Ko-fi monthly", "Every month. Thank you."),
                   "monthly_again": ("Ko-fi monthly", "Another month. Thank you."),
                   "shop": ("Ko-fi shop", "Thank you for the order."),
                   "commission": ("Commission", "Thank you very much.")}[e["kind"]]
    if amount := money(data.get("amount"), data.get("currency")):
        line = {"tip": f"{amount}. Repair bill sorted. Thanks.",
                "monthly": f"{amount} every month. Thank you.",
                "monthly_again": f"{amount}, another month. Thanks."}.get(e["kind"], line)
    public = _first(data, "isPublic", "is_public") is True
    message = clean_message(data.get("message")) if public and e["kind"] in ("tip", "monthly") else None
    return {**_card("kofi", "kofi", label, e["name"], line, message), "id": e["id"]}


def _plain(raw) -> dict:
    """The same keys whether they came as top_predictors, topPredictors or TopPredictors."""
    return {str(k).replace("_", "").lower(): v for k, v in raw.items()} if isinstance(raw, dict) else {}


def read_twitch_win(data) -> tuple[str | None, int, int]:
    """Who won most on a Twitch prediction, how many points they gained, and how many people were right.
    Twitch names the top predictors, but Streamer.bot's docs don't say if it passes them on: no name then."""
    p = _plain(data)
    p = _plain(p.get("prediction")) or p
    winner = _plain(p.get("winningoutcome"))
    which = p.get("winningoutcomeid") or winner.get("id")
    outcomes = p.get("outcomes") if isinstance(p.get("outcomes"), list) else []
    won = next((o for o in map(_plain, outcomes) if which and o.get("id") == which), winner)
    best = (None, 0)
    top = won.get("toppredictors")
    for who in map(_plain, top if isinstance(top, list) else []):
        name = _person({"name": _first(who, "username", "name", "userlogin", "login")}) \
            or _person(who.get("user"))
        got = _first(who, "channelpointswon", "pointswon")
        used = _first(who, "channelpointsused", "pointsused")
        gain = got - (used if type(used) is int else 0) if type(got) is int else 0
        if name and gain > best[1]:
            best = (name, gain)
    people = won.get("users")
    return *best, people if type(people) is int and people > 0 else 0


# what the dashboard's test buttons show
SAMPLES = {
    "follow": _card("follow", "twitch", "New follower", "TestViewer", "Thank you. No returns."),
    "sub": _card("sub", "twitch", "Resubscribed", "TestViewer", "7 months. Thank you.",
                 "Seven months of this and you still can't angle a tank."),
    "gift": _card("gift", "twitch", "Gift subs", "TestViewer", "Gifted 5 subs. Thank you."),
    "bits": _card("bits", "twitch", "Bits", "TestViewer", "500 bits. Thank you.",
                  "Is that ship meant to be on fire?"),
    "raid": _card("raid", "twitch", "Raid", "TestViewer", "42 people. Welcome in."),
    "youtube": _card("youtube", "youtube", "New member", "TestViewer", "Thank you for joining.",
                     sky="sunset"),
    "kofi": _card("kofi", "kofi", "Ko-fi tip", "TestViewer", "£5. Repair bill sorted. Thanks.",
                  "That last battle looked expensive. This should cover some of it."),
    "win": _card("win", "youtube", "Prediction", "TestViewer", "Called it. Won 750 points."),
}


class Alerts:
    def __init__(self, saved: dict | None = None, clock: Callable[[], float] = time.time, words: str = ""):
        self.clock = clock
        self.dirty = False
        self.words = Words(words)                  # a message with one of these is held
        self.read = True                           # read messages out
        self.ask = False                           # and hold every one until Jack allows it
        self.bits_min, self.volume = 100, 100
        self.voice: Callable | None = None         # Voice.ask: text → Take. None: nothing's read out
        self.muted = False                         # every sound on the overlays is off
        self.away = ""                             # "wait": Starting soon and the break. "end": the ending
        self.chaos = False                         # a vote or roll is up, in the same place as the card
        self.held_up: dict[int, float] = {}        # those that would be showing but for that, and since when
        self.making = None                         # the voice being made now
        self.said: tuple[int, bytes] | None = None  # the sound for the card showing
        self.on = self.sound = self.messages = True
        self.here = True                           # the dashboard plays the sound, so Jack hears it too
        self.win_min = 500
        self.kinds = dict.fromkeys(KINDS, True)
        self.queue: list[dict] = []                # in the order they'll show
        self.past: list[dict] = []                 # shown, skipped, removed or missed: he can show them again
        self.paused = False                        # by hand, and never saved: a restart always shows alerts
        self.rush = False                          # no follow cards until everyone waiting has had theirs
        self.followed: set[str] = set()            # following again and again gets one card a night
        self.recent: deque[tuple[float, str]] = deque(maxlen=50)
        self.current: dict | None = None           # as the overlay draws it
        self.showing: dict = {}                    # the same one as it was in the queue
        self.next_at = 0.0
        self.number = 0
        if isinstance(saved, dict):
            for key, value in saved.items():       # a hand-edited value that doesn't fit is left out
                try:
                    self.set({key: value})
                except (ValueError, TypeError):
                    pass
            self.dirty = False

    def set(self, p: dict) -> None:
        new = {}
        for key in ("on", "sound", "messages", "here", "read", "ask"):
            if key in p:
                if type(p[key]) is not bool:
                    raise ValueError("Expected an on/off setting")
                new[key] = p[key]
        for key, what, least, most in (("win_min", "Points", 1, WIN_MOST), ("bits_min", "Bits", 1, WIN_MOST),
                                       ("volume", "Volume", 0, VOLUME_MOST)):
            if key in p:
                if type(p[key]) is not int or not least <= p[key] <= most:
                    raise ValueError(f"{what}: a whole number from {least} to {most:,}")
                new[key] = p[key]
        if "kinds" in p:
            kinds = p["kinds"]
            if not isinstance(kinds, dict) or any(k not in KINDS or type(v) is not bool
                                                  for k, v in kinds.items()):
                raise ValueError("Expected an on/off setting for each kind of alert")
            new["kinds"] = {**self.kinds, **kinds}
        for key, value in new.items():
            setattr(self, key, value)
        if not self.on:
            self.clear()
        self.dirty = True

    # -- the queue ---------------------------------------------------------------------------------
    def arrives(self, msg: dict) -> None:
        card = read_alert(msg)
        if card is None:
            return
        card["mid"] = card.pop("id")
        if self._again(card["mid"]):
            return
        if card["kind"] == "follow":
            if (who := card["name"].casefold()) in self.followed:
                return
            self.followed.add(who)
        self.add(card)

    def _again(self, uid: str) -> bool:
        """The same event sent twice."""
        now = self.clock()
        if uid and any(uid == old and now - at < AGAIN for at, old in self.recent):
            return True
        if uid:
            self.recent.append((now, uid))
        return False

    def won(self, name: str, points: int, platform: str = "youtube") -> None:
        """The biggest winner of a prediction, for our own points or Twitch's."""
        if points >= self.win_min:
            self.add(_card("win", platform, "Prediction", name.lstrip("@"),
                           f"Called it. Won {points:,} points."))

    def twitch_won(self, data, uid: str = "") -> str:
        """A Twitch prediction that ended, ours or one Jack ran himself. Says what it had to go on."""
        name, points, people = read_twitch_win(data)
        if not self._again(uid and f"prediction:{uid}"):
            if name:
                self.won(name, points, "twitch")
            elif people:
                self.add(_card("win", "twitch", "Prediction", f"{people:,} people" if people > 1
                               else "One person", "Called it on Twitch."))
        return "name" if name else "count" if people else "nothing"

    def add(self, card: dict) -> None:
        if not self.on or not self.kinds[card["kind"]]:
            return
        card = self._numbered(card)
        follows = [c for c in self.queue if c["kind"] == "follow"]
        if card["kind"] == "follow":
            self.rush = self.rush or len(follows) >= FOLLOWS
            if self.rush:
                return self._been(card, "missed")
        elif sum(c["kind"] != "follow" and not self._waits(c) for c in self.queue) + 1 >= RUSH:
            # waiting follows go too: they'd come far too late
            self.rush = True
            for late in [c for c in follows if not c["first"]]:
                self.queue.remove(late)
                self._been(late, "missed")
        if len(self.queue) >= WAITING:
            return self._been(card, "missed")
        self._join(card)

    def _numbered(self, card: dict) -> dict:
        self.number += 1
        test = bool(card.get("test"))
        return self._checked({"allowed": test, "mid": "", "uid": "", "quiet": False, **card,
                              "id": self.number, "came": self.clock(), "first": False, "let": test})

    def _checked(self, card: dict) -> dict:
        """With what the word list makes of it, and what the voice would say."""
        said = spoken(card["message"])
        say = f"{spoken_name(card['name'], self.words)} says: {said}" if said else None
        if say != card.get("say"):
            card = {k: v for k, v in card.items() if k != "take"}
        return {**card, "listed": self.words.found(card["message"]), "say": say}

    def set_words(self, words: Words) -> None:
        self.words = words
        self.queue, self.past = [self._checked(c) for c in self.queue], [self._checked(c) for c in self.past]

    def _join(self, card: dict) -> None:
        """At the end, but ahead of waiting follows, except any that Jack moved to the front."""
        at = len(self.queue)
        while card["kind"] != "follow" and at and self.queue[at - 1]["kind"] == "follow" \
                and not self.queue[at - 1]["first"]:
            at -= 1
        self.queue.insert(at, card)

    def _been(self, card: dict, how: str) -> None:
        if card.get("test"):
            return
        self.past.append({**{k: v for k, v in card.items() if k not in ("take", "due")}, "how": how})
        if len(self.past) > PAST:                  # missed follows go first, so a flood keeps the rest
            self.past.remove(next((c for c in self.past if (c["kind"], c["how"]) == ("follow", "missed")),
                                  self.past[0]))

    def test(self, kind) -> None:
        if kind not in SAMPLES:
            raise ValueError("Pick an alert to test")
        if not self.on:
            raise ValueError("Turn alerts on first")
        self._join(self._numbered({**SAMPLES[kind], "test": True}))        # even when that kind is off

    def skip(self, number=None) -> None:
        """Take down the one showing; the next one follows. Given a number, only if it's still that one."""
        if self.current and number in (None, self.current["id"]):
            self._down("skipped")

    def _down(self, how: str) -> None:
        self._been(self.showing, how)
        self.current, self.said, self.next_at = None, None, self.clock() + GAP

    def change(self, do, number=None, on=None) -> None:
        """Jack's buttons on the queue: pause it, or move, remove, quieten or bring back one alert, or allow
        a message that's held. One he moves or brings back shows even while it's paused."""
        if do == "pause":
            if type(on) is not bool:
                raise ValueError("Expected an on/off setting")
            self.paused = on
            return
        if do not in ("next", "remove", "quiet", "allow", "again", "again_allow"):
            raise ValueError("Unknown change to the queue")
        old = do.startswith("again")
        card = next((c for c in (self.past if old else self.queue) if c["id"] == number), None)
        if card is None:
            raise ValueError("That alert isn't in the list any more")
        if old:
            if not self.on:
                raise ValueError("Turn alerts on first")
            self.past.remove(card)
            if do == "again_allow":
                card = {**card, "allowed": True, "quiet": False}
            self._to_front(self._numbered({k: v for k, v in card.items() if k != "how"}))
        elif do == "quiet":
            if type(on) is not bool:
                raise ValueError("Expected an on/off setting")
            card["quiet"] = on
        elif do == "allow":
            card["allowed"], card["quiet"] = True, False
        else:
            self.queue.remove(card)
            if do == "next":
                self._to_front(card)
            else:
                self._been(card, "removed")

    def take(self, number) -> bool:
        """An open dashboard asks to play the sound of the card showing. Only one page gets it, and the
        overlay stays quiet then: OBS captures Jack's speakers, so viewers would hear both."""
        c = self.current
        if not (c and c["id"] == number and (self.sound or c["voice"]) and self.here and not c["taken"]
                and self.clock() - c["at"] <= TAKE):
            return False
        self.current = {**c, "taken": True}        # a new one: the feed only sends what changed
        return True

    def _to_front(self, card: dict) -> None:
        at = 0
        while self.paused and at < len(self.queue) and self.queue[at]["let"]:
            at += 1                                # let through one at a time, in the order he asked
        self.queue.insert(at, {**card, "first": True, "let": self.paused})

    def clear(self) -> None:
        """Everything, the one showing too. The last few can still be brought back."""
        self.skip()
        for card in self.queue:
            self._been(card, "removed")
        self.queue, self.rush = [], False

    def _seconds(self, card: dict) -> float:
        usual = READING if self._message(card) else SECONDS.get(card["kind"], USUAL)
        said = self._voice(card)
        return max(usual, said["at"] + said["seconds"] + VOICE_AFTER) if said else usual

    def _names(self, card: dict) -> dict:
        """The name and the line, which can name who got a gift, without any that are on the word list."""
        return {"name": "Someone" if self.words.found(card["name"]) else card["name"],
                "line": "Thank you." if self.words.found(card["line"]) else card["line"]}

    def _held(self, card: dict) -> bool:
        """It has a message that Jack hasn't allowed yet."""
        return bool(self.messages and card["message"] and not card["quiet"] and not card["allowed"]
                    and (self.ask or card["listed"]))

    def _message(self, card: dict) -> str | None:
        return card["message"] if self.messages and not card["quiet"] and not self._held(card) else None

    def _says(self, card: dict) -> bool:
        """Its message is to be read out now: never while Jack's away."""
        return self._would_say(card) and (not self.away or card.get("test", False))

    def _would_say(self, card: dict) -> bool:
        return bool(self.voice and self.read and not self.muted and self.volume and card["say"]
                    and self._message(card) and card.get("bits", WIN_MOST) >= self.bits_min)

    def _waits(self, card: dict) -> bool:
        """The others go past it: it's waiting for Jack to allow its message, or to be back to hear it."""
        if card["first"] or card.get("test"):
            return False
        if self._held(card):
            return self.ask and self.clock() - card["came"] < ASKED
        return self.away == "wait" and self._would_say(card)

    def _voice(self, card: dict) -> dict | None:
        """When the voice starts on this card and how long it takes, once it's made."""
        take = card.get("take")
        if not (take and take.done.is_set() and take.wav and self._says(card)):
            return None
        return {"at": VOICE_AT if self.sound else VOICE_ALONE, "seconds": round(take.seconds, 2)}

    def _make_voices(self) -> None:
        """One at a time, for those that show soonest."""
        if self.making and not self.making.done.is_set():
            return
        soon = [c for c in self.queue if self._says(c) and not self._waits(c)][:AHEAD]
        card = next((c for c in soon if "take" not in c), None)
        if card:
            card["take"] = self.making = self.voice(card["say"])

    def moderated(self, platform: str, uid: str = "", name: str = "", mid: str = "") -> None:
        """Somebody was banned or timed out, or a message was deleted: it isn't shown or read either."""
        def theirs(card: dict) -> bool:
            if card["platform"] != platform or not card["message"]:
                return False
            if mid:
                return card["mid"] == mid
            if uid:
                return card["uid"] == uid
            return not name or card["name"].casefold() == name.casefold()
        if self.current and self.current["message"] and theirs(self.showing):
            self._down("skipped")
        for card in (*self.queue, *self.past):
            if theirs(card):
                card["message"] = card["say"] = None

    def tick(self) -> None:
        now = self.clock()
        if self.current and now >= self.current["at"] + self.current["seconds"]:
            self._down("shown")
        self._make_voices()
        if not self.chaos:
            self.held_up = {}
        if self.current or now < self.next_at:
            return
        ready = [c for c in self.queue if (c["let"] or not self.paused) and not self._waits(c)]
        if self.chaos and ready:
            self.held_up = {c["id"]: self.held_up.get(c["id"], now) for c in ready}
            ready = [c for c in ready if now - self.held_up[c["id"]] >= CHAOS_MOST]
            if not ready:
                return
        card = next(iter(ready), None)
        if card is None:                           # nobody, or paused, or all waiting for Jack
            self.rush = self.rush and self.paused and bool(self.queue)
            return
        if self._says(card):
            take = card.get("take")
            if not (take and take.done.is_set()) and now - card.setdefault("due", now) < VOICE_WAIT:
                return                             # a moment longer: its voice is still being made
        self.queue.remove(card)
        self.showing, said = card, self._voice(card)
        if said:
            self.said = (card["id"], card["take"].wav)
        self.current = {**{k: card[k] for k in SHOWN}, **self._names(card),
                        "message": self._message(card), "at": now,
                        "taken": False, "seconds": self._seconds(card), "voice": said}

    # -- saving and showing ------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"on": self.on, "sound": self.sound, "messages": self.messages, "here": self.here,
                "win_min": self.win_min, "kinds": self.kinds, "read": self.read, "ask": self.ask,
                "bits_min": self.bits_min, "volume": self.volume}

    def state(self) -> dict:
        def row(c: dict, **more) -> dict:
            return {**{k: c[k] for k in SHOWN}, "came": c["came"], "quiet": c["quiet"],
                    "test": c.get("test", False), "held": self._held(c), "listed": c["listed"], **more}
        return {**self.to_dict(), "kinds": dict(self.kinds), "labels": KINDS, "current": self.current,
                "waiting": len(self.queue), "rush": self.rush, "paused": self.paused,
                "queue": [row(c, waits=self._waits(c)) for c in self.queue[:LISTED]],
                "takes": round(sum(self._seconds(c) + GAP for c in self.queue if not self._waits(c))),
                "asking": sum(self._held(c) for c in self.queue), "words": len(self.words.words),
                "away": self.away, "chaos": bool(self.held_up and self.queue and not self.current),
                "past": [row(c, how=c["how"]) for c in reversed(self.past)]}
