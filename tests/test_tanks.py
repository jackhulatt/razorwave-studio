"""World of Tanks battles (T2): the replay reader, the watcher, and results reaching the right battle.
Synthetic files only: no real replays, no real names."""

from __future__ import annotations

import json
import os
import struct
from datetime import datetime

import pytest

from live.archive import archived
from live.tanks.replay import MAGIC, OWN_NAME, TANK_MARK, TankReplayError, read_replay, tank_in_opening
from live.tanks.stats import TankStats
from live.tanks.vehicles import Vehicles, tag_name
from live.tanks.watcher import AFTER_LEAVING, PENDING, STALLED, TanksThread, TanksWatcher
from tests.test_live import FakeObsSwitcher, drive, make_app, play, profile  # noqa: F401 - fixtures

T0 = datetime(2026, 12, 24, 20, 0, 0).timestamp()
LIST = {"65617": {"tank_id": 65617, "name": "FV4602 Victorious", "tier": 10, "type": "heavyTank",
                  "nation": "uk", "tag": "GB159_FV4602_Victorious", "is_premium": False, "next_tanks": None},
        "1393": {"tank_id": 1393, "name": "Škoda T 25", "tier": 6, "type": "mediumTank", "nation": "czech",
                 "tag": "Cz08_T_25", "is_premium": False,
                 "next_tanks": {"4977": 50750, "1649": 57950}},
        "289": {"tank_id": 289, "name": "M3 Stuart", "tier": 3, "type": "lightTank", "nation": "usa",
                "tag": "A03_M3_Stuart", "is_premium": True, "next_tanks": None},
        "4977": {"tank_id": 4977, "name": "Škoda T 17", "tier": 7, "type": "mediumTank", "nation": "czech",
                 "tag": "Cz20_T_17", "is_premium": False, "next_tanks": {"1649": 90000}},
        "1649": {"tank_id": 1649, "name": "Konštrukta", "tier": 8, "type": "mediumTank", "nation": "czech",
                 "tag": "Cz21_K", "is_premium": False, "next_tanks": {"5000": 1, "4977": 2}},
        "5000": {"tank_id": 5000, "name": "End", "tier": 10, "type": "mediumTank", "nation": "czech",
                 "tag": "Cz99_End", "is_premium": False, "next_tanks": {}}}
VEHICLE = {65617: "uk-GB159_FV4602_Victorious", 1393: "czech-Cz08_T_25", 289: "usa-A03_M3_Stuart",
           4977: "czech-Cz20_T_17", 1649: "czech-Cz21_K", 5000: "czech-Cz99_End"}


def opening(tank: int, name=b"SomeoneSecret") -> bytes:
    def record(who, tank_id):
        return (bytes([len(who)]) + who + b"\x07" * 120 + TANK_MARK + struct.pack("<I", tank_id)
                + b"\x09" * 150)
    head = b"\x01" * OWN_NAME + bytes([len(name)]) + name + b"\x02" * 2000
    others = record(b"AnotherPlayer", 999), record(b"ThirdPlayer", 888)
    return head + others[0] + record(name, tank) + others[1] + b"\x03" * 3000


def replay(at: float, tank=65617, *, results=True, battle_type=1, map_="128_last_frontier_v", shown="Outpost",
           winner=1, **mine) -> bytes:
    head = {"dateTime": datetime.fromtimestamp(at).strftime("%d.%m.%Y %H:%M:%S"), "mapName": map_,
            "mapDisplayName": shown, "playerVehicle": VEHICLE[tank], "battleType": battle_type,
            "playerName": "SomeoneSecret", "playerID": 42}
    own = {"typeCompDescr": tank, "team": 1, "deathReason": -1, "damageDealt": 3058, "kills": 0,
           "damageAssistedRadio": 40, "damageAssistedTrack": 15, "damageAssistedStun": 0,
           "damageBlockedByArmor": 1530, "spotted": 1, "originalXP": 410, "xp": 6232, "freeXP": 95,
           "markOfMastery": 0, "percentFromTotalTeamDamage": 21.6, **mine}
    end = [{"common": {"winnerTeam": winner}, "personal": {"avatar": {}, str(tank): own}}, {}, {}]
    blocks = [json.dumps(b).encode() for b in ([head, end] if results else [head])]
    body = b"".join(struct.pack("<I", len(b)) + b for b in blocks)
    return struct.pack("<II", MAGIC, len(blocks)) + body + b"x"


class Game:
    """A pretend World of Tanks folder with its own clock."""

    def __init__(self, root):
        self.root, self.now = root, T0
        (root / "replays").mkdir(parents=True)
        self.log = root / "game.log"
        self.log.write_bytes(b"")
        self.temp = root / "replays" / "temp.wotreplay"
        self.temp.write_bytes(b"")

    def line(self, text, script="[Avatar] "):
        stamp = datetime.fromtimestamp(self.now).strftime("%Y-%m-%d %H:%M:%S")
        with open(self.log, "ab") as fh:
            fh.write(f"[{stamp}.123] [INFO] [Main] [SCRIPT] {script}{text}\r\n".encode())

    def space(self, name):
        self.line(f"Loading space: spaces/{name}", "[scripts/client/game.py, 415] [SPACE] ")

    def enter(self, map_="128_last_frontier_v"):
        self.line("client Avatar.init")
        self.space(map_)
        self.temp.write_bytes(b"")

    def leave(self):
        self.line("Avatar.leaveArena")
        self.temp.write_bytes(b"")
        self.space("h41_newyear_2027")

    def record(self, tank=65617):
        old = self.temp.read_bytes()
        self.temp.write_bytes(old + (b"more" if old else opening(tank)))

    def save(self, name, data):
        path = self.root / "replays" / name
        path.write_bytes(data)
        os.utime(path, (self.now, self.now))


@pytest.fixture
def game(tmp_path):
    return Game(tmp_path / "World_of_Tanks_ASIA")


@pytest.fixture
def watcher(game):
    w = TanksWatcher(game.root, clock=lambda: game.now)
    w.poll()
    return w


def poll(game, watcher, times=1, grow=None):
    out = []
    for _ in range(times):
        game.now += 1
        if grow:
            game.record(grow)
        out += watcher.poll()
    return out


def kinds(events):
    return [k for k, _ in events]


# ---- replays ------------------------------------------------------------------------------------

def test_results_are_jacks_own_and_no_names_come_out(tmp_path):
    f = tmp_path / "a.wotreplay"
    f.write_bytes(replay(T0, kills=2, markOfMastery=4, deathReason=3))
    h = read_replay(f)
    assert h["results"] == {"outcome": "win", "survived": False, "damage": 3058, "kills": 2, "assistance": 55,
                            "blocked": 1530, "spotted": 1, "xp": 410, "xp_total": 6232, "xp_bonus": 0,
                            "mastery": 4, "team_share": 22}
    assert (h["tank_id"], h["map"], h["at"], h["random"]) == (65617, "Outpost", T0, True)
    assert "Secret" not in json.dumps(h)
    for winner, outcome in ((2, "loss"), (0, "draw")):
        f.write_bytes(replay(T0, winner=winner))
        assert read_replay(f)["results"]["outcome"] == outcome
    f.write_bytes(replay(T0, results=False))
    assert read_replay(f)["results"] is None


def test_broken_replays_are_an_error_not_a_crash(tmp_path):
    f = tmp_path / "a.wotreplay"
    good = replay(T0)
    for bad in (b"", b"1234", b"\0" * 40, good[:60], good[:len(good) // 2 + 200],
                good.replace(b"personal", b"persona1")):
        f.write_bytes(bad)
        with pytest.raises(TankReplayError):
            read_replay(f)


def test_the_tank_is_the_one_after_jacks_name():
    data = opening(1393)
    assert tank_in_opening(data) == 1393
    assert tank_in_opening(data[:2200]) is None and tank_in_opening(b"") is None
    assert tank_in_opening(data + opening(289)[OWN_NAME + 500:]) is None        # two answers: neither


# ---- the watcher ----------------------------------------------------------------------------------

def test_a_battle_from_start_to_results(game, watcher):
    poll(game, watcher)
    game.enter()
    started = game.now
    assert poll(game, watcher) == []                 # nothing recorded yet
    events = poll(game, watcher, 3, grow=65617)
    assert events[0] == ("start", {"at": started, "map_code": "128_last_frontier_v", "tank_id": None})
    assert events[1][0] == "info" and events[1][1]["tank_id"] == 65617 and len(events) == 2
    game.leave()
    assert kinds(poll(game, watcher)) == ["end"]
    game.save("a.wotreplay", replay(started + 10))
    events = poll(game, watcher, 3)
    assert kinds(events) == ["result"] and events[0][1]["replay_file"] == "a.wotreplay"


def test_watching_a_replay_is_not_a_battle(game, watcher):
    game.enter()                                     # the log says so, but nothing is recorded
    assert poll(game, watcher, int(PENDING) + 5) == []
    game.leave()
    assert poll(game, watcher, 3) == []


def test_without_the_log_the_growing_file_starts_and_ends_it(game, watcher):
    game.log.unlink()
    assert kinds(poll(game, watcher, 6, grow=1393)) == ["start", "info"]
    assert not watcher.log_ok
    game.temp.write_bytes(b"")
    assert kinds(poll(game, watcher, 4)) == ["end"]


def test_a_crash_ends_the_battle_and_leftovers_do_not_start_one(game, watcher):
    game.enter()
    poll(game, watcher, 2, grow=65617)
    assert kinds(poll(game, watcher, int(STALLED) + 3)) == ["end"]
    game.leave()
    poll(game, watcher)
    assert poll(game, watcher, int(AFTER_LEAVING) - 3, grow=65617) == []


def test_the_app_can_start_during_a_battle_and_reads_a_new_log(game):
    game.enter()
    started = game.now
    game.record()
    w = TanksWatcher(game.root, clock=lambda: game.now)
    events = poll(game, w, 3, grow=65617)
    assert kinds(events)[0] == "start" and events[0][1]["at"] == started
    game.leave()
    poll(game, w)
    game.log.write_bytes(b"")                        # the game was restarted
    poll(game, w)
    game.enter("08_ruinberg")
    assert poll(game, w, 2, grow=289)[0][1]["map_code"] == "08_ruinberg"


def test_old_replays_are_left_alone_and_added_results_are_noticed(game):
    game.save("old.wotreplay", replay(T0 - 90000))
    os.utime(game.root / "replays" / "old.wotreplay", (T0 - 80000, T0 - 80000))
    w = TanksWatcher(game.root, clock=lambda: game.now)
    assert poll(game, w, 3) == []
    game.save("a.wotreplay", replay(T0, results=False))
    assert kinds(poll(game, w, 3)) == ["saved"]
    game.save("a.wotreplay", replay(T0))
    assert kinds(poll(game, w, 3)) == ["result"]
    game.save("bad.wotreplay", b"not a replay")
    assert kinds(poll(game, w, 10)) == ["unreadable"]


def test_the_thread_reports_a_missing_folder(tmp_path, game):
    cfg = {"enabled": True, "folder": str(tmp_path / "nowhere")}
    t = TanksThread(lambda: cfg, lambda *a: None, Vehicles(tmp_path / "v.json"), find=lambda: None)
    t.tick()
    assert t.status["state"] == "missing"
    cfg["folder"] = str(game.root)
    t.tick()
    assert t.status["state"] == "watching"
    cfg["enabled"] = False
    t.tick()
    assert t.status["state"] == "off" and t.watcher is None


# ---- tank names -----------------------------------------------------------------------------------

def test_the_tank_list_is_kept_and_survives_being_offline(tmp_path):
    def offline():
        raise OSError("no network")
    path = tmp_path / "v.json"
    assert "Couldn't update" in Vehicles(path, offline).load()
    assert Vehicles(path, lambda: LIST).load() is None
    v = Vehicles(path, offline)
    assert v.load() is None and v.card(65617) == {
        "ship_id": 65617, "name": "FV4602 Victorious", "tier": 10, "tier_roman": "X", "class_short": "HT",
        "nation_label": "UK"}
    os.utime(path, (1, 1))                           # old and offline: still used
    assert v.load() and v.card(tag="Cz08_T_25")["name"] == "Škoda T 25"
    assert v.card(5, "X12_New_Tank") == {"ship_id": 5, "name": "New Tank"} and v.card(5) is None
    assert tag_name("GB159_FV4602_Victorious") == "FV4602 Victorious"


# ---- in the app -----------------------------------------------------------------------------------

class Night:
    """The app, the pretend game and the watcher between them."""

    def __init__(self, app, game):
        self.app, self.game = app, game
        self.w = TanksWatcher(game.root, clock=lambda: game.now)
        for s in app.sessions.values():
            s.clock = lambda: game.now
            s.now = lambda: datetime.fromtimestamp(game.now).astimezone()
            s.freshen()                              # the game started on this clock, not the real one
        self.w.poll()

    def run(self, seconds=1, grow=None):
        for kind, data in poll(self.game, self.w, seconds, grow):
            self.app.calls.put((f"tank_{kind}", data))
        self.app.step()

    def battle(self, tank=65617, map_="128_last_frontier_v"):
        """Enter and play a while. Returns when the replay will say it started."""
        self.game.enter(map_)
        at = self.game.now + 10
        self.run(20, grow=tank)
        return at

    def leave(self):
        self.game.leave()
        self.run(2)

    @property
    def rows(self):
        return self.app.sessions["wot"].battles


@pytest.fixture
def night(make_app, game):  # noqa: F811
    app = make_app()
    app.obs = FakeObsSwitcher()
    app.vehicles._use(LIST)
    drive(app, "settings", {"tanks": {"folder": str(game.root / "replays")}})
    assert app.settings["tanks"]["folder"] == str(game.root)
    drive(app, "title", {"title": "wot"})
    return Night(app, game)


def test_a_full_battle_needs_no_key_press(night):
    night.game.save("before.wotreplay", replay(T0 - 5000))           # the app learns the map's name from it
    at = night.battle()
    current = night.app.state()["current"]
    assert current["ship"]["name"] == "FV4602 Victorious" and current["map"] == "Outpost"
    night.leave()
    assert night.app.state()["phase"] == "result"
    night.game.save("a.wotreplay", replay(at, markOfMastery=1))
    night.run(3)
    state = night.app.state()
    b = state["battles"][0]
    assert state["phase"] == "intermission" and state["summary"]["wins"] == 1
    assert (b["outcome"], b["survived"], b["battle_type"]) == ("win", True, "Random")
    assert (b["replay"]["blocked"], b["replay"]["mastery"]) == (1530, 1)
    drive(night.app, "end_game")
    assert archived(night.app.store.history()[0])    # still fits the analytics format


def test_leaving_early_puts_both_results_on_their_own_rows(night):
    first = night.battle(65617)
    night.leave()
    night.game.save("first.wotreplay", replay(first, results=False))
    night.run(3)
    assert "Left early" in night.app.state()["tanks"]["note"]
    night.run(60)
    second = night.battle(1393, "08_ruinberg")
    assert [b["outcome"] for b in night.rows] == [None]              # the forgotten form saved itself
    night.leave()
    night.game.save("second.wotreplay", replay(second, 1393, winner=2, damageDealt=700))
    night.run(3)
    night.game.save("first.wotreplay", replay(first))
    night.run(3)
    assert [(b["ship"]["name"], b["outcome"], b["replay"]["damage"]) for b in night.rows] == [
        ("FV4602 Victorious", "win", 3058), ("Škoda T 25", "loss", 700)]


def test_the_same_tank_twice_still_matches_by_time(night):
    first = night.battle()
    night.leave()
    second = night.battle()
    night.leave()
    night.game.save("2.wotreplay", replay(second, damageDealt=2))
    night.run(3)
    night.game.save("1.wotreplay", replay(first, damageDealt=1))
    night.run(3)
    assert [b["replay"]["damage"] for b in night.rows] == [1, 2]


def test_a_result_arriving_during_the_next_battle(night):
    first = night.battle()
    night.leave()
    night.battle(1393)
    night.game.save("1.wotreplay", replay(first))
    night.run(3, grow=1393)
    state = night.app.state()
    assert night.rows[0]["outcome"] == "win"
    assert state["phase"] == "battle" and state["current"]["outcome"] is None
    assert "replay" not in state["current"]


def test_hotkeys_work_with_and_without_the_log(night):
    drive(night.app, "battle_start")                 # a moment before the log says so
    at = night.battle()
    assert night.rows == [] and night.app.state()["current"]["ship"]["name"] == "FV4602 Victorious"
    drive(night.app, "battle_end")
    night.leave()
    night.game.save("a.wotreplay", replay(at))
    night.run(3)
    assert len(night.rows) == 1 and night.rows[0]["outcome"] == "win"
    night.game.now += 300
    drive(night.app, "battle_start")                 # the watcher sees nothing at all this time
    at = night.game.now + 12
    night.game.now += 200
    drive(night.app, "battle_end")
    drive(night.app, "result", {"outcome": "loss", "ship_name": "My tank"})
    night.game.save("b.wotreplay", replay(at, 1393))
    night.run(3)
    b = night.rows[1]
    assert b["outcome"] == "loss" and b["ship"] == {"name": "My tank"}         # Jack's word stands
    assert b["replay"]["outcome"] == "win"


def test_results_that_belong_to_no_battle_here_are_ignored(night):
    at = night.battle()
    drive(night.app, "battle_cancel")
    night.run(5, grow=65617)
    assert night.app.state()["phase"] == "intermission"              # it stays cancelled
    night.leave()
    night.game.save("a.wotreplay", replay(at))
    night.run(3)
    assert night.rows == []


def test_only_random_battles_count(night):
    at = night.battle()
    night.leave()
    night.game.save("a.wotreplay", replay(at, battle_type=2))
    night.run(3)
    state = night.app.state()
    assert state["phase"] == "intermission" and night.rows == [] and "Only random" in state["tanks"]["note"]


def test_a_late_result_reaches_a_finished_or_replaced_game(night):
    for n, finish in enumerate(("end_game", "new_game")):
        at = night.battle()
        night.leave()
        drive(night.app, "result", {})
        drive(night.app, finish)
        assert night.app.store.history()[0]["battles"][0]["outcome"] is None
        night.game.save(f"{n}.wotreplay", replay(at))
        night.run(3)
        saved = night.app.store.history()[0]
        assert saved["battles"][0]["outcome"] == "win" and saved["summary"]["wins"] == 1
        if finish == "end_game":
            night.game.now += 60
            drive(night.app, "new_game")
    assert night.rows == []


def test_going_to_warships_does_not_wait_for_a_late_result(night):
    at = night.battle()
    drive(night.app, "title", {"title": "wows"})
    night.run()
    assert night.app.title_id == "wot"               # still in the battle
    night.leave()
    night.run()
    assert night.app.title_id == "wows"
    night.game.save("a.wotreplay", replay(at))
    night.run(3)
    assert night.rows[0]["outcome"] == "win" and night.app.sessions["wows"].battles == []
    night.battle()                                   # Tanks played while the app is on Warships
    assert len(night.rows) == 1 and night.app.state()["phase"] == "intermission"
    assert "not counted" in night.app.state()["tanks"]["note"]


def test_a_battle_that_ended_while_the_app_was_closed(night):
    at = night.battle()
    night.game.leave()
    night.game.save("a.wotreplay", replay(at))
    night.w = TanksWatcher(night.game.root, clock=lambda: night.game.now)
    night.run(4)
    assert night.app.state()["phase"] == "intermission" and night.rows[0]["outcome"] == "win"


def test_read_again(night):
    at = night.battle()
    night.leave()
    night.game.save("a.wotreplay", replay(at))
    night.run(3)
    night.rows[0]["replay"] = None
    drive(night.app, "replay_reread", {"n": 1})
    assert night.rows[0]["replay"]["damage"] == 3058
    night.rows[0]["replay_file"] = "../a.wotreplay"
    with pytest.raises(ValueError):
        drive(night.app, "replay_reread", {"n": 1})


def test_most_played_maps_and_classes(night):
    now = datetime.now().timestamp()
    folder = night.game.root / "replays"
    for i, tank in enumerate((65617, 65617, 1393)):
        (folder / f"{i}.wotreplay").write_bytes(replay(now - 60 * (i + 1), tank))
    (folder / "replay_last_battle.wotreplay").write_bytes(replay(now - 60))           # the same battle again
    (folder / "other.wotreplay").write_bytes(replay(now - 600, battle_type=2))
    (folder / "bad.wotreplay").write_bytes(b"nope")
    s = TankStats().summary(night.game.root, night.app.vehicles, datetime.now())
    assert s["total"] == 3
    if s["periods"]:                                 # not just after midnight on a Monday
        assert s["periods"][0]["top"][0] == {"name": "FV4602 Victorious", "battles": 2}
    if s["classes"]:
        assert s["classes"] == {"MT": 1, "HT": 2} and s["maps"] == [{"name": "Outpost", "battles": 3}]
    night.app._replay_stats_at = float("-inf")
    assert night.app.state()["replay_stats"]["total"] == 3


def test_tanks_settings_are_checked(night):
    for bad in ({"tanks": 1}, {"tanks": {"x": 1}}, {"tanks": {"folder": "a\nb"}}):
        with pytest.raises(ValueError):
            drive(night.app, "settings", bad)
