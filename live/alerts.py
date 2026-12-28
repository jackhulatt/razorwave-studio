"""Alerts: a card on stream for each follow, sub, gift, cheer, raid, YouTube member and Super Chat, and for
whoever won the most points on a prediction. One at a time, each for a few seconds.

Streamer.bot sends the events (chaos/chat.py subscribes) and /el/alerts draws ``current``. Ko-fi tips have
Ko-fi's own alert box in OBS, so they aren't here. Names and messages stay in memory: only the switches
are saved, in ``data/live/alerts.json``. Never an amount of money.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from .supporters import AGAIN, LINK, _count, _first, _person, read_event

KINDS = {"follow": "Follows", "sub": "Subs and resubs", "gift": "Gift subs", "bits": "Bits", "raid": "Raids",
         "youtube": "YouTube members and Super Chats", "win": "Prediction winners"}
YOUTUBE = ("NewSponsor", "MemberMileStone", "MembershipGift", "SuperChat", "SuperSticker")
SECONDS = {"follow": 5.0, "raid": 10.0, "gift": 10.0}
USUAL = 8.0
READING = 12.0                   # a card with somebody's message on it
GAP = 0.6                        # between two cards
TAKE = 0.5                       # an open dashboard may take the sound for this long, or the overlay plays it
FOLLOWS = 20                     # waiting at once; any more share one card at the end (follow bots)
WAITING = 60
MESSAGE_MAX = 160
WIN_MOST = 1_000_000


def clean_message(raw) -> str | None:
    """A viewer's message fit for the stream, or None: no links."""
    if not isinstance(raw, str):
        return None
    text = " ".join("".join(c if c.isprintable() or c == "\u200d" else " " for c in raw).split())
    if not text or LINK.search(text):
        return None
    return text if len(text) <= MESSAGE_MAX else text[:MESSAGE_MAX - 1].rstrip() + "…"


def _card(kind: str, platform: str, label: str, name: str | None, after: str,
          message: str | None = None) -> dict:
    return {"kind": kind, "platform": platform, "label": label, "before": "Thank you ",
            "name": name or "whoever you are", "after": after, "message": message}


def _months(n: int) -> str:
    return f" for {n} months" if n > 1 else ""


def read_alert(msg: dict) -> dict | None:
    """A Streamer.bot event as a card, or None when it isn't one."""
    event, data = msg.get("event") or {}, msg.get("data")
    source, kind = str(event.get("source") or "").lower(), event.get("type")
    if not isinstance(data, dict) or data.get("isFromSharedChatGuest"):
        return None
    if source == "youtube" and kind in YOUTUBE:
        name, n = _person(data.get("user")), _count(data.get("count"))
        label, after = {
            "NewSponsor": ("New member", " for becoming a member!"),
            "MemberMileStone": ("Member", f" for being a member{_months(_count(data.get('months')))}!"),
            "MembershipGift": ("Gift memberships", f" for gifting {n} memberships!" if n > 1
                               else " for gifting a membership!"),
            "SuperChat": ("Super Chat", " for the Super Chat!"),
            "SuperSticker": ("Super Sticker", " for the Super Sticker!")}[kind]
        return {**_card("youtube", source, label, name, after), "id": str(data.get("eventId") or "")}
    if source != "twitch":
        return None
    if kind == "Follow":
        name = _person(data.get("user")) or _person(data.get("targetUser"))
        return {**_card("follow", source, "New follower", name, " for following! No returns."), "id": ""} \
            if name else None
    if kind == "Cheer":
        bits = _count(data.get("bits"))
        name = None if data.get("anonymous") else _person(data.get("user"))
        return {**_card("bits", source, "Bits", name, f" for the {bits:,} bit{'s' * (bits != 1)}!"),
                "id": str(data.get("messageId") or "")}
    if kind == "Raid":
        n = _count(data.get("viewers"))
        crowd = f" with {n:,} people" if n > 1 else ""
        return {**_card("raid", source, "Raid", _person(data.get("raider")),
                        f" for raiding{crowd}! Welcome in."), "id": ""}
    e = read_event(msg)                            # subs and gifts, read as the supporters list reads them
    if e is None or e.get("quiet"):                # quiet: one of several gifts, on their own card already
        return None
    if e["kind"] == "gift":
        n, to = e.get("count", 1), f" to {e['to']}" if e.get("to") else ""
        card = _card("gift", source, "Gift subs" if n > 1 else "Gift sub", e["name"],
                     f" for gifting {n} subs!" if n > 1 else f" for gifting a sub{to}!")
    else:
        months = e.get("months", 1)
        card = _card("sub", source, "Resubscribed" if months > 1 else "New subscriber", e["name"],
                     f" for subscribing{_months(months)}!",
                     clean_message(_first(data, "text", "message")) if e["kind"] == "resub" else None)
    return {**card, "id": e["id"]}


# what the dashboard's test buttons show
SAMPLES = {
    "follow": _card("follow", "twitch", "New follower", "TestViewer", " for following! No returns."),
    "sub": _card("sub", "twitch", "Resubscribed", "TestViewer", " for subscribing for 7 months!",
                 "Seven months of this and you still can't angle a tank."),
    "gift": _card("gift", "twitch", "Gift subs", "TestViewer", " for gifting 5 subs!"),
    "bits": _card("bits", "twitch", "Bits", "TestViewer", " for the 500 bits!"),
    "raid": _card("raid", "twitch", "Raid", "TestViewer", " for raiding with 42 people! Welcome in."),
    "youtube": _card("youtube", "youtube", "New member", "TestViewer", " for becoming a member!"),
    "win": {**_card("win", "youtube", "Prediction", "TestViewer", " called it and won 750 points!"),
            "before": ""},
}


class Alerts:
    def __init__(self, saved: dict | None = None, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.dirty = False
        self.on = self.sound = self.messages = True
        self.here = True                           # the dashboard plays the sound, so Jack hears it too
        self.win_min = 500
        self.kinds = dict.fromkeys(KINDS, True)
        self.queue: list[dict] = []
        self.more_follows = 0
        self.followed: set[str] = set()            # following again and again gets one card a night
        self.recent: deque[tuple[float, str]] = deque(maxlen=50)
        self.current: dict | None = None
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
        for key in ("on", "sound", "messages", "here"):
            if key in p:
                if type(p[key]) is not bool:
                    raise ValueError("Expected an on/off setting")
                new[key] = p[key]
        if "win_min" in p:
            if type(p["win_min"]) is not int or not 1 <= p["win_min"] <= WIN_MOST:
                raise ValueError(f"Points: a whole number from 1 to {WIN_MOST:,}")
            new["win_min"] = p["win_min"]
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
        now, uid = self.clock(), card.pop("id")
        if uid:
            if any(uid == old and now - at < AGAIN for at, old in self.recent):
                return
            self.recent.append((now, uid))
        if card["kind"] == "follow":
            if (who := card["name"].casefold()) in self.followed:
                return
            self.followed.add(who)
        self.add(card)

    def won(self, name: str, points: int) -> None:
        """The biggest winner of a prediction, for our own points."""
        if points >= self.win_min:
            self.add({**SAMPLES["win"], "name": name.lstrip("@"),
                      "after": f" called it and won {points:,} points!"})

    def add(self, card: dict) -> None:
        if not self.on or not self.kinds[card["kind"]]:
            return
        if card["kind"] == "follow" and sum(c["kind"] == "follow" for c in self.queue) >= FOLLOWS:
            self.more_follows += 1
        elif len(self.queue) < WAITING:
            self.queue.append(card)

    def test(self, kind) -> None:
        if kind not in SAMPLES:
            raise ValueError("Pick an alert to test")
        if not self.on:
            raise ValueError("Turn alerts on first")
        self.queue.append(SAMPLES[kind])           # even when that kind is off

    def skip(self) -> None:
        """Take down the one showing; the next one follows."""
        if self.current:
            self.current, self.next_at = None, self.clock() + GAP

    def take(self, number) -> bool:
        """An open dashboard asks to play the sound of the card showing. Only one page gets it, and the
        overlay stays quiet then: OBS captures Jack's speakers, so viewers would hear both."""
        c = self.current
        if not (c and c["id"] == number and self.sound and self.here and not c["taken"]
                and self.clock() - c["at"] <= TAKE):
            return False
        self.current = {**c, "taken": True}        # a new one: the feed only sends what changed
        return True

    def clear(self) -> None:
        self.queue, self.more_follows = [], 0
        self.skip()

    def tick(self) -> None:
        now = self.clock()
        if self.current and now >= self.current["at"] + self.current["seconds"]:
            self.skip()
        if self.current or now < self.next_at:
            return
        if self.queue:                             # everything else goes ahead of waiting follows
            card = next((c for c in self.queue if c["kind"] != "follow"), self.queue[0])
            self.queue.remove(card)
        elif self.more_follows:
            n, self.more_follows = self.more_follows, 0
            who = f"{n:,} more people" if n > 1 else "one more person"
            card = _card("follow", "twitch", "New followers", who, " for following! No returns.")
        else:
            return
        self.number += 1
        message = card["message"] if self.messages else None
        self.current = {**card, "message": message, "id": self.number, "at": now, "taken": False,
                        "seconds": READING if message else SECONDS.get(card["kind"], USUAL)}

    # -- saving and showing ------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"on": self.on, "sound": self.sound, "messages": self.messages, "here": self.here,
                "win_min": self.win_min, "kinds": self.kinds}

    def state(self) -> dict:
        return {**self.to_dict(), "kinds": dict(self.kinds), "labels": KINDS, "current": self.current,
                "waiting": len(self.queue) + self.more_follows}
