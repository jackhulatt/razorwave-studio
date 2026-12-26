"""Predictions: viewers say how the battle will go, for points worth nothing else. Two questions: win or
loss, and over or under a damage number set for the vehicle (live/averages.py).

- Twitch uses its own Channel Points. Streamer.bot actions (``ACTIONS``) open, settle and cancel the
  prediction there; the app only runs them, and believes nothing it hasn't heard back from Twitch.
- YouTube uses our own points, by chat command: ``!bet win 100``, ``!points``, ``!top``.

The two never mix. No prizes: points buy a place on the list, nothing else, and nobody can pay for them
(docs/build/08-audience-and-chat-bingo.md, "Predictions"). Only people who use a point command are saved,
and they're forgotten after ``FORGET`` unseen.

One prediction at a time, tied to one battle. The app decides when it opens and what the result is.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime

WINDOW = 60                      # seconds to bet; the Twitch action has the same length
LONGEST = 45 * 60                # no result by then: everyone gets their points back
ON_FOR = 12 * 3600               # the switch is for tonight's stream, not for good
START, PER_MINUTE, PER_DAY = 500, 10, 300
FORGET = 90 * 86400
NAME_MAX = 40

ACTIONS = {"open": "RW prediction open", "settle": "RW prediction settle", "cancel": "RW prediction cancel",
           "damage": "RW prediction damage"}
TWITCH_WAIT = 15.0               # how long Twitch gets to confirm
COMMANDS = ("bet", "points", "top")
SIDES = {"win": "win", "won": "win", "w": "win", "loss": "loss", "lose": "loss", "lost": "loss", "l": "loss",
         "over": "over", "above": "over", "more": "over", "under": "under", "below": "under", "less": "under"}
QUESTIONS = {"result": ("win", "loss"), "damage": ("over", "under")}      # Twitch's outcomes, in this order
ASK = ("result", "damage", "turns")
EVENTS = {"PredictionCreated": "open", "PredictionLocked": "locked",
          "PredictionCompleted": "settled", "PredictionCanceled": "cancelled"}


def _on(side: str) -> str:
    return f"a {side}" if side in ("win", "loss") else side


def _points(n: int) -> str:
    return f"{n:,} point{'' if n == 1 else 's'}"


class Predictions:
    def __init__(self, saved: dict | None = None, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.dirty = False
        self.on_until = 0.0
        self.platforms = {"twitch": True, "youtube": True}
        self.ask = "result"
        self.current: dict | None = None        # the battle, when betting closes, the YouTube bets
        self.last: dict | None = None
        self.seen: list | None = None           # the last battle that had one: never two for a battle
        self.people: dict[str, dict] = {}       # YouTube id → name, points, when seen, earned today
        self.twitch = {"state": "idle", "at": 0.0}
        self.actions: list[str] | None = None   # what Streamer.bot has; None until it has said
        try:
            self._restore(saved or {})
        except (TypeError, ValueError, KeyError, AttributeError):
            pass                                # a hand-edited file: whatever was read before the bad part

    def _restore(self, d: dict) -> None:
        now = self.clock()
        self.people = {str(k): {"name": str(p["name"])[:NAME_MAX], "points": max(0, int(p["points"])),
                                "seen": float(p["seen"]), "day": str(p.get("day", "")),
                                "earned": int(p.get("earned", 0)), "paid": float(p.get("paid", 0))}
                       for k, p in (d.get("people") or {}).items() if now - float(p["seen"]) < FORGET}
        self.on_until = min(float(d.get("on_until", 0)), now + ON_FOR)
        self.platforms = {k: bool((d.get("platforms") or {}).get(k, True)) for k in self.platforms}
        self.ask = d["ask"] if d.get("ask") in ASK else "result"
        self.seen, self.last = d.get("seen"), d.get("last")
        c = d.get("current")
        needed = {"title", "game", "n", "no", "started", "at", "closes", "bets",
                  "line", "vehicle", "vehicle_id"}
        if c and c.get("kind") in QUESTIONS and needed | set(self.platforms) <= set(c):
            self.current = c
            if isinstance(d.get("twitch"), dict) and d["twitch"].get("state") in ("open", "locked"):
                self.twitch = {"state": d["twitch"]["state"], "at": now}

    def to_dict(self) -> dict:
        return {"on_until": self.on_until, "platforms": self.platforms, "ask": self.ask,
                "current": self.current, "last": self.last, "seen": self.seen,
                "people": self.people, "twitch": self.twitch}

    # -- the dashboard ----------------------------------------------------------------------------
    @property
    def on(self) -> bool:
        return self.clock() < self.on_until

    @property
    def betting(self) -> bool:
        return self.current is not None and self.clock() < self.current["closes"]

    def set(self, p: dict) -> None:
        p = dict(p)
        ask = p.pop("ask", self.ask)
        if ask not in ASK or any(k not in ("on", *self.platforms) or type(v) is not bool
                                 for k, v in p.items()):
            raise ValueError("Expected an on/off setting, or what to ask")
        self.ask = ask
        if "on" in p:
            self.on_until = self.clock() + ON_FOR if p["on"] else 0.0
        self.platforms.update({k: v for k, v in p.items() if k != "on"})
        self.dirty = True

    def missing(self) -> list[str]:
        return [a for k, a in ACTIONS.items()
                if a not in (self.actions or ()) and (k != "damage" or self.ask != "result")]

    def twitch_can_ask(self, kind: str) -> bool:
        needs = ("open" if kind == "result" else kind, "settle", "cancel")
        return self.actions is not None and all(ACTIONS[k] in self.actions for k in needs)

    @property
    def next_kind(self) -> str:
        if self.ask != "turns":
            return self.ask
        return "result" if self.last and self.last.get("kind") == "damage" else \
            "damage" if self.last else "result"

    def state(self) -> dict:
        """No viewer ids: this goes to every page."""
        c = self.current
        bets = list(c["bets"].values()) if c else []
        return {"on": self.on, "platforms": dict(self.platforms), "twitch": self.twitch["state"],
                "ask": self.ask,
                "actions": list(ACTIONS.values()),
                "missing": None if self.actions is None else self.missing(),
                "current": c and {"no": c["no"], "closes": c["closes"], "betting": self.betting,
                                  "youtube": c["youtube"], "twitch": c["twitch"],
                                  "kind": c["kind"], "line": c["line"], "vehicle": c["vehicle"],
                                  "sides": [{"side": side, "people": sum(b["side"] == side for b in bets),
                                             "points": sum(b["stake"] for b in bets if b["side"] == side)}
                                            for side in QUESTIONS[c["kind"]]]},
                "last": self.last, "top": self._top(10), "people": len(self.people)}

    # -- one prediction ----------------------------------------------------------------------------
    def open(self, title: str, game: str, n: int, no: int, started: str = "", t0: float = 0.0,
             line: int | None = None, vehicle: dict | None = None) -> None:
        """With a ``line`` it's about damage. A battle started after a cancelled one has its number too, so
        its start tells them apart."""
        now = self.clock()
        self.seen = [title, game, n, t0]
        self.current = {"title": title, "game": game, "n": n, "no": no, "started": started,
                        "at": now, "closes": now + WINDOW, "bets": {}, **self.platforms,
                        "kind": "damage" if line else "result", "line": line,
                        "vehicle": (vehicle or {}).get("name"), "vehicle_id": (vehicle or {}).get("ship_id")}
        self.dirty = True

    def settle(self, outcome: str | None, why: str = "", damage: int | None = None) -> dict:
        """Pay out, or give everyone their points back when there's no winner (no result, or a draw)."""
        c, self.current = self.current, None
        winners = []
        for uid, b in c["bets"].items():
            person = self.people.get(uid)
            if person is None:
                continue
            if outcome not in QUESTIONS[c["kind"]]:
                person["points"] += b["stake"]
            elif b["side"] == outcome:
                person["points"] += 2 * b["stake"]
                winners.append((b["stake"], person["name"]))
        winners.sort(key=lambda w: (-w[0], w[1]))
        self.last = {"no": c["no"], "kind": c["kind"], "line": c["line"], "damage": damage,
                     "outcome": outcome, "why": why, "bets": len(c["bets"]),
                     "right": len(winners), "winners": [[name, stake] for stake, name in winners[:3]]}
        self.dirty = True
        return self.last

    # -- Twitch ------------------------------------------------------------------------------------
    def twitch_is(self, state: str) -> None:
        self.twitch = {"state": state, "at": self.clock()}
        self.dirty = True

    def twitch_event(self, kind: str) -> None:
        """What Twitch says happened. Only counts for a prediction of ours: Jack can run his own."""
        new, now = EVENTS.get(kind), self.twitch["state"]
        allowed = {"open": ("asked",), "locked": ("open",)}.get(new, ("open", "locked", "settling"))
        if new and now in allowed:
            self.twitch_is(new)

    def tick(self) -> None:
        if self.twitch["state"] in ("asked", "settling") and self.clock() - self.twitch["at"] > TWITCH_WAIT:
            self.twitch_is("not opened" if self.twitch["state"] == "asked" else "not settled")

    # -- YouTube points ----------------------------------------------------------------------------
    def _person(self, uid: str, name: str) -> dict:
        p = self.people.setdefault(uid, {"points": START, "day": "", "earned": 0, "paid": self.clock()})
        p.update(name=" ".join(name.split()).lstrip("@")[:NAME_MAX], seen=self.clock())
        self.dirty = True
        return p

    def chatted(self, uid: str) -> None:
        """A message from someone who already plays earns a little, once a minute and so much a day."""
        p, now = self.people.get(uid), self.clock()
        if p is None or now - p["paid"] < 60:
            return
        today = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
        if p["day"] != today:
            p.update(day=today, earned=0)
        gain = min(PER_MINUTE, PER_DAY - p["earned"])
        if gain > 0:
            p.update(points=p["points"] + gain, earned=p["earned"] + gain, paid=now, seen=now)
            self.dirty = True

    def bet(self, uid: str, name: str, text: str) -> str:
        """``text``: what came after !bet. "win 100", "100 win" and "loss all" all work."""
        c = self.current
        if c is None or not c["youtube"]:
            return "There's no prediction open right now."
        if not self.betting:
            return "Betting has closed for this battle."
        words = text.lower().replace(",", "").split()[:2]
        sides = QUESTIONS[c["kind"]]
        side = next((SIDES[w] for w in words if SIDES.get(w) in sides), None)
        amount = next((w for w in words if w not in SIDES), "")
        number = amount.isascii() and amount.isdigit() and len(amount) < 10
        if side is None or not (number or amount == "all"):
            return f"Type it like this: !bet {sides[0]} 100, or !bet {sides[1]} 100."
        p = self._person(uid, name)
        before = c["bets"].get(uid)
        has = p["points"] + (before["stake"] if before else 0)      # a new bet replaces the old one
        stake = has if amount == "all" else int(amount)
        if stake < 1:
            return "You're out of points. Chatting earns more." if not has else "Bet at least 1 point."
        if stake > has:
            return f"You have {_points(has)}."
        p["points"] = has - stake
        c["bets"][uid] = {"side": side, "stake": stake}
        return f"{_points(stake)} on {_on(side)}. {p['points']:,} left."

    def balance(self, uid: str, name: str) -> str:
        p = self._person(uid, name)
        bet = (self.current or {}).get("bets", {}).get(uid)
        return (f"{_points(p['points'])}" + (f", and {bet['stake']:,} on {_on(bet['side'])}" if bet else "")
                + ". Chatting earns more.")

    def _top(self, n: int) -> list[list]:
        best = sorted(self.people.values(), key=lambda p: (-p["points"], p["name"].lower()))
        return [[p["name"], p["points"]] for p in best[:n]]

    def top(self) -> str:
        rows = self._top(5)
        return "Most points: " + ", ".join(f"{name} {n:,}" for name, n in rows) + "." if rows \
            else "Nobody has any points yet. Type !points to start."

    def opening(self) -> str:
        if line := self.current["line"]:
            return (f"{line:,} damage or more in the {(self.current['vehicle'] or '')[:30]}? "
                    f"Type !bet over 100 or !bet under 100 in the next {WINDOW} seconds. "
                    "!points shows what you have.")
        return ("Will this battle be a win? Type !bet win 100 or !bet loss 100 "
                f"in the next {WINDOW} seconds. "
                "!points shows what you have.")

    def result(self) -> str:
        """After settle(): only posted when somebody bet."""
        r = self.last
        if r["kind"] == "damage" and r["outcome"] is None:
            return "No damage figure for that battle, so everyone has their points back."
        if r["outcome"] not in QUESTIONS[r["kind"]]:
            return ("It's a draw" if r["outcome"] == "draw" else "No result for that battle") + (
                ", so everyone has their points back.")
        lead = f"It's a {r['outcome']}." if r["kind"] == "result" else (
            f"{r['damage']:,} damage, {r['outcome']} {r['line']:,}." if r["damage"] is not None
            else f"It was {r['outcome']} {r['line']:,} damage.")
        if not r["right"]:
            return f"{lead} Nobody called it."
        names = ", ".join(f"{name} +{stake:,}" for name, stake in r["winners"])
        more = r["right"] - len(r["winners"])
        return f"{lead} Called it: {names}" + (f" and {more} more." if more else ".")
