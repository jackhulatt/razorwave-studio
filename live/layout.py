"""The stream's OBS browser sources: one per overlay element, placed and sized in OBS (Jack, 10 Dec).

Each element is its own page (``/el/<name>``, live/web/elements.js) that draws only itself and fits
whatever size its source is given, so Jack arranges the stream with OBS's own tools. This module lists
the sources the app expects, where each starts on the 2560x1440 canvas, and which scene it belongs in.
"Add missing sources" on the dashboard creates any a scene lacks (``obs_plan``); it never moves one
that's already there.

Some stay whole-canvas pages for now: the chaos HUD and covers (/chaos/overlay, /masks: the covers have
to line up with the game's own screen) and the ship banner. ``/overlay`` and ``/intermission`` put the
elements together at these boxes, for /preview and for the full-page sources from before.

Defaults: the locked in-battle layout and the framed port (12-stream-layout.md). No camera yet (Jack,
10 Dec): the Tonight panel takes the camera's corner; drop the camera on top of it when there is one.
"""

from __future__ import annotations

from .screens import SCREENS

STAGE = (2560, 1440)
SCENES = ("battle", "between", *SCREENS)

# the game, shrunk into a frame between battles: Jack sizes the game capture to this box in OBS
GAME_BOX = {"x": 24, "y": 24, "w": 1920, "h": 1080}


def _src(name: str, label: str, url: str, scenes: tuple[str, ...], x: int, y: int, w: int, h: int) -> dict:
    return {"name": name, "label": label, "url": url, "scenes": list(scenes),
            "box": {"x": x, "y": y, "w": w, "h": h}}


# bottom to top within each scene (the order new sources are stacked in)
SOURCES = [
    # between battles: a plain background under the shrunk game, and a frame round it
    _src("background", "Overlay: background", "/el/background", ("between",), 0, 0, 2560, 1440),
    _src("frame", "Overlay: game frame", "/el/frame", ("between",), 19, 19, 1930, 1090),
    # in battle (locked 10 Dec): the widget over the FPS readout
    _src("widget", "Overlay: battle widget", "/el/widget", ("battle",), 8, 8, 430, 150),
    _src("battle-chat", "Overlay: battle chat", "/el/battle-chat", ("battle",), 8, 604, 467, 450),
    # between battles (Jack, 10 Dec): game top left, the ship card down the right, the bottom bar
    _src("topic", "Overlay: bottom bar", "/el/topic", ("between",), 24, 1128, 1776, 288),
    # Tonight sits level with the bottom bar (Jack, 10 Dec)
    _src("tonight", "Overlay: tonight", "/el/tonight", ("between",), 1816, 1128, 720, 288),
    _src("info", "Overlay: info", "/el/info", (), 40, 200, 560, 520),
    _src("panel", "Overlay: mode panel", "/el/panel", (), 1880, 200, 640, 900),
    _src("card", "Overlay: ship card", "/el/card", ("between",), 1968, 24, 568, 469),
    # chat down the right-hand bar, under the ship card (Jack, 10 Dec)
    _src("chat", "Overlay: chat", "/el/chat", ("between",), 1968, 517, 568, 587),
    # whole-canvas pages
    _src("chaos", "Overlay: chaos", "/chaos/overlay", ("battle",), 0, 0, 2560, 1440),
    # not on stream (Jack, 11 Dec: a second ship box beside the widget); the URL still works
    _src("banner", "Overlay: ship banner", "/banner?pos=tr", (), 0, 0, 2560, 1440),
    _src("masks", "Chaos Agent Masks", "/masks", ("battle",), 0, 0, 2560, 1440),
    # Starting soon, Be right back and Stream ending, each in its own scene (live/screens.py)
    *(_src(name, f"Screen: {s['label'].lower()}", f"/screen/{name}", (name,), 0, 0, 2560, 1440)
      for name, s in SCREENS.items()),
    # follows, subs, raids...: under the battle timers, on top of every scene (live/alerts.py)
    _src("alerts", "Overlay: alerts", "/el/alerts", SCENES, 1020, 245, 520, 380),
]
BY_NAME = {s["name"]: s for s in SOURCES}

# Where a title's own HUD needs a source elsewhere (x, y). Tanks (Jack, 24 Dec, checked on his footage at
# 2560x1440): the widget between the team list and the score bar, viewer chat straight under the team list.
TITLE_SPOTS = {"wot": {"widget": (470, 8), "battle-chat": (8, 446)}}


def title_sources(title: str = "wows") -> list[dict]:
    spots = TITLE_SPOTS.get(title, {})
    return [{**s, "box": {**s["box"], **dict(zip("xy", spots[s["name"]], strict=True))}}
            if s["name"] in spots else s for s in SOURCES]


def scene_sources(scene: str, title: str = "wows") -> list[dict]:
    """The sources a scene should have, bottom to top."""
    return [s for s in title_sources(title) if scene in s["scenes"]]


def page_path(url: str) -> str:
    """A source's page on our server, whatever host or port it was added with: '/el/card'."""
    rest = url.split("://", 1)[-1]
    return "/" + rest.split("/", 1)[1] if "/" in rest else "/"


def obs_plan(scene: str, existing_urls: list[str], base: str, title: str = "wows") -> list[dict]:
    """The sources to add to a scene: those whose page isn't in it yet (matched on the page, so the
    "Chaos Agent Masks" Jack added by hand counts). ``base``: our address as OBS should load it."""
    have = {page_path(u) for u in existing_urls if u}
    return [{**s, "url": base + s["url"]} for s in scene_sources(scene, title) if s["url"] not in have]
