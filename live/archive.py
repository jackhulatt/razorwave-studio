"""Stage a selected historical game locally. No discovery, SSH or automatic uploads."""

import argparse
import json
import uuid
from datetime import datetime
from pathlib import Path

from analytics.live_events import MAX_BATCH, receive
from live.broadcast import battle_info, details, record


def archived(game):
    key = game["id"]
    sid = uuid.uuid5(uuid.NAMESPACE_URL, f"razorwave:game:{key}:{game['started']}").hex
    link = {"game": key, "mode": game["mode"]}
    pending = []

    def add(at, kind, **data):
        stamp = datetime.fromisoformat(at)
        if stamp.tzinfo is None:
            raise ValueError("Historical times must include a UTC offset")
        pending.append((stamp, kind, details(kind, {**link, **data})))

    add(game["started"], "start", source="archive", title=f"Archived game {key}",
        youtube="", twitch="", topic="", preset="")
    add(game["started"], "game_start")
    for battle in game["battles"]:
        info = battle_info(battle)
        add(battle["started"], "battle_start", **info)
        if battle.get("ended"):
            end = battle["ended"]
            add(end, "battle_end", **info, seconds=battle.get("seconds"))
            add(end, "battle_result", **info, outcome=battle.get("outcome"), survived=battle.get("survived"))
            if battle.get("replay"):
                add(end, "replay_results", **{**battle["replay"], **info})
    for mark in game.get("marks", []):
        add(mark["at"], "moment_marked", n=mark.get("battle"))
    add(game["ended"], "game_end")
    add(game["ended"], "end")
    pending.sort(key=lambda entry: entry[0])
    if pending[-1][1] != "end":
        raise ValueError("Game ended before the last event")
    return [record(sid, seq, kind, data, stamp)
            for seq, (stamp, kind, data) in enumerate(pending, 1)]


def stage(path, directory):
    events = archived(json.loads(path.read_text(encoding="utf-8")))
    directory.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(events), MAX_BATCH):
        receive(directory, json.dumps(events[i:i + MAX_BATCH], ensure_ascii=False, sort_keys=True).encode())
    return len(events)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    args = parser.parse_args()
    print(stage(args.game, Path("data/live/archive-staging")), "events staged locally")
