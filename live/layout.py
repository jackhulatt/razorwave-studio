"""Where everything sits on stream: one layout per scene, edited in /preview, saved with the settings.

Every element is a box on the 2560x1440 stage, ``{x, y, w, h, show}``. What a box means depends on the
element (the pages decide how to draw into it):

  widget, info, panel, card, spin   our flat cards: scaled to the box's width, the height is the space
                                    they may grow into
  chat, topic, alert                filled to the box (chat grows up from the bottom)
  cam, game                         OBS sources: our pages only draw the frame round them; "Move OBS
                                    sources" in /preview puts the camera and game capture into the box

``between`` also has ``framed``: the game is shrunk into the ``game`` box on a plain background (Jack's
pick, 10 Dec). Defaults: the locked in-battle layout and the framed port (12-stream-layout.md).
"""

from __future__ import annotations

import copy

STAGE = (2560, 1440)
MIN_SIZE = 40

SCENES = ("battle", "between")


def _box(x: int, y: int, w: int, h: int, show: bool = True) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "show": show}


DEFAULT_LAYOUT = {
    # locked 10 Dec: facecam over team chat, chat where the damage panels were, alert under the timers
    "battle": {
        "widget": _box(8, 8, 430, 150),
        "cam": _box(8, 604, 720, 450),
        "chat": _box(445, 1070, 415, 360),
        "alert": _box(1020, 245, 520, 120),
    },
    # the framed port (P2). Jack, 10 Dec: game top left, a bar down the right with the ship card (or the
    # bingo board while Bingo runs) above chat, chat half the bar's height, a bigger cam in the bottom right
    # corner that overlaps the game's corner a little, and the topic strip along the bottom
    "between": {
        "framed": True,
        "game": _box(24, 24, 1920, 1080),
        "card": _box(1968, 24, 568, 469),
        "bingo": _box(1968, 24, 568, 469),
        "chat": _box(1968, 509, 568, 486),
        "cam": _box(1816, 1011, 720, 405),
        "topic": _box(24, 1128, 1776, 288),
        "alert": _box(484, 140, 1000, 120),
        "spin": _box(574, 120, 820, 820),
        "info": _box(40, 200, 560, 520, False),
        "panel": _box(1880, 200, 640, 900, False),
    },
}

ELEMENTS = {scene: tuple(k for k in DEFAULT_LAYOUT[scene] if k != "framed") for scene in SCENES}

# the old settings (before the editor): a widget {x, y, scale} and two panels between battles. Only
# moved over if Jack had dragged them away from these placeholder spots
_OLD_DEFAULTS = {"widget": (24, 24), "info": (40, 200), "panel": (1880, 200)}
_NATURAL_WIDTH = {"widget": 430, "info": 560, "panel": 640}


def default_layout() -> dict:
    return copy.deepcopy(DEFAULT_LAYOUT)


def full_layout(saved, legacy_widget=None) -> dict:
    """The saved layout with every scene and element present (older files have fewer, or the old shape).
    Never raises: anything unreadable falls back to the default."""
    out = default_layout()
    saved = saved if isinstance(saved, dict) else {}
    for scene in SCENES:
        part = saved.get(scene)
        if not isinstance(part, dict):
            continue
        if scene == "between" and isinstance(part.get("framed"), bool):
            out[scene]["framed"] = part["framed"]
        for name in ELEMENTS[scene]:
            try:
                out[scene][name] = clean_box(part.get(name), out[scene][name], name)
            except ValueError:
                pass
    old = saved.get("intermission")
    moved = {"widget": legacy_widget}
    if isinstance(old, dict):
        moved.update(info=old.get("info"), panel=old.get("panel"))
    for name, pos in moved.items():
        _migrate(out, name, pos)
    return out


def _migrate(out: dict, name: str, pos) -> None:
    if not isinstance(pos, dict):
        return
    try:
        x, y, scale = int(pos.get("x")), int(pos.get("y")), float(pos.get("scale", 1.0))
    except (TypeError, ValueError):
        return
    if (x, y) == _OLD_DEFAULTS[name]:
        return
    scene = "battle" if name == "widget" else "between"
    box = out[scene][name]
    w = max(MIN_SIZE, min(STAGE[0], round(_NATURAL_WIDTH[name] * scale)))
    box.update(x=max(0, min(x, STAGE[0] - w)), y=max(0, min(y, STAGE[1] - box["h"])), w=w)


def clean_box(raw, base: dict, label: str) -> dict:
    """``{x, y, w, h, show}`` merged into ``base``; the box must lie on the stage."""
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must be {{x, y, w, h, show}}")
    if unknown := set(raw) - {"x", "y", "w", "h", "show"}:
        raise ValueError(f"{label}: unknown key(s) {', '.join(sorted(unknown))}")
    out = dict(base)
    for key in ("x", "y", "w", "h"):
        if key in raw:
            v = raw[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{label} {key} must be a number")
            out[key] = int(round(v))
    if "show" in raw:
        out["show"] = bool(raw["show"])
    if out["w"] < MIN_SIZE or out["h"] < MIN_SIZE:
        raise ValueError(f"{label} must be at least {MIN_SIZE}×{MIN_SIZE}")
    if out["x"] < 0 or out["y"] < 0 or out["x"] + out["w"] > STAGE[0] or out["y"] + out["h"] > STAGE[1]:
        raise ValueError(f"{label} must fit on the {STAGE[0]}×{STAGE[1]} screen")
    return out


def clean_layout(raw, base: dict) -> dict:
    """Merge a (partial) layout from /preview into ``base``; raises ValueError with a readable message."""
    if not isinstance(raw, dict):
        raise ValueError("layout must be an object")
    out = copy.deepcopy(base)
    for scene, part in raw.items():
        if scene not in SCENES or not isinstance(part, dict):
            raise ValueError(f"layout: unknown screen {scene!r}")
        for name, value in part.items():
            if scene == "between" and name == "framed":
                out[scene]["framed"] = bool(value)
            elif name in ELEMENTS[scene]:
                out[scene][name] = clean_box(value, out[scene][name], f"{scene} {name}")
            else:
                raise ValueError(f"layout: {scene} has no {name!r}")
    return out


def obs_items(layout: dict, scene: str, camera: str, game: str) -> list[dict]:
    """What "Move OBS sources" sends for one scene: the camera, and the game capture between battles
    (framed: into the game box; not framed: back to full screen). Sources not named are left alone."""
    part = layout[scene]
    items = []
    if camera:
        items.append({"source": camera, "box": _xywh(part["cam"]), "show": part["cam"]["show"], "crop": True})
    if game and scene == "between":
        box = _xywh(part["game"]) if part.get("framed") else [0, 0, *STAGE]
        items.append({"source": game, "box": box, "show": True, "crop": False})
    return items


def _xywh(box: dict) -> list[int]:
    return [box["x"], box["y"], box["w"], box["h"]]
