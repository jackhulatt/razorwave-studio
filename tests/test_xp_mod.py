"""The World of Tanks mod that saves the XP and builds on Jack's tanks: its logic with a pretend
game, and, where the game is installed, the built file in the game's own Python 2.7."""

from __future__ import annotations

import json
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest

from live.tanks.grinds import read_garage
from live.tanks.mod import build
from live.tanks.watcher import find_game

ROOT = Path(__file__).resolve().parents[1]

# a pretend game, in Python that both 2.7 and 3 understand
PRETEND = '''
import sys, types
class Event(list):
    def __iadd__(self, f):
        if f not in self: self.append(f)
        return self
    def __isub__(self, f):
        if f in self: self.remove(f)
        return self
    def __call__(self, *a, **k):
        for f in self[:]: f(*a, **k)
class Thing(object):
    def __init__(self, **k): self.__dict__.update(k)
def module(name, **k):
    m = sys.modules[name] = types.ModuleType(name)
    m.__dict__.update(k)
    return m
data = {"vehTypeXP": {1393: 38470, 4977: 0}, "unlocks": set([4977, 101, 1393])}
player = Thing(databaseID=7)
synced = [True]
stats = Thing(getCacheValue=lambda key, default=None: data.get(key, default))
cache = Thing(onSyncCompleted=Event(), isSynced=lambda: synced[0], items=Thing(stats=stats))
events = Thing(onAccountShowGUI=Event())
def names(*all): return [Thing(userName=n) for n in all]
def tank(cd, equipment, *crew):
    fitted = Thing(getItems=lambda: names(*equipment))
    return Thing(intCD=cd, optDevices=Thing(installed=fitted), crew=list(enumerate(crew)))
picked = Thing(onChanged=Event(), item=tank(
    1393, ["Rammer", "Vents"], Thing(skills=names("Recon", "Repairs")), None,
    Thing(skills=names("Repairs", "Deadeye"))))
module("CurrentVehicle", g_currentVehicle=picked)
world = module("BigWorld", player=lambda: player)
module("helpers", dependency=Thing(instance=lambda cls: cache))
module("PlayerEvents", g_playerEvents=events)
module("skeletons"); module("skeletons.gui")
module("skeletons.gui.shared", IItemsCache=object)
'''


BUILD = {"equipment": ["Rammer", "Vents"], "skills": ["Repairs", "Recon", "Deadeye"]}      # most shared first


@pytest.fixture
def mod(tmp_path, monkeypatch):
    before = dict(sys.modules)
    game = {}
    exec(PRETEND, game)
    monkeypatch.chdir(tmp_path)
    m = types.ModuleType("mod_razorwave_xp")
    exec(compile(build.SOURCE.read_text(encoding="utf-8"), "mod", "exec"), m.__dict__)
    m.game, m.root, now = types.SimpleNamespace(**game), tmp_path, [1000.0]
    m.time = types.SimpleNamespace(time=lambda: now[0])
    m.now = now
    yield m
    for name in set(sys.modules) - set(before):
        if name.split(".")[0] in (
                "BigWorld", "helpers", "PlayerEvents", "skeletons", "CurrentVehicle"):
            del sys.modules[name]


def test_it_saves_the_numbers_in_the_garage_and_nothing_else(mod, capsys):
    g = mod.game
    mod.init()
    assert not (mod.root / mod.PATH).exists()
    g.events.onAccountShowGUI({})
    assert json.loads((mod.root / mod.PATH).read_text()) == {
        "format": 1, "version": mod.VERSION, "account": 7, "at": 1000.0,
        "xp": {"1393": 38470, "4977": 0}, "unlocks": [101, 1393, 4977],
        "builds": {"1393": BUILD}}
    assert read_garage(mod.root, 7) == {
        "at": 1000.0, "xp": {1393: 38470, 4977: 0}, "unlocks": [101, 1393, 4977],
        "builds": {1393: BUILD}}
    g.events.onAccountShowGUI({})                                    # back from a battle: still one listener
    assert len(g.cache.onSyncCompleted) == len(g.picked.onChanged) == 1
    assert [p.name for p in (mod.root / mod.FOLDER).iterdir()] == ["razorwave_xp.json"]
    assert capsys.readouterr().out.count("[razorwave_xp]") == 2
    mod.fini()
    assert not g.cache.onSyncCompleted and not g.picked.onChanged and not g.events.onAccountShowGUI


def test_it_writes_when_something_changed_or_now_and_then(mod):
    def at():
        return read_garage(mod.root, 7)["at"]
    mod.init()
    mod.game.events.onAccountShowGUI()
    mod.now[0] = 1010.0
    mod.game.cache.onSyncCompleted(1, {})
    assert at() == 1000.0
    mod.game.data["vehTypeXP"][1393] = 40000
    mod.game.cache.onSyncCompleted(1, {})
    assert at() == 1010.0
    mod.now[0] = 1075.0
    mod.game.cache.onSyncCompleted(1, {})
    assert at() == 1075.0


def test_it_keeps_the_build_of_every_tank_he_picks(mod, capsys):
    g = mod.game
    mod.init()
    g.events.onAccountShowGUI()
    g.picked.item = g.tank(4977, [])
    g.picked.onChanged()                                             # nothing else changed
    assert read_garage(mod.root, 7)["builds"] == {1393: BUILD, 4977: {"equipment": [], "skills": []}}
    g.picked.item = None                                             # no tank picked
    g.cache.onSyncCompleted()
    g.picked.item = g.Thing(intCD=1)                                 # a game update moved something
    g.data["vehTypeXP"][1393] = 40000
    g.cache.onSyncCompleted()
    g.cache.onSyncCompleted()
    found = read_garage(mod.root, 7)
    assert found["xp"][1393] == 40000 and set(found["builds"]) == {1393, 4977}      # the XP is still saved
    assert capsys.readouterr().out.count("couldn't read the build") == 1


def test_without_the_picked_tank_the_xp_still_works(mod, capsys):
    del sys.modules["CurrentVehicle"].g_currentVehicle
    mod.init()
    mod.game.events.onAccountShowGUI()
    found = read_garage(mod.root, 7)
    assert found["xp"][1393] == 38470 and "builds" not in found
    assert "couldn't follow the picked tank" in capsys.readouterr().out
    mod.fini()
    assert not mod.game.cache.onSyncCompleted


def test_it_never_saves_half_the_story_or_breaks_the_game(mod, capsys):
    g = mod.game
    mod.init()
    g.synced[0] = False
    g.events.onAccountShowGUI()
    g.synced[0] = True
    g.world.player = lambda: None                                    # logging in
    g.cache.onSyncCompleted()
    g.world.player = lambda: g.Thing()                               # in a battle
    g.cache.onSyncCompleted()
    g.world.player = lambda: g.player
    unlocks = g.data.pop("unlocks")
    g.cache.onSyncCompleted()
    assert not (mod.root / mod.PATH).exists()
    g.data["unlocks"] = unlocks
    mod._save = lambda *a: open("no/such/folder", "w")
    g.cache.onSyncCompleted()
    g.cache.onSyncCompleted()
    assert capsys.readouterr().out.count("couldn't write") == 1      # said once, and carried on


GAME = find_game()


@pytest.mark.skipif(not GAME or not (GAME / "win64/python27.dll").is_file(), reason="needs World of Tanks")
def test_the_built_mod_runs_in_the_games_own_python(tmp_path):
    path = build.build(GAME, tmp_path / "out")
    assert path.relative_to(tmp_path / "out").parts[:2] == ("mods", "version")
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
        assert z.namelist()[0] == "meta.xml" and build.INSIDE in z.namelist()
        code = z.read(build.INSIDE)
    (tmp_path / "mod.pyc").write_bytes(code)
    library = (GAME / "res/packages/scripts.pkg/scripts/common/Lib").as_posix()
    script = tmp_path / "run.py"
    script.write_text(f"sys_path = {library!r}\nimport sys\nsys.path[:] = [sys_path]\n{PRETEND}\n" + '''
import marshal, os
os.chdir(FOLDER)
m = types.ModuleType("mod_razorwave_xp")
exec(marshal.loads(open("mod.pyc", "rb").read()[8:]), m.__dict__)
m.init()
events.onAccountShowGUI({})
data["vehTypeXP"][1393] = 40000
cache.onSyncCompleted(1, {})       # over the file that's there
m.fini()
'''.replace("FOLDER", repr(str(tmp_path))), encoding="ascii")
    run = ("import sys; from pathlib import Path; from live.tanks.mod.build import run_python2; "
           "sys.exit(run_python2(Path(sys.argv[1]), open(sys.argv[2]).read()) and 1)")
    done = subprocess.run([sys.executable, "-c", run, str(GAME / "win64/python27.dll"), str(script)],
                          capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    found = read_garage(tmp_path, 7)
    assert found["xp"] == {1393: 40000, 4977: 0} and found["builds"] == {1393: BUILD}
