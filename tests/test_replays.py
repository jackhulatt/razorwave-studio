"""Replays folder (M1b step 1): header reading, the watcher, and the app starting and ending battles.
Synthetic headers only: no real replays, no real names."""

from __future__ import annotations

import json
import os
import struct
import time

import pytest

from live.replays.header import (
    REPLAY_MAGIC,
    HeaderError,
    map_name,
    read_arena_info,
    read_replay_header,
    vehicle_name,
)
from live.replays.watcher import (
    ARENA,
    END_GRACE,
    STALE_ARENA,
    ReplayWatcher,
    WatcherThread,
    newest_version_dir,
)
from tests.test_live import drive, make_app, profile  # noqa: F401  (fixtures)


def header(started="11.12.2026 20:00:00", ship_id=111, vehicle="PUSD510-Vampire-2", group="pvp",
           map_="54_Faroe") -> dict:
    return {"matchGroup": group, "gameType": "RandomBattle", "mapDisplayName": map_,
            "dateTime": started,
            "playerVehicle": vehicle, "playerName": "SomeoneSecret", "playerID": 42,
            "clientVersionFromExe": "15,11,0,1",
            "vehicles": [{"shipId": ship_id, "relation": 0, "id": 1, "name": "SomeoneSecret"},
                         {"shipId": 999, "relation": 2, "id": 2, "name": "AnotherPlayer"}]}


def write_replay(path, h: dict, extra: bytes = b"packets") -> None:
    raw = json.dumps(h).encode()
    path.write_bytes(struct.pack("<III", REPLAY_MAGIC, 3, len(raw)) + raw + extra)


def test_localised_maps(tmp_path):
    folder = tmp_path / "replays" / "15.11.0.0"
    folder.mkdir(parents=True)
    arena, replay = folder / ARENA, folder / "test.wowsreplay"
    key, value = b"IDS_SPACES/57_RIODEJANEIRO", b"Raider's Bay"
    # Minimal GNU MO with one original and one translation.
    mo = struct.pack("<11I", 0x950412DE, 0, 1, 28, 36, 0, 0, len(key), 44, len(value), 45 + len(key))
    for build, contents in [(9, mo + key + b"\0" + value + b"\0"), (10, b"broken")]:
        catalogue = tmp_path / "bin" / str(build) / "res/texts/en/LC_MESSAGES/global.mo"
        catalogue.parent.mkdir(parents=True)
        catalogue.write_bytes(contents)
    arena.write_text(json.dumps(header(map_="57_RioDeJaneiro")))
    write_replay(replay, dict(header(map_=""), mapName="spaces/57_RioDeJaneiro"))
    assert read_arena_info(arena)["map"] == read_replay_header(replay)["map"] == "Raider's Bay"
    write_replay(replay, header(map_="99_NewMap"))
    assert read_replay_header(replay)["map"] == "New Map"


def test_corrupt_catalogue_keeps_battle(tmp_path):
    catalogue = tmp_path / "bin/11/res/texts/en/LC_MESSAGES/global.mo"
    catalogue.parent.mkdir(parents=True)
    catalogue.write_bytes(struct.pack("<5I", 0x950412DE, 0, 1, 200, 400))
    replay = tmp_path / "replays/test.wowsreplay"
    replay.parent.mkdir()
    write_replay(replay, header())
    assert read_replay_header(replay)["map"] == "Faroe"


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "replays"
    (root / "15.6.0.0").mkdir(parents=True)
    d = root / "15.11.0.0"
    d.mkdir()
    write_replay(d / "20261210_old.wowsreplay", header(started="10.12.2026 19:00:00"))
    (d / "temp.wowsreplay").write_bytes(b"")
    return root, d


# ---- header --------------------------------------------------------------------------------------

def test_header_keeps_the_ship_and_map_but_no_names(tmp_path):
    p = tmp_path / "x.wowsreplay"
    write_replay(p, header())
    h = read_replay_header(p)
    assert h["ship_id"] == 111 and h["ship_name"] == "Vampire 2" and h["map"] == "Faroe"
    assert h["battle_type"] == "Random" and h["version"] == "15.11.0.1"
    assert "SomeoneSecret" not in json.dumps(h) and "AnotherPlayer" not in json.dumps(h)
    a = tmp_path / ARENA
    a.write_text(json.dumps(header()), encoding="utf-8")
    assert read_arena_info(a) == h                       # the same battle, whichever file


def test_header_refuses_half_written_and_foreign_files(tmp_path):
    a = tmp_path / ARENA
    a.write_text('{"matchGroup": "pvp", "veh', encoding="utf-8")
    with pytest.raises(HeaderError):
        read_arena_info(a)
    p = tmp_path / "x.wowsreplay"
    p.write_bytes(b"not a replay at all")
    with pytest.raises(HeaderError):
        read_replay_header(p)


def test_names_from_the_game_files():
    assert vehicle_name("PRSC610-Smolensk") == "Smolensk"
    assert map_name("18_NE_ice_islands") == "Ice Islands"
    assert map_name("spaces/16_OC_bees_to_honey") == "Bees to Honey"
    assert map_name("57_RioDeJaneiro") == "Rio de Janeiro"          # Jack, 11 Dec 2026


def test_follows_the_newest_version_folder(folder):
    root, d = folder
    assert newest_version_dir(root) == d


# ---- watcher -------------------------------------------------------------------------------------

def test_watcher_start_then_end_from_the_finished_replay(folder):
    root, d = folder
    w = ReplayWatcher(root)
    assert w.poll() == []                                # the old replay is never a battle
    (d / ARENA).write_text(json.dumps(header()), encoding="utf-8")
    (kind, h), = w.poll()
    assert kind == "start" and h["ship_name"] == "Vampire 2"
    assert w.poll() == []                                # same file: no second start
    os.remove(d / ARENA)
    write_replay(d / "20261211_200000_PUSD510-Vampire-2_54_Faroe.wowsreplay", header())
    assert w.poll() == []                                # wait until the size stops changing
    (kind, h), = w.poll()
    assert kind == "end" and h["replay_file"].endswith("Faroe.wowsreplay")
    assert w.poll() == []


def test_watcher_ends_without_a_replay_after_the_grace(folder):
    root, d = folder
    clock = Clock()
    w = ReplayWatcher(root, clock=clock)
    w.poll()
    (d / ARENA).write_text(json.dumps(header()), encoding="utf-8")
    assert w.poll()[0][0] == "start"
    os.remove(d / ARENA)
    assert w.poll() == []
    clock.t += END_GRACE
    (kind, h), = w.poll()
    assert kind == "end" and h["replay_file"] is None
    write_replay(d / "late.wowsreplay", header())        # the replay turns up later: only named
    w.poll()
    assert w.poll() == [("replay", {**h, "replay_file": "late.wowsreplay",
                                    "replay_path": str(d / "late.wowsreplay")})]


def test_watcher_ignores_a_stale_arena_file_at_startup(folder):
    root, d = folder
    a = d / ARENA
    a.write_text(json.dumps(header()), encoding="utf-8")
    old = time.time() - STALE_ARENA - 60
    os.utime(a, (old, old))
    assert ReplayWatcher(root).poll() == []
    fresh = d / ARENA                                    # a battle running when the app starts: picked up
    fresh.write_text(json.dumps(header(started="11.12.2026 21:00:00")), encoding="utf-8")
    assert ReplayWatcher(root).poll()[0][0] == "start"


def test_watcher_never_opens_files_for_writing(folder, monkeypatch):
    import builtins
    root, d = folder
    real_open = builtins.open
    modes = []

    def spy(file, mode="r", *a, **k):
        modes.append(mode)
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", spy)
    w = ReplayWatcher(root)
    w.poll()
    (d / ARENA).write_text(json.dumps(header()), encoding="utf-8")
    write_replay(d / "new.wowsreplay", header(started="11.12.2026 22:00:00"))
    for _ in range(3):
        w.poll()
    assert modes and all(m in ("r", "rb") for m in modes)


def test_watcher_thread_reports_a_missing_folder(tmp_path):
    t = WatcherThread(lambda: {"enabled": True, "folder": str(tmp_path / "nope")}, lambda *_: None)
    t.tick()
    assert t.status["state"] == "missing"
    t = WatcherThread(lambda: {"enabled": False, "folder": ""}, lambda *_: None)
    t.tick()
    assert t.status["state"] == "off"


# ---- the app -------------------------------------------------------------------------------------

def feed(app, kind, h):
    from live.replays.header import clean
    extra = {"replay_file": "x.wowsreplay"} if kind != "start" else {}
    app.calls.put((f"replay_{kind}", {**clean(h), **extra}))
    app.step()


def test_app_starts_and_ends_battles_from_replays(make_app):  # noqa: F811
    app = make_app()
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    feed(app, "start", header())
    st = app.state()
    assert st["phase"] == "battle" and st["current"]["ship"]["name"] == "Vampire 2"
    assert st["current"]["map"] == "Faroe" and st["current"]["battle_type"] == "Random"
    feed(app, "end", header())
    st = app.state()
    assert st["phase"] == "result" and st["current"]["replay_file"] == "x.wowsreplay"
    feed(app, "end", header())                           # a second end changes nothing
    assert app.state()["phase"] == "result"


def test_hotkey_first_then_replay_adds_to_the_same_battle(make_app):  # noqa: F811
    app = make_app()
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    drive(app, "battle_start")
    feed(app, "start", header())
    st = app.state()
    assert st["phase"] == "battle" and st["current"]["n"] == 1      # no double start
    assert st["current"]["ship"]["name"] == "Vampire 2"              # the gap is filled
    drive(app, "battle_end")
    feed(app, "end", header())
    st = app.state()
    assert st["phase"] == "result" and st["current"]["replay_file"] == "x.wowsreplay"


def test_unticked_battle_types_are_left_alone(make_app):  # noqa: F811
    app = make_app()
    drive(app, "new_game", {"mode": "freeplay", "ships": {"rule": "pick"}})
    feed(app, "start", header(group="pve"))
    st = app.state()
    assert st["phase"] == "intermission" and "Co-op" in st["replays"]["note"]
    drive(app, "settings", {"replays": {"types": ["pvp", "pve"]}})
    feed(app, "start", header(group="pve", started="11.12.2026 20:30:00"))
    assert app.state()["phase"] == "battle"


def test_replay_settings_are_checked(make_app):  # noqa: F811
    app = make_app()
    folder = ' "D:\\Games\\World_of_Warships\\replays" '
    drive(app, "settings", {"replays": {"folder": folder, "enabled": False}})
    cfg = app.settings["replays"]
    assert cfg["folder"] == "D:\\Games\\World_of_Warships\\replays" and cfg["enabled"] is False
    with pytest.raises(ValueError):
        drive(app, "settings", {"replays": {"types": ["chess"]}})
