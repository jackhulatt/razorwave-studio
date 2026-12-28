"""The result of a Warships battle Jack left early, from Wargaming's stats for that ship.

His replay stops when he leaves, before the game writes who won. Wargaming's stats for the ship change
within seconds of the battle really ending, so the app reads them as the battle starts and again until
they move. What changed is the result.

A random battle carries ``battle["waits"]``: its ship and the stats from before it (None until they've been
read). It's dropped once the battle has been counted, or when it can't be told apart from another one.
Then Jack fills the result in.
"""

from __future__ import annotations

from datetime import datetime

COUNTS = ("battles", "wins", "losses", "draws", "survived")
OUTCOMES = {"wins": "win", "losses": "loss", "draws": "draw"}
FIELDS = ("ship_id,last_battle_time,pvp.battles,pvp.wins,pvp.losses,pvp.draws,pvp.survived_battles")
GROUP = "pvp"                    # random battles: the only ones these stats count
# Wargaming's last_battle_time is the battle's start: 27 to 43 s after ours in nine ships, 27 December 2026
STARTED = (-30, 120)


def fetch(client, account_id: int, ship_id: int) -> dict:
    """The ship's counts now. All zero for one he has never taken into a random battle."""
    data = client.get("ships/stats", account_id=account_id, ship_id=ship_id, fields=FIELDS) or {}
    rows = data.get(str(account_id)) or []
    row = next((r for r in rows if r.get("ship_id") == ship_id), {})
    pvp = row.get("pvp") or {}
    return {**{k: int(pvp.get("survived_battles" if k == "survived" else k) or 0) for k in COUNTS},
            "last": int(row.get("last_battle_time") or 0)}


def _start(battle: dict) -> float:
    return datetime.fromisoformat(battle["started"]).timestamp()


def _is(battle: dict, last: float) -> bool:
    return STARTED[0] <= last - _start(battle) <= STARTED[1]


def _finished(waiting: list[dict], before: dict, now: dict, n: int) -> list[dict] | None:
    """Which of these battles the ``n`` new ones are. None when that can't be told."""
    if n == 1:
        found = [b for b in waiting if _is(b, now["last"])]
        if not found and now["last"] == before["last"]:      # an older one, over after a newer one
            found = [b for b in waiting if _start(b) < now["last"]]
        return found if len(found) == 1 else None
    return waiting if len(waiting) == n and any(_is(b, now["last"]) for b in waiting) else None


def settle(waiting: list[dict], now: dict) -> list[tuple[dict, dict]]:
    """What a new reading says about the battles still waiting in that ship: [(battle, result)]. Their
    ``waits`` is brought up to date, and taken off the ones that are done."""
    done: list[tuple[dict, dict]] = []
    known = [b for b in waiting if b["waits"]["before"]]
    if known:
        before = known[0]["waits"]["before"]
        new = {k: now[k] - before[k] for k in COUNTS}
        n = new["battles"]
        if n < 0 or n and new["wins"] + new["losses"] + new["draws"] != n:
            return []                                        # half updated: the next reading will do
        if n:
            finished = _finished(known, before, now, n)
            if finished is None and not any(_is(b, now["last"]) for b in known) and n == 1:
                finished = []                                # a battle the app didn't count
            if finished is None:
                for b in known:
                    del b["waits"]
                known = []
            else:
                done = _results(finished, new)
                for b in finished:
                    del b["waits"]
    for b in waiting:
        if "waits" not in b:
            continue
        if b["waits"]["before"] is None and now["last"] - _start(b) >= STARTED[0]:
            del b["waits"]                                   # read too late: this one is in there already
        else:
            b["waits"]["before"] = dict(now)
    return done


def _results(finished: list[dict], new: dict) -> list[tuple[dict, dict]]:
    left = {OUTCOMES[k]: new[k] for k in OUTCOMES}
    asked = []
    for b in finished:                                       # the ones already known narrow it down
        if b["outcome"] and left[b["outcome"]] > 0:
            left[b["outcome"]] -= 1
        else:
            asked.append(b)
    sure = [k for k, count in left.items() if count]
    outcome = sure[0] if len(sure) == 1 else None
    survived = {0: False, len(finished): True}.get(new["survived"]) if finished else None
    return [(b, {"outcome": outcome if b in asked else None, "survived": survived}) for b in finished]
