"""The battle loop every mode runs on (docs/build/04-battle-loop-and-content.md).

Phases:
    intermission ──Start battle──▶ battle ──End battle──▶ result ──Save result──▶ intermission … finished
                                     │
                                     └──Cancel (started by mistake)──▶ intermission

- Start battle while the result form is still open saves that battle's result as it stands (outcome
  unknown) first, so a forgotten form never blocks the next battle.
- Every change sets ``dirty``; the app saves state.json on the main loop, not on every tick.
- A finished game (or one replaced by a new game) is archived for History.

Pure Python: the clock and the event sink are injected, so tests drive it directly.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime

from .modes import MODE_CLASSES, Mode
from .titles import DEFAULT_TITLE, TITLES, game_title

OUTCOMES = ("win", "loss", "draw")
STATE_VERSION = 1
MAX_NOTE = 200
MAX_SHIP_NAME = 60
# How the ship is chosen, picked at game setup (any mode). "pick": Jack chooses, no selector;
# "spin": the selector spins every battle (its lock is cleared when the battle ends);
# "keep": spin once and keep that ship until Jack spins again.
SHIP_RULES = {"pick": "My pick", "spin": "Spin every battle", "keep": "Spin once, keep the ship"}
DEFAULT_SHIPS = {"rule": "spin", "preset": None}
# What /intermission shows over the port (Jack, 9 Dec). Changeable mid-game; a new game keeps the last choice.
BETWEEN = {"panels": "Panels", "selector": "Ship selector only", "nothing": "Nothing"}


REPLAY_KEYS = ("outcome", "survived", "damage", "kills", "spotting", "potential", "assists", "captures",
               "finished")
TANK_KEYS = ("outcome", "survived", "damage", "kills", "assistance", "blocked", "spotted", "xp",
             "xp_total", "xp_bonus", "mastery", "team_share")
# A Tanks replay's clock starts about 10 s after the game's log says we entered the battle
REPLAY_AFTER = 10.0
MATCH_SECONDS = 45.0
MATCH_BY_HAND = 120.0        # the battle was started with a hotkey or button, so its time is rougher


class SessionError(ValueError):
    """An action that doesn't make sense right now (the message is shown on the dashboard)."""


def clean_ships(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    rule = raw.get("rule") or DEFAULT_SHIPS["rule"]
    if rule not in SHIP_RULES:
        raise SessionError("Ship rule: pick one of the options")
    preset = raw.get("preset") or None
    if preset is not None:
        preset = str(preset)[:40]
    return {"rule": rule, "preset": None if rule == "pick" else preset}


def clean_between(raw) -> str:
    value = raw or "panels"
    if value not in BETWEEN:
        raise SessionError("Between battles: pick one of the options")
    return value


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class Session:
    def __init__(self, emit: Callable[[dict], None], rules: dict[str, dict],
                 now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
                 clock: Callable[[], float] = time.time, title: str = DEFAULT_TITLE):
        self.emit = emit
        self.title = TITLES[title]            # every game of this session belongs to it
        self.rules = rules                    # mode id → rules dict (from the mode files)
        self.now = now
        self.clock = clock
        self.dirty = False
        self.game: dict = {}
        self.mode: Mode | None = None
        self.new_game("freeplay", {}, archive=False, announce=False)
        self.dirty = False

    # -- helpers ---------------------------------------------------------------------------------
    @property
    def phase(self) -> str:
        return self.game["phase"]

    @property
    def mode_id(self) -> str:
        return self.game["mode"]

    @property
    def battles(self) -> list[dict]:
        return self.game["battles"]

    @property
    def has_battles(self) -> bool:
        """Deleted ones count: they can still come back."""
        return bool(self.battles or self.game.get("deleted"))

    def _event(self, type_: str, **payload) -> None:
        self.emit({"type": type_, "game": self.game.get("id"), **payload})

    def _changed(self) -> None:
        self.dirty = True

    def _need(self, *phases: str, doing: str) -> None:
        if self.phase not in phases:
            raise SessionError(f"Can't {doing} now ({self.phase.replace('_', ' ')})")

    # -- games -----------------------------------------------------------------------------------
    def new_game(self, mode: str = "freeplay", options: dict | None = None, archive: bool = True,
                 announce: bool = True, ships: dict | None = None, between: str | None = None) -> dict | None:
        """Start a fresh game. Returns the previous game's record if it had battles (to archive)."""
        cls = MODE_CLASSES.get(mode)
        if cls is None or mode not in self.rules:
            raise SessionError(f"Unknown mode {mode!r}")
        if self.game and self.phase in ("battle", "result"):
            raise SessionError("Finish the current battle first (End battle, then save the result)")
        clean = cls.check_options(self.rules[mode], options or {})
        # no spin in this title: Jack picks
        ship_rule = clean_ships(ships if self.title.spin else {"rule": "pick"})
        shown = clean_between(between or (self.game or {}).get("between"))
        previous = self.record() if archive and self.game and self.has_battles else None
        if previous and self.phase != "finished":
            previous["ended"] = _iso(self.now())
            previous["finished"] = False
        start = self.now()
        self.mode = cls(self.rules[mode], clean)
        self.game = {
            "version": STATE_VERSION,
            "id": start.strftime("%Y%m%d-%H%M%S") + self.title.id_suffix,
            "title": self.title.id,
            "mode": mode,
            "mode_name": cls.name,
            "options": clean,
            "ships": ship_rule,
            "between": shown,
            "started": _iso(start),
            "ended": None,
            "phase": "intermission",
            "battles": [],
            "current": None,
            "marks": [],
        }
        if announce:
            self._event("game_start", mode=mode, options=clean, ships=ship_rule)
        self._changed()
        return previous

    def freshen(self) -> None:
        """Jack came to this title: a game nothing has happened in yet starts now, not days ago."""
        if self.phase == "intermission" and not self.battles and not self.game["marks"]:
            start = self.now()
            self.game["id"] = start.strftime("%Y%m%d-%H%M%S") + self.title.id_suffix
            self.game["started"] = _iso(start)
            self._changed()

    def end_game(self) -> dict:
        self._need("intermission", doing="end the game")
        self.game["phase"] = "finished"
        self.game["ended"] = _iso(self.now())
        record = self.record()
        self._event("game_end", summary=record["summary"], battles=len(self.battles))
        self._changed()
        return record

    def record(self) -> dict:
        """The whole game as stored in history."""
        summary = self.mode.summary(self.battles) if self.mode else {}
        return {**self.game, "finished": self.phase == "finished", "summary": summary,
                "mode_state": self.mode.to_dict() if self.mode else {}}

    # -- the battle loop ----------------------------------------------------------------------
    def start_battle(self, ship: dict | None = None) -> dict:
        if self.phase == "result":                       # forgotten form: keep what we know
            self.save_result({})
        self._need("intermission", doing="start a battle")
        # a deleted battle's number is never used again: results and analytics find a battle by it
        n = max((b["n"] for b in [*self.battles, *self.game.get("deleted", [])]), default=0) + 1
        self.mode.before_battle(n)
        battle = {"n": n, "ship": ship, "started": _iso(self.now()), "t0": self.clock(),
                  "ended": None, "seconds": None, "outcome": None, "survived": None, "note": ""}
        self.game["current"] = battle
        self.game["phase"] = "battle"
        self._event("battle_start", n=n, ship=(ship or {}).get("name"))
        self._changed()
        return battle

    def end_battle(self) -> dict:
        self._need("battle", doing="end the battle")
        b = self.game["current"]
        b["ended"] = _iso(self.now())
        b["seconds"] = round(max(0.0, self.clock() - b["t0"]), 1)
        self.game["phase"] = "result"
        self._event("battle_end", n=b["n"], seconds=b["seconds"])
        self._changed()
        return b

    def cancel_battle(self) -> None:
        self._need("battle", "result", doing="cancel the battle")
        b = self.game["current"]
        self.game["current"] = None
        self.game["phase"] = "intermission"
        self._event("battle_cancelled", n=b["n"])
        self._changed()

    def save_result(self, payload: dict) -> dict:
        self._need("result", doing="save a result")
        b = self.game["current"]
        self._apply_result(b, payload)
        b.pop("t0", None)
        self.battles.append(b)
        self.game["current"] = None
        self.mode.after_battle(b)
        self._event("battle_result", n=b["n"], outcome=b["outcome"], survived=b["survived"],
                    ship=(b.get("ship") or {}).get("name"), note=b["note"] or None)
        if self.mode.finished(len(self.battles)):
            self.game["phase"] = "intermission"
            self.end_game()
        else:
            self.game["phase"] = "intermission"
        self._changed()
        return b

    def edit_result(self, n: int, payload: dict) -> dict:
        for b in self.battles:
            if b["n"] == n:
                self._apply_result(b, payload)
                self._event("result_edited", n=n, outcome=b["outcome"], survived=b["survived"])
                self._changed()
                return b
        raise SessionError(f"No battle {n}")

    def delete_battle(self, n: int, back: bool = False) -> None:
        """Take a saved battle out of the game, or put a deleted one ``back`` where it was."""
        deleted = self.game.setdefault("deleted", [])
        source, target = (deleted, self.battles) if back else (self.battles, deleted)
        b = next((b for b in source if b["n"] == n), None)
        if b is None:
            raise SessionError("That battle isn't there any more")
        source.remove(b)
        target.append(b)
        target.sort(key=lambda b: b["n"])
        self._changed()

    @staticmethod
    def _apply_result(b: dict, payload: dict) -> None:
        if "outcome" in payload:
            outcome = payload["outcome"] or None
            if outcome is not None and outcome not in OUTCOMES:
                raise SessionError("Outcome must be win, loss or draw")
            b["outcome"] = outcome
        if "survived" in payload:
            s = payload["survived"]
            b["survived"] = None if s is None or s == "" else bool(s)
        if "note" in payload:
            b["note"] = str(payload["note"] or "")[:MAX_NOTE]
        if "ship_name" in payload:                    # typed by Jack ("My pick", or a correction)
            name = " ".join(str(payload["ship_name"] or "").split())[:MAX_SHIP_NAME]
            if not name:
                b["ship"] = None
            elif not b.get("ship") or b["ship"].get("name") != name:
                b["ship"] = {"name": name}

    def attach_replay(self, info: dict, ship: dict | None = None) -> dict | None:
        """What the replays folder knows about a battle (map, battle type, replay file): onto the
        battle in progress or waiting for its result, else the latest saved one that has none yet.
        The ship only fills a gap; Jack's own choice is never replaced."""
        b = self.game.get("current") if self.game else None
        if b is None:
            b = next((x for x in reversed(self.battles) if not x.get("replay_file")), None)
        if b is None:
            return None
        for k in ("map", "battle_type", "replay_file"):
            if info.get(k):
                b[k] = info[k]
        if ship and not b.get("ship"):
            b["ship"] = ship
        self._changed()
        return b

    # -- Tanks: results name their battle by when it started ----------------------------------------
    def _all(self) -> list[dict]:
        current = self.game.get("current")
        return ([current] if current else []) + list(reversed(self.battles))

    def battle_entered(self, at: float) -> dict | None:
        """The battle the game's log says we entered at this time."""
        return next((b for b in self._all() if b.get("entered") == at), None)

    def battle_for_replay(self, at: float, replay_file: str) -> dict | None:
        """The battle a replay belongs to, however late it comes. None when it isn't one of ours."""
        for b in self._all():
            if b.get("replay_file") == replay_file:
                return b
        near = []
        for b in self._all():
            entered = b.get("entered")
            start = entered if entered is not None else datetime.fromisoformat(b["started"]).timestamp()
            off = abs(at - REPLAY_AFTER - start)
            if off <= (MATCH_SECONDS if entered is not None else MATCH_BY_HAND) and not b.get("replay"):
                near.append((off, b["n"], b))
        return min(near)[2] if near else None

    def know(self, b: dict, info: dict, ship: dict | None = None) -> None:
        """What the game's files say about this battle. The tank replaces one the app worked out, never
        a name Jack typed."""
        for k in ("entered", "map", "battle_type", "replay_file"):
            if info.get(k) is not None:
                b[k] = info[k]
        now = b.get("ship") or {}
        if ship and now.get("ship_id") == ship["ship_id"] is not None:
            b["ship"] = {**now, **ship}                       # as spun: keep how it was chosen
        elif ship and (not now or "ship_id" in now):
            b["ship"] = ship
        self._changed()

    def fill(self, b: dict, results: dict) -> None:
        """What the app found out about a battle's result, where Jack hasn't said."""
        filled = [k for k in ("outcome", "survived") if b[k] is None and results.get(k) is not None]
        for k in filled:
            b[k] = results[k]
        if filled and b is not self.game.get("current"):
            self._event("result_edited", n=b["n"], outcome=b["outcome"], survived=b["survived"])
        if filled:
            self._changed()

    def tank_results(self, b: dict, results: dict) -> None:
        """A finished battle's numbers. They fill in the result and survival unless Jack already has."""
        b["replay"] = {k: results.get(k) for k in TANK_KEYS}
        self.fill(b, results)
        self._event("replay_results", n=b["n"], outcome=results.get("outcome"),
                    survived=results.get("survived"), kills=results.get("kills"))
        self._changed()

    def attach_results(self, replay_file: str, results: dict) -> dict | None:
        """Numbers read from a finished replay, onto the battle with that replay file (current or
        saved) as `battle["replay"]`. They fill in the result and survival unless Jack already has. A
        replay he left early doesn't know who won, and if he left afloat it doesn't know if he lasted."""
        current = self.game.get("current") if self.game else None
        pool = ([current] if current else []) + list(reversed(self.battles))
        b = next((x for x in pool if x.get("replay_file") == replay_file), None)
        if b is None:
            return None
        b["replay"] = {k: results.get(k) for k in REPLAY_KEYS}
        afloat = results.get("survived") and results.get("outcome") is None
        self.fill(b, {**results, "survived": None} if afloat else results)
        self._event("replay_results", n=b["n"], outcome=results.get("outcome"),
                    survived=results.get("survived"), kills=results.get("kills"))
        self._changed()
        return b

    def mark(self, note: str = "") -> dict:
        """'Mark a moment' (Ctrl+Alt+F3): a timestamp for the edit."""
        current = self.game.get("current")
        mark = {"at": _iso(self.now()), "battle": current["n"] if current else None,
                "note": str(note or "")[:MAX_NOTE]}
        self.game["marks"].append(mark)
        self._event("moment_marked", battle=mark["battle"], note=mark["note"] or None)
        self._changed()
        return mark

    def set_between(self, value) -> None:
        self.game["between"] = clean_between(value)
        self._changed()

    def mode_action(self, name: str, payload: dict) -> None:
        self.mode.action(name, payload)
        self._changed()

    # -- state -----------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        g = self.game
        current = g["current"]
        limit = self.mode.battle_limit() if self.mode else 0
        shown = dict(current) if current else None
        if shown is not None:
            shown.pop("t0", None)
            shown["no"] = len(g["battles"]) + 1
        return {
            "game": g["id"], "title": self.title.id, "words": self.title.words,
            "can": {"auto_battles": self.title.auto_battles, "spin": self.title.spin,
                    "chaos": self.title.chaos},
            "mode": g["mode"], "mode_name": g["mode_name"],
            "options": g["options"],
            "ships": g.get("ships") or dict(DEFAULT_SHIPS),
            "between": g.get("between") or "panels",
            "phase": g["phase"], "started": g["started"], "ended": g["ended"],
            "battle_no": len(g["battles"]) + (1 if current else 0),
            "battle_limit": limit,
            "current": shown,
            # "no" is the number to show: it has no gaps where a battle was deleted
            "battles": [{**{k: v for k, v in b.items() if k != "t0"}, "no": i}
                        for i, b in enumerate(g["battles"], 1)],
            "marks": g["marks"][-20:],
            "mode_state": self.mode.snapshot() if self.mode else {},
            "summary": self.mode.summary(g["battles"]) if self.mode else {},
        }

    def to_dict(self) -> dict:
        return {"game": self.game, "mode_state": self.mode.to_dict() if self.mode else {}}

    def restore(self, data: dict) -> None:
        """Put back a saved game. Raises SessionError if it doesn't fit this version."""
        game = data.get("game")
        if not isinstance(game, dict) or game.get("version") != STATE_VERSION:
            raise SessionError("saved game is from another version")
        if game_title(game) != self.title.id:
            raise SessionError("saved game belongs to the other game")
        mode = game.get("mode")
        cls = MODE_CLASSES.get(mode)
        if cls is None or mode not in self.rules:
            raise SessionError(f"saved game uses an unknown mode {mode!r}")
        needed = {"id", "phase", "battles", "current", "marks", "options", "started"}
        if missing := needed - set(game):
            raise SessionError(f"saved game is missing {', '.join(sorted(missing))}")
        self.mode = cls.from_dict(self.rules[mode], data.get("mode_state") or {"options": game["options"]})
        try:
            game["ships"] = clean_ships(game.get("ships"))   # games saved before the ship rule
        except SessionError:
            game["ships"] = dict(DEFAULT_SHIPS)
        if game.get("between") not in BETWEEN:
            game["between"] = "panels"                         # games saved before the option
        game["title"] = self.title.id                          # games saved before the switch
        self.game = game
        if game["current"] is not None and not isinstance(game["current"].get("t0"), (int, float)):
            game["current"]["t0"] = self.clock()     # wall-clock seconds, so it survives a restart
        self.dirty = False
