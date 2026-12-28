"""What's on Jack's ship, for !build: its upgrades and his captain's skills.

The game writes both into `temp.wowsreplay` as a battle loads, in the first 40 KB (44 of his replays from
15.11 checked on 28 December 2026). They're numbers. Wargaming's API has the names, kept in a file so it's
only asked for one it hasn't seen.

Only his own ship is read: never what other players use.
"""

from __future__ import annotations

import json
import struct
import time
from collections.abc import Callable
from pathlib import Path

from ..store import write_json_atomic
from .defs import Defs
from .results import BASE_PLAYER_CREATE, CELL_PLAYER_CREATE, ENTITY_CREATE, _create_state
from .stream import packets
from .watcher import TEMP

HEAD = 1024 * 1024               # how much of the battle to look at: his ship comes in the first 40 KB
# learnedSkills has a list for each kind of ship, in this order (4 is for ships nobody plays). Every one of
# 13,442 skills in 22 battles was one that Wargaming lists for that kind
KINDS = {"CV": (0, "AirCarrier"), "BB": (1, "Battleship"), "CA": (2, "Cruiser"), "DD": (3, "Destroyer"),
         "SS": (5, "Submarine")}
MOST_CHOICES = 20                # upgrades to choose from in one slot; more means this isn't the list


def upgrades(blob: bytes, ship_id: int) -> list[int] | None:
    """The upgrades in a `shipConfig`. None unless it's this ship's and reads exactly as expected.

    u32s: version, ship, length, the modules (a count, then each), a list that's been empty so far, then
    the upgrade slots: a count, then for each the one fitted (0: none), how many fit there, and those."""
    v = struct.unpack(f"<{len(blob) // 4}I", blob[:len(blob) // 4 * 4])
    try:
        if v[1] != ship_id:
            return None
        i = 4 + v[3]
        i += 1 + v[i]
        out = []
        slots, i = v[i], i + 1
        for _ in range(slots):
            fitted, count = v[i], v[i + 1]
            choices = v[i + 2:i + 2 + count]
            if count > MOST_CHOICES or len(choices) < count or fitted and fitted not in choices:
                return None
            if fitted:
                out.append(fitted)
            i += 2 + count
    except IndexError:
        return None
    return out


def own_build(data: bytes, defs: Defs, ship_id: int) -> dict | None:
    """{"upgrades": [ids], "skills": [ids for each kind of ship]} from the start of a battle, or None when
    his ship isn't in there (yet)."""
    vehicle, avatar = defs.entities["Vehicle"], None
    for ptype, _clock, body in packets(data):
        if ptype in (BASE_PLAYER_CREATE, CELL_PLAYER_CREATE) and len(body) >= 4:
            avatar = struct.unpack_from("<I", body, 0)[0]
        elif ptype == ENTITY_CREATE and avatar is not None and len(body) >= 42:
            if defs.by_index.get(struct.unpack_from("<iH", body, 0)[1]) is not vehicle:
                continue
            state = _create_state(vehicle, body)
            if state.get("owner") != avatar:
                continue
            fitted = upgrades(state.get("shipConfig") or b"", ship_id)
            skills = (state.get("crewModifiersCompactParams") or {}).get("learnedSkills")
            return None if fitted is None else {"upgrades": fitted, "skills": skills or []}
    return None


def fetch_names(client) -> dict:
    """Wargaming's names, and what each captain skill costs for each kind of ship."""
    found: dict = {"upgrades": {}, "skills": {}}
    for page in client.paginate("encyclopedia/consumables", type="Modernization",
                                fields="consumable_id,name"):
        for i, u in page.items():
            found["upgrades"][i] = " ".join(u["name"].split()).replace("Modification", "Mod")
    for i, s in client.get("encyclopedia/crewskills").items():
        found["skills"][i] = {"name": " ".join(s["name"].split()),
                              "cost": {k: c["tier"] for k, c in s["customization"].items()}}
    return found


def _missing(build: dict, names: dict) -> bool:
    return any(str(i) not in names["upgrades"] for i in build["upgrades"]) or any(
        str(i) not in names["skills"] for kind in build["skills"] for i in kind)


def named(build: dict, kind: str | None, path: Path, fetch: Callable[[], dict]) -> dict:
    """The build in words: {"equipment": [names], "skills": [names, the ones that cost most first]}. A
    number Wargaming doesn't name is left out, and so are the skills when the kind of ship isn't known."""
    try:
        names = json.loads(path.read_text(encoding="utf-8"))
        ask = _missing(build, names)
    except (OSError, ValueError, KeyError, TypeError):
        names, ask = None, True
    if ask:
        try:
            names = fetch()
            write_json_atomic(path, names)
        except Exception:
            if names is None:                          # offline, with nothing saved to go on
                raise
    index, label = KINDS.get(kind or "", (99, ""))
    learned = build["skills"][index] if index < len(build["skills"]) else []
    skills = [s for i in learned if (s := names["skills"].get(str(i)))]
    skills.sort(key=lambda s: -s["cost"].get(label, 0))
    return {"equipment": [n for i in build["upgrades"] if (n := names["upgrades"].get(str(i)))],
            "skills": [s["name"] for s in skills]}


def wait_for_build(folder: Path, ship_id: int, scripts: Path, seconds: float = 180,
                   pause: float = 2.0) -> dict:
    """This battle's build, as soon as the game has written it. Raises LookupError when it never comes."""
    defs, until = Defs(scripts), time.monotonic() + seconds
    while True:
        try:
            with open(folder / TEMP, "rb") as fh:      # opened, read and closed: the game is writing it
                build = own_build(fh.read(HEAD), defs, ship_id)
        except OSError:
            build = None
        if build is not None:
            return build
        if time.monotonic() >= until:
            raise LookupError("your ship wasn't in the battle's file")
        time.sleep(pause)
