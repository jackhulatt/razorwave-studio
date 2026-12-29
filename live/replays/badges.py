"""The efficiency badge a Warships battle earned, from Wargaming's list of badges.

The replay doesn't have it. Wargaming only gives the best badge he has ever earned in each ship, so the app
reads it as the battle starts and again once it's over: a better one than before came from that battle.
Earning the same one again, or a lower one, can't be seen.

A random battle carries ``battle["badge_waits"]``: its ship, and the badge and number of battles from before
it (None until they've been read). It's dropped once a better badge has come, or when it can't come any more
or be told apart from another battle's. The badge goes on ``battle["badge"]``.
"""

from __future__ import annotations

from .late import STARTED, _is, _start

# 1 is the best: Jack's Friedrich Carl has it and shows Expert in the game. 2 to 4 are Grade I to Grade III
NONE, EXPERT = 0, 1


def fetch(client, account_id: int, ship_id: int) -> int | None:
    """His best badge in this ship, or NONE. None when Wargaming doesn't say."""
    data = client.get("ships/badges", account_id=account_id, ship_id=ship_id,
                      fields="ship_id,top_grade_class") or {}
    rows = data.get(str(account_id))
    if rows is None:
        return None
    row = next((r for r in rows if r.get("ship_id") == ship_id), {})
    return int(row.get("top_grade_class") or NONE)


def better(badge: int, before: int) -> bool:
    return badge != NONE and (before == NONE or badge < before)


def settle(waiting: list[dict], now: dict) -> list[tuple[dict, int]]:
    """What a new reading says about the battles still waiting in that ship: [(battle, badge)]. ``now`` is
    late.fetch's counts with ``badge`` added. The badge can come after the counts, so a battle goes on waiting
    until the next one in that ship has been counted."""
    badge = now.get("badge")
    done = []
    for b in waiting:
        before = b["badge_waits"]["before"]
        if badge is None:                                       # no answer
            if before is None:                                  # so there's nothing to beat
                del b["badge_waits"]
            continue
        n = now["battles"] - before["battles"] if before else 0
        if before and n == 1 and _is(b, now["last"]):
            if better(badge, before["badge"]):
                done.append((b, badge))
                del b["badge_waits"]
        elif not b["ended"]:                                    # what it has to beat, right up to its end
            if badge == EXPERT or now["last"] - _start(b) >= STARTED[0]:
                del b["badge_waits"]                            # nothing better to earn, or already in there
            else:
                b["badge_waits"]["before"] = {"battles": now["battles"], "badge": badge}
        elif before is None or n != 0:
            del b["badge_waits"]                                # read too late, or not the only battle
    return done
