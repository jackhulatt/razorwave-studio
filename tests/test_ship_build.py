"""!build in Warships: the upgrades and captain skills from the start of a battle's file."""

from __future__ import annotations

import struct
import time
from pathlib import Path

import pytest

from chaos.chat import ChatMessage
from live.replays.build import fetch_names, named, own_build, upgrades, wait_for_build
from live.replays.defs import Defs
from live.replays.header import clean
from tests.test_live import make_app, profile  # noqa: F401  (fixtures)
from tests.test_replay_results import AVATAR, DEFS, packet, prop_index
from tests.test_replays import header

SHIP, RAMS, HELM, PAINT = 4_000_000_001, 4_100_000_001, 4_100_000_002, 4_100_000_003
VEHICLE = """<root><Properties>
    <owner><Type>INT32</Type><Flags>ALL_CLIENTS</Flags></owner>
    <shipConfig><Type>BLOB</Type><Flags>ALL_CLIENTS</Flags></shipConfig>
    <crewModifiersCompactParams><Type>FIXED_DICT<Properties>
      <paramsId><Type>UINT32</Type></paramsId>
      <learnedSkills><Type>ARRAY<of>ARRAY<of>UINT8</of></of></Type></learnedSkills>
    </Properties></Type><Flags>ALL_CLIENTS</Flags></crewModifiersCompactParams>
  </Properties></root>"""
NAMES = {"upgrades": {str(RAMS): "Main Battery Mod 3", str(HELM): "Steering Gears Mod 1"},
         "skills": {"3": {"name": "Grease the Gears", "cost": {"Cruiser": 1, "Destroyer": 1}},
                    "12": {"name": "Concealment Expert", "cost": {"Cruiser": 4, "Destroyer": 4}}}}


@pytest.fixture
def scripts(tmp_path):
    base = tmp_path / "res" / "scripts"
    for name, text in {**DEFS, "entity_defs/Vehicle.def": VEHICLE}.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text, encoding="utf-8")
    return base


def config(*slots, ship=SHIP):
    """Two modules, the empty list, then (fitted, choices) for each slot, and something after them."""
    v = [1, ship, 99, 2, 7, 8, 0, len(slots)]
    for fitted, choices in slots:
        v += [fitted, len(choices), *choices]
    return struct.pack(f"<{len(v) + 1}I", *v, 5)


def ship(defs, blob, skills=((), (), (), (12, 3), (), ()), owner=AVATAR):
    def prop(name, data):
        return bytes([prop_index(defs, "Vehicle", name)]) + data
    learned = bytes([len(skills)]) + b"".join(bytes([len(s), *s]) for s in skills)
    state = (b"\x03" + prop("owner", struct.pack("<i", owner)) + prop("shipConfig", bytes([len(blob)]) + blob)
             + prop("crewModifiersCompactParams", struct.pack("<I", 1) + learned))
    index = list(defs.entities).index("Vehicle") + 1
    head = struct.pack("<iH", 10, index).ljust(38, b"\0")
    return packet(0x05, head + struct.pack("<I", len(state)) + state)


FITTED = config((RAMS, [HELM, RAMS]), (0, [PAINT]), (HELM, [HELM]))


def opening(defs, blob=FITTED):
    theirs = ship(defs, config((PAINT, [PAINT]), ship=2), owner=999)
    return packet(0, struct.pack("<I", AVATAR)) + theirs + ship(defs, blob)


def test_the_upgrades_are_read_only_when_everything_fits():
    assert upgrades(FITTED, SHIP) == [RAMS, HELM]                    # and the empty slot is left out
    assert upgrades(config(), SHIP) == []
    assert upgrades(FITTED, 2) is None                               # another ship's
    assert upgrades(config((PAINT, [HELM, RAMS])), SHIP) is None     # not one of the choices: a new layout
    assert upgrades(config((RAMS, [RAMS] * 21)), SHIP) is None
    assert upgrades(FITTED[:-16], SHIP) is None and upgrades(b"", SHIP) is None


def test_his_own_ship_and_nobody_elses(scripts):
    defs = Defs(scripts)
    data = opening(defs)
    assert own_build(data, defs, SHIP) == {
        "upgrades": [RAMS, HELM], "skills": [[], [], [], [12, 3], [], []]}
    assert own_build(data[:-5], defs, SHIP) is None                  # still being written
    assert own_build(b"", defs, SHIP) is None


def test_waiting_for_the_game_to_write_it(tmp_path, scripts):
    data = opening(Defs(scripts))
    with pytest.raises(LookupError):
        wait_for_build(tmp_path, SHIP, scripts, seconds=0)           # no file at all
    (tmp_path / "temp.wowsreplay").write_bytes(data + b"half a packet")
    assert wait_for_build(tmp_path, SHIP, scripts, seconds=0)["upgrades"] == [RAMS, HELM]
    with pytest.raises(LookupError):                                 # the battle before is still there
        wait_for_build(tmp_path, 3, scripts, seconds=0)


def test_names_are_asked_for_once(tmp_path):
    asked, path = [], tmp_path / "names.json"
    build = {"upgrades": [RAMS, HELM], "skills": [[], [], [3], [3, 12], [], []]}

    def fetch():
        asked.append(1)
        return NAMES
    want = {"equipment": ["Main Battery Mod 3", "Steering Gears Mod 1"],
            "skills": ["Concealment Expert", "Grease the Gears"]}        # the most expensive first
    assert named(build, "DD", path, fetch) == named(build, "DD", path, fetch) == want
    assert named(build, "CA", path, fetch)["skills"] == ["Grease the Gears"]
    assert named(build, None, path, fetch)["skills"] == [] and len(asked) == 1
    new = {**build, "upgrades": [RAMS, PAINT]}                           # new in a patch: ask again
    assert named(new, "DD", path, fetch)["equipment"] == ["Main Battery Mod 3"] and len(asked) == 2

    def offline():
        raise OSError
    assert named(new, "DD", path, offline)["equipment"] == ["Main Battery Mod 3"]
    with pytest.raises(OSError):
        named(build, "DD", tmp_path / "none.json", offline)


def test_reading_wargamings_names():
    class Client:
        def paginate(self, method, **params):
            assert method == "encyclopedia/consumables" and params["type"] == "Modernization"
            yield {"5": {"consumable_id": 5, "name": "Main Battery\xa0Modification\n3"}}
            yield {"6": {"consumable_id": 6, "name": "Torpedo Lookout System"}}

        def get(self, method):
            return {"12": {"name": "Concealment Expert", "customization": {"Destroyer": {"tier": 4}}}}
    assert fetch_names(Client()) == {
        "upgrades": {"5": "Main Battery Mod 3", "6": "Torpedo Lookout System"},
        "skills": {"12": {"name": "Concealment Expert", "cost": {"Destroyer": 4}}}}


def test_build_in_chat_after_a_battle_starts(make_app, tmp_path):  # noqa: F811
    app, sent, asked = make_app(), [], []
    app.post_chat = lambda text, platform: sent.append((platform, text))
    app.engine.dry_run = False
    app.replays.watcher = type("Watcher", (), {"folder": lambda self: tmp_path})()
    build = {"equipment": [f"Upgrade number {n}" for n in range(6)],
             "skills": [f"Skill {n}" for n in range(15)]}

    def find(folder: Path, ship_id: int, kind):
        asked.append((folder, ship_id))
        return build
    app.ship_build = find

    def say(platform):
        app.chat_in(ChatMessage(platform, "1", "Ann", "!build"))
        app.step()
    say("twitch")
    assert sent == []                                                # nothing known yet: quiet
    app.calls.put(("replay_start", {**clean(header()), "ship_id": SHIP, "match_group": "pvp"}))
    app.step()
    until = time.monotonic() + 5
    while not app.builds["wows"] and time.monotonic() < until:
        time.sleep(0.01)
        app.step()
    assert asked == [(tmp_path, SHIP)]
    say("twitch")
    (platform, text), = sent
    assert platform == "twitch" and text.endswith("Skill 14.")
    assert "Upgrade number 5. Captain: Skill 0" in text
    sent.clear()
    say("youtube")                                                   # 200 characters: two messages
    assert [p for p, _ in sent] == ["youtube"] * 2 and all(len(t) <= 200 for _, t in sent)
    assert sent[0][1].endswith("Upgrade number 5") and " captain: Skill 0, " in sent[1][1]
    assert all(app.commands.is_echo("youtube", t) for _, t in sent)
    sent.clear()
    say("youtube")
    assert sent == []                                                # the usual wait
