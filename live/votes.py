"""Votes: Jack asks a question from the dashboard, it's posted in YouTube and Twitch chat, and viewers in
either answer with a number (or the option's own words). Both chats count as one vote.

One vote at a time and one answer per person; answering again changes it. Someone who answers in both
chats counts twice, as nothing links the two accounts. The vote only informs: Jack decides, and nobody
answering is a normal ending. Votes are kept in memory only, and who voted for what is never shown or saved.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Callable

from .commands import PLATFORMS, TEXT_MAX

OPTIONS_MAX = 9                  # one digit each
QUESTION_MAX, OPTION_MAX = 120, 40
SHORTEST, LONGEST = 15, 3600     # seconds; one without a time limit closes itself after LONGEST

NUMBER = re.compile(r"!?\s*(?:vote\s+)?#?([1-9])[\s.!)]*", re.IGNORECASE)


def _plain(text) -> str:
    return " ".join(str(text or "").split())


def _key(text: str) -> str:
    """An option's words as people type them: any case, no full stop, with or without !vote."""
    text = _plain(unicodedata.normalize("NFKC", text)).casefold()
    return text.removeprefix("!vote ").strip(" .!?")


def _listed(parts: list[str], last: str) -> str:
    return ", ".join(parts[:-1]) + f" {last} {parts[-1]}" if len(parts) > 1 else parts[0]


def _length(seconds: float) -> str:
    n = round(seconds)
    if n > 90:                                 # "2 minutes left", not "107 seconds left"
        n = round(n / 60) * 60
    if n >= 60 and n % 60 == 0:
        return "1 minute" if n == 60 else f"{n // 60} minutes"
    return f"{n} seconds"


def read_vote(p: dict) -> dict:
    """What Jack typed, checked: {"question", "options", "seconds"}."""
    question, raw, seconds = _plain(p.get("question")), p.get("options"), p.get("seconds", 0)
    if not isinstance(raw, list) or any(not isinstance(o, str) for o in raw):
        raise ValueError("Expected the options, one per line")
    options = [o for o in map(_plain, raw) if o]
    if not question:
        raise ValueError("Write a question first")
    if len(question) > QUESTION_MAX:
        raise ValueError(f"The question can be {QUESTION_MAX} characters at most")
    if not 2 <= len(options) <= OPTIONS_MAX:
        raise ValueError(f"Give 2 to {OPTIONS_MAX} options, one per line")
    keys = [_key(o) for o in options]
    for i, (option, key) in enumerate(zip(options, keys, strict=True)):
        if len(option) > OPTION_MAX:
            raise ValueError(f"“{option[:20]}…” is too long: {OPTION_MAX} characters at most")
        if key in keys[:i]:
            raise ValueError(f"“{option}” is there twice")
        if key.isdecimal() and 1 <= int(key) <= len(options):
            raise ValueError(f"“{option}” would be mixed up with option number {int(key)}. Add a word to it")
    if type(seconds) is not int or seconds and not SHORTEST <= seconds <= LONGEST:
        raise ValueError(f"A vote lasts {SHORTEST} seconds to {LONGEST // 60} minutes, or until you close it")
    vote = {"question": question, "options": options, "seconds": seconds}
    over = len(asking(vote, seconds)) - TEXT_MAX
    if over > 0:
        raise ValueError(f"{over} character{'s' * (over != 1)} too long for one YouTube message")
    return vote


def asking(vote: dict, left: float, again: bool = False) -> str:
    """The line posted in chat."""
    question = vote["question"] + ("" if vote["question"][-1] in ".?!:…" else ".")
    how = _listed([f"{i} for {o}" for i, o in enumerate(vote["options"], 1)], "or")
    time_left = f" {_length(left)}{' left' if again else ''}." if left else ""
    return f"Vote: {question} Type {how}.{time_left}"


class Votes:
    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.current: dict | None = None
        self.last: dict | None = None
        self.ballots: dict[tuple[str, str], int] = {}      # (platform, user id) → option, while it's open
        self.number = 0

    def open(self, p: dict) -> str:
        """Start a vote; returns the line to post."""
        if self.current:
            raise ValueError("Close the vote that's open first")
        vote, now = read_vote(p), self.clock()
        self.number += 1
        self.ballots = {}
        self.current = {**vote, "id": self.number, "at": now, "sent": dict.fromkeys(PLATFORMS, False),
                        "ends": now + vote["seconds"] if vote["seconds"] else None}
        return asking(vote, vote["seconds"])

    def again(self) -> str:
        """The question once more, for people who have just come in."""
        c = self._open_one()
        return asking(c, max(1.0, c["ends"] - self.clock()) if c["seconds"] else 0, again=True)

    def _open_one(self) -> dict:
        if self.current is None:
            raise ValueError("There's no vote open")
        return self.current

    def reads(self, text: str) -> int | None:
        """The option a chat message votes for, or None. Safe from any thread."""
        c = self.current
        if c is None:
            return None
        typed = unicodedata.normalize("NFKC", text).strip()              # some keyboards type a wide １
        if (m := NUMBER.fullmatch(typed)) and int(m[1]) <= len(c["options"]):
            return int(m[1]) - 1
        key = _key(text)
        return next((i for i, o in enumerate(c["options"]) if _key(o) == key), None)

    def cast(self, platform: str, uid: str, text: str) -> bool:
        """Count a chat message. True for somebody's first answer in this vote."""
        option = self.reads(text)
        if option is None or platform not in PLATFORMS:
            return False
        new = (platform, uid) not in self.ballots
        self.ballots[platform, uid] = option
        return new

    def due(self) -> bool:
        c = self.current
        return c is not None and self.clock() >= (c["at"] + LONGEST if c["ends"] is None else c["ends"])

    def close(self) -> str | None:
        """End it and keep the result. Returns the line to post, or None when nobody voted."""
        self.last = {**self._result(self._open_one()), "closed": self.clock()}
        self.current, self.ballots = None, {}
        last = self.last
        if not last["voters"]:
            return None
        best = [last["options"][i] for i in last["leading"]]
        n, names = best[0]["votes"], [o["name"] for o in best]
        if len(best) > 1:
            return f"Vote result: a tie between {_listed(names, 'and')}, {n} vote{'s' * (n != 1)} each."
        return f"Vote result: {names[0]}, with {n} of {last['voters']} vote{'s' * (last['voters'] != 1)}."

    def cancel(self) -> None:
        """Drop it: no result, nothing posted."""
        self._open_one()
        self.current, self.ballots = None, {}

    def _result(self, c: dict) -> dict:
        votes = list(self.ballots.values())
        counts = [votes.count(i) for i in range(len(c["options"]))]
        top = max(counts)
        return {**c, "options": [{"name": o, "votes": n} for o, n in zip(c["options"], counts, strict=True)],
                "leading": [i for i, n in enumerate(counts) if n == top and n], "voters": len(votes),
                "by": {p: sum(k[0] == p for k in self.ballots) for p in PLATFORMS}}

    def state(self) -> dict:
        return {"current": self._result(self.current) if self.current else None, "last": self.last}
