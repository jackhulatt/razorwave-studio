"""Fake data for /preview: scenarios and a sped-up simulated game.

Everything here is built from throwaway objects (a chaos Engine and Controller in dry run, a
Session) with a fake clock and no saving, so previewing never touches the real game, the chaos
engine, input hooks, chat or anything on disk. The page plays the states back on its own feed.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from pathlib import Path

from chaos.config import Profile, load_calibration, resolve_regions
from chaos.controller import Controller
from chaos.engine import Engine
from chaos.inputs import InputFilter
from chaos.triggers import RandomTimer, Wheel

from .content import Content
from .session import Session

STAGE = (2560, 1440)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

SHIPS = [
    {"ship_id": 1, "name": "Gearing", "tier": 10, "tier_roman": "X", "nation_label": "USA",
     "type": "Destroyer", "class_label": "destroyer", "class_short": "DD"},
    {"ship_id": 2, "name": "Des Moines", "tier": 10, "tier_roman": "X", "nation_label": "USA",
     "type": "Cruiser", "class_label": "cruiser", "class_short": "CA"},
    {"ship_id": 3, "name": "Yamato", "tier": 10, "tier_roman": "X", "nation_label": "Japan",
     "type": "Battleship", "class_label": "battleship", "class_short": "BB"},
    {"ship_id": 4, "name": "Shimakaze", "tier": 10, "tier_roman": "X", "nation_label": "Japan",
     "type": "Destroyer", "class_label": "destroyer", "class_short": "DD"},
]

SCENARIOS = {
    "fresh": "New game, nothing played yet",
    "in_battle": "Battle 4 under way, an effect running",
    "result": "Battle 4 just ended (result form open)",
    "vote": "Chat vote open in battle",
    "finished": "Game over after 10 battles",
}


class FakeClock:
    def __init__(self, t: float = 10_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


class Sandbox:
    """One throwaway chaos engine + session. Nothing is saved; no hooks, no chat."""

    def __init__(self, profile: Profile, content: Content, seed: int = 7):
        self.clock = FakeClock()
        self.start = datetime(2026, 12, 9, 20, 0).astimezone()
        self.rng = random.Random(seed)
        self.events: list[tuple[str, dict]] = []
        self.content = content
        self.engine = Engine(profile, clock=self.clock, rng=self.rng)
        self.engine.dry_run = True
        self.engine.add_listener(lambda e: self.events.append(("chaos", e)))
        try:
            calibration = load_calibration()          # read only: the overlay lines up with Jack's HUD
        except Exception:
            calibration = {}
        regions = resolve_regions(profile, *STAGE, calibration)
        game = next(iter(profile.processes), "")
        self.ctrl = Controller(self.engine, RandomTimer(self.engine, profile.timer_min, profile.timer_max,
                                                        enabled=False),
                               Wheel(self.engine, profile.spin_seconds),
                               InputFilter(profile.hotkeys, lambda name: None),
                               lambda: game, regions, STAGE, settings=None, settings_path=None)
        self.session = Session(lambda e: self.events.append(("live", e)),
                               {m.id: m.raw for m in content.modes.values()},
                               now=lambda: self.start + timedelta(seconds=self.clock() - 10_000.0),
                               clock=self.clock)
        self.ship: dict | None = None

    # -- driving ------------------------------------------------------------------------------
    def chaos(self, *cmds: str) -> None:
        for c in cmds:
            self.ctrl.command(c)
        self.ctrl.step()

    def wait(self, seconds: float) -> None:
        self.clock.advance(seconds)
        self.ctrl.step()

    def effect(self) -> str | None:
        """A visible effect to show off (one with a screen cover, else any)."""
        effects = list(self.engine.effects.values())
        covered = [e for e in effects if e.regions]
        pick = self.rng.choice(covered or effects) if effects else None
        if pick:
            self.chaos(f"effect/{pick.id}")
        return pick.id if pick else None

    def play(self, n: int, outcome: str, survived: bool) -> None:
        self.ship = SHIPS[(n - 1) % len(SHIPS)]
        self.session.start_battle(self.ship)
        self.wait(60 * 12)
        self.session.end_battle()
        self.session.save_result({"outcome": outcome, "survived": survived})

    # -- states ----------------------------------------------------------------------------------
    def selector_state(self) -> dict:
        ship = self.ship
        return {"state": "locked" if ship else "idle", "locked": ship, "result": ship,
                "locked_meta": {"label": "Worst ships", "challenge": None} if ship else None,
                "result_meta": ({"label": "Worst ships", "joke": "from the worst ships pool."}
                                if ship else None),
                "history": [], "card_seconds": 12}

    def live_state(self, settings: dict | None = None) -> dict:
        from .app import DEFAULT_SETTINGS, mode_list
        from .layout import GAME_BOX, SOURCES
        return {**self.session.snapshot(), "settings": settings or DEFAULT_SETTINGS,
                "content": self.content.summary(), "modes": mode_list(self.content),
                "selector": {"status": "ready", "error": None}, "notices": [], "save_error": None,
                "hotkeys": {}, "headless": True, "stage": list(STAGE), "preview": True,
                "sources": SOURCES, "game_box": GAME_BOX}

    def states(self) -> dict:
        return {"live": self.live_state(), "chaos": self.ctrl.state(), "selector": self.selector_state()}


RESULTS = [("win", True), ("loss", False), ("win", False), ("draw", True), ("loss", True),
           ("win", True), ("win", True), ("loss", False), ("win", True), ("loss", False)]


def scenario_list() -> list[dict]:
    return [{"id": k, "name": v} for k, v in SCENARIOS.items()]


def scenario(sid: str, profile: Profile, content: Content) -> dict:
    if sid not in SCENARIOS:
        raise KeyError(sid)
    sb = Sandbox(profile, content)
    sb.session.new_game("freeplay", {"battles": 10}, archive=False)
    if sid in ("in_battle", "result", "vote", "finished"):
        for n in range(1, (11 if sid == "finished" else 4)):
            sb.play(n, *RESULTS[n - 1])
    if sid in ("in_battle", "result", "vote"):
        sb.chaos("start")
        sb.ship = SHIPS[3]
        sb.session.start_battle(sb.ship)
        sb.wait(200)
    if sid == "in_battle":
        sb.effect()
        sb.wait(4)
    elif sid == "result":
        sb.wait(600)
        sb.session.end_battle()
    elif sid == "vote":
        sb.chaos("mode", "spin")
        sb.wait(6)
    return {"id": sid, "name": SCENARIOS[sid], "states": sb.states(),
            "events": [{"m": m, "e": e} for m, e in sb.events[-30:]]}


def simulate(profile: Profile, content: Content, battles: int = 10) -> dict:
    """A whole game as a list of frames: {at (s of playback), states, events}. ~4 s per battle."""
    battles = max(1, min(int(battles), 20))
    sb = Sandbox(profile, content, seed=11)
    frames: list[dict] = []
    at = 0.0

    def frame(gap: float) -> None:
        nonlocal at
        at += gap
        events = [{"m": m, "e": e} for m, e in sb.events]
        sb.events.clear()
        frames.append({"at": round(at, 2), "states": sb.states(), "events": events})

    sb.session.new_game("freeplay", {"battles": battles}, archive=False)
    sb.chaos("start")
    frame(0)
    for n in range(1, battles + 1):
        sb.ship = SHIPS[(n - 1) % len(SHIPS)]
        sb.session.start_battle(sb.ship)
        frame(1.2)
        sb.wait(120)
        if n % 2:
            sb.effect()
            sb.wait(1)
            frame(1.2)
            sb.wait(60)
            frame(1.0)
        sb.wait(600)
        sb.session.end_battle()
        frame(0.8)
        outcome, survived = RESULTS[(n - 1) % len(RESULTS)]
        sb.session.save_result({"outcome": outcome, "survived": survived})
        frame(0.8)
    frame(1.5)
    return {"battles": battles, "frames": frames}


def backgrounds(directory: Path) -> list[dict]:
    """Jack's screenshots in data/live/preview/ (battle_*.png / port_*.png); empty if none."""
    if not directory.is_dir():
        return []
    out = []
    for p in sorted(directory.iterdir()):
        if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file():
            kind = "port" if p.stem.lower().startswith(("port", "intermission")) else "battle"
            out.append({"name": p.stem, "url": f"/preview/bg/{p.name}", "kind": kind})
    return out
