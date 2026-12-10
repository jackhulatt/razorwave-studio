"""What happened to Jack in one battle, from its packet stream: result, survived, damage, kills,
spotting.

Everything comes from the game's own definitions (no third-party labels):
- own ship: the Vehicle whose `owner` is the player's Avatar
- result: `BattleLogic.battleResult.winnerTeamId` against the own ship's `teamId` (-1: draw)
- kills / sunk: `Avatar.receiveVehicleDeath(victim, killer, reason)`
- damage and spotting: `Avatar.receiveDamageStat`, a pickle of {(weapon, category): [hits, amount]}
  holding only the entries that changed, each a running total; category 0 dealt, 2 spotting.
  Read with `safe_loads`, keeping the latest value per (weapon, category)

Only Jack's own numbers come out: never other players' names or ids.
"""

from __future__ import annotations

import io
import pickle
import pickletools
import struct

from live.replays.defs import Defs, DefsError, decode_args

BASE_PLAYER_CREATE, CELL_PLAYER_CREATE = 0x00, 0x01
ENTITY_CREATE, ENTITY_PROPERTY, ENTITY_METHOD = 0x05, 0x07, 0x08
STATE_OFFSET = 38                     # EntityCreate in 15.11: u32 state length at 38, state from 42
DEALT, SPOTTING = 0, 2

# A damage-stat pickle is plain data. Anything that could load or call code is refused outright.
SAFE_OPS = {
    "PROTO", "FRAME", "STOP", "MARK", "POP", "POP_MARK", "DUP", "MEMOIZE",
    "PUT", "BINPUT", "LONG_BINPUT", "GET", "BINGET", "LONG_BINGET",
    "NONE", "NEWTRUE", "NEWFALSE", "INT", "BININT", "BININT1", "BININT2", "LONG", "LONG1", "LONG4",
    "FLOAT", "BINFLOAT", "STRING", "BINSTRING", "SHORT_BINSTRING", "BINBYTES", "SHORT_BINBYTES",
    "BINBYTES8", "UNICODE", "BINUNICODE", "SHORT_BINUNICODE", "BINUNICODE8",
    "EMPTY_LIST", "APPEND", "APPENDS", "LIST", "EMPTY_TUPLE", "TUPLE", "TUPLE1", "TUPLE2", "TUPLE3",
    "EMPTY_DICT", "DICT", "SETITEM", "SETITEMS", "EMPTY_SET", "ADDITEMS", "FROZENSET",
}


class _NoClasses(pickle.Unpickler):
    def find_class(self, module, name):
        raise pickle.UnpicklingError(f"refused {module}.{name}")

    def persistent_load(self, pid):
        raise pickle.UnpicklingError("refused persistent id")


def safe_loads(blob: bytes):
    """Unpickle plain data only (numbers, strings, lists, tuples, dicts, sets). Raises ValueError."""
    try:
        for op, _arg, _pos in pickletools.genops(blob):
            if op.name not in SAFE_OPS:
                raise ValueError(f"pickle uses {op.name}")
        return _NoClasses(io.BytesIO(blob)).load()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"unreadable pickle: {exc}") from None


def summarise(data: bytes, defs: Defs, packets) -> dict:
    """The battle from Jack's side. `packets` is `stream.packets` (passed in to keep this testable).

    Returns {"outcome": "win"|"loss"|"draw"|None, "survived": bool|None, "damage": int|None,
    "kills": int, "spotting": int|None, "finished": bool}. None means "not in this replay".
    """
    try:
        avatar_ent = defs.entities["Avatar"]
        vehicle_ent = defs.entities["Vehicle"]
    except KeyError:
        raise DefsError("the definitions have no Avatar or Vehicle") from None
    entities: dict[int, dict] = {}
    avatar = None
    me = team = None
    alive = None
    winner = None
    kills = 0
    sunk = False
    stats: dict = {}
    for ptype, _clock, body in packets(data):
        if ptype in (BASE_PLAYER_CREATE, CELL_PLAYER_CREATE) and len(body) >= 4:
            avatar = struct.unpack_from("<I", body, 0)[0]
            entities[avatar] = avatar_ent
        elif ptype == ENTITY_CREATE and len(body) >= STATE_OFFSET + 4:
            eid, index = struct.unpack_from("<iH", body, 0)
            ent = defs.by_index.get(index)
            if ent is None:
                continue
            entities[eid] = ent
            if ent is vehicle_ent and me is None and avatar is not None:
                state = _create_state(ent, body)
                if state.get("owner") == avatar:
                    me, team, alive = eid, state.get("teamId"), state.get("isAlive")
        elif ptype == ENTITY_PROPERTY and len(body) >= 12:
            eid, index, size = struct.unpack_from("<III", body, 0)
            ent = entities.get(eid)
            if ent is None or index >= len(ent["props_client"]):
                continue
            prop = ent["props_client"][index]
            if prop["name"] == "battleResult" and ent["name"] == "BattleLogic":
                value = _value(prop, body[12:12 + size])
                if isinstance(value, dict) and isinstance(value.get("winnerTeamId"), int):
                    winner = value["winnerTeamId"]
            elif prop["name"] == "isAlive" and eid == me:
                value = _value(prop, body[12:12 + size])
                if value is not None:
                    alive = value
        elif ptype == ENTITY_METHOD and len(body) >= 12:
            eid, index, size = struct.unpack_from("<III", body, 0)
            if entities.get(eid) is not avatar_ent or index >= len(avatar_ent["methods"]):
                continue
            method = avatar_ent["methods"][index]
            if method["name"] == "receiveVehicleDeath":
                try:
                    victim, killer, _reason = decode_args(method, body[12:12 + size])
                except Exception:
                    continue
                if me is not None and killer == me and victim != me:
                    kills += 1
                if me is not None and victim == me:
                    sunk = True
            elif method["name"] == "receiveDamageStat":
                _merge_stat(stats, method, body[12:12 + size])
    damage, spotting = _damage(stats)
    if winner is None or team is None:
        outcome = None
    elif winner < 0:
        outcome = "draw"
    else:
        outcome = "win" if winner == team else "loss"
    if me is None:
        survived = None
    else:
        survived = not sunk and alive not in (0, False)
    return {"outcome": outcome, "survived": survived, "damage": damage, "kills": kills,
            "spotting": spotting, "finished": winner is not None}


def _create_state(ent: dict, body: bytes) -> dict:
    """The properties in an EntityCreate, as far as they decode (later ones can change per patch)."""
    (size,) = struct.unpack_from("<I", body, STATE_OFFSET)
    s = io.BytesIO(body[STATE_OFFSET + 4:STATE_OFFSET + 4 + size])
    out = {}
    try:
        for _ in range(s.read(1)[0]):
            prop = ent["props_client"][s.read(1)[0]]
            out[prop["name"]] = prop["type"].read(s)
    except Exception:
        pass
    return out


def _value(prop: dict, payload: bytes):
    try:
        return prop["type"].read(io.BytesIO(payload))
    except Exception:
        return None


def _merge_stat(stats: dict, method: dict, payload: bytes) -> None:
    try:
        (blob,) = decode_args(method, payload)
        table = safe_loads(blob)
    except Exception:
        return
    if not isinstance(table, dict):
        return
    for key, value in table.items():
        if (isinstance(key, tuple) and len(key) == 2 and isinstance(value, (list, tuple))
                and len(value) == 2 and isinstance(value[1], (int, float))):
            stats[key] = value[1]


def _damage(stats: dict) -> tuple[int | None, int | None]:
    if not stats:
        return None, None
    dealt = sum(v for (_w, cat), v in stats.items() if cat == DEALT)
    spotting = sum(v for (_w, cat), v in stats.items() if cat == SPOTTING)
    return round(dealt), round(spotting)
