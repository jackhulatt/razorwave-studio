"""What the app reads from World of Tanks replays.

A finished `.wotreplay` starts with u32 magic, u32 count, then `count` JSON blocks (u32 size + text): the
header, and the results once that battle is over (leave early and they're added later). Its packets are
never needed. During a battle, `temp.wotreplay` holds the bare packet stream; its opening names Jack's tank.

Only Jack's own numbers come out of here. Other players' names and account ids stay in the file.
"""

from __future__ import annotations

import json
import struct
from datetime import datetime
from pathlib import Path

MAGIC = 0x11343212
MAX_BLOCK = 32 * 1024 * 1024
DATE_FORMAT = "%d.%m.%Y %H:%M:%S"
RANDOM = 1                       # header battleType; the only kind that counts for now
RANDOM_TYPE = "Random"
OTHER_TYPE = "Other"

OPENING = 64 * 1024              # the tank is named in the first 16 KB or so
OWN_NAME = 155                   # u8 length, then Jack's own name
TANK_MARK = bytes.fromhex("0102810000858207")      # every tank's record: this, then u32 tank id
NAME_TO_MARK = 420               # his record: his name, then the mark (135 to 347 bytes on in 46 replays)


class TankReplayError(ValueError):
    pass


def read_blocks(path: Path, most: int = 2) -> list:
    """The JSON blocks at the start of a finished replay."""
    out = []
    try:
        with open(path, "rb") as fh:
            start = fh.read(8)
            if len(start) < 8:
                raise TankReplayError(f"{path.name} is too short to be a replay")
            magic, count = struct.unpack("<II", start)
            if magic != MAGIC or not 1 <= count <= 8:
                raise TankReplayError(f"{path.name} isn't a finished World of Tanks replay")
            for _ in range(min(count, most)):
                size_raw = fh.read(4)
                size = struct.unpack("<I", size_raw)[0] if len(size_raw) == 4 else 0
                if not 0 < size <= MAX_BLOCK:
                    raise TankReplayError(f"{path.name} has a broken header")
                raw = fh.read(size)
                if len(raw) < size:
                    raise TankReplayError(f"{path.name} is cut short")
                out.append(json.loads(raw.decode("utf-8")))
    except OSError as exc:
        raise TankReplayError(f"couldn't read {path.name}: {exc.strerror or exc}") from None
    except ValueError as exc:
        if isinstance(exc, TankReplayError):
            raise
        raise TankReplayError(f"{path.name} has a broken header") from None
    return out


def _header(raw, name: str) -> dict:
    try:
        nation, _, tag = str(raw["playerVehicle"]).partition("-")
        started = str(raw["dateTime"])
        return {"started": started, "at": datetime.strptime(started, DATE_FORMAT).timestamp(),
                "map_code": str(raw["mapName"]), "map": str(raw.get("mapDisplayName") or ""),
                "nation": nation, "vehicle": tag, "random": raw.get("battleType") == RANDOM,
                "battle_type": RANDOM_TYPE if raw.get("battleType") == RANDOM else OTHER_TYPE}
    except (KeyError, TypeError, ValueError):
        raise TankReplayError(f"{name} has a broken header") from None


def read_header(path: Path) -> dict:
    return _header(read_blocks(path, 1)[0], path.name)


def read_replay(path: Path) -> dict:
    """The header, `tank_id` and `results` (both None until the battle is over)."""
    blocks = read_blocks(path)
    out = {**_header(blocks[0], path.name), "tank_id": None, "results": None}
    if len(blocks) > 1:
        try:
            out["tank_id"], out["results"] = _results(blocks[1])
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise TankReplayError(f"{path.name} has results the app can't read") from None
    return out


def _bonus(mine: dict) -> int:
    """What the tank gets on top if Jack uses one of his daily bonuses on the results screen. The replay is
    saved before that. Matched the garage in all five battles measured on 25 December 2026."""
    factor = int(mine.get("additionalXPFactor10") or 10) / 10
    if factor <= 1:
        return 0
    first_win = int(mine.get("dailyXPFactor10") or 10) > 10
    return round(int(mine.get("subtotalXP") or 0) * (factor if first_win else factor - 1))


def _results(block) -> tuple[int, dict]:
    battle = block[0] if isinstance(block, list) else block
    mine = next(v for k, v in battle["personal"].items() if k != "avatar" and "damageDealt" in v)
    winner = battle["common"]["winnerTeam"]
    return int(mine["typeCompDescr"]), {
        "outcome": "draw" if winner == 0 else "win" if winner == mine["team"] else "loss",
        "survived": mine["deathReason"] == -1,
        "damage": int(mine["damageDealt"]), "kills": int(mine["kills"]),
        "assistance": sum(int(mine.get(f"damageAssisted{k}") or 0) for k in ("Radio", "Track", "Stun")),
        "blocked": int(mine.get("damageBlockedByArmor") or 0), "spotted": int(mine.get("spotted") or 0),
        "xp": int(mine.get("originalXP") or 0),           # before boosters and events
        "xp_total": int(mine.get("xp") or 0),              # what the tank gets: every bonus, no free XP
        "xp_bonus": _bonus(mine),
        "mastery": int(mine.get("markOfMastery") or 0),    # 1 to 3: 3rd to 1st Class, 4: Ace Tanker
        "team_share": round(float(mine.get("percentFromTotalTeamDamage") or 0)),
    }


def tank_in_opening(data: bytes) -> int | None:
    """Jack's tank id, from the opening of the battle's packet stream. Every tank nearby has a record with
    the same mark; his is the one that follows his own name. None unless exactly one tank fits."""
    if len(data) <= OWN_NAME:
        return None
    size = data[OWN_NAME]
    name = data[OWN_NAME:OWN_NAME + 1 + size]              # with its length byte
    if not 2 <= size <= 64 or len(name) <= size:
        return None
    found, at = set(), data.find(name, OWN_NAME + 1)
    while at >= 0:
        mark = data.find(TANK_MARK, at, at + NAME_TO_MARK + len(TANK_MARK))
        if mark >= 0 and len(data) >= mark + len(TANK_MARK) + 4:
            found.add(struct.unpack_from("<I", data, mark + len(TANK_MARK))[0])
        at = data.find(name, at + 1)
    return found.pop() if len(found) == 1 else None
