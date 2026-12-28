"""Results from a finished replay (M1b step 2): definitions, decryption, the packet walk, the safe
pickle reader, and the app filling the result form. Synthetic definitions and packets only: no real
replays, no real names."""

from __future__ import annotations

import json
import pickle
import struct
import time
import zlib
from pathlib import Path

import pytest
from cryptography.hazmat.decrepit.ciphers.algorithms import Blowfish
from cryptography.hazmat.primitives.ciphers import Cipher, modes

from live.replays.defs import Defs, DefsError
from live.replays.header import REPLAY_MAGIC, HeaderError
from live.replays.reader import ReadError, read_here
from live.replays.results import safe_loads, summarise
from live.replays.stream import KEY, decrypt, packets, read_replay
from tests.test_live import drive, make_app, profile  # noqa: F401  (fixtures)
from tests.test_replays import header

AVATAR, ME, ENEMY, LOGIC = 500, 10, 20, 30

DEFS = {
    "entities.xml": ("<root><ClientServerEntities><Avatar/><Vehicle/><BattleLogic/>"
                     "</ClientServerEntities></root>"),
    "entity_defs/alias.xml": "<root><SHIP_ID>INT32</SHIP_ID></root>",
    "entity_defs/Avatar.def": """<root><Properties>
        <teamId><Type>INT8</Type><Flags>OWN_CLIENT</Flags></teamId>
        <privateVehicleState><Type>FIXED_DICT<Properties>
          <buffs><Type>UINT8</Type></buffs>
          <rageMode><Type>UINT8</Type></rageMode>
          <ribbons><Type>ARRAY<of>FIXED_DICT<Properties>
            <ribbonId><Type>INT8</Type></ribbonId><count><Type>UINT16</Type></count>
          </Properties></of><AllowNone>true</AllowNone></Type></ribbons>
        </Properties><AllowNone>true</AllowNone></Type><Flags>OWN_CLIENT</Flags></privateVehicleState>
      </Properties><ClientMethods>
        <receiveDamageStat><Arg>BLOB</Arg></receiveDamageStat>
        <receiveVehicleDeath><Arg>SHIP_ID</Arg><Arg>SHIP_ID</Arg><Arg>UINT32</Arg></receiveVehicleDeath>
      </ClientMethods></root>""",
    "entity_defs/Vehicle.def": """<root><Properties>
        <owner><Type>INT32</Type><Flags>ALL_CLIENTS</Flags></owner>
        <teamId><Type>INT8</Type><Flags>ALL_CLIENTS</Flags></teamId>
        <isAlive><Type>UINT8</Type><Flags>ALL_CLIENTS</Flags></isAlive>
        <secret><Type>UINT8</Type><Flags>CELL_PRIVATE</Flags></secret>
      </Properties></root>""",
    "entity_defs/BattleLogic.def": """<root><Properties>
        <battleResult><Type>FIXED_DICT<Properties>
          <winnerTeamId><Type>INT8</Type></winnerTeamId>
          <finishReason><Type>UINT8</Type></finishReason>
        </Properties></Type><Flags>ALL_CLIENTS</Flags></battleResult>
      </Properties></root>""",
}


@pytest.fixture
def scripts(tmp_path):
    base = tmp_path / "res" / "scripts"
    for name, text in DEFS.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text, encoding="utf-8")
    return base


@pytest.fixture
def defs(scripts):
    return Defs(scripts)


# ---- building a synthetic stream ------------------------------------------------------------------

def packet(ptype: int, body: bytes, clock: float = 1.0) -> bytes:
    return struct.pack("<IIf", len(body), ptype, clock) + body


def prop_index(defs, entity, name):
    return next(i for i, p in enumerate(defs.entities[entity]["props_client"]) if p["name"] == name)


def method_index(defs, name):
    return next(i for i, m in enumerate(defs.entities["Avatar"]["methods"]) if m["name"] == name)


def create(defs, eid, entity, props: dict) -> bytes:
    index = list(defs.entities).index(entity) + 1
    state = bytes([len(props)])
    for name, value in props.items():
        fmt = "<i" if name == "owner" else "<b"
        state += bytes([prop_index(defs, entity, name)]) + struct.pack(fmt, value)
    body = struct.pack("<iH", eid, index).ljust(38, b"\0") + struct.pack("<I", len(state)) + state
    return packet(0x05, body)


def set_prop(defs, eid, entity, name, value: bytes) -> bytes:
    return packet(0x07, struct.pack("<III", eid, prop_index(defs, entity, name), len(value)) + value)


def call(defs, name, args: bytes) -> bytes:
    return packet(0x08, struct.pack("<III", AVATAR, method_index(defs, name), len(args)) + args)


def nested(steps: list[tuple[int, int]], value: bytes, is_slice=False) -> bytes:
    """A nested property update on the Avatar: `steps` are (value, bits) pairs, most significant first."""
    bits = "".join(format(v, f"0{n}b") if n else "" for v, n in steps)
    bits += "0" * (-len(bits) % 8)
    payload = int(bits, 2).to_bytes(len(bits) // 8, "big") + value if bits else value
    return packet(0x23, struct.pack("<IBI", AVATAR, int(is_slice), len(payload)) + payload)


# privateVehicleState is the Avatar's second client property (1 bit); ribbons its third field (2 bits)
RIBBONS = [(1, 1), (1, 1), (1, 1), (2, 2)]


def ribbon(rid: int, count: int) -> bytes:
    return struct.pack("<bH", rid, count)


def blob(data: bytes) -> bytes:
    return bytes([len(data)]) + data if len(data) < 0xFF else b"\xff" + len(data).to_bytes(3, "little") + data


def damage_stat(defs, table: dict) -> bytes:
    return call(defs, "receiveDamageStat", blob(pickle.dumps(table, protocol=2)))


def death(defs, victim, killer) -> bytes:
    return call(defs, "receiveVehicleDeath", struct.pack("<iiI", victim, killer, 1))


def battle(defs, *, winner: int | None = 1, my_team=1, sunk=False) -> bytes:
    out = packet(0x00, struct.pack("<I", AVATAR))
    out += create(defs, ENEMY, "Vehicle", {"owner": 999, "teamId": 0, "isAlive": 1})
    out += create(defs, ME, "Vehicle", {"owner": AVATAR, "teamId": my_team, "isAlive": 1})
    out += create(defs, LOGIC, "BattleLogic", {})
    out += damage_stat(defs, {(1, 0): [3, 1000.4], (1, 2): [1, 500.0]})
    out += damage_stat(defs, {(1, 0): [5, 2000.6], (2, 0): [1, 300.0]})   # only what changed, as totals
    out += death(defs, ENEMY, ME)
    out += death(defs, 77, 88)                                            # someone else's kill
    if sunk:
        out += death(defs, ME, ENEMY)
    if winner is not None:
        out += set_prop(defs, LOGIC, "BattleLogic", "battleResult", struct.pack("<bB", winner, 2))
    return out


# ---- definitions ------------------------------------------------------------------------------------

def test_defs_sort_methods_and_client_props_by_size(defs):
    av = defs.entities["Avatar"]
    assert [m["name"] for m in av["methods"]] == ["receiveVehicleDeath", "receiveDamageStat"]
    names = [p["name"] for p in defs.entities["Vehicle"]["props_client"]]
    assert names == ["teamId", "isAlive", "owner"] and "secret" not in names
    assert defs.by_index[3]["name"] == "BattleLogic"


def test_missing_defs_are_a_plain_error(tmp_path):
    with pytest.raises(DefsError):
        Defs(tmp_path / "nowhere")


# ---- the packet walk --------------------------------------------------------------------------------

def test_summarise_a_won_battle(defs):
    out = summarise(battle(defs), defs, packets)
    assert out == {"outcome": "win", "survived": True, "damage": 2301, "kills": 1, "spotting": 500,
                   "potential": 0, "assists": None, "captures": None, "finished": True}


def test_potential_damage_assists_and_captures(defs):
    data = battle(defs)
    data += damage_stat(defs, {(1, 3): [4, 9000.0], (32, 3): [2, 1000.0]})
    data += nested(RIBBONS + [(0, 1), (0, 0), (0, 0)], ribbon(10, 1), is_slice=True)   # captured, at 0
    data += nested(RIBBONS + [(0, 1), (1, 1), (1, 1)], ribbon(54, 1), is_slice=True)   # assist, at 1
    data += nested(RIBBONS + [(1, 1), (1, 1), (0, 1), (1, 1)], struct.pack("<H", 2))   # assist count → 2
    data += nested(RIBBONS + [(0, 1), (2, 2), (2, 2)], ribbon(11, 3), is_slice=True)   # capture assist
    data += nested([(1, 1), (0, 1)], struct.pack("<b", 1))                               # other property
    out = summarise(data, defs, packets)
    assert out["potential"] == 10000 and out["assists"] == 2 and out["captures"] == 4


def test_ribbons_with_no_assists_are_zero_and_a_bad_update_is_skipped(defs):
    data = battle(defs) + nested(RIBBONS + [(0, 1), (0, 0), (0, 0)], ribbon(5, 1), is_slice=True)
    data += nested(RIBBONS + [(1, 1), (0, 0)], b"")                                     # value cut off
    out = summarise(data, defs, packets)
    assert out["assists"] == 0 and out["captures"] == 0


def test_summarise_loss_sunk_draw_and_left_early(defs):
    assert summarise(battle(defs, winner=0, sunk=True), defs, packets)["outcome"] == "loss"
    assert summarise(battle(defs, winner=0, sunk=True), defs, packets)["survived"] is False
    assert summarise(battle(defs, winner=-1), defs, packets)["outcome"] == "draw"
    early = summarise(battle(defs, winner=None), defs, packets)
    assert early["outcome"] is None and early["finished"] is False and early["damage"] == 2301


def test_a_cut_off_stream_still_reads_what_is_whole(defs):
    data = battle(defs)
    out = summarise(data[:-5], defs, packets)               # last packet (the result) cut short
    assert out["outcome"] is None and out["kills"] == 1


def test_no_own_ship_means_unknown(defs):
    out = summarise(packet(0x00, struct.pack("<I", AVATAR)), defs, packets)
    assert out["survived"] is None and out["damage"] is None and out["outcome"] is None


# ---- pickles never run code -------------------------------------------------------------------------

def test_safe_loads_reads_plain_data():
    assert safe_loads(pickle.dumps({(1, 0): [2, 3.5]}, protocol=2)) == {(1, 0): [2, 3.5]}


@pytest.mark.parametrize("payload", [
    pickle.dumps(print, protocol=2),                         # GLOBAL
    b"cos\nsystem\n(S'echo hi'\ntR.",                        # GLOBAL + REDUCE
    b"\x80\x02c__builtin__\neval\nq\x00.",
    b"not a pickle",
])
def test_safe_loads_refuses_anything_else(payload):
    with pytest.raises(ValueError):
        safe_loads(payload)


def test_a_hostile_damage_stat_is_skipped(defs):
    evil = call(defs, "receiveDamageStat", blob(b"cos\nsystem\n(S'echo hi'\ntR."))
    data = packet(0x00, struct.pack("<I", AVATAR)) + create(defs, ME, "Vehicle", {"owner": AVATAR}) + evil
    assert summarise(data, defs, packets)["damage"] is None


# ---- the replay file --------------------------------------------------------------------------------

def encrypt(stream: bytes) -> bytes:
    comp = zlib.compress(stream)
    comp += b"\0" * (-len(comp) % 8)
    chained, prev = bytearray(), 0
    for i in range(0, len(comp), 8):
        (v,) = struct.unpack_from("<Q", comp, i)
        chained += struct.pack("<Q", v ^ prev)
        prev = v
    return Cipher(Blowfish(KEY), modes.ECB()).encryptor().update(bytes(chained))


def write_full_replay(path, stream: bytes, h: dict | None = None) -> None:
    raw = json.dumps(h or header()).encode()
    payload = encrypt(stream)
    path.write_bytes(struct.pack("<III", REPLAY_MAGIC, 1, len(raw)) + raw
                     + struct.pack("<II", len(stream), len(payload)) + payload)


def test_decrypt_round_trip(tmp_path):
    stream = b"packets " * 1000
    assert decrypt(encrypt(stream)) == stream
    write_full_replay(tmp_path / "a.wowsreplay", stream)
    h, data = read_replay(tmp_path / "a.wowsreplay")
    assert data == stream and h["mapDisplayName"] == "54_Faroe"


def test_damaged_or_cut_replays_are_plain_errors(tmp_path):
    p = tmp_path / "a.wowsreplay"
    write_full_replay(p, b"x" * 100)
    p.write_bytes(p.read_bytes()[:-10])
    with pytest.raises(HeaderError):
        read_replay(p)
    with pytest.raises(HeaderError):
        decrypt(b"\x01" * 64)


def test_read_here_end_to_end(tmp_path, scripts, defs):
    p = tmp_path / "a.wowsreplay"
    write_full_replay(p, battle(defs, winner=0))
    out = read_here(p, str(scripts.parent))
    assert out["outcome"] == "loss" and out["kills"] == 1 and out["version"] == "15.11.0.1"
    with pytest.raises(ReadError, match="definitions"):
        read_here(p, str(tmp_path / "nowhere"))
    write_full_replay(p, b"")                                   # no own ship: wrong definitions?
    with pytest.raises(ReadError, match="your ship"):
        read_here(p, str(scripts.parent))


# ---- the app ----------------------------------------------------------------------------------------

def finish_battle(app, path="D:/replays/x.wowsreplay"):
    from live.replays.header import clean
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    app.calls.put(("replay_start", clean(header())))
    app.step()
    app.calls.put(("replay_end", {**clean(header()), "replay_file": "x.wowsreplay", "replay_path": path}))
    app.step()


def wait_for_results(app):
    import time
    for _ in range(200):
        app.step()
        st = app.state()
        if any(b and b.get("replay") for b in (st["current"], *st["battles"])) or st["replays"].get("note"):
            return
        time.sleep(0.01)


def test_app_fills_the_form_from_the_replay(make_app):  # noqa: F811
    app = make_app()
    seen = []
    app.read_results = lambda path, defs: seen.append(str(path)) or {
        "outcome": "win", "survived": False, "damage": 61234, "kills": 2, "spotting": 9000,
        "potential": 1200000, "assists": 1, "captures": 0, "finished": True, "version": "15.11.0.1"}
    finish_battle(app)
    wait_for_results(app)
    st = app.state()
    assert seen == ["D:\\replays\\x.wowsreplay"] or seen == ["D:/replays/x.wowsreplay"]
    assert st["phase"] == "intermission"                        # nothing left to ask: it saved itself
    b = st["battles"][-1]
    assert (b["outcome"], b["survived"]) == ("win", False)
    assert b["replay"] == {"outcome": "win", "survived": False, "damage": 61234, "kills": 2,
                                       "spotting": 9000, "potential": 1200000, "assists": 1, "captures": 0,
                                       "finished": True}
    drive(app, "edit_result", {"n": 1, "outcome": "loss"})      # Jack knows better
    app.session.attach_results("x.wowsreplay", {"outcome": "win", "survived": True, "damage": 5})
    b = app.state()["battles"][-1]
    assert (b["outcome"], b["survived"], b["replay"]["damage"]) == ("loss", False, 5)


def test_results_after_saving_land_on_the_saved_battle(make_app):  # noqa: F811
    app = make_app()
    finish_battle(app)
    drive(app, "result", {"outcome": "win"})
    app.session.attach_results("x.wowsreplay", {"damage": 5, "kills": 0})
    assert app.state()["battles"][-1]["replay"]["damage"] == 5
    assert app.session.attach_results("other.wowsreplay", {"damage": 5}) is None


def test_a_failed_read_leaves_the_form_empty_with_a_note(make_app):  # noqa: F811
    app = make_app()

    def broken(path, defs):
        raise ReadError("couldn't read results (game version 16.0)")
    app.read_results = broken
    app.read_wait = 0
    finish_battle(app)
    wait_for_results(app)
    st = app.state()
    assert st["phase"] == "result" and "replay" not in st["current"]
    assert "16.0" in st["replays"]["note"]


def test_a_replay_still_being_written_is_read_again(make_app):  # noqa: F811
    # Groningen, 11 Dec 2026: the first read came a second before the game finished the file
    app = make_app()
    app.read_wait = 0
    tries = []

    def flaky(path, defs):
        tries.append(path)
        if len(tries) == 1:
            raise ReadError("x.wowsreplay isn't a WoWS replay")
        return {"outcome": "win", "survived": True, "damage": 47599, "kills": 1, "spotting": 51934,
                "finished": True}
    app.read_results = flaky
    finish_battle(app)
    wait_for_results(app)
    st = app.state()
    assert len(tries) == 2 and st["battles"][-1]["replay"]["damage"] == 47599
    assert not st["replays"].get("note")


def test_read_again_finds_the_replay_and_fills_a_saved_battle(make_app, tmp_path):  # noqa: F811
    # Groningen, 11 Dec 2026: Jack saved the battle, then read its replay again from the table
    app = make_app()
    app.read_wait = 0
    (tmp_path / "15.11.0.0").mkdir()
    (tmp_path / "15.11.0.0" / "x.wowsreplay").write_bytes(b"replay")
    drive(app, "settings", {"replays": {"folder": str(tmp_path)}})

    def broken(path, defs):
        raise ReadError("x.wowsreplay isn't a WoWS replay")
    app.read_results = broken
    app.read_tries = 1
    finish_battle(app)
    wait_for_results(app)
    drive(app, "result", {"outcome": "win", "survived": True})
    assert "replay" not in app.state()["battles"][-1]

    seen = []
    app.read_results = lambda path, defs: seen.append(Path(path)) or {
        "outcome": "win", "survived": True, "damage": 47599, "kills": 1, "spotting": 51934, "finished": True}
    drive(app, "replay_reread", {"n": 1})
    assert not app.state()["replays"].get("note")
    for _ in range(200):
        app.step()
        if app.state()["battles"][-1].get("replay"):
            break
        time.sleep(0.01)
    b = app.state()["battles"][-1]
    assert seen == [tmp_path / "15.11.0.0" / "x.wowsreplay"]
    assert b["replay"]["damage"] == 47599 and b["outcome"] == "win"      # Jack's result untouched


def test_read_again_says_why_it_cant(make_app, tmp_path):  # noqa: F811
    app = make_app()
    drive(app, "settings", {"replays": {"folder": str(tmp_path)}})
    with pytest.raises(ValueError, match="no battle 3"):
        drive(app, "replay_reread", {"n": 3})
    finish_battle(app)
    with pytest.raises(ValueError, match="couldn't find x.wowsreplay"):
        drive(app, "replay_reread", {"n": 1})


def test_defs_setting_is_checked(make_app):  # noqa: F811
    app = make_app()
    drive(app, "settings", {"replays": {"defs": ' "C:\\wows-defs\\res" '}})
    assert app.settings["replays"]["defs"] == "C:\\wows-defs\\res"
    with pytest.raises(ValueError):
        drive(app, "settings", {"replays": {"defs": "a\nb"}})
