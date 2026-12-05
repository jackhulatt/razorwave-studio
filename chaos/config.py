"""Game profiles (TOML) and calibrated screen regions.

Pure Python: no Windows APIs, so it is fully testable anywhere.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from .keys import Hotkey, parse_hotkey, parse_keys

PROFILE_DIR = Path(__file__).parent / "profiles"
DATA_DIR = Path("data") / "chaos"
REGIONS_FILE = DATA_DIR / "regions.json"

KINDS = {"block", "mask", "pulse"}
MOUSE_INPUTS = {"wheel", "left", "right", "middle"}
MASK_STYLES = {"solid", "tunnel", "letterbox"}
GAGS = {"black", "standby", "buffering", "blink", "splash"}
MODES = {"random", "chat"}


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class EffectDef:
    id: str
    name: str
    kind: str
    duration: float
    description: str = ""
    caption: str = ""                  # dry one-liner drawn on the cover ("a|b": letterbox top|bottom)
    keys: frozenset[int] = frozenset()
    mouse: frozenset[str] = frozenset()
    regions: tuple[str, ...] = ()      # one is picked at random when the effect starts
    style: str = "solid"               # how a mask is drawn: solid / tunnel / letterbox
    gags: tuple[str, ...] = ("black",)  # pulse effects: one gag screen picked per pulse
    excludes: frozenset[str] = frozenset()
    cooldown: float = 60.0
    weight: float = 1.0
    pulse_seconds: float = 3.0
    gap_min: float = 6.0
    gap_max: float = 15.0

    @property
    def region(self) -> str | None:
        return self.regions[0] if self.regions else None


@dataclass(frozen=True)
class ChatSettings:
    mode: str = "random"              # starting mode: "random" or "chat"
    url: str = "ws://127.0.0.1:8080/"
    vote_seconds: float = 20.0
    options: int = 3
    min_voters: int = 3               # fewer distinct voters than this → a random pick instead
    vote_on_spin: bool = True         # in chat mode the spin hotkey opens a vote too
    post_messages: bool = True        # post rolled effects and open votes in chat
    post_platforms: tuple[str, ...] = ("twitch", "youtube")
    post_as_bot: bool = True


@dataclass(frozen=True)
class Profile:
    name: str
    processes: tuple[str, ...]
    effects: dict[str, EffectDef]
    regions: dict[str, tuple[float, float, float, float]]   # fractions of the primary screen
    hotkeys: dict[str, Hotkey]
    max_concurrent: int = 2
    max_duration: float = 300.0
    timer_enabled: bool = True
    timer_min: float = 90.0
    timer_max: float = 240.0
    spin_seconds: float = 4.0
    rolls_when_unfocused: bool = False
    covers_when_unfocused: bool = False
    chat: ChatSettings = field(default_factory=ChatSettings)
    source: str = ""
    extra: dict = field(default_factory=dict)


def _num(d: dict, key: str, default: float, where: str, minimum: float = 0.0) -> float:
    value = d.get(key, default)
    if not isinstance(value, int | float) or value < minimum:
        raise ProfileError(f"{where}.{key} must be a number >= {minimum}, got {value!r}")
    return float(value)


def parse_profile(data: dict, source: str = "") -> Profile:
    game = data.get("game", {})
    engine = data.get("engine", {})
    timer = data.get("timer", {})
    wheel = data.get("wheel", {})

    max_duration = _num(engine, "max_duration", 300, "engine", 1)
    default_cooldown = _num(engine, "default_cooldown", 60, "engine")

    regions: dict[str, tuple[float, float, float, float]] = {}
    for rname, box in data.get("regions", {}).items():
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, int | float) for v in box)):
            raise ProfileError(f"regions.{rname} must be [x, y, w, h] fractions")
        if any(v < 0 or v > 1 for v in box):
            raise ProfileError(f"regions.{rname} values must be fractions between 0 and 1")
        regions[rname] = tuple(float(v) for v in box)  # type: ignore[assignment]

    effects: dict[str, EffectDef] = {}
    for eid, e in data.get("effects", {}).items():
        where = f"effects.{eid}"
        kind = e.get("kind")
        if kind not in KINDS:
            raise ProfileError(f"{where}.kind must be one of {sorted(KINDS)}")
        keys = parse_keys(e.get("keys", []))
        mouse = frozenset(m.lower() for m in e.get("mouse", []))
        if unknown := mouse - MOUSE_INPUTS:
            raise ProfileError(f"{where}.mouse has unknown inputs {sorted(unknown)}")
        raw_region = e.get("region", [])
        effect_regions = tuple([raw_region] if isinstance(raw_region, str) else raw_region)
        if kind == "block" and not (keys or mouse):
            raise ProfileError(f"{where}: a block effect needs keys or mouse")
        if kind in {"mask", "pulse"} and not effect_regions:
            raise ProfileError(f"{where}: a {kind} effect needs a region")
        for r in effect_regions:
            if r not in regions:
                raise ProfileError(f"{where}.region {r!r} is not defined under [regions]")
        style = e.get("style", "solid")
        if style not in MASK_STYLES:
            raise ProfileError(f"{where}.style must be one of {sorted(MASK_STYLES)}")
        gags = tuple(e.get("gags", ["black"]))
        if not gags or set(gags) - GAGS:
            raise ProfileError(f"{where}.gags must be a non-empty list from {sorted(GAGS)}")
        duration = min(_num(e, "duration", 60, where, 1), max_duration)  # hard cap
        gap_min = _num(e, "gap_min", 6, where, 0.5)
        gap_max = _num(e, "gap_max", 15, where, 0.5)
        if gap_max < gap_min:
            raise ProfileError(f"{where}: gap_max must be >= gap_min")
        effects[eid] = EffectDef(
            id=eid, name=str(e.get("name", eid.upper())), kind=kind, duration=duration,
            description=str(e.get("description", "")), caption=str(e.get("caption", "")),
            keys=keys, mouse=mouse, regions=effect_regions,
            style=style, gags=gags, excludes=frozenset(e.get("excludes", [])),
            cooldown=_num(e, "cooldown", default_cooldown, where), weight=_num(e, "weight", 1.0, where),
            pulse_seconds=_num(e, "pulse_seconds", 3, where, 0.2), gap_min=gap_min, gap_max=gap_max,
        )
    if not effects:
        raise ProfileError("profile defines no effects")
    # exclusions work both ways: if A excludes B, B excludes A
    for e in list(effects.values()):
        for other in e.excludes:
            if other not in effects:
                raise ProfileError(f"effects.{e.id}.excludes names unknown effect {other!r}")
            o = effects[other]
            if e.id not in o.excludes:
                effects[other] = replace(o, excludes=o.excludes | {e.id})

    hotkeys = {name: parse_hotkey(combo) for name, combo in data.get("hotkeys", {}).items()}
    if "kill" not in hotkeys:
        raise ProfileError("hotkeys.kill is required")
    kill_keys = hotkeys["kill"].all_vks()
    for e in effects.values():
        if e.keys & kill_keys:
            raise ProfileError(f"effects.{e.id} blocks a kill-switch key; the kill switch must stay free")

    chat_raw = data.get("chat", {})
    mode = chat_raw.get("mode", "random")
    if mode not in MODES:
        raise ProfileError(f"chat.mode must be one of {sorted(MODES)}")
    chat = ChatSettings(
        mode=mode, url=str(chat_raw.get("url", "ws://127.0.0.1:8080/")),
        vote_seconds=_num(chat_raw, "vote_seconds", 20, "chat", 3),
        options=int(_num(chat_raw, "options", 3, "chat", 2)),
        min_voters=int(_num(chat_raw, "min_voters", 3, "chat", 1)),
        vote_on_spin=bool(chat_raw.get("vote_on_spin", True)),
        post_messages=bool(chat_raw.get("post_messages", True)),
        post_platforms=tuple(str(p).lower() for p in chat_raw.get("post_platforms", ["twitch", "youtube"])),
        post_as_bot=bool(chat_raw.get("post_as_bot", True)),
    )

    tmin = _num(timer, "min_interval", 90, "timer", 1)
    tmax = _num(timer, "max_interval", 240, "timer", 1)
    if tmax < tmin:
        raise ProfileError("timer.max_interval must be >= timer.min_interval")

    return Profile(
        name=str(game.get("name", "game")),
        processes=tuple(p.lower() for p in game.get("processes", [])),
        effects=effects, regions=regions, hotkeys=hotkeys,
        max_concurrent=int(_num(engine, "max_concurrent", 2, "engine", 1)),
        max_duration=max_duration,
        timer_enabled=bool(timer.get("enabled", True)), timer_min=tmin, timer_max=tmax,
        spin_seconds=_num(wheel, "spin_seconds", 4, "wheel", 0),
        rolls_when_unfocused=bool(game.get("rolls_when_unfocused", False)),
        covers_when_unfocused=bool(game.get("covers_when_unfocused", False)),
        chat=chat,
        source=source,
    )


def load_profile(name_or_path: str = "wows") -> Profile:
    path = Path(name_or_path)
    if not path.suffix:
        path = PROFILE_DIR / f"{name_or_path}.toml"
    if not path.exists():
        raise ProfileError(f"profile not found: {path}")
    with path.open("rb") as fh:
        return parse_profile(tomllib.load(fh), source=str(path))


# ---- regions --------------------------------------------------------------------------------

Box = tuple[int, int, int, int]


def load_calibration(path: Path = REGIONS_FILE) -> dict[str, Box]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: tuple(int(v) for v in box) for k, box in raw.items()}  # type: ignore[misc]


def save_calibration(name: str, box: Box, path: Path = REGIONS_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_calibration(path)
    current[name] = tuple(int(v) for v in box)  # type: ignore[assignment]
    path.write_text(json.dumps({k: list(v) for k, v in current.items()}, indent=2), encoding="utf-8")


def resolve_regions(profile: Profile, screen_w: int, screen_h: int,
                    calibration: dict[str, Box] | None = None) -> dict[str, Box]:
    """Pixel boxes for every region: calibrated pixels win, else profile fractions of the screen."""
    calibration = calibration or {}
    out: dict[str, Box] = {}
    for name, (fx, fy, fw, fh) in profile.regions.items():
        if name in calibration:
            out[name] = calibration[name]
        else:
            out[name] = (round(fx * screen_w), round(fy * screen_h),
                         max(1, round(fw * screen_w)), max(1, round(fh * screen_h)))
    for name, box in calibration.items():
        out.setdefault(name, box)
    return out
