"""The full-screen scenes with nothing being played: Starting soon, Be right back and Stream ending.

Each has its own title, lines and countdown, set on the dashboard's Screens tab and drawn by
``/screen/<name>`` (live/web/screen.html), from Jack's countdown and Twitch scenes (26 Dec 2026). The clock
lives here rather than in the page, so OBS and the dashboard always agree and a restart doesn't lose it.

A running countdown is kept as the time it ends (``end``), a stopped one as the seconds left (``left``).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta

# name → its label, its scene in settings["obs"], and what it starts with
SCREENS = {
    "starting": {"label": "Starting soon", "scene_key": "starting_scene", "title": "STARTING SOON",
                 "line": "pretend you're early.", "done": "any minute now.", "timer": True, "seconds": 600},
    "break": {"label": "Be right back", "scene_key": "break_scene", "title": "BE RIGHT BACK",
              "line": "allegedly.", "done": "any minute now.", "timer": True, "seconds": 300},
    "ending": {"label": "Stream ending", "scene_key": "ending_scene", "title": "THAT'S IT",
               "line": "thanks for watching. it can't have been easy.", "done": "", "timer": False,
               "seconds": 300},
}
SCREEN_KEYS = tuple(s["scene_key"] for s in SCREENS.values())
TEXT_MAX = {"title": 40, "line": 80, "done": 80}
LONGEST = 12 * 3600
DAY = 24 * 3600                  # "20:00" can be most of a day away
OLD = 3600                       # a countdown that ended longer ago than this is from another stream


def target(clock: str, now: float) -> float:
    """When the PC's clock next says "20:00". Up to an hour ago still counts as today: it's just late."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", clock)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Count down to a time like 20:00")
    at = datetime.fromtimestamp(now).replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
    if at.timestamp() < now - OLD:
        at += timedelta(days=1)
    return at.timestamp()


def _number(value, most: int = LONGEST) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not abs(value) <= most:
        raise ValueError(f"A countdown is {most // 3600} hours at most")
    return value


def _text(key: str, value) -> str:
    text = " ".join(str(value).split())
    if len(text) > TEXT_MAX[key]:
        raise ValueError(f"{'Title' if key == 'title' else 'Line'}: {TEXT_MAX[key]} characters at most")
    return text


class Screens:
    def __init__(self, saved: dict | None = None, now: Callable[[], float] = time.time):
        self.now = now
        self.dirty = False
        saved = saved if isinstance(saved, dict) else {}
        self.screens = {name: self._restore(name, saved.get(name)) for name in SCREENS}

    def _restore(self, name: str, saved) -> dict:
        d = SCREENS[name]
        s = {"title": d["title"], "line": d["line"], "done": d["done"], "timer": d["timer"],
             "seconds": d["seconds"], "until": "", "auto": True, "end": None, "left": d["seconds"]}
        if not isinstance(saved, dict):
            return s
        try:
            for key in TEXT_MAX:
                if key in saved:
                    s[key] = _text(key, saved[key])
            for key in ("timer", "auto"):
                s[key] = bool(saved.get(key, s[key]))
            s["seconds"] = max(1, round(_number(saved.get("seconds", s["seconds"]))))
            if saved.get("until"):
                target(str(saved["until"]), self.now())
                s["until"] = str(saved["until"])
            s["left"] = max(0, _number(saved.get("left", s["seconds"]), DAY))
            end = saved.get("end")
            if isinstance(end, (int, float)) and self.now() - OLD < end <= self.now() + DAY:
                s["end"] = end
            elif end is not None:
                s["left"] = s["seconds"]
        except ValueError:
            pass                                 # a hand-edited value: what's been read so far, then defaults
        return s

    # -- the clock ------------------------------------------------------------------------------
    def left(self, s: dict) -> float:
        return s["left"] if s["end"] is None else max(0.0, s["end"] - self.now())

    def _restart(self, s: dict) -> None:
        s["end"] = target(s["until"], self.now()) if s["until"] else self.now() + s["seconds"]

    def command(self, p: dict) -> None:
        """One dashboard button, or the page saying its OBS scene has just gone live."""
        s = self.screens.get(str(p.get("screen")))
        if s is None:
            raise ValueError(f"screen: any of {', '.join(SCREENS)}")
        action = p.get("action")
        if action == "live":
            if not (s["timer"] and s["auto"]):
                return
            self._restart(s)
        elif action == "restart":
            self._restart(s)
        elif action == "pause":
            s["left"], s["end"] = self.left(s), None
        elif action == "resume":
            if s["end"] is None:
                s["end"] = self.now() + s["left"]
        elif action == "add":
            left = min(DAY, max(0.0, self.left(s) + _number(p.get("seconds"))))
            if s["end"] is None:
                s["left"] = left
            else:
                s["end"] = self.now() + left
        elif action == "set":
            seconds = round(_number(p.get("seconds")))
            if seconds < 1:
                raise ValueError("A countdown needs at least a second")
            s["seconds"], s["until"] = seconds, ""
            self._restart(s)
        elif action == "until":
            clock = str(p.get("time") or "")
            target(clock, self.now())
            s["until"] = clock
            self._restart(s)
        elif action == "save":
            text = {key: _text(key, p[key]) for key in TEXT_MAX if key in p}
            if text.get("title") == "":
                raise ValueError("The screen needs a title")
            for key in ("timer", "auto"):
                if key in p and type(p[key]) is not bool:
                    raise ValueError("Expected an on/off setting")
            s.update(text, **{key: p[key] for key in ("timer", "auto") if key in p})
        else:
            raise ValueError("Unknown countdown button")
        self.dirty = True

    def to_dict(self) -> dict:
        return {name: dict(s) for name, s in self.screens.items()}

    def state(self) -> dict:
        """For the pages: nothing here changes as the clock runs, they count down to ``end`` themselves."""
        return {name: {**s, "label": SCREENS[name]["label"], "scene_key": SCREENS[name]["scene_key"]}
                for name, s in self.screens.items()}
