"""Game profiles (TOML) and calibrated screen regions.

Pure Python: no Windows APIs, so it is fully testable anywhere.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .keys import Hotkey, parse_hotkey, parse_keys

PROFILE_DIR = Path(__file__).parent / "profiles"
DATA_DIR = Path("data") / "chaos"
REGIONS_FILE = DATA_DIR / "regions.json"

KINDS = {"block", "mask", "pulse"}
MOUSE_INPUTS = {"wheel", "left", "right", "middle"}


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class EffectDef:
    id: str
    name: str
    kind: str
    duration: float
    description: str = ""
    keys: frozenset[int] = frozenset()
    mouse: frozenset[str] = frozenset()
    region: str | None = None
    cooldown: float = 60.0
    weight: float = 1.0
    pulse_seconds: float = 3.0
    gap_min: float = 6.0
    gap_max: float = 15.0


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
        region = e.get("region")
        if kind == "block" and not (keys or mouse):
            raise ProfileError(f"{where}: a block effect needs keys or mouse")
        if kind in {"mask", "pulse"} and region not in regions:
            raise ProfileError(f"{where}.region {region!r} is not defined under [regions]")
        duration = min(_num(e, "duration", 60, where, 1), max_duration)  # hard cap
        gap_min = _num(e, "gap_min", 6, where, 0.5)
        gap_max = _num(e, "gap_max", 15, where, 0.5)
        if gap_max < gap_min:
            raise ProfileError(f"{where}: gap_max must be >= gap_min")
        effects[eid] = EffectDef(
            id=eid, name=str(e.get("name", eid.upper())), kind=kind, duration=duration,
            description=str(e.get("description", "")), keys=keys, mouse=mouse, region=region,
            cooldown=_num(e, "cooldown", default_cooldown, where), weight=_num(e, "weight", 1.0, where),
            pulse_seconds=_num(e, "pulse_seconds", 3, where, 0.2), gap_min=gap_min, gap_max=gap_max,
        )
    if not effects:
        raise ProfileError("profile defines no effects")

    hotkeys = {name: parse_hotkey(combo) for name, combo in data.get("hotkeys", {}).items()}
    if "kill" not in hotkeys:
        raise ProfileError("hotkeys.kill is required")
    kill_keys = hotkeys["kill"].all_vks()
    for e in effects.values():
        if e.keys & kill_keys:
            raise ProfileError(f"effects.{e.id} blocks a kill-switch key; the kill switch must stay free")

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
