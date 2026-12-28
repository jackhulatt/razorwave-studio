"""Razorwave XP: a World of Tanks mod that writes down the XP on Jack's own tanks for the Live app.

It listens for the game saying that the account data is up to date or another tank was picked, copies four
things (the XP on each tank, what's been researched, the account number, and the equipment and crew skills on
each tank picked since the game started), and saves them in `mods/configs/razorwave_xp.json`.
That is all: it changes nothing, sends nothing anywhere, shows nothing, and does nothing during a battle.

This file runs inside the game, on Python 2.7. Build it with `build.py`. If anything here goes wrong, the game
carries on without it, and the app goes back to the game's log and the replays.
"""

import json
import os
import time

import BigWorld
from helpers import dependency
from PlayerEvents import g_playerEvents
from skeletons.gui.shared import IItemsCache

VERSION = "1.1.0"
FORMAT = 1
FOLDER = os.path.join("mods", "configs")      # the game runs from its own folder
PATH = os.path.join(FOLDER, "razorwave_xp.json")
AGAIN = 60.0                                  # nothing new: still say so, but at most this often

_last = {"data": None, "at": 0.0, "problem": None, "build_problem": None}
_builds = {}                                  # tank -> its build, for tanks picked since the game started


def _say(text):
    print("[razorwave_xp] " + text)           # goes to the game's log


def _current():
    """The tank picked in the garage. Imported here, so a change in the game can't cost him the XP."""
    from CurrentVehicle import g_currentVehicle
    return g_currentVehicle


def _note_build():
    """The names of what's on the picked tank: equipment, and crew skills with the most shared ones first."""
    try:
        tank = _current().item
        if tank is None:
            return
        equipment = [device.userName for device in tank.optDevices.installed.getItems()]
        skills, count = [], {}
        for _slot, man in tank.crew:
            for skill in (man.skills if man is not None else ()):
                if skill.userName not in count:
                    skills.append(skill.userName)
                count[skill.userName] = count.get(skill.userName, 0) + 1
        skills.sort(key=lambda name: -count[name])                   # keeps the crew's order otherwise
        _builds[str(int(tank.intCD))] = {"equipment": equipment, "skills": skills}
        _last["build_problem"] = None
    except Exception as exc:                  # the XP is still saved
        if _last["build_problem"] != type(exc).__name__:
            _last["build_problem"] = type(exc).__name__
            _say("couldn't read the build: " + type(exc).__name__)


def _read():
    """The account's numbers, or None when they aren't complete or he isn't in the garage."""
    account = getattr(BigWorld.player(), "databaseID", None)      # only the garage's player has one
    cache = dependency.instance(IItemsCache)
    if not account or not cache.isSynced():
        return None
    stats = cache.items.stats
    xp = stats.getCacheValue("vehTypeXP", None)
    unlocks = stats.getCacheValue("unlocks", None)
    if xp is None or not unlocks:             # every account has something researched
        return None
    _note_build()
    return {"account": int(account), "builds": dict(_builds),
            "xp": dict((str(int(k)), int(v or 0)) for k, v in xp.items()),
            "unlocks": sorted(int(i) for i in unlocks)}


def _save(data, now):
    if not os.path.isdir(FOLDER):
        os.makedirs(FOLDER)
    part = PATH + ".part"
    with open(part, "w") as fh:
        fh.write(json.dumps(dict(data, format=FORMAT, version=VERSION, at=now)))
    if os.path.exists(PATH):                  # Python 2 can't rename over a file on Windows
        os.remove(PATH)
    os.rename(part, PATH)


def _update(*_args, **_kwargs):
    try:
        data, now = _read(), time.time()
        if data is None or (data == _last["data"] and 0 <= now - _last["at"] < AGAIN):
            return
        _save(data, now)
        if _last["data"] is None:
            _say("writing the XP on " + str(len(data["xp"])) + " tanks")
        _last.update(data=data, at=now, problem=None)
    except Exception as exc:                  # never the game's problem
        if _last["problem"] != type(exc).__name__:
            _last["problem"] = type(exc).__name__
            _say("couldn't write the XP: " + type(exc).__name__)


def _garage(*_args, **_kwargs):
    """He's in the garage, so the game's services exist. Adding the same listener twice does nothing."""
    try:
        cache = dependency.instance(IItemsCache)
        cache.onSyncCompleted += _update
    except Exception as exc:
        _say("couldn't start: " + type(exc).__name__)
        return
    try:
        _current().onChanged += _update       # another tank picked: the account data stays the same
    except Exception as exc:
        _say("couldn't follow the picked tank: " + type(exc).__name__)
    _update()


def init():
    g_playerEvents.onAccountShowGUI += _garage
    _say("version " + VERSION + " loaded")


def fini():
    try:
        g_playerEvents.onAccountShowGUI -= _garage
        cache = dependency.instance(IItemsCache)
        cache.onSyncCompleted -= _update
        _current().onChanged -= _update
    except Exception:                         # the game is closing
        pass
