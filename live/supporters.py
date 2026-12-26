"""Supporters: people who tip on Ko-fi or subscribe on Twitch get a thank-you in chat and a place in the side
panel between battles, newest first, for ``KEEP``.

Streamer.bot sends the events (chaos/chat.py subscribes; Ko-fi reaches it through its website's webhook).
What's kept is a name, where from and when, in ``data/live/supporters.json``. Never an amount or a message:
nobody is ranked, and a tip buys nothing else. A Ko-fi payment that isn't marked public is thanked
without a name and never listed.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable

KEEP = 30 * 86400                # about as long as a Twitch sub lasts
KEPT = 200
NAME_MAX = 30
AGAIN = 60.0                     # the same event sent twice within this is one event
SOURCES = ("kofi", "twitch")
KOFI = {"Donation": "tip", "Subscription": "monthly", "Resubscription": "monthly_again",
        "ShopOrder": "shop", "Commission": "commission"}
TWITCH = {"Sub": "sub", "ReSub": "resub", "GiftSub": "gift", "GiftBomb": "gift"}
# names nobody chose: what Ko-fi and Twitch put when there isn't one
NOBODY = {"ko-fi supporter", "kofi supporter", "anonymous", "someone", "ananonymousgifter"}
LINK = re.compile(r"://|\bwww\.|\.(?:com|net|org|tv|gg|io|co|ru|xyz|me|ly|link|info|uk)\b", re.I)


def clean_name(raw) -> str | None:
    """A name fit for chat and the stream, or None. On Ko-fi it's whatever the person typed, so a link or
    something that would set off a command doesn't count as one."""
    name = " ".join("".join(c if c.isprintable() else " " for c in str(raw or "")).split()).lstrip("@ ")
    if not name or name[0] in "!/" or LINK.search(name) or name.casefold() in NOBODY:
        return None
    return name if len(name) <= NAME_MAX else name[:NAME_MAX - 1].rstrip() + "…"


def _first(data: dict, *keys: str):
    return next((data[k] for k in keys if data.get(k) is not None), None)


def _person(raw) -> str | None:
    return clean_name(raw.get("name") or raw.get("login")) if isinstance(raw, dict) else None


def _count(raw) -> int:
    return raw if type(raw) is int and raw > 0 else 1


def read_event(msg: dict) -> dict | None:
    """A Streamer.bot event as the few facts used here. The amount and the message stop here. Streamer.bot's
    docs don't show Ko-fi's fields, so both spellings it uses are read (its own and Ko-fi's)."""
    event, data = msg.get("event") or {}, msg.get("data")
    source, kind = str(event.get("source") or "").lower(), event.get("type")
    if not isinstance(data, dict):
        return None
    uid = str(_first(data, "messageId", "message_id") or "")
    if source == "kofi" and kind in KOFI:
        public = _first(data, "isPublic", "is_public") is True         # anything else counts as private
        return {"source": "kofi", "kind": KOFI[kind], "id": uid,
                "name": clean_name(_first(data, "from", "from_name", "fromName")) if public else None}
    if source != "twitch" or kind not in TWITCH or data.get("isFromSharedChatGuest"):
        return None                                                    # a guest's sub is another channel's
    out = {"source": "twitch", "kind": TWITCH[kind], "id": uid,
           "name": _person(data.get("user")) or clean_name(_first(data, "displayName", "userName"))}
    if data.get("isAnonymous"):
        out["name"] = None
    if kind == "ReSub":
        out["months"] = _count(data.get("cumulativeMonths"))
    elif kind == "GiftBomb":
        out["count"] = _count(data.get("total"))
    elif kind == "GiftSub":
        out["to"] = _person(data.get("recipient")) or clean_name(data.get("recipientDisplayName"))
        # one of several: the GiftBomb event speaks for them all
        out["quiet"] = bool(_first(data, "communityGiftId", "fromCommunitySubGift", "fromSubBomb"))
    return out


def thanks(e: dict) -> str:
    who, kind, n = e["name"] or "Someone", e["kind"], e.get("count", 1)
    if kind == "gift":
        to = f" to {e['to']}" if e.get("to") else ""
        what = f"just gifted {n} subs" if n > 1 else f"just gifted a sub{to}"
    elif kind == "resub" and e.get("months", 1) > 1:
        what = f"has now subscribed for {e['months']} months"
    else:
        what = {"tip": "just tipped on Ko-fi", "monthly": "is now a monthly supporter on Ko-fi",
                "monthly_again": "is supporting on Ko-fi for another month",
                "shop": "just bought something from the Ko-fi shop",
                "commission": "just commissioned something on Ko-fi",
                "sub": "just subscribed", "resub": "just subscribed"}[kind]
    return f"{who} {what}. Thank you!"


def _note(e: dict) -> str:
    if e["source"] == "kofi":
        return "Ko-fi"
    n = e.get("count", 1)
    return "Twitch sub" if e["kind"] != "gift" else f"{n} gift subs" if n > 1 else "Gift sub"


class Supporters:
    def __init__(self, saved: dict | None = None, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.dirty = False
        self.thank = True
        self.people: list[dict] = []           # oldest first; one row per person and source
        self.recent: deque[tuple[float, str]] = deque(maxlen=50)
        saved = saved if isinstance(saved, dict) else {}
        if type(saved.get("thank")) is bool:
            self.thank = saved["thank"]
        rows = saved.get("people")
        for row in rows if isinstance(rows, list) else []:
            try:                               # a hand-edited row that doesn't fit is left out
                name, at = clean_name(row["name"]), min(float(row["at"]), clock())
                if name and row["source"] in SOURCES:
                    self._put(name, row["source"], str(row.get("note") or "")[:20], at)
            except (KeyError, TypeError, ValueError):
                pass
        self.people.sort(key=lambda p: p["at"])

    def _find(self, name: str, source: str) -> dict | None:
        return next((p for p in self.people if p["source"] == source
                     and p["name"].casefold() == name.casefold()), None)

    def _put(self, name: str, source: str, note: str, at: float) -> None:
        if old := self._find(name, source):
            self.people.remove(old)
        self.people = [*self.people, {"name": name, "source": source, "note": note, "at": at}][-KEPT:]

    def _current(self) -> list[dict]:
        since = self.clock() - KEEP
        return [p for p in self.people if p["at"] > since]

    def add(self, e: dict) -> str | None:
        """Someone supported the stream: listed, and what to say in chat (None for a repeat, or when the
        thank-yous are off)."""
        now = self.clock()
        if e["id"]:
            if any(uid == e["id"] and now - at < AGAIN for at, uid in self.recent):
                return None
            self.recent.append((now, e["id"]))
        quiet = e.get("quiet", False)
        if e["name"] and not (quiet and self._find(e["name"], e["source"])):
            self._put(e["name"], e["source"], _note(e), now)
            self.dirty = True
        return thanks(e) if self.thank and not quiet else None

    # -- the dashboard ----------------------------------------------------------------------------
    def set(self, p: dict) -> None:
        if type(p.get("thank")) is not bool:
            raise ValueError("Expected an on/off setting")
        self.thank, self.dirty = p["thank"], True

    def add_by_hand(self, name, source) -> None:
        """Someone from before the app listened. Listed, never announced."""
        if source not in SOURCES:
            raise ValueError("Pick Ko-fi or Twitch")
        cleaned = clean_name(name)
        if cleaned is None:
            raise ValueError("Type a name, not a link or a command")
        self._put(cleaned, source, "Ko-fi" if source == "kofi" else "Twitch sub", self.clock())
        self.dirty = True

    def remove(self, name, source) -> None:
        row = self._find(str(name or ""), str(source or ""))
        if row is None:
            raise ValueError("They aren't on the list any more")
        self.people.remove(row)
        self.dirty = True

    def to_dict(self) -> dict:
        self.people = self._current()          # older ones are forgotten, not only hidden
        return {"thank": self.thank, "people": self.people}

    def state(self) -> dict:
        return {"thank": self.thank, "people": [dict(p) for p in reversed(self._current())]}
