"""Live settings from the control page, layered over the profile and saved between runs.

Stored in data/chaos/settings.json as overrides only (anything not set falls back to the profile):

    {"timer": {"min_interval": 60, "max_interval": 180},
     "spin_seconds": 4, "max_concurrent": 2, "cooldown": 60,
     "chat": {"vote_seconds": 20, "min_voters": 3},
     "effects": {"hold_fire": {"enabled": false}, "no_zoom": {"duration": 45, "weight": 2}}}

Pure Python: validation and applying are tested without the app.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from .config import DATA_DIR, Profile

SETTINGS_FILE = DATA_DIR / "settings.json"

# (min, max) for every number the control page can set
LIMITS = {
    "timer.min_interval": (10, 1800), "timer.max_interval": (10, 1800),
    "spin_seconds": (1, 10), "max_concurrent": (1, 6), "cooldown": (0, 600),
    "chat.vote_seconds": (5, 120), "chat.min_voters": (1, 50),
    "effect.duration": (3, 300), "effect.weight": (0, 5), "duration_scale": (0.25, 2),
    "sound.volume": (0, 1),
}
SOUND_THEMES = ("synth", "arcade", "off")

# Pace presets for the control page. They set the general fields and a duration multiplier, and keep
# any per-effect changes. "steady" matches the WoWS profile's defaults.
PRESETS = {
    "light": {"timer": {"min_interval": 240, "max_interval": 360}, "max_concurrent": 1, "cooldown": 180,
              "duration_scale": 1.0},
    "steady": {"timer": {"min_interval": 120, "max_interval": 240}, "max_concurrent": 2, "cooldown": 120,
               "duration_scale": 1.0},
    "chaotic": {"timer": {"min_interval": 60, "max_interval": 120}, "max_concurrent": 2, "cooldown": 60,
                "duration_scale": 0.75},
}


class SettingsError(ValueError):
    pass


def _num(value, key: str, integer: bool = False) -> float:
    lo, hi = LIMITS[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{key} must be a number")
    if not lo <= value <= hi:
        raise SettingsError(f"{key} must be between {lo} and {hi}")
    return int(value) if integer else float(value)


def validate(raw: dict, profile: Profile) -> dict:
    """Check a settings dict from the control page; returns a clean copy or raises SettingsError."""
    if not isinstance(raw, dict):
        raise SettingsError("settings must be an object")
    out: dict = {}
    if "timer" in raw:
        t = raw["timer"] or {}
        out["timer"] = {}
        for k in ("min_interval", "max_interval"):
            if k in t:
                out["timer"][k] = _num(t[k], f"timer.{k}")
        lo = out["timer"].get("min_interval", profile.timer_min)
        hi = out["timer"].get("max_interval", profile.timer_max)
        if hi < lo:
            raise SettingsError("the longest time between rolls must be at least the shortest")
    for k, integer in (("spin_seconds", False), ("max_concurrent", True), ("cooldown", False),
                       ("duration_scale", False)):
        if k in raw:
            out[k] = _num(raw[k], k, integer)
    if "chat" in raw:
        c = raw["chat"] or {}
        out["chat"] = {}
        if "vote_seconds" in c:
            out["chat"]["vote_seconds"] = _num(c["vote_seconds"], "chat.vote_seconds")
        if "min_voters" in c:
            out["chat"]["min_voters"] = _num(c["min_voters"], "chat.min_voters", integer=True)
    if "sound" in raw:
        snd = raw["sound"] or {}
        out["sound"] = {}
        if "theme" in snd:
            if snd["theme"] not in SOUND_THEMES:
                raise SettingsError(f"sound.theme must be one of {', '.join(SOUND_THEMES)}")
            out["sound"]["theme"] = snd["theme"]
        if "volume" in snd:
            out["sound"]["volume"] = _num(snd["volume"], "sound.volume")
    if "effects" in raw:
        out["effects"] = {}
        for eid, e in (raw["effects"] or {}).items():
            if eid not in profile.effects:
                raise SettingsError(f"unknown effect {eid!r}")
            clean = {}
            if "duration" in e:
                clean["duration"] = _num(e["duration"], "effect.duration")
            if "weight" in e:
                clean["weight"] = _num(e["weight"], "effect.weight")
            if "enabled" in e:
                clean["enabled"] = bool(e["enabled"])
            out["effects"][eid] = clean
    return out


def merge(base: dict, extra: dict) -> dict:
    out = json.loads(json.dumps(base))
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def apply(profile: Profile, settings: dict) -> Profile:
    """The profile with the overrides applied. Disabled effects get weight 0 (never rolled; still
    fireable by hand from the control page)."""
    effects = dict(profile.effects)
    cooldown = settings.get("cooldown")
    scale = settings.get("duration_scale", 1.0)
    for eid, eff in profile.effects.items():
        o = settings.get("effects", {}).get(eid, {})
        new = eff
        if "duration" in o:
            new = replace(new, duration=min(o["duration"], profile.max_duration))
        if scale != 1.0:
            new = replace(new, duration=max(3.0, min(round(new.duration * scale), profile.max_duration)))
        if "weight" in o:
            new = replace(new, weight=o["weight"])
        if o.get("enabled") is False:
            new = replace(new, weight=0.0)
        if cooldown is not None:
            new = replace(new, cooldown=cooldown)
        effects[eid] = new
    timer = settings.get("timer", {})
    chat = settings.get("chat", {})
    return replace(
        profile, effects=effects,
        timer_min=timer.get("min_interval", profile.timer_min),
        timer_max=timer.get("max_interval", profile.timer_max),
        spin_seconds=settings.get("spin_seconds", profile.spin_seconds),
        max_concurrent=settings.get("max_concurrent", profile.max_concurrent),
        chat=replace(profile.chat, vote_seconds=chat.get("vote_seconds", profile.chat.vote_seconds),
                     min_voters=chat.get("min_voters", profile.chat.min_voters)),
    )


def describe(profile: Profile, base: Profile, settings: dict) -> dict:
    """Everything the control page shows: current values, profile defaults, and what's overridden."""
    cooldowns = {e.cooldown for e in profile.effects.values()}
    overrides = settings.get("effects", {})
    return {
        "timer": {"min_interval": profile.timer_min, "max_interval": profile.timer_max},
        "spin_seconds": profile.spin_seconds,
        "max_concurrent": profile.max_concurrent,
        "cooldown": settings.get("cooldown", cooldowns.pop() if len(cooldowns) == 1 else None),
        "chat": {"vote_seconds": profile.chat.vote_seconds, "min_voters": profile.chat.min_voters},
        "duration_scale": settings.get("duration_scale", 1.0),
        "sound": {"theme": settings.get("sound", {}).get("theme", "synth"),
                  "volume": settings.get("sound", {}).get("volume", 0.6)},
        "preset": active_preset(profile, settings),
        "presets": list(PRESETS),
        "effects": [
            {"id": e.id, "name": e.name, "kind": e.kind, "duration": e.duration,
             "base_duration": overrides.get(e.id, {}).get("duration", base.effects[e.id].duration),
             "weight": overrides.get(e.id, {}).get("weight", base.effects[e.id].weight),
             "enabled": overrides.get(e.id, {}).get("enabled", True),
             "default_duration": base.effects[e.id].duration, "default_weight": base.effects[e.id].weight}
            for e in profile.effects.values()
        ],
        "limits": {k: list(v) for k, v in LIMITS.items()},
        "overridden": bool(settings),
    }


def active_preset(profile: Profile, settings: dict) -> str | None:
    """Which preset the current general settings match, if any."""
    cooldowns = {e.cooldown for e in profile.effects.values()}
    current = {"timer": {"min_interval": profile.timer_min, "max_interval": profile.timer_max},
               "max_concurrent": profile.max_concurrent,
               "cooldown": cooldowns.pop() if len(cooldowns) == 1 else None,
               "duration_scale": settings.get("duration_scale", 1.0)}
    for name, preset in PRESETS.items():
        if all(current[k] == v for k, v in preset.items()):
            return name
    return None


def load(path: Path = SETTINGS_FILE) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(settings: dict, path: Path = SETTINGS_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
