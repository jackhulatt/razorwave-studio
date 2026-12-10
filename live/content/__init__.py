"""Editable content for the modes: objectives, the handicap deck and mode rules (TOML in this folder).

Loaded and checked when the app starts. Every problem is collected and reported together, with the file
and the entry it's in, so a typo in a TOML file gives one clear message instead of a crash mid-stream.

A file of the same name in ``data/live/content/`` (git-ignored) replaces the repo's copy, so Jack can
try changes without touching the repo.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONTENT_DIR = Path(__file__).parent
OVERRIDE_DIR = Path("data") / "live" / "content"

POOLS = ("dd", "ca", "bb", "random")
CLASSES = ("dd", "ca", "bb", "cv", "ss")
TIERS = ("easy", "medium", "hard", "very_hard", "good_luck")
TIER_LABELS = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "very_hard": "Very hard",
               "good_luck": "Good luck"}
DEFAULT_POINTS = {"easy": 1, "medium": 2, "hard": 3, "very_hard": 5, "good_luck": 8}
CATEGORIES = {"combat", "objective", "survival", "achievement", "spotting", "silly"}
MODES = {"freeplay", "bingo", "gauntlet", "chat_vs_me"}
DURATION_WORDS = {"battle", "until_death"}
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
VERIFY_RE = re.compile(r"^(manual|achievement:[A-Z0-9_]+|ribbon:[a-z0-9_]+|stat:[a-z_]+>=\d+)$")


class ContentError(ValueError):
    """One or more problems in the content files; ``problems`` lists them all."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Content files have problems:\n  " + "\n  ".join(problems))


@dataclass(frozen=True)
class Square:
    """An objective as it appears in one pool (dd / ca / bb / random)."""
    id: str
    name: str
    note: str
    tier: str
    class_lock: str | None
    category: str
    centre: bool = False


@dataclass(frozen=True)
class Objective:
    id: str
    name: str
    category: str
    verification: str
    difficulty: dict[str, str]
    note: str | dict[str, str] = ""
    class_lock: str | None = None
    damage: dict[str, int] = field(default_factory=dict)
    modes: tuple[str, ...] = ()
    centre: bool = False

    def in_pool(self, pool: str) -> bool:
        return pool in self.difficulty

    def for_pool(self, pool: str) -> Square:
        name = self.name
        if "{damage}" in name:
            name = name.replace("{damage}", short_number(self.damage[pool]))
        note = self.note.get(pool, "") if isinstance(self.note, dict) else self.note
        return Square(self.id, name, note, self.difficulty[pool],
                      self.class_lock if pool == "random" else None, self.category, self.centre)


@dataclass(frozen=True)
class Handicap:
    id: str
    name: str
    description: str
    difficulty: int
    duration: float | str
    enforcement: str                     # "chaos" / "honour" / "hybrid"
    effect: str | None                   # chaos effect id for chaos and hybrid cards
    team_safe: bool
    classes: tuple[str, ...] = CLASSES
    excludes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModeRules:
    id: str
    name: str
    description: str
    raw: dict

    @property
    def battles(self) -> int:
        return int(self.raw.get("battles", 0))


@dataclass(frozen=True)
class Content:
    objectives: dict[str, Objective]
    handicaps: dict[str, Handicap]
    modes: dict[str, ModeRules]
    sources: dict[str, str]              # which file each part came from

    def pool(self, pool: str, mode: str | None = None) -> list[Square]:
        return [o.for_pool(pool) for o in self.objectives.values()
                if o.in_pool(pool) and (mode is None or not o.modes or mode in o.modes)]

    def summary(self) -> dict:
        return {"objectives": len(self.objectives), "handicaps": len(self.handicaps),
                "modes": sorted(self.modes),
                "pools": {p: len(self.pool(p)) for p in POOLS}, "sources": self.sources}


def short_number(n: int) -> str:
    """30000 → '30k', 1500 → '1.5k', 500 → '500'."""
    if n >= 1000:
        k = n / 1000
        return f"{k:g}k"
    return str(n)


# --- loading ---------------------------------------------------------------------------------------
def _pick(name: str, base: Path, override: Path | None) -> Path:
    if override is not None and (override / name).is_file():
        return override / name
    return base / name


def _read(path: Path, problems: list[str]) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        problems.append(f"{path}: missing")
    except tomllib.TOMLDecodeError as exc:
        problems.append(f"{path}: not valid TOML ({exc})")
    return {}


def _objectives(raw: dict, where: str, problems: list[str]) -> dict[str, Objective]:
    out: dict[str, Objective] = {}
    known = {"id", "name", "note", "difficulty", "class_lock", "damage", "category", "verification",
             "modes", "centre"}
    entries = raw.get("objective", [])
    if not isinstance(entries, list) or not entries:
        problems.append(f"{where}: no [[objective]] entries")
        return out
    for i, d in enumerate(entries, 1):
        oid = d.get("id")
        tag = f"{where}: objective {oid or f'#{i}'}"
        bad = len(problems)
        if not isinstance(oid, str) or not ID_RE.match(oid):
            problems.append(f"{tag}: id must be lower_snake_case")
        elif oid in out:
            problems.append(f"{tag}: duplicate id")
        if unknown := set(d) - known:
            problems.append(f"{tag}: unknown field(s) {', '.join(sorted(unknown))}")
        name = d.get("name")
        if not isinstance(name, str) or not name.strip():
            problems.append(f"{tag}: needs a name")
        diff = d.get("difficulty")
        if not isinstance(diff, dict) or not diff:
            problems.append(f"{tag}: difficulty must be a table like {{ dd = \"easy\" }}")
            diff = {}
        for pool, tier in diff.items():
            if pool not in POOLS:
                problems.append(f"{tag}: unknown pool {pool!r} (pools: {', '.join(POOLS)})")
            if tier not in TIERS:
                problems.append(f"{tag}: difficulty {tier!r} for {pool} isn't one of {', '.join(TIERS)}")
        note = d.get("note", "")
        if isinstance(note, dict):
            if extra := set(note) - set(diff):
                problems.append(f"{tag}: note for pool(s) it isn't in: {', '.join(sorted(extra))}")
        elif not isinstance(note, str):
            problems.append(f"{tag}: note must be text or a table per pool")
        lock = d.get("class_lock")
        if lock is not None and lock not in CLASSES:
            problems.append(f"{tag}: class_lock {lock!r} isn't one of {', '.join(CLASSES)}")
        damage = d.get("damage", {})
        if isinstance(name, str) and "{damage}" in name:
            if not isinstance(damage, dict) or set(diff) - set(damage):
                problems.append(f"{tag}: '{{damage}}' in the name needs a damage figure for every pool")
            elif any(not isinstance(v, int) or v <= 0 for v in damage.values()):
                problems.append(f"{tag}: damage figures must be positive whole numbers")
        elif damage:
            problems.append(f"{tag}: has damage figures but no '{{damage}}' in its name")
        if d.get("category") not in CATEGORIES:
            problems.append(f"{tag}: category must be one of {', '.join(sorted(CATEGORIES))}")
        if not VERIFY_RE.match(str(d.get("verification", ""))):
            problems.append(f"{tag}: verification must be manual, achievement:<NAME>, ribbon:<name> "
                            "or stat:<field>>=<n>")
        modes = d.get("modes", [])
        if not isinstance(modes, list) or set(modes) - MODES:
            problems.append(f"{tag}: modes must be a list from {', '.join(sorted(MODES))}")
        if len(problems) == bad:
            out[oid] = Objective(oid, name.strip(), d["category"], d["verification"], dict(diff),
                                 note, lock, dict(damage), tuple(modes), bool(d.get("centre", False)))
    centres = [o.id for o in out.values() if o.centre]
    if out and len(centres) != 1:
        problems.append(f"{where}: exactly one objective needs centre = true (found {len(centres)})")
    return out


def _handicaps(raw: dict, where: str, chaos_effects: dict[str, dict] | None,
               problems: list[str]) -> dict[str, Handicap]:
    out: dict[str, Handicap] = {}
    known = {"id", "name", "description", "difficulty", "duration", "enforcement", "effect", "team_safe",
             "classes", "excludes"}
    entries = raw.get("handicap", [])
    if not isinstance(entries, list) or not entries:
        problems.append(f"{where}: no [[handicap]] entries")
        return out
    for i, d in enumerate(entries, 1):
        hid = d.get("id")
        tag = f"{where}: handicap {hid or f'#{i}'}"
        bad = len(problems)
        if not isinstance(hid, str) or not ID_RE.match(hid):
            problems.append(f"{tag}: id must be lower_snake_case")
        elif hid in out:
            problems.append(f"{tag}: duplicate id")
        if unknown := set(d) - known:
            problems.append(f"{tag}: unknown field(s) {', '.join(sorted(unknown))}")
        if d.get("team_safe") is not True:
            problems.append(f"{tag}: every card must say team_safe = true (cards that make Jack abandon "
                            "his team don't belong in the deck)")
        enf = str(d.get("enforcement", ""))
        effect: str | None = None
        if enf.startswith("chaos:"):
            kind, effect = "chaos", enf.split(":", 1)[1]
            if "effect" in d:
                problems.append(f"{tag}: chaos cards name the effect in enforcement, not in effect")
        elif enf == "hybrid":
            kind, effect = "hybrid", d.get("effect")
            if not effect:
                problems.append(f"{tag}: hybrid cards need effect = \"<chaos effect id>\"")
        elif enf == "honour":
            kind = "honour"
            if "effect" in d:
                problems.append(f"{tag}: honour cards don't take an effect (use hybrid)")
        else:
            problems.append(f"{tag}: enforcement must be chaos:<effect_id>, honour or hybrid")
            kind = "honour"
        base = {}
        if effect and chaos_effects is not None:
            if effect not in chaos_effects:
                problems.append(f"{tag}: no chaos effect {effect!r} in the chaos profile")
            else:
                base = chaos_effects[effect]
        name = d.get("name") or (base.get("name", "").capitalize() if kind == "chaos" else "")
        desc = d.get("description") or (base.get("description", "") if kind == "chaos" else "")
        if not name:
            problems.append(f"{tag}: needs a name")
        if not desc:
            problems.append(f"{tag}: needs a description")
        diff = d.get("difficulty")
        if diff not in (1, 2, 3):
            problems.append(f"{tag}: difficulty must be 1, 2 or 3")
        duration = d.get("duration", base.get("duration") if kind == "chaos" else None)
        if not (isinstance(duration, (int, float)) and duration > 0) and duration not in DURATION_WORDS:
            problems.append(f"{tag}: duration must be seconds, \"battle\" or \"until_death\"")
        classes = d.get("classes", list(CLASSES))
        if not isinstance(classes, list) or not classes or set(classes) - set(CLASSES):
            problems.append(f"{tag}: classes must be a list from {', '.join(CLASSES)}")
        excludes = d.get("excludes", [])
        if not isinstance(excludes, list):
            problems.append(f"{tag}: excludes must be a list of card ids")
            excludes = []
        if len(problems) == bad:
            out[hid] = Handicap(hid, name, desc, diff, duration, kind, effect, True, tuple(classes),
                                tuple(excludes))
    for h in out.values():
        for x in h.excludes:
            if x not in out:
                problems.append(f"{where}: handicap {h.id}: excludes unknown card {x!r}")
    return out


def _modes(files: list[Path], problems: list[str]) -> dict[str, ModeRules]:
    out: dict[str, ModeRules] = {}
    for path in files:
        raw = _read(path, problems)
        if not raw:
            continue
        tag = f"{path}"
        mid = raw.get("id")
        if mid != path.stem:
            problems.append(f"{tag}: id must match the file name ({path.stem!r})")
            continue
        if mid not in MODES:
            problems.append(f"{tag}: unknown mode {mid!r}")
            continue
        if not isinstance(raw.get("name"), str) or not raw["name"]:
            problems.append(f"{tag}: needs a name")
            continue
        battles = raw.get("battles", 0)
        if not isinstance(battles, int) or battles < 0:
            problems.append(f"{tag}: battles must be 0 (no limit) or more")
            continue
        out[mid] = ModeRules(mid, raw["name"], str(raw.get("description", "")), raw)
    if "freeplay" not in out:
        problems.append("modes: freeplay.toml is required")
    return out


def load_content(base: Path = CONTENT_DIR, override: Path | None = OVERRIDE_DIR,
                 chaos_effects: dict[str, dict] | None = None) -> Content:
    """Load and check everything. Raises ContentError listing every problem found.

    ``chaos_effects``: effect id → {name, description, duration} from the chaos profile, to check
    the deck's chaos cards against (None skips that check)."""
    problems: list[str] = []
    sources: dict[str, str] = {}
    obj_path = _pick("objectives.toml", base, override)
    hc_path = _pick("handicaps.toml", base, override)
    sources["objectives"], sources["handicaps"] = str(obj_path), str(hc_path)
    objectives = _objectives(_read(obj_path, problems), str(obj_path), problems)
    handicaps = _handicaps(_read(hc_path, problems), str(hc_path), chaos_effects, problems)
    mode_files = {p.name: p for p in sorted((base / "modes").glob("*.toml"))}
    if override is not None and (override / "modes").is_dir():
        mode_files |= {p.name: p for p in sorted((override / "modes").glob("*.toml"))}
    modes = _modes(list(mode_files.values()), problems)
    sources["modes"] = ", ".join(str(p) for p in mode_files.values())
    if problems:
        raise ContentError(problems)
    return Content(objectives, handicaps, modes, sources)


def chaos_effect_info(profile) -> dict[str, dict]:
    """effect id → {name, description, duration} from a loaded chaos Profile."""
    return {e.id: {"name": e.name, "description": e.description, "duration": e.duration}
            for e in profile.effects.values()}
