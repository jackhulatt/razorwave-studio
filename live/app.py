"""The live app: one program for the whole stream (chaos engine + ship selector + game modes).

Built from the existing pieces rather than changing them: the chaos Engine/Controller, the
SelectorApp (given the shared log and feed), and the battle-loop Session.

Threads:
- main loop (Tk ``after`` on Windows, a plain loop with ``--headless``): every 50 ms steps the chaos
  controller, handles queued live commands, saves state when it changed, publishes state
- HTTP threads: chaos commands go on the chaos controller's own queue; live commands go on this
  app's queue and wait (with a timeout) for the main loop's answer; selector commands use the
  selector's own lock
- selector worker: starts the selector (Wargaming data can take a few seconds) and ticks its spin
- hook thread (Windows): hotkeys; kill clears instantly there, everything else is queued

Nothing here blocks the main loop: saving is a small atomic write, and a failed save is reported
on the dashboard instead of stopping anything.
"""

from __future__ import annotations

import base64
import copy
import json
import os
import queue
import random
import shutil
import signal
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from chaos import settings as chaos_settings
from chaos.chat import Removal
from chaos.config import Profile, load_calibration, load_profile, resolve_regions
from chaos.controller import Controller
from chaos.engine import Engine
from chaos.eventlog import EventLog
from chaos.inputs import InputFilter
from chaos.keys import parse_hotkey
from chaos.server import PUSHED_EVENTS as CHAOS_PUSHED
from chaos.triggers import RandomTimer, Wheel

from . import corner, layout
from .alerts import Alerts
from .aloud import Words, spoken
from .averages import Averages
from .broadcast import MARKERS, Broadcast, battle_info
from .commands import PLATFORMS, Commands, command_name
from .content import Content, ContentError, chaos_effect_info, load_content
from .feed import Feed, SharedModule
from .games import GameWatcher, title_to_pick
from .microphone import Microphone
from .modes import MODE_CLASSES
from .monitor import Monitor
from .obs import ObsSwitcher
from .predictions import ACTIONS, LONGEST, QUESTIONS, TWITCH_TRIES, Predictions
from .predictions import COMMANDS as POINT_COMMANDS
from .replays import badges, late
from .replays.build import fetch_names, named, wait_for_build
from .replays.header import BATTLE_TYPES, DEFAULT_TYPES
from .replays.reader import ReadError, read_results, scripts_dir
from .replays.stats import ReplayStats
from .replays.stats import summarise as summarise_replays
from .replays.watcher import WatcherThread, find_replays_folder
from .scenes import SceneFollower, SceneWatcher
from .screens import SCREEN_KEYS, SCREENS, Screens
from .session import BETWEEN, SHIP_RULES, Session, SessionError
from .sky import CLEAR, DUSK, sky_at
from .store import StateStore, write_json_atomic
from .supporters import Supporters, read_event
from .tanks.grinds import Grinds, GrindThread
from .tanks.pictures import Pictures
from .tanks.replay import read_replay
from .tanks.stats import TankStats
from .tanks.vehicles import Vehicles, tag_name
from .tanks.watcher import TanksThread, find_game
from .titles import DEFAULT_TITLE, ROLES, SCENE_KEYS, TITLES, Title, game_title, scene_for, scene_roles
from .voice import LIMIT, Voice
from .votes import Votes, asking, read_vote

DATA_DIR = Path("data") / "live"
PORT = 8765
TICK_SECONDS = 0.05
REEL_SECONDS = 5.0                   # chaos/web/overlay.html keeps the result up for 4.5, then slides it away
REPLY_TIMEOUT = 3.0
STAGE = (2560, 1440)                   # the overlay canvas (Jack streams at 1440p)

# New hotkeys, next to the chaos ones (Ctrl+Alt+F7-F12) and the selector's (F5, F6).
LIVE_HOTKEYS = {
    "battle_start": "ctrl+alt+f1",
    "battle_end": "ctrl+alt+f2",
    "mark": "ctrl+alt+f3",
    "ship_spin": "ctrl+alt+f5",
    "ship_lock": "ctrl+alt+f6",
    "alert_skip": "ctrl+alt+backspace",  # not a letter: letting go of one mid-turn would never reach the game
}

CARD_SECONDS = corner.QUEUE_S                       # how long a new result has before the next one's card
CARD_HOURS = 12                                     # an older result isn't tonight's "last battle"
CHAT_AWAKE = 1800.0                                 # a chat quiet for longer: nobody to announce to
CHAOS_POSTS = ("CHAOS ROLL:", "CHAOS VOTE (")       # the bot's own posts: not someone chatting
SHIP_KNOWN = 30.0                                   # the game says which vehicle it is by then
BET_FROM = 60.0                                     # a battle older than this is too far in to bet on
RESULT_DUE = 1800.0                                 # a battle left early is over by then
STATS_AGAIN = 30.0                                  # how often Wargaming is asked while a result is due
STATS_EVERY = 30.0                                  # seconds between replays folder rescans

SELECTOR_PUSHED = {"ship_spin_start", "ship_spin_result", "ship_locked", "ship_cleared",
                   "ship_session_reset", "ship_preset", "ship_refresh", "ship_error"}

# Overlay settings (positions and looks), saved in data/live/settings.json.
DEFAULT_SETTINGS = {
    "marker_keys": {},
    "marker_back": 0,
    "hud": "flat",                                # flat | synthwave (Jack chose flat, 9 Dec)
    "ticks": "stamp",                             # stamp | fill | cross (decided in preview)
    "sounds": True,
    # the stream look (Jack, 10 Dec: clearer, less corporate): soft | flat, font, framed-port backdrop.
    # Tried and saved in /preview (live/web/look.js has the fonts)
    "look": {"style": "nightfall", "font": "montserrat", "backdrop": "nightfall"},
    # the bottom bar between battles: the current activity, or Jack's own text ("Ranked grind")
    # youtube/twitch/kofi: channel handles shown in the bottom bar with the platform's logo; empty hides one
    "topic": {"mode": "activity", "text": "", "youtube": "@RazorwaveTV", "twitch": "@RazorwaveTV",
              "kofi": "ko-fi.com/razorwavetv"},
    "battle_widget": {"map": True, "type": True, "number": True, "tier": True, "class": True,
                      "nation": True, "footer": "auto", "text": ""},
    # the cards that take turns in the top right corner between battles (live/corner.py)
    "corner": dict.fromkeys(corner.KINDS, True),
    # OBS scene switching (Jack, 9 Dec: bigger facecam between battles). Off until Jack picks the scenes.
    # The password is OBS_WEBSOCKET_PASSWORD in .env, never here.
    # Each overlay element is its own OBS browser source (live/layout.py), placed in OBS by Jack.
    # Each title has its own two scenes (live/titles.py); being on one also picks the title.
    "obs": {"enabled": False, "host": "localhost", "port": 4455, **dict.fromkeys(SCENE_KEYS, ""),
            "follow": False, "sample": False, **dict.fromkeys(SCREEN_KEYS, ""), "stream_preset": ""},
    # battles start and end by themselves from the WoWS replays folder (M1b; Q19, Q20). folder "" finds
    # it in the usual install places; types are header matchGroups (live/replays/header.py)
    "replays": {"enabled": True, "folder": "", "defs": "", "types": list(DEFAULT_TYPES)},
    # the same for World of Tanks, from its log and replays (live/tanks/). folder "" finds the game
    "tanks": {"enabled": True, "folder": ""},
}
HUD_STYLES = ("synthwave", "flat")
TOPIC_MODES = ("activity", "text")
TOPIC_TEXT_MAX = 60
WIDGET_FOOTERS = ("auto", "topic", "objective", "selection", "results", "grind", "custom", "hidden")
HANDLE_KEYS = ("youtube", "twitch", "kofi")
HANDLE_MAX = 30
LOOK_CHOICES = {"style": ("combined", "nightfall", "soft", "flat"),
                "font": ("montserrat", "inter", "anton", "nunito", "lexend", "atkinson",
                         "fredoka", "rubik", "outfit"),
                "backdrop": ("charcoal", "nightfall", "slate", "navy", "plum", "paper")}
TICK_STYLES = ("stamp", "fill", "cross")


def clean_settings(raw: dict, base: dict) -> dict:
    """Merge ``raw`` into ``base`` after checking it; raises ValueError with a readable message."""
    out = {**base,
           "look": {**DEFAULT_SETTINGS["look"],
                    **(base.get("look") if isinstance(base.get("look"), dict) else {})},
           "topic": {**DEFAULT_SETTINGS["topic"],
                     **(base.get("topic") if isinstance(base.get("topic"), dict) else {})},
           "obs": {**DEFAULT_SETTINGS["obs"],
                   **(base.get("obs") if isinstance(base.get("obs"), dict) else {})},
           "replays": {**DEFAULT_SETTINGS["replays"],
                       **(base.get("replays") if isinstance(base.get("replays"), dict) else {})},
           "tanks": {**DEFAULT_SETTINGS["tanks"],
                     **(base.get("tanks") if isinstance(base.get("tanks"), dict) else {})}}
    if not isinstance(raw, dict):
        raise ValueError("Settings must be an object")
    if unknown := set(raw) - set(DEFAULT_SETTINGS):
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    keys = raw.get("marker_keys", out.get("marker_keys", {}))
    if not isinstance(keys, dict) or any(
            k not in MARKERS or v not in [f"ctrl+shift+f{i}" for i in range(1, 13)]
            for k, v in keys.items()):
        raise ValueError("Invalid marker shortcut")
    out["marker_keys"] = dict(keys)
    back = raw.get("marker_back", out.get("marker_back", 0))
    if type(back) is not int or back not in (0, 30, 60, 120):
        raise ValueError("Invalid marker offset")
    out["marker_back"] = back
    # settings from before the overlay was split into OBS sources: placed in OBS now (10 Dec)
    out.pop("widget", None)
    out.pop("layout", None)
    widget = dict(DEFAULT_SETTINGS["battle_widget"])
    saved = base.get("battle_widget")
    if isinstance(saved, dict):
        widget.update(saved)
    changes = raw.get("battle_widget", {})
    if not isinstance(changes, dict):
        raise ValueError("Battle widget settings must be an object")
    for key, value in changes.items():
        if key == "footer":
            if value not in WIDGET_FOOTERS:
                raise ValueError("Unknown battle widget footer")
        elif key == "text" and isinstance(value, str):
            value = " ".join(value.split())
            if len(value) > TOPIC_TEXT_MAX:
                raise ValueError("Widget text must be 60 characters or fewer")
        elif key == "text" or key not in DEFAULT_SETTINGS["battle_widget"] or not isinstance(value, bool):
            raise ValueError(f"Invalid battle widget setting: {key}")
        widget[key] = value
    out["battle_widget"] = widget
    saved, changes = base.get("corner"), raw.get("corner", {})
    if not isinstance(changes, dict) or any(k not in corner.KINDS or not isinstance(v, bool)
                                            for k, v in changes.items()):
        raise ValueError("Invalid corner card setting")
    out["corner"] = {**DEFAULT_SETTINGS["corner"], **(saved if isinstance(saved, dict) else {}), **changes}
    for gone in ("camera_source", "game_source"):
        out["obs"].pop(gone, None)
    if "hud" in raw:
        if raw["hud"] not in HUD_STYLES:
            raise ValueError(f"hud must be one of {', '.join(HUD_STYLES)}")
        out["hud"] = raw["hud"]
    if "ticks" in raw:
        if raw["ticks"] not in TICK_STYLES:
            raise ValueError(f"ticks must be one of {', '.join(TICK_STYLES)}")
        out["ticks"] = raw["ticks"]
    if "sounds" in raw:
        out["sounds"] = bool(raw["sounds"])
    if "obs" in raw:
        out["obs"] = _clean_obs(raw["obs"], out["obs"])
    if "topic" in raw:
        out["topic"] = _clean_topic(raw["topic"], out["topic"])
    if "replays" in raw:
        out["replays"] = _clean_replays(raw["replays"], out["replays"])
    if "tanks" in raw:
        out["tanks"] = _clean_tanks(raw["tanks"], out["tanks"])
    if "look" in raw:
        if not isinstance(raw["look"], dict):
            raise ValueError("look must be an object")
        for key, value in raw["look"].items():
            if key not in LOOK_CHOICES:
                raise ValueError(f"Unknown look setting: {key}")
            if value not in LOOK_CHOICES[key]:
                raise ValueError(f"look.{key} must be one of {', '.join(LOOK_CHOICES[key])}")
            out["look"][key] = value
    return out


def _clean_topic(raw, base: dict) -> dict:
    out = dict(base)
    if not isinstance(raw, dict):
        raise ValueError("topic must be an object")
    if unknown := set(raw) - set(DEFAULT_SETTINGS["topic"]):
        raise ValueError(f"Unknown bottom bar setting(s): {', '.join(sorted(unknown))}")
    if "mode" in raw:
        if raw["mode"] not in TOPIC_MODES:
            raise ValueError(f"topic.mode must be one of {', '.join(TOPIC_MODES)}")
        out["mode"] = raw["mode"]
    if "text" in raw:
        text = " ".join(str(raw["text"]).split())          # one line, no stray spaces or control characters
        if len(text) > TOPIC_TEXT_MAX:
            raise ValueError(f"Bottom bar text: {TOPIC_TEXT_MAX} characters at most")
        out["text"] = text
    for key in HANDLE_KEYS:
        if key in raw:
            handle = "".join(str(raw[key]).split())         # a handle has no spaces
            if len(handle) > HANDLE_MAX:
                name = "Ko-fi" if key == "kofi" else key.capitalize()
                raise ValueError(f"{name} handle: {HANDLE_MAX} characters at most")
            out[key] = handle
    return out


def _clean_replays(raw, base: dict) -> dict:
    out = dict(base)
    if not isinstance(raw, dict):
        raise ValueError("replays must be an object")
    if unknown := set(raw) - set(DEFAULT_SETTINGS["replays"]):
        raise ValueError(f"Unknown replays setting(s): {', '.join(sorted(unknown))}")
    if "enabled" in raw:
        out["enabled"] = bool(raw["enabled"])
    if "folder" in raw:
        folder = str(raw["folder"] or "").strip().strip('"')
        if len(folder) > 260 or any(c in folder for c in "\0\n\r"):
            raise ValueError("Replays folder: a folder path, e.g. D:\\Games\\World_of_Warships\\replays")
        out["folder"] = folder
    if "defs" in raw:
        defs = str(raw["defs"] or "").strip().strip('"')
        if len(defs) > 260 or any(c in defs for c in "\0\n\r"):
            raise ValueError("Game definitions: a folder path, e.g. C:\\wows-defs\\res")
        out["defs"] = defs
    if "types" in raw:
        types = raw["types"]
        if not isinstance(types, list) or any(t not in BATTLE_TYPES for t in types):
            raise ValueError(f"replays.types: any of {', '.join(BATTLE_TYPES)}")
        out["types"] = [t for t in BATTLE_TYPES if t in types]
    return out


def _clean_tanks(raw, base: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("tanks must be an object")
    if unknown := set(raw) - set(DEFAULT_SETTINGS["tanks"]):
        raise ValueError(f"Unknown tanks setting(s): {', '.join(sorted(unknown))}")
    out = dict(base)
    if "enabled" in raw:
        out["enabled"] = bool(raw["enabled"])
    if "folder" in raw:
        folder = str(raw["folder"] or "").strip().strip('"').rstrip("\\/")
        if len(folder) > 260 or any(c in folder for c in "\0\n\r"):
            raise ValueError("World of Tanks folder: a folder path, e.g. D:\\Games\\World_of_Tanks_ASIA")
        if folder.lower().endswith(("\\replays", "/replays")):       # its replays folder is fine too
            folder = folder[:-len("/replays")]
        out["folder"] = folder
    return out


def _clean_obs(raw, base: dict) -> dict:
    out = dict(base)
    if not isinstance(raw, dict):
        raise ValueError("obs must be an object")
    if unknown := set(raw) - set(DEFAULT_SETTINGS["obs"]):
        raise ValueError(f"Unknown OBS setting(s): {', '.join(sorted(unknown))}")
    for key in ("follow", "sample"):
        if key in raw:
            if type(raw[key]) is not bool:
                raise ValueError("Expected an on/off setting")
            out[key] = raw[key]
    if "enabled" in raw:
        out["enabled"] = bool(raw["enabled"])
    if "host" in raw:
        host = str(raw["host"]).strip()
        if not host or len(host) > 100 or any(c in host for c in "/ :@"):
            raise ValueError("OBS host: a computer name or address, e.g. localhost")
        out["host"] = host
    if "port" in raw:
        try:
            port = int(raw["port"])
        except (TypeError, ValueError):
            raise ValueError("OBS port must be a number") from None
        if not 1 <= port <= 65535:
            raise ValueError("OBS port must be between 1 and 65535")
        out["port"] = port
    for key in (*SCENE_KEYS, *SCREEN_KEYS, "stream_preset"):
        if key in raw:
            out[key] = str(raw[key] or "").strip()[:100]
    return out


def live_hotkeys(profile: Profile, markers=None) -> dict:
    """The chaos profile's hotkeys plus the live ones, refusing a combination used twice."""
    merged = dict(profile.hotkeys)
    used = {(frozenset(h.modifiers), h.key): name for name, h in merged.items()}
    for name, combo in {**LIVE_HOTKEYS, **{"marker/"+k: v for k, v in (markers or {}).items()}}.items():
        hk = parse_hotkey(combo)
        clash = used.get((frozenset(hk.modifiers), hk.key))
        if clash:
            raise ValueError(f"Hotkey {combo} is used for both {clash} and {name}")
        merged[name] = hk
        used[(frozenset(hk.modifiers), hk.key)] = name
    return merged


def mode_list(content: Content) -> list[dict]:
    """The modes the dashboard can start (a mode file plus its code), with their setup forms."""
    return [{"id": m.id, "name": m.name, "description": m.description,
             "setup": MODE_CLASSES[m.id].setup_schema(m.raw)}
            for m in content.modes.values() if m.id in MODE_CLASSES]


def console_line(event: dict) -> None:
    e = event
    text = {
        "game_start": lambda: f"new game: {e['mode']}",
        "game_end": lambda: f"game over ({e['battles']} battles)",
        "battle_start": lambda: f"battle {e['n']} started" + (f" in {e['ship']}" if e.get("ship") else ""),
        "battle_end": lambda: f"battle {e['n']} ended after {e['seconds']:.0f}s: fill in the result",
        "battle_cancelled": lambda: f"battle {e['n']} cancelled",
        "battle_result": lambda: f"battle {e['n']}: {e['outcome'] or 'result not given'}"
                                 + ("" if e["survived"] is None else
                                    (", survived" if e["survived"] else ", sunk")),
        "moment_marked": lambda: "moment marked" + (f": {e['note']}" if e.get("note") else ""),
        "live_error": lambda: f"! {e['error']}",
    }.get(e["type"])
    if text:
        print("  " + text(), flush=True)


@dataclass
class _Call:
    cmd: str
    payload: dict
    done: threading.Event = field(default_factory=threading.Event)
    reply: dict | None = None
    error: Exception | None = None


class SelectorWorker(threading.Thread):
    """Starts a title's selector off the main loop and ticks its spin. If it can't start (no account
    yet, no database, Wargaming down) the rest of the app carries on and the Ships tab says why."""

    def __init__(self, factory: Callable[..., object] | None, port: int, log: Callable[[dict], None],
                 hub, title: Title):
        super().__init__(name=f"live-selector-{title.id}", daemon=True)
        self.factory, self.port, self.log, self.hub, self.title = factory, port, log, hub, title
        self.app = None
        self.status = "off" if factory is None else "starting"
        self.error: str | None = None
        self._halt = threading.Event()

    def info(self) -> dict:
        return {"status": self.status, "error": self.error}

    def run(self) -> None:
        if self.factory is None:
            return
        try:
            app = self.factory(port=self.port, log=self.log, hub=self.hub, quiet=True)
        except SystemExit as exc:            # SelectorApp's "no account yet" message
            self.status, self.error = "unavailable", str(exc)
            return
        except Exception as exc:
            self.status, self.error = "unavailable", f"{type(exc).__name__}: {exc}"
            return
        self.app = app
        self.status = "loading"
        try:
            app.refresh(fetch=True)
        except Exception as exc:
            self.error = (f"couldn't ask Wargaming for the {self.title.words['port']} ({exc}); "
                          "using stored data")
            try:
                app.refresh(fetch=False)
            except Exception as exc2:
                self.status = "unavailable"
                self.error = f"couldn't load your {self.title.words['vehicles']}: {exc2}"
                return
        self.status = "ready"
        while not self._halt.wait(0.1):
            try:
                with app.lock:
                    before = app.ctl.state
                    app.ctl.tick()
                    changed = app.ctl.state != before
                if changed:
                    app.publish_state()
                if sync := getattr(app, "sync", None):
                    sync()
            except Exception as exc:          # keep ticking; report once
                self.error = f"selector tick: {exc!r}"

    def stop(self) -> None:
        self._halt.set()

    def command(self, cmd: str, payload: dict) -> dict:
        if self.app is None or self.status not in ("ready", "loading"):
            raise ValueError(f"The {self.title.words['vehicle']} spin isn't available "
                             f"({self.error or self.status})")
        return self.app.command(cmd, payload)

    def hotkey(self, action: str) -> None:
        if self.app is not None and self.status == "ready":
            self.app.on_hotkey(action)


def summarise_game(games: list[dict]) -> dict | None:
    """Facts about the newest game (newest first) with at least one battle with a result."""
    for g in games:
        done = [b for b in g.get("battles") or [] if b.get("outcome")]
        if not done:
            continue
        ships: dict[str, int] = {}
        for b in done:
            name = (b.get("ship") or {}).get("name")
            if name:
                ships[name] = ships.get(name, 0) + 1
        top = max(ships.items(), key=lambda kv: kv[1])[0] if ships else None
        return {
            "date": g.get("ended") or g.get("started"), "mode_name": g.get("mode_name") or "",
            "played": len(done), "wins": sum(b["outcome"] == "win" for b in done),
            "outcomes": [b["outcome"] for b in done][-12:],
            "most_played": top, "most_played_count": ships.get(top, 0) if top else 0,
        }
    return None


class LiveApp:
    def __init__(self, profile: Profile, *, data_dir: Path = DATA_DIR, port: int = PORT,
                 headless: bool = False, dry_run: bool = False, start: bool = False,
                 screen: tuple[int, int] = STAGE, focus: Callable[[], str] | None = None,
                 regions=None, chaos_settings_path: Path | None = chaos_settings.SETTINGS_FILE,
                 content_dirs: tuple[Path, Path | None] | None = None,
                 selector_factory: Callable[..., object] | None = None,
                 tank_selector_factory: Callable[..., object] | None = None,
                 clock: Callable[[], float] = time.monotonic, rng: random.Random | None = None,
                 log: EventLog | None = None, obs: ObsSwitcher | None = None):
        self.profile, self.port, self.headless = profile, port, headless
        self.microphone = Microphone()
        self.data_dir = data_dir
        self.notices: list[str] = []
        self.replay_note = self.tank_note = ""
        self.read_results = read_results          # tests swap in a stub
        # a ship's random battles so far, from Wargaming; None (tests, previews): results never come late
        self.ship_stats: Callable[[int], dict] | None = None
        self._stats_asked: dict[int, float] = {}
        # replays folder, ship and kind of ship → what's on it; None (tests, previews): not looked for
        self.ship_build: Callable[[Path, int, str | None], dict] | None = None
        self.read_tries, self.read_wait = 4, 2.0   # the game can still be writing the replay
        self.calls: queue.SimpleQueue[_Call | tuple[str, dict]] = queue.SimpleQueue()
        self.feed = Feed({"chaos": CHAOS_PUSHED, "selector": SELECTOR_PUSHED})
        # the latest chat lines from Streamer.bot, for the chat overlay element (nothing is saved)
        self.chat_lines: deque[dict] = deque(maxlen=40)
        self.chat_lock = threading.Lock()         # lines arrive on the chat thread and are removed on ours
        self.feed.set_state("chat", {"lines": []})
        self.log = log or EventLog.for_session(data_dir / "logs")
        self.store = StateStore(data_dir)

        # content (refuses to start on a broken file: the message lists every problem)
        self._content_dirs = content_dirs
        self.content: Content = self._load_content()
        self.broadcast = Broadcast(data_dir, preview=headless or dry_run)
        self._last_scene = None

        # chaos
        self.engine = Engine(profile, clock=clock, rng=rng)
        self.engine.dry_run = dry_run or headless
        self.engine.add_listener(lambda e: self.log({"tool": "chaos", "mode": self.mode_id, **e}))
        self.engine.add_listener(lambda e: self.feed.publish("chaos", e))
        self.engine.add_listener(self._broadcast_effect)
        self._reel_until = 0.0                    # the reel stays up for a moment once it has landed
        self.engine.add_listener(self._reel_landed)
        self.hotkeys = live_hotkeys(profile)
        self.filt = InputFilter(self.hotkeys, self.on_hotkey)
        if regions is None:
            regions = resolve_regions(profile, *screen, load_calibration())
        game = next(iter(profile.processes), "")
        self.ctrl = Controller(
            self.engine, RandomTimer(self.engine, profile.timer_min, profile.timer_max,
                                     enabled=profile.timer_enabled),
            Wheel(self.engine, profile.spin_seconds), self.filt,
            focus or (lambda: game), regions, screen, str(self.log.path),
            settings=chaos_settings.load(chaos_settings_path) if chaos_settings_path else None,
            settings_path=chaos_settings_path, start=start)

        settings, problem = self.store.load_settings()
        if problem:
            self.notices.append(problem)
        # one game (battle loop) per title, so their results never mix; `session` is the current title's.
        # A saved game comes back, chaos effects never do
        self.sessions = {t: Session(lambda e, t=t: self._session_event(e, t), self._rules(), title=t)
                         for t in TITLES}
        saved = (settings or {}).get("title")
        self.title_id = saved if saved in TITLES else DEFAULT_TITLE
        self.pending_title: tuple[str, str] | None = None     # (title, "obs" | "dashboard"), after a battle
        self.follower = SceneFollower(clock)
        self._uncounted = False                      # a Warships battle played while on another title
        for t in TITLES:
            self._restore(t)
        try:
            # saved settings are the base, not a change: keys an older version saved are dropped
            self.settings = clean_settings({}, {**DEFAULT_SETTINGS, **(settings or {})})
            self.marker_hotkeys = live_hotkeys(profile, self.settings["marker_keys"])
        except ValueError as exc:
            self.notices.append(f"overlay settings ignored: {exc}")
            self.settings = clean_settings({}, DEFAULT_SETTINGS)
            self.marker_hotkeys = self.hotkeys
        self._last_marker_key = ("", -1.0)

        # one selector per title; the pages see the one for the game being played
        self.vehicles = Vehicles(data_dir / "wot-vehicles.json")
        self.tank_pictures = Pictures(self._tanks_folder)
        if tank_selector_factory is not None:
            tank_selector_factory = partial(tank_selector_factory, vehicles=self.vehicles,
                                            root=self._tanks_folder, facts=lambda: self.tank_facts)
        # what the spin's goal filters follow: grind targets, and tanks played and Aces earned since the start
        self.tank_facts = {"targets": frozenset(), "played": frozenset(), "aces": frozenset()}
        self.selector_feed = SharedModule(self.feed, "selector", self.title_id)
        self.selectors = {
            tid: SelectorWorker(factory, port, lambda rec: self.log({**rec, "mode": self.mode_id}),
                                self.selector_feed.source(tid), TITLES[tid])
            for tid, factory in (("wows", selector_factory), ("wot", tank_selector_factory))}
        self.signing_in = ""                         # the title whose Wargaming sign-in is under way

        # OBS scenes (started by the run functions, like the selector)
        self.obs = obs or ObsSwitcher(os.environ.get("OBS_WEBSOCKET_PASSWORD", ""), self._obs_status)
        self.monitor = Monitor(self.broadcast, self._auto_start, getattr(self.obs, "password", ""), clock)
        self.obs.configure(self.settings["obs"]["host"], self.settings["obs"]["port"])
        if self.settings["obs"]["enabled"]:          # new run, maybe new page code: refresh OBS's sources
            self.obs.refresh_pages(port, self.settings["obs"]["battle_scene"] if not headless else "")
        # the live OBS scene picks the title (started by the Windows run function)
        self.scenes = SceneWatcher(self._scene_address, getattr(self.obs, "password", ""),
                                   lambda scene: self.calls.put(("obs_live_scene", {"scene": scene})))
        # so does opening a game (started by the Windows run function)
        self.open_games: frozenset[str] = frozenset()
        self._first_scene = True                     # OBS's scene when the app started hasn't counted yet
        self.games = GameWatcher(lambda titles: self.calls.put(("open_games", {"titles": titles})))
        # the replays folder (started by the run functions, like the selector)
        self.replays = WatcherThread(lambda: self.settings["replays"],
                                     lambda kind, h: self.calls.put((f"replay_{kind}", h)),
                                     lambda rec: self.log({"tool": "live", "mode": self.mode_id, **rec}))
        # World of Tanks: its log and replays (started by the Windows run function)
        self.tanks = TanksThread(lambda: self.settings["tanks"],
                                 lambda kind, h: self.calls.put((f"tank_{kind}", h)), self.vehicles)
        self.tank_stats = TankStats()
        # what Jack is grinding towards (started by the Windows run function)
        self.grinds_path = data_dir / "grinds.json"
        saved = self._read_saved(self.grinds_path, "the grinds")
        if isinstance(saved, dict) and saved.get("version") == 1:       # an older app can't read the new file
            shutil.copy2(self.grinds_path, data_dir / "grinds-v1.json")
        self.grinds = Grinds(self.vehicles, saved)
        self.grinds_wanted = self.grinds.wanted()
        self._tank_fact(targets=self.grinds_wanted["shown"])
        self.grind_thread = GrindThread(lambda: self.grinds_wanted, self._tanks_folder,
                                        lambda kind, d: self.calls.put((f"grinds_{kind}", d)),
                                        lambda: getattr(self.selectors["wot"].app, "account_id", None))
        # Starting soon, Be right back and Stream ending, with their countdowns
        self.screens_path = data_dir / "screens.json"
        self.screens = Screens(self._read_saved(self.screens_path, "the screens and countdowns"))
        # chat commands and their answers; `post_chat` is set by the Windows run function
        self.commands_path = data_dir / "commands.json"
        self.commands = Commands(self._read_saved(self.commands_path, "the chat commands"))
        # game → ship or tank → what's on it: from the game mod in Tanks, from the battle's file in Warships
        self.builds: dict[str, dict[int, dict]] = {t: {} for t in TITLES}
        self.post_chat: Callable[[str, str], object] | None = None      # (text, platform)
        # win or loss, for points; the last two are set by the Windows run function too
        self.predictions_path = data_dir / "predictions.json"
        self.predictions = Predictions(self._read_saved(self.predictions_path, "the predictions and points"))
        # a question from the dashboard, answered in both chats
        self.votes = Votes()
        # people who tip on Ko-fi or subscribe on Twitch
        self.supporters_path = data_dir / "supporters.json"
        self.supporters = Supporters(self._read_saved(self.supporters_path, "the supporters"))
        # a card on stream for each follow, sub, raid...
        self.alerts_path = data_dir / "alerts.json"
        self.alert_words_path = data_dir / "alert-words.txt"
        self.alerts = Alerts(self._read_saved(self.alerts_path, "the alerts"), words=self._read_words())
        self.voice: Voice | None = None            # set by the Windows run function: reads messages out
        self.averages = Averages(data_dir / "damage.json")
        self.run_action: Callable[[str, dict], bool] | None = None
        self.list_actions: Callable[[], bool] | None = None
        self.youtube_at = float("-inf")                                 # the last YouTube message
        # facts across the whole replays folder for the side panel's cards; rescanned at most every
        # STATS_EVERY seconds (only new files are read)
        self.replay_stats_reader = ReplayStats()
        # the corner's cards about this month (its thread is started by the Windows run function)
        self.months: dict[str, list[dict]] = {t: [] for t in TITLES}
        self.month_reader = corner.MonthReader(
            data_dir / "ship-results.json", lambda: self.title_id, self._month_wanted,
            lambda: any(s.phase == "battle" for s in self.sessions.values()),
            lambda path: self.read_results(path, self.settings["replays"].get("defs", "")),
            lambda title, battles: self.calls.put(("month", {"title": title, "battles": battles})))
        self.sky, self._sky_live = DUSK, False       # behind Nightfall's cards, and whether that was live
        self._month_cards: tuple = ()                # (what they were made from, the cards)
        self._ship_cards: dict[int, dict] = {}
        self._corner_kinds: tuple = ()               # the cards in this round, and when it began
        self._corner_since = 0.0
        self._spent: tuple | None = None             # the spin whose battle is over ("My pick" in Warships)
        self._replay_stats: dict | None = None
        self._replay_stats_at = float("-inf")
        self._stop = threading.Event()
        self.publish()

    @property
    def selector(self) -> SelectorWorker:
        return self.selectors[self.title_id]

    # -- setup helpers -------------------------------------------------------------------------
    def _load_content(self) -> Content:
        base, override = self._content_dirs or (None, None)
        kwargs = {"chaos_effects": chaos_effect_info(self.profile)}
        if base is not None:
            kwargs.update(base=base, override=override)
        return load_content(**kwargs)

    def _rules(self) -> dict[str, dict]:
        return {mid: m.raw for mid, m in self.content.modes.items()}

    def _restore(self, title: str) -> None:
        session = self.sessions[title]
        data, problem = self.store.load(title)
        if problem:
            self.notices.append(problem)
        if not data:
            return
        try:
            session.restore(data)
        except SessionError as exc:
            self.notices.append(f"saved game not restored: {exc}")
            return
        if title != self.title_id:
            return
        g = session.game
        where = {"battle": "a battle was in progress", "result": "a result was waiting to be saved"}
        self.notices.append(f"Restored game {g['id']} ({g['mode_name']}, {len(g['battles'])} battles"
                            + (f"; {where[g['phase']]}" if g["phase"] in where else "") + ")")
        self.log({"tool": "live", "mode": self.mode_id, "type": "game_restored", "game": g["id"],
                  "phase": g["phase"], "battles": len(g["battles"])})

    @property
    def title(self):
        return TITLES[self.title_id]

    @property
    def session(self) -> Session:
        return self.sessions[self.title_id]

    @property
    def mode_id(self) -> str:
        return self.session.mode_id if hasattr(self, "sessions") else "freeplay"

    # -- the title (Warships or Tanks) -----------------------------------------------------------
    def _set_title(self, title: str, source: str) -> None:
        """Jack chose a title ("dashboard"), went to one of its scenes ("obs") or opened the
        game ("game"). During a battle, or while a result is waiting, it's applied afterwards."""
        if title not in TITLES:
            raise ValueError("Pick one of the games")
        if title == self.title_id:
            self.pending_title = None
        elif not self._can_leave():
            self.pending_title = (title, source)
        else:
            self._switch_title(title, source)

    def _can_leave(self) -> bool:
        """Between battles. A battle left early may wait minutes for its result; it's saved as it
        stands, and the result finds it later."""
        s = self.session
        if s.phase == "result" and self._result_comes(s.game["current"]):
            self._save_result(s, {})
        return s.phase not in ("battle", "result")

    def _switch_title(self, title: str, source: str) -> None:
        settings = {**self.settings, "title": title}
        if not self.store.save_settings(settings):
            raise ValueError(self.store.last_error or "couldn't save the game choice")
        self.settings, self.title_id, self.pending_title = settings, title, None
        self.selector_feed.show(title)
        self.replay_note = self.tank_note = ""
        self._replay_stats_at = float("-inf")        # the cards are about the other game now
        self.session.freshen()
        self.log({"tool": "live", "mode": self.mode_id, "type": "title", "title": title, "source": source})
        self._link_game()
        if source == "dashboard":                    # from OBS, Jack is on the scene he wants
            self._obs_scene("battle" if self.session.phase == "battle" else "between")
        elif source == "game":
            self._leave_other_scene()

    def _open_games(self, titles: frozenset[str]) -> None:
        """A game opened or closed. Only that moment counts, so a scene or the dashboard can still choose
        the other one afterwards."""
        title = title_to_pick(self.open_games, titles)
        self.open_games = titles
        if title:
            self._set_title(title, "game")

    def _leave_other_scene(self) -> None:
        """OBS is on the other game's scene: go to this game's. Break and other scenes are left alone."""
        title, _role = scene_roles(self.settings["obs"]).get(self.follower.scene, (None, ""))
        if title and title != self.title_id:
            self._obs_scene("battle" if self.session.phase == "battle" else "between")

    def _scenes_tell_titles(self) -> bool:
        return {title for title, _role in scene_roles(self.settings["obs"]).values() if title} == set(TITLES)

    def _chaos_in_the_way(self) -> bool:
        """A chaos vote or roll is on stream, where the alerts go. Pausing chaos freezes a vote, so a paused
        one doesn't count: alerts would wait for as long as Jack's away."""
        role = scene_roles(self.settings["obs"]).get(self.follower.scene, (None, "battle"))[1]
        if role != "battle" or self.follower.scene in self._screen_scenes():
            return False                             # viewers can't see it: chaos is only in the battle scene
        ctrl = self.ctrl
        if ctrl.run_state == "running" and (ctrl.vote or ctrl.wheel.pending):
            return True
        return ctrl.run_state in ("running", "paused") and self.engine.clock() < self._reel_until

    def _port_showing(self) -> bool:
        """The port or garage may be on screen. OBS's scene decides where it's known, or else the game."""
        scene = self.follower.scene
        role = scene_roles(self.settings["obs"]).get(scene, (None, None))[1]
        if self._scene_address() is None or not (role or scene in self._screen_scenes()):
            return self.session.phase != "battle"
        return role == "between" or self.follower.clock() - self.follower.since < CLEAR

    def _move_sky(self) -> None:
        """The sky for the time streamed. Nobody should see it change, so it waits until the port is off
        screen, apart from when the stream starts or stops."""
        streamed = self.monitor.stream.get("duration_ms")
        live, now = streamed is not None, sky_at(streamed)
        if now != self.sky and (live != self._sky_live or not self._port_showing()):
            self.sky = now
        self._sky_live = live

    def _screen_scenes(self) -> set[str]:
        """The OBS scenes with only a full-screen page: Starting soon, Be right back, Stream ending."""
        cfg = self.settings["obs"]
        return {cfg[key] for key in SCREEN_KEYS if cfg[key]} - set(scene_roles(cfg))

    def _scene_address(self) -> tuple[str, int] | None:
        """Where to read the live scene, or None when nothing depends on it."""
        cfg = self.settings["obs"]
        wanted = self._scenes_tell_titles() or self._screen_scenes()
        return (cfg["host"], cfg["port"]) if cfg["enabled"] and wanted else None

    def _live_scene(self, scene: str) -> None:
        settled = self.follower.see(scene)
        if settled is None or self._scene_address() is None or not self._scenes_tell_titles():
            return
        title, _role = scene_roles(self.settings["obs"]).get(settled, (None, ""))
        first, self._first_scene = self._first_scene, False
        if first and self.open_games == {self.title_id}:
            self._leave_other_scene()                # left over from last time: the open game decides
        elif title:                                  # break and other scenes leave the title alone
            self._set_title(title, "obs")

    # -- events ----------------------------------------------------------------------------------
    def _reel_landed(self, event: dict) -> None:
        if event["type"] == "spin_result":
            self._reel_until = self.engine.clock() + REEL_SECONDS

    def _broadcast_effect(self, event):
        if event["type"] in ("effect_start", "effect_end", "vote_start", "vote_end",
                             "vote_cast", "vote_cancelled"):
            self.broadcast.capture(event["type"], effect=event.get("effect") or event.get("result"),
                                   platform=event.get("platform"), voters=event.get("voters"),
                                   decided_by=event.get("decided_by"))

    def _session_event(self, event: dict, title: str | None = None) -> None:
        """`title`: the session it came from (a late replay result can belong to the other one)."""
        session = self.sessions[title or self.title_id]
        self.log({"tool": "live", "mode": session.mode_id, **event})
        self.feed.publish("live", event)
        console_line(event)
        if self.broadcast.active:
            fields = {**event, "mode": session.mode_id}
            n = event.get("n", event.get("battle"))
            if n is not None:
                fields["n"] = n
                current = session.game.get("current")
                battle = current if current and current["n"] == n else next(
                    (b for b in reversed(session.battles) if b["n"] == n), None)
                if battle:
                    fields.update(battle_info(battle))
                    if event["type"] == "replay_results":
                        fields.update(battle.get("replay") or {})
            self.broadcast.capture(event["type"], **fields)

    def _error(self, message: str) -> None:
        self._session_event({"type": "live_error", "error": message})

    # -- commands (any thread) ----------------------------------------------------------------
    def call(self, cmd: str, payload: dict | None = None, timeout: float = REPLY_TIMEOUT) -> dict:
        """Run a live command on the main loop and wait for its answer."""
        c = _Call(cmd, dict(payload or {}))
        self.calls.put(c)
        if not c.done.wait(timeout):
            raise TimeoutError("The app is busy; try again")
        if c.error is not None:
            raise c.error
        return c.reply or {}

    def chaos_command(self, cmd: str) -> None:
        if not self.title.chaos and cmd != "kill":
            raise ValueError(f"Chaos is off in {self.title.name}")
        self.ctrl.command(cmd)

    def chaos_settings(self, raw: dict) -> None:
        self.ctrl.update_settings(raw)

    def selector_command(self, cmd: str, payload: dict) -> dict:
        if not self.title.spin:
            raise ValueError(f"There's no {self.title.words['vehicle']} spin yet")
        return self.selector.command(cmd, payload)

    def on_hotkey(self, name: str) -> None:
        """Hook thread: must return quickly. kill has already cleared blocking in the filter."""
        if name.startswith("marker/"):
            now = time.monotonic()
            last, at = self._last_marker_key
            self._last_marker_key = (name, now)
            if last != name or now - at > 0.7:
                self.calls.put(("marker", {"category": name[7:]}))
        elif name in LIVE_HOTKEYS:
            self.calls.put((name, {}))
        elif self.title.chaos or name == "kill":
            self.ctrl.command(name)

    # -- main loop -------------------------------------------------------------------------------
    def step(self) -> None:
        self.broadcast.tick()
        try:
            self.monitor.tick(self.settings["obs"])
        except (ValueError, TypeError, KeyError):
            self.monitor.status = "Tracking error · check settings"
        if not self.title.chaos and (self.engine.active or self.ctrl.run_state in ("running", "paused")):
            self.ctrl.command("kill")                 # clears everything and hides the overlay
        self.feed.set_state("chaos", self.ctrl.step())
        while True:
            try:
                item = self.calls.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, _Call):
                try:
                    item.reply = self.handle(item.cmd, item.payload)
                except (SessionError, ValueError, LookupError, TypeError) as exc:
                    item.error = exc if isinstance(exc, (ValueError, LookupError)) else ValueError(str(exc))
                except Exception as exc:                  # never kill the loop over one command
                    item.error = ValueError(f"{type(exc).__name__}: {exc}")
                finally:
                    item.done.set()
            else:
                try:
                    self.handle(*item)
                except (SessionError, ValueError, LookupError) as exc:
                    self._error(str(exc))
                except Exception as exc:
                    self._error(f"{item[0]}: {exc!r}")
        if self.pending_title and self._can_leave():
            title, source = self.pending_title
            self.pending_title = None
            try:
                self._switch_title(title, source)
            except ValueError as exc:
                self._error(str(exc))
        for title, session in self.sessions.items():
            if session.dirty:
                session.dirty = False
                if not self.store.save(session.to_dict(), title):
                    self._error(self.store.last_error or "couldn't save the game")
        self._queue_cards()
        if self.grinds.dirty:
            self.grinds.dirty = False
            try:
                write_json_atomic(self.grinds_path, self.grinds.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the grinds: {exc.strerror or exc}")
        if self.screens.dirty:
            self.screens.dirty = False
            try:
                write_json_atomic(self.screens_path, self.screens.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the countdown: {exc.strerror or exc}")
        self._watch_results()
        self._watch_predictions()
        if self.votes.due():
            self._close_vote()
        self.ctrl.chat_busy = self.votes.current is not None
        if self.post_chat is not None and not self.engine.dry_run:
            for platform in PLATFORMS:
                if text := self.commands.reminder(platform, self.title_id, CHAT_AWAKE):
                    self._announce(text, platform)
        scene, ending = self.follower.scene, self.settings["obs"]["ending_scene"]
        self.alerts.away = "" if scene not in self._screen_scenes() else "end" if scene == ending else "wait"
        self.alerts.muted = not self.settings["sounds"]
        self.alerts.voice = self.voice and self.voice.ask
        self.alerts.chaos = self._chaos_in_the_way()
        self._move_sky()
        self.alerts.tick()
        self.ctrl.timer_waits = self.alerts.current is not None
        if self.alerts.dirty:
            self.alerts.dirty = False
            try:
                write_json_atomic(self.alerts_path, self.alerts.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the alerts: {exc.strerror or exc}")
        if self.supporters.dirty:
            self.supporters.dirty = False
            try:
                write_json_atomic(self.supporters_path, self.supporters.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the supporters: {exc.strerror or exc}")
        if self.predictions.dirty:
            self.predictions.dirty = False
            try:
                write_json_atomic(self.predictions_path, self.predictions.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the predictions: {exc.strerror or exc}")
        if self.commands.dirty:
            self.commands.dirty = False
            try:
                write_json_atomic(self.commands_path, self.commands.to_dict())
            except OSError as exc:
                self._error(f"couldn't save the chat commands: {exc.strerror or exc}")
        self.grinds_wanted = self.grinds.wanted()
        self._tank_fact(targets=self.grinds_wanted["shown"])
        self.filt.hotkeys = self.marker_hotkeys if self.broadcast.active else self.hotkeys
        self.publish()

    def _auto_start(self, metadata, started):
        self.broadcast.command("start", metadata, automatic=True, started=started)
        self._link_game()

    def _link_game(self):
        s = self.session
        self._last_scene = None
        self.broadcast.capture("game_start", game=s.game["id"], mode=s.mode_id)
        if s.game.get("current"):
            self.broadcast.capture("battle_info", game=s.game["id"], mode=s.mode_id,
                                   **battle_info(s.game["current"]))

    def handle(self, cmd: str, p: dict) -> dict:
        s = self.session
        if cmd == "marker":
            event = self.broadcast.marker(p.get("category"), self.settings["marker_back"],
                                          self.monitor.clocks)
            return {"offset": event["data"]["stream_ms"]}
        if cmd.startswith("broadcast/"):
            action = cmd.split("/", 1)[1]
            if (action == "end" and self.broadcast.active and self.settings["obs"]["follow"]
                    and not self.broadcast.preview):
                self.handle("settings", {"obs": {"follow": False}})
            self.broadcast.command(action, p)
            if action == "start":
                self._link_game()
        elif cmd == "title":
            self.follower.settle()
            self._set_title(str(p.get("title", "")), "dashboard")
            return {"title": self.title_id, "pending": bool(self.pending_title)}
        elif cmd == "obs_live_scene":
            self._live_scene(p["scene"])
        elif cmd == "open_games":
            self._open_games(frozenset(p["titles"]))
        elif cmd == "battle_start":
            s.start_battle(None if self._ship_rule() == "pick" else self._locked_ship())
            self._obs_scene("battle")
        elif cmd == "battle_end":
            self._end_battle()
        elif cmd in ("replay_start", "replay_end", "replay_replay"):
            self._replay_event(cmd.removeprefix("replay_"), p)
        elif cmd == "replay_results":
            self._replay_results(p)
        elif cmd == "ship_build":
            self.builds[DEFAULT_TITLE][p["ship_id"]] = p["build"]
        elif cmd == "ship_stats":                     # from Wargaming
            self._stats_in(p["ship_id"], p["now"])
        elif cmd == "month":                          # from the month reader
            self.months[p["title"]] = p["battles"]
        elif cmd.startswith("tank_"):                 # from the watcher
            self._tank_event(cmd.removeprefix("tank_"), p)
        elif cmd.startswith("grinds_"):               # from the grind thread
            self._grinds_found(cmd.removeprefix("grinds_"), p)
        elif cmd == "screen":
            self.screens.command(p)
        elif cmd == "chat_command":                   # from Streamer.bot
            self._chat_command(p)
        elif cmd == "chat_seen":
            self.commands.seen(p["platform"])
            if p["platform"] == "youtube":
                self.youtube_at = self.predictions.clock()
                if self.predictions.on:
                    self.predictions.chatted(p["uid"])
        elif cmd == "vote_cast":
            if self.votes.cast(p["platform"], p["uid"], p["text"]):
                self.broadcast.capture("vote_cast", platform=p["platform"])
        elif cmd == "vote_open":
            if self.ctrl.vote:
                raise ValueError("A chaos vote is open. Try again when it's over")
            text = self.votes.open(p)
            self.ctrl.chat_busy = True
            self.votes.current["sent"] = self._post_vote(text)
        elif cmd == "vote_preview":
            vote = read_vote(p)
            return {"text": asking(vote, vote["seconds"])}
        elif cmd == "vote_again":
            self.votes.current["sent"] = self._post_vote(self.votes.again())
        elif cmd == "vote_close":
            self._close_vote()
        elif cmd == "vote_cancel":
            self.votes.cancel()
        elif cmd == "chat_clear":                     # by hand, on the dashboard
            self._remove_chat(lambda line: True)
        elif cmd == "streamerbot":
            self._streamerbot(p["kind"], p["data"])
        elif cmd == "supporters":
            self.supporters.set(p)
        elif cmd == "supporter_add":
            self.supporters.add_by_hand(p.get("name"), p.get("source"))
        elif cmd == "supporter_remove":
            self.supporters.remove(p.get("name"), p.get("source"))
        elif cmd == "alerts":
            self.alerts.set(p)
        elif cmd == "alert_test":
            self.alerts.test(p.get("kind"))
        elif cmd == "alert_take":
            return {"play": self.alerts.take(p.get("id"))}
        elif cmd == "alert_skip":
            self.alerts.clear() if p.get("all") is True else self.alerts.skip(p.get("id"))
        elif cmd == "alert_words":
            if "text" in p:
                text = str(p["text"])
                self.alerts.set_words(Words(text))
                self.alert_words_path.write_text(text, encoding="utf-8")
                with self.chat_lock:
                    self._show_chat()
            return {"text": "\n".join(self.alerts.words.words)}
        elif cmd == "alert_queue":
            self.alerts.change(p.get("do"), p.get("id"), p.get("on"))
        elif cmd == "predictions":
            self.predictions.set(p)
        elif cmd == "prediction_result":              # the dashboard's buttons, when Jack can't wait
            self._prediction_by_hand(p.get("outcome"))
        elif cmd == "prediction_check":
            if self.list_actions is None or not self.list_actions():
                raise ValueError("Streamer.bot isn't connected")
        elif cmd == "commands":
            self.commands.set(p)
        elif cmd == "command_test":                   # the dashboard's test box: never posts
            name = command_name(str(p.get("text") or ""))
            if name is None:
                raise ValueError("Type a command, like !ship")
            return {"reply": self.commands.answer(name, self._chat_facts())}
        elif cmd == "grind_set":
            self.grinds.set(p)
        elif cmd == "grind_hide":
            self.grinds.hide(int(p.get("tank_id") or 0))
        elif cmd == "grind_show":
            self.grinds.hide(int(p.get("tank_id") or 0), False)
        elif cmd == "grind_pin":
            self.grinds.pin(int(p.get("tank_id") or 0), p.get("on") is not False)
        elif cmd == "grind_modules":
            self.grinds.look_up(int(p.get("tank_id") or 0), int(p.get("next_id") or 0))
        elif cmd == "grind_undo":
            self.grinds.take_back()
        elif cmd == "replay_reread":
            self._reread(int(p.get("n", 0)))
        elif cmd == "battle_cancel":
            s.cancel_battle()
            self._obs_scene("between")
        elif cmd == "result":
            self._save_result(s, p)
        elif cmd == "edit_result":
            s.edit_result(int(p.get("n", 0)), p)
        elif cmd == "mark":
            s.mark(p.get("note", ""))
        elif cmd == "new_game":
            previous = s.new_game(str(p.get("mode", "freeplay")), p.get("options") or {},
                                  ships=p.get("ships"), between=p.get("between"))
            if previous:
                self._archive(previous)
            self._set_up_selector(s.game["ships"])
        elif cmd == "end_game":
            self._archive(s.end_game())
        elif cmd == "session_list":
            return {"current": [copy.deepcopy(x.record()) for x in self.sessions.values() if x.has_battles]}
        elif cmd == "session_delete":
            self._delete_session(str(p.get("id") or ""))
        elif cmd == "session_restore":
            if not self.store.delete(str(p.get("id") or ""), back=True):
                raise ValueError("That session isn't in the deleted list")
        elif cmd in ("battle_delete", "battle_restore"):
            self._delete_battle(str(p.get("id") or s.game["id"]), int(p.get("n") or 0),
                                back=cmd == "battle_restore")
        elif cmd == "session_continue":
            self._continue_session(str(p.get("id") or ""))
        elif cmd == "between":
            s.set_between(p.get("value"))
        elif cmd == "mode_action":
            s.mode_action(str(p.get("action", "")), p.get("data") or {})
            self.broadcast.capture("activity", game=s.game["id"], mode=s.mode_id, action=p.get("action"))
        elif cmd == "settings":
            updated = clean_settings(p, self.settings)
            hotkeys = live_hotkeys(self.profile, updated["marker_keys"])
            if not self.store.save_settings(updated):
                raise ValueError(self.store.last_error or "couldn't save settings")
            self.settings, self.marker_hotkeys = updated, hotkeys
            self.obs.configure(self.settings["obs"]["host"], self.settings["obs"]["port"])
        elif cmd == "obs_scene":                    # dashboard "Switch now" buttons
            which = str(p.get("which", ""))
            if which == "game":                     # back from a full-screen scene
                role = "battle" if s.phase == "battle" else "between"
                scene = scene_for(self.settings["obs"], self.title, role)
                if not scene:
                    raise ValueError(f"Pick the {self.title.name} scenes in Settings first")
                self.obs.switch(scene)
                return {"scene": scene}
            if which not in SCENE_KEYS + SCREEN_KEYS:
                raise ValueError(f"which: any of {', '.join(SCENE_KEYS + SCREEN_KEYS)}")
            if not self.settings["obs"][which]:
                raise ValueError("Pick that OBS scene first")
            self.obs.switch(self.settings["obs"][which])   # like clicking it in OBS: it picks the title too
        elif cmd == "reload_content":
            try:
                self.content = self._load_content()
            except ContentError as exc:
                raise ValueError(str(exc)) from None
            for session in self.sessions.values():
                session.rules = self._rules()
            return {"message": "Content reloaded", "summary": self.content.summary()}
        elif cmd == "dismiss_notices":
            self.notices.clear()
        elif cmd == "ship_spin":
            self._need_spin()
            self.selector.hotkey("spin")
        elif cmd == "ship_lock":
            self._need_spin()
            self.selector.hotkey("lock")
        else:
            raise LookupError(f"Unknown command {cmd!r}")
        return {}

    # -- the session manager (the dashboard's Sessions tab) --------------------------------------
    def _between_battles(self, s: Session) -> None:
        if s.phase in ("battle", "result"):
            raise ValueError(f"Finish the current {s.title.name} battle first")

    def _delete_session(self, game_id: str) -> None:
        """Out of the list and off the overlays. The file is kept, so it can come back. Deleting the
        current session starts a fresh one with the same setup."""
        s = next((x for x in self.sessions.values() if x.game["id"] == game_id and x.has_battles), None)
        if s:
            self._between_battles(s)
            if self.store.archive(s.record()) is None:
                raise ValueError(self.store.last_error or "couldn't save the session")
        if not self.store.delete(game_id):
            raise ValueError("That session isn't there any more")
        if s:
            s.new_game(s.mode_id, s.game["options"], archive=False, ships=s.game["ships"])

    def _delete_battle(self, game_id: str, n: int, back: bool) -> None:
        """One battle out of a current or past session, or back into it."""
        s = next((x for x in self.sessions.values() if x.game["id"] == game_id), None)
        if s:
            s.delete_battle(n, back)
            if s.phase != "finished":
                return
        else:
            game = self.store.past_game(game_id)
            if game is None:
                raise ValueError("That session isn't there any more")
            s = Session(lambda _event: None, self._rules(), title=game_title(game))
            s.restore({"game": game, "mode_state": game.get("mode_state")})
            s.delete_battle(n, back)
        if self.store.archive(s.record()) is None:
            raise ValueError(self.store.last_error or "couldn't save the session")
        self._last_stream_key = None                  # same files, new contents

    def _continue_session(self, game_id: str) -> None:
        """Make a past session the current one of its game; the one it replaces goes to the list.
        Its file stays in History until it's saved over, so a crash can't lose it."""
        game = self.store.past_game(game_id)
        if game is None:
            raise ValueError("That session isn't there any more")
        title = game_title(game)
        s = self.sessions[title]
        self._between_battles(s)
        mode_state = game.pop("mode_state", None) or {"options": game.get("options") or {}}
        for key in ("finished", "summary"):
            game.pop(key, None)
        limit = (game.get("options") or {}).get("battles") or 0
        if limit and len(game.get("battles") or []) >= limit:     # it had reached its end: no limit now
            game["options"] = {**game["options"], "battles": 0}
            mode_state = {**mode_state, "options": game["options"]}
        game.update(phase="intermission", ended=None, current=None)
        if s.has_battles and s.game["id"] != game_id and self.store.archive(s.record()) is None:
            raise ValueError(self.store.last_error or "couldn't save the current session")
        s.restore({"game": game, "mode_state": mode_state})
        s.dirty = True
        if title == self.title_id:
            self._set_up_selector(s.game["ships"])
            self._link_game()

    def _save_result(self, s: Session, p: dict) -> None:
        s.save_result(p)
        if s.phase == "finished":
            self._archive(s.record())

    # -- results that come late (live/replays/late.py) ----------------------------------------------
    def _result_comes(self, b: dict) -> bool:
        """The app will find out by itself how this battle went: Tanks from its replay, Warships from
        Wargaming's stats."""
        return "waits" in b or b.get("entered") is not None

    def _watch_results(self) -> None:
        """Save a Warships battle once its result is known, and ask Wargaming about the ones left early."""
        s = self.sessions[DEFAULT_TITLE]
        b = s.game["current"]
        if s.phase == "result" and b["outcome"]:
            self._save_result(s, {})
        now = s.clock()
        for b in [*([s.game["current"]] if s.game["current"] else []), *s.battles]:
            waits, badge = b.get("waits"), b.get("badge_waits")
            if not waits and not badge:
                continue
            age = now - datetime.fromisoformat(b["started"]).timestamp()
            if age > RESULT_DUE:                      # never counted: Jack can still fill it in
                b.pop("waits", None)
                b.pop("badge_waits", None)            # no better badge than before
                s.dirty = True
            elif waits and (waits["before"] is None or b["ended"] and b["outcome"] is None):
                self._ask_stats(waits["ship"], now)
            elif badge and (badge["before"] is None or b["ended"]):
                self._ask_stats(badge["ship"], now)

    def _ask_stats(self, ship_id: int, now: float) -> None:
        if self.ship_stats is None or now - self._stats_asked.get(ship_id, 0) < STATS_AGAIN:
            return
        self._stats_asked[ship_id] = now

        def work():
            try:
                self.calls.put(("ship_stats", {"ship_id": ship_id, "now": self.ship_stats(ship_id)}))
            except Exception as exc:                  # offline, or Wargaming is down: it asks again
                self.log({"tool": "live", "type": "ship_stats_failed", "ship_id": ship_id,
                          "error": f"{type(exc).__name__}: {exc}"[:200]})
        threading.Thread(target=work, name="ship-stats", daemon=True).start()

    def _stats_in(self, ship_id: int, now: dict) -> None:
        s = self.sessions[DEFAULT_TITLE]
        current = s.game["current"]
        waiting = [b for b in [*s.battles, *([current] if current else [])]
                   if (b.get("waits") or {}).get("ship") == ship_id]
        found = late.settle(waiting, now)
        for b, result in found:
            s.fill(b, result)
        hoping = [b for b in [*s.battles, *([current] if current else [])]
                  if (b.get("badge_waits") or {}).get("ship") == ship_id]
        earned = badges.settle(hoping, now)
        for b, badge in earned:
            b["badge"] = badge
            self.log({"tool": "live", "type": "ship_badge", "n": b["n"], "ship_id": ship_id, "badge": badge})
        if (found or earned) and s.phase == "finished":
            self._archive(s.record())                 # the game was over: update its History entry
        if waiting or hoping:
            s.dirty = True

    def _ship_stats(self, ship_id: int) -> dict:
        """Off the main loop. Set as ``ship_stats`` by the Windows run function."""
        app = self.selectors[DEFAULT_TITLE].app
        if app is None or app.client is None:
            raise LookupError("the ship selector isn't ready")
        try:                                          # before the counts, so a new badge has its battle there
            badge = badges.fetch(app.client, app.account_id, ship_id)
        except Exception as exc:                      # the result matters more
            badge = None
            self.log({"tool": "live", "type": "ship_badge_failed", "ship_id": ship_id,
                      "error": f"{type(exc).__name__}: {exc}"[:200]})
        return {**late.fetch(app.client, app.account_id, ship_id), "badge": badge}

    def _find_build(self, ship_id: int | None, kind: str | None) -> None:
        """What's on Jack's ship, for !build (live/replays/build.py). Off the main loop: the game writes it
        while the battle loads."""
        watcher = self.replays.watcher
        if self.ship_build is None or ship_id is None or watcher is None:
            return
        folder = watcher.folder()

        def work():
            try:
                build = self.ship_build(folder, ship_id, kind)
                self.calls.put(("ship_build", {"ship_id": ship_id, "build": build}))
            except Exception as exc:                  # !build says it hasn't got this ship's
                self.log({"tool": "live", "type": "ship_build_failed", "ship_id": ship_id,
                          "error": f"{type(exc).__name__}: {exc}"[:200]})
        threading.Thread(target=work, name="ship-build", daemon=True).start()

    def _ship_build(self, folder: Path, ship_id: int, kind: str | None) -> dict:
        """Off the main loop. Set as ``ship_build`` by the Windows run function."""
        found = wait_for_build(folder, ship_id, scripts_dir(self.settings["replays"].get("defs", "")))
        app = self.selectors[DEFAULT_TITLE].app

        def fetch() -> dict:
            if app is None or app.client is None:
                raise LookupError("the ship selector isn't ready")
            return fetch_names(app.client)
        return named(found, kind, self.data_dir / "ship-build-names.json", fetch)

    def _need_spin(self) -> None:
        if not self.title.spin:
            raise ValueError(f"There's no {self.title.words['vehicle']} spin yet")

    def _end_battle(self) -> None:
        self.session.end_battle()
        # the ship is on the battle already; spin afresh. With "My pick" in Tanks, a spin had the grind
        # cards' corner until now: give it back
        if self._ship_rule() == "spin" or (self.title_id == "wot" and self._ship_rule() == "pick"):
            self._selector_quiet("clear")
        self._spent = self._spin_up()
        self._obs_scene("between")

    def _spin_up(self) -> tuple | None:
        """Which spin's ship has the corner, if any."""
        state = self.feed.state("selector")
        ship = state.get("result")
        spun = (state.get("history") or [{}])[-1]
        return (ship.get("ship_id"), spun.get("at")) if isinstance(ship, dict) else None

    def _replay_event(self, kind: str, h: dict) -> None:
        """From the replays folder. Whichever comes first, hotkey or replay, starts or ends the battle;
        the other only adds what it knows (map, replay file). Battle types Jack hasn't ticked are
        left alone. The folder is Warships': in another title no battle starts, but a replay the game
        finishes late still goes to its own battle."""
        s = self.sessions[DEFAULT_TITLE]
        if self.title_id != DEFAULT_TITLE and kind == "start":
            self.replay_note = f"A Warships battle started, but the app is on {self.title.name}: not counted"
            self._uncounted = True
            return
        if kind == "start":
            self._uncounted = False
        elif self._uncounted:                         # its end and replay belong to no battle here
            return
        info = {"map": h.get("map"), "battle_type": h.get("battle_type"), "replay_file": h.get("replay_file")}
        if h.get("match_group") not in self.settings["replays"]["types"]:
            self.replay_note = (f"{h.get('battle_type')} battle on {h.get('map')}: "
                                "not counted (Settings → Replays)")
            return
        self.replay_note = ""
        if s.game is None:
            return
        if kind == "start":
            ship = self._ship_from_game(h)
            if s.phase in ("intermission", "result"):
                s.start_battle(ship)
                self._obs_scene("battle")
            self._find_build(h.get("ship_id"), ship.get("class_short"))
            battle = s.attach_replay(info, ship)
            if battle:
                self.broadcast.capture("battle_info", game=s.game["id"], mode=s.mode_id,
                                       **battle_info(battle))
                if self.ship_stats is not None and h["match_group"] == late.GROUP and h.get("ship_id"):
                    battle.setdefault("waits", {"ship": h["ship_id"], "before": None})
                    battle.setdefault("badge_waits", {"ship": h["ship_id"], "before": None})
                    self._stats_asked.pop(h["ship_id"], None)          # now, before it can be over
        elif kind == "end":
            if s.phase == "battle":
                s.attach_replay(info)
                self._end_battle()
            elif s.phase == "result":
                s.attach_replay(info)
        elif kind == "replay":
            s.attach_replay(info)
        if kind in ("end", "replay") and h.get("replay_path"):
            self._read_results(h["replay_path"], h["replay_file"])

    # -- World of Tanks (live/tanks/watcher.py) ---------------------------------------------------
    def _tanks_root(self) -> Path | None:
        folder = self.settings["tanks"]["folder"]
        return Path(folder) if folder else self.tanks.found

    def _tanks_folder(self) -> Path | None:
        """For other threads: the same, looking for the game if the watcher hasn't yet."""
        return self._tanks_root() or find_game()

    def _tank_event(self, kind: str, h: dict) -> None:
        """A battle started or ended, the app learnt its map or tank, or a replay was saved. Every one
        says which battle it means, so a late result can't land on the wrong row."""
        s = self.sessions["wot"]
        if h.get("tank_id") in self.vehicles.tanks:
            self._grind_played(h["tank_id"], h["at"])
            self._tank_fact(played=self.tank_facts["played"] | {h["tank_id"]})
            if kind == "result":
                if h["results"].get("mastery") == 4:
                    self._tank_fact(aces=self.tank_facts["aces"] | {h["tank_id"]})
                h = {**h, "grind": self.grinds.count(h["tank_id"], h["at"], h["saved_at"],
                                                     h["results"]["xp_total"])}
        if kind == "unreadable":
            self.tank_note = f"Couldn't read {h['replay_file']}"
        elif kind in ("saved", "result"):
            self._tank_replay(s, h)
        elif kind == "end":
            current = s.game["current"]
            if s.phase == "battle" and current.get("entered") in (None, h["at"]):
                self._end_battle()
        elif self.title_id != "wot":
            if kind == "start":
                self.tank_note = f"A Tanks battle started, but the app is on {self.title.name}: not counted"
        else:
            self._tank_battle(s, kind, h)

    def _tank_fact(self, **facts) -> None:
        """A new dict each time: the spin's thread reads it."""
        self.tank_facts = {**self.tank_facts, **{k: frozenset(v) for k, v in facts.items()}}

    def _tank_battle(self, s: Session, kind: str, h: dict) -> None:
        ship = self.vehicles.tanks.get(h["tank_id"])      # only a real tank counts
        info = {"entered": h["at"], "map": self.tank_stats.map_name(self._tanks_root(), h["map_code"])}
        battle = s.battle_entered(h["at"])
        if battle is None:
            if kind != "start":                       # its battle was cancelled
                return
            self.tank_note = ""
            if s.phase == "battle" and s.game["current"].get("entered"):
                s.end_battle()                        # the app was closed when that one ended
            if s.phase == "battle":                   # started with the hotkey a moment ago
                battle = s.game["current"]
            else:
                if s.phase == "finished":
                    return
                # the spun tank until the game's own files say which one it is
                battle = s.start_battle(None if self._ship_rule() == "pick" else self._locked_ship())
                self._obs_scene("battle")
        self._check_locked(battle.get("ship") or {}, ship, fresh=kind == "start")
        s.know(battle, info, dict(ship) if ship else None)
        self.broadcast.capture("battle_info", game=s.game["id"], mode=s.mode_id, **battle_info(battle))

    def _check_locked(self, locked: dict, played: dict | None, fresh: bool) -> None:
        """A different vehicle from the spun one is a notice, never a block."""
        if fresh:
            self.notices[:] = [n for n in self.notices if not n.startswith("Locked ")]
        if played and locked.get("selection") and locked.get("ship_id") != played["ship_id"]:
            self.notices.append(f"Locked {locked.get('name')}, but you're in {played['name']}")

    def _tank_replay(self, s: Session, h: dict) -> None:
        self._replay_stats_at = float("-inf")         # most played and maps have a new battle
        b = s.battle_for_replay(h["at"], h["replay_file"])
        if b is None:
            if h["results"]:
                self._tank_archived(h)
            return
        if b.get("replay"):                           # read before the app restarted
            return
        current = b is s.game["current"]
        if not h["random"]:
            self.tank_note = "Only random battles count: the last one was another type"
            if current:
                s.cancel_battle()
                self._obs_scene("between")
            return
        self._tank_fill(s, b, h)
        if h["results"] and current:                  # nothing left to ask: save it
            self.tank_note = ""
            if s.phase == "battle":                   # it ended while the app was closed
                self._end_battle()
            self._save_result(s, {})
        elif h["results"] and s.phase == "finished":
            self._archive(s.record())                 # the game was over: update its History entry
        elif not h["results"]:
            self.tank_note = "Left early: the result fills in when that battle is over"

    def _tank_fill(self, s: Session, b: dict, h: dict) -> None:
        s.know(b, {k: h[k] or None for k in ("map", "battle_type", "replay_file")},
               self.vehicles.card(h["tank_id"], h["vehicle"]))
        if h["results"]:
            b["arrived"] = s.clock()
            if h.get("grind"):
                b["grind"] = h["grind"]
            s.tank_results(b, h["results"])

    # -- the grind cards (live/tanks/grinds.py) ----------------------------------------------------
    def _read_saved(self, path: Path, what: str) -> dict | None:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            aside = path.with_suffix(".corrupt.json")
            try:
                os.replace(path, aside)
            except OSError:
                pass
            self.notices.append(f"Couldn't read {what}: moved to {aside.name}, set them again")
            return None

    def _grind_played(self, tank_id: int, at: float) -> None:
        """Jack is in this tank. For one without a record, older replays may show he has played it before."""
        before, root = False, self._tanks_root()
        if self.grinds.get(tank_id) is None and root:
            tag = self.vehicles.rows[tank_id].get("tag")
            before = any(h["vehicle"] == tag and h["at"] < at - 60 for h in self.tank_stats.scan(root))
        self.grinds.played(tank_id, at, before)

    def _grinds_found(self, kind: str, p: dict) -> None:
        if kind == "battles":                         # also ones played while the app was closed
            for b in p["battles"]:
                if b["tank_id"] in self.vehicles.tanks:
                    self._grind_played(b["tank_id"], b["at"])
                    self.grinds.count(b["tank_id"], b["at"], b["saved_at"], b["xp"])
            self.grinds.scanned(p["battles"])
        elif kind == "counts":
            self.grinds.battle_counts(p["counts"])
        elif kind == "modules":
            self.grinds.module_paths(p["paths"])
        elif kind == "garage":                        # everything at once, from the game mod
            self.grinds.in_garage(p)
            self.builds["wot"].update(p.get("builds", {}))
        elif kind == "log":                           # exact XP, research and bonuses from the game's log
            for u in p["updates"]:
                self.grinds.update(u)
                if u["bonus"]:
                    self._tank_bonus(next(iter(u["xp"])), u["at"])

    def _tank_bonus(self, tank_id: int, at: float) -> None:
        """Jack used a bonus on the results screen: it goes on his last battle in that tank, once."""
        s = self.sessions["wot"]
        fought = [b for b in s.battles if (b.get("ship") or {}).get("ship_id") == tank_id
                  and b.get("replay") and (b.get("entered") or float("inf")) < at]
        b = max(fought, key=lambda b: b["entered"], default=None)
        if b is None or "bonus_xp" in b or not b["replay"].get("xp_bonus"):
            return
        b["bonus_xp"] = b["replay"]["xp_bonus"]
        if b.get("grind"):
            b["grind"] = {**b["grind"], "after": b["grind"]["after"] + b["bonus_xp"]}
        s.dirty = True

    def grind_tanks(self) -> list[dict]:
        """For the dashboard's list (HTTP thread)."""
        app = self.selectors["wot"].app
        garage = {t.ship_id for t in app.ctl.owned} if app is not None else set()
        return self.grinds.tree(garage)

    # -- the corner between battles (live/corner.py) --------------------------------------------------
    def _queue_cards(self) -> None:
        """Give each new result its turn in the corner, oldest first. The corner is off screen during a
        battle, so results that arrive then wait until it's over."""
        s = self.session
        if s.phase == "battle":
            return
        battles = self._fought(s)
        new = [b for b in battles if "arrived" in b and "card_at" not in b]
        last = max((b["card_at"] for b in battles if "card_at" in b), default=float("-inf"))
        for b in sorted(new, key=lambda b: b["arrived"]):
            last = b["card_at"] = max(s.clock(), last + CARD_SECONDS)
            s.dirty = True
        # with "My pick", the ship he spun for that battle had the corner until now
        if (new and self.title_id == DEFAULT_TITLE and self._ship_rule() == "pick"
                and self._spent and self._spent == self._spin_up()):
            self._selector_quiet("clear")

    def _fought(self, s: Session) -> list[dict]:
        """Tonight's battles that are over, the one still waiting for its result included."""
        current = s.game["current"] if s.phase == "result" else None
        since = s.clock() - CARD_HOURS * 3600
        return [b for b in [*s.battles, *([current] if current else [])]
                if datetime.fromisoformat(b["started"]).timestamp() > since]

    def _corner(self) -> dict:
        """The cards that take turns, in order, and when the round began. A spin takes the corner from them
        at once: the page sees to that."""
        s, title, show = self.session, self.title_id, self.settings["corner"]
        now, tonight = s.clock(), self._fought(s)
        day = datetime.fromtimestamp(now)
        last = max((b for b in tonight if b.get("card_at", float("inf")) <= now),
                   key=lambda b: b["card_at"], default=None)
        if last and title == DEFAULT_TITLE and any(b["n"] > last["n"] and not b.get("replay")
                                                   for b in tonight):
            last = None                      # a later battle's replay wasn't readable, or isn't in yet
        if not show["last"]:
            last = None
        best = corner.best_tonight(tonight) if show["best"] else None
        performer, top = self._month_facts(day)
        performer, top = performer if show["performer"] else None, top if show["top"] else None
        by_hand = self._ship_rule() == "pick"
        turns = []
        if last:
            turns.append({"kind": "last", "seconds": corner.LAST_S, **self._battle_card(last),
                          "good": corner.how_good(last, tonight, self.months[title], day)})
        if title == "wot" and by_hand and self.vehicles.rows and self.grinds.rows():
            turns.append({"kind": "grinds", "seconds": corner.GRINDS_S})
        if best and best is not last:
            turns.append({"kind": "best", "seconds": corner.BEST_S, **self._battle_card(best)})
        if performer:
            turns.append({"kind": "performer", "seconds": corner.MONTH_S, **self._month_card(performer)})
        if top and (performer is None or top["vehicle"] != performer["vehicle"]):
            turns.append({"kind": "top", "seconds": corner.MONTH_S, **self._month_card(top)})
        # the month's cards are too short to go round by themselves
        longer = sum(t["seconds"] > corner.MONTH_S for t in turns)
        if not longer or longer < 2 and not (title == "wot" and by_hand):
            turns.append({"kind": "pool", "seconds": corner.POOL_S})   # what the spin picks from, or the port
        kinds = (title, *(t["kind"] for t in turns))
        if kinds != self._corner_kinds:
            self._corner_kinds, self._corner_since = kinds, now
        since = max(self._corner_since, last["card_at"]) if last else self._corner_since
        return {"since": since, "turns": turns}

    def _month_facts(self, day: datetime) -> tuple[dict | None, dict | None]:
        """Best performer and Top this month, worked out again only when something behind them has changed."""
        battles, typical = self.months[self.title_id], self.averages.typical[self.title_id]
        if not (self._month_cards and self._month_cards[0] is battles and self._month_cards[1] is typical
                and self._month_cards[2] == day.date()):
            self._month_cards = (battles, typical, day.date(), (
                corner.month_performer(battles, typical, day), corner.month_top(battles, day)))
        return self._month_cards[3]

    def _battle_card(self, b: dict) -> dict:
        r, ship = b.get("replay") or {}, b.get("ship") or {}
        keys = ("damage", "kills", "assistance", "blocked", "spotted", "spotting", "potential", "mastery")
        return {"at": b.get("card_at"), "ship": self._pictured(ship.get("ship_id"), ship),
                "map": b.get("map"), "outcome": b["outcome"], "survived": b["survived"],
                "grind": b.get("grind"), "badge": b.get("badge"),
                **{k: r[k] for k in keys if r.get(k) is not None},
                "xp_total": (r.get("xp_total") or 0) + b.get("bonus_xp", 0)}

    def _month_card(self, facts: dict) -> dict:
        return {**{k: v for k, v in facts.items() if k not in ("vehicle", "name")},
                "ship": self._pictured(facts["vehicle"], {"name": facts["name"]})}

    def _pictured(self, vehicle, known: dict) -> dict:
        """A ship or tank with its name, tier, class, nation and picture, as far as the app knows them."""
        if self.title_id == "wot":
            card = self.vehicles.tanks.get(vehicle) or known
            picture = f"/live/tank-picture/{vehicle}.png" if isinstance(vehicle, int) else None
            return {**card, "image": picture}
        if vehicle not in self._ship_cards:
            app = self.selectors[DEFAULT_TITLE].app
            if app is None or not app.lock.acquire(blocking=False):      # busy with Wargaming: next time
                return {**known, "image": None}
            try:
                card = app.ctl.ships[vehicle].to_card()
            except Exception:                        # a ship he no longer has, say: never stop the app for it
                return {**known, "image": None}
            finally:
                app.lock.release()
            self._ship_cards[vehicle] = {k: card.get(k) for k in ("ship_id", "name", "tier", "tier_roman",
                                                                  "class_short", "nation_label", "image")}
        return self._ship_cards[vehicle]

    def _month_wanted(self) -> dict | None:
        """For the month reader's thread: which battles, or None when the game's replays are off."""
        if self.title_id == "wot":
            root = self._tanks_folder()
            if not self.settings["tanks"]["enabled"] or root is None or not self.vehicles.tags:
                return None
            tags = self.vehicles.tags

            def vehicle(tag: str) -> tuple:
                card = tags.get(tag)
                return (card["ship_id"], card["name"]) if card else (tag, tag_name(tag))
            return {"title": "wot", "root": root, "vehicle": vehicle}
        cfg = self.settings["replays"]
        folder = (cfg.get("folder") or "").strip()
        root = Path(folder) if folder else find_replays_folder()
        if not cfg.get("enabled") or root is None or not root.is_dir():
            return None
        return {"title": DEFAULT_TITLE, "root": root, "types": cfg.get("types") or []}

    def _grind_state(self) -> dict | None:
        """Current grinds and the dashboard's Grinds box."""
        if self.title_id != "wot":
            return None
        s, now = self.sessions["wot"], self.sessions["wot"].clock()
        battles = [*s.battles, *([s.game["current"]] if s.game["current"] else [])]
        waiting = {(b.get("ship") or {}).get("ship_id") for b in battles
                   if not b.get("replay") and b.get("outcome") is None
                   and (b is s.game["current"] and s.phase == "battle"
                        or now - (b.get("entered") or float("-inf")) < RESULT_DUE)}
        ship = (s.game["current"] or {}).get("ship") or {}
        return {"rows": self.grinds.rows(waiting) if self.vehicles.rows else [],
                "now": self.grinds.now(ship.get("ship_id")) if self.vehicles.rows else None,
                "others": self.grinds.others() if self.vehicles.rows else [],
                "ready": bool(self.vehicles.rows), "undo": self.grinds.undo_text(),
                "garage_at": self.grinds.garage_at or None,
                "modules": self.grinds.modules}

    def _tank_archived(self, h: dict) -> None:
        """A result for a battle of a game that has since been replaced: put it in History."""
        for game in self.store.history(limit=5):
            if game_title(game) != "wot":
                continue
            old = Session(lambda _event: None, self._rules(), title="wot")
            try:
                old.restore({"game": game, "mode_state": game.get("mode_state")})
                b = old.battle_for_replay(h["at"], h["replay_file"])
            except (SessionError, ValueError, KeyError, TypeError):
                continue
            if b is not None:
                if h["random"] and not b.get("replay"):
                    self._tank_fill(old, b, h)
                    self._archive(old.record())
                return

    def _tank_reread(self, s: Session, b: dict) -> None:
        root, name = self._tanks_root() or find_game(), b["replay_file"]
        path = root / "replays" / name if root else None
        if Path(name).name != name or path is None or not path.is_file():
            raise ValueError(f"couldn't find {name} in the Tanks replays folder")
        h = read_replay(path)
        if not h["results"]:
            raise ValueError("That battle's results aren't in its replay yet")
        s.tank_results(b, h["results"])

    def _read_results(self, path: str, name: str) -> None:
        """Result, survived, damage, kills and spotting from the finished replay, read off the main
        loop (a child process with a time limit); the answer comes back as `replay_results`."""
        defs = self.settings["replays"].get("defs", "")

        def settled(f: Path) -> None:
            """Wait (up to ~15 s) until the game stops writing the file: the replay can appear
            a second before it's complete (Groningen, 11 Dec 2026)."""
            last = None
            for _ in range(int(15 / max(self.read_wait, 0.5)) if self.read_wait else 0):
                try:
                    size = f.stat().st_size
                except OSError:
                    return
                if size == last:
                    return
                last = size
                time.sleep(self.read_wait)

        def work():
            f = Path(path)
            out = {"replay_file": name, "error": "couldn't read results"}
            for attempt in range(self.read_tries):
                settled(f)
                try:
                    out = {"replay_file": name, "results": self.read_results(f, defs)}
                    break
                except ReadError as exc:
                    out = {"replay_file": name, "error": str(exc)}
                except Exception as exc:          # never let the reader take the app down
                    out = {"replay_file": name, "error": f"couldn't read results: {exc}"}
                if attempt + 1 < self.read_tries:
                    time.sleep(self.read_wait)
            self.calls.put(("replay_results", out))

        threading.Thread(target=work, name="replay-results", daemon=True).start()

    def _replay_file(self, name: str) -> Path | None:
        """A replay by file name, in the replays folder or one of its per-version folders."""
        if not name or Path(name).name != name or not name.endswith(".wowsreplay"):
            return None
        folder = (self.settings["replays"].get("folder") or "").strip()
        root = Path(folder) if folder else find_replays_folder()
        if root is None or not root.is_dir():
            return None
        if (root / name).is_file():
            return root / name
        try:
            subs = sorted((d for d in root.iterdir() if d.is_dir()), reverse=True)
        except OSError:
            return None
        return next((d / name for d in subs if (d / name).is_file()), None)

    def _reread(self, n: int) -> None:
        """'Read again' on the battles table: the battle's replay, read like it was at the end."""
        game = self.session.game or {}
        pool = ([game["current"]] if game.get("current") else []) + list(game.get("battles") or [])
        b = next((x for x in pool if x.get("n") == n), None)
        if b is None:
            raise ValueError(f"no battle {n} in this game")
        name = b.get("replay_file")
        if not name:
            raise ValueError(f"battle {n} has no replay")
        if self.title_id == "wot":
            self._tank_reread(self.session, b)
            return
        path = self._replay_file(name)
        if path is None:
            raise ValueError(f"couldn't find {name} in the replays folder")
        self.replay_note = ""
        self._read_results(str(path), name)

    def _replay_results(self, payload: dict) -> None:
        if payload.get("error"):
            self.replay_note = f"Couldn't read results from {payload.get('replay_file')}: {payload['error']}"
            self.log({"tool": "live", "mode": self.mode_id, "type": "replay_results_failed",
                      "file": payload.get("replay_file"), "error": payload["error"]})
            return
        session = self.sessions[DEFAULT_TITLE]        # only Warships replays are read so far
        if session.game is not None:
            b = session.attach_results(payload["replay_file"], payload.get("results") or {})
            # its turn in the corner, once, unless he has already finished a newer battle
            newer = b and any(x.get("replay") and x["n"] > b["n"] for x in session.battles)
            if b and "arrived" not in b and not newer:
                b["arrived"] = session.clock()

    def _ship_from_game(self, h: dict) -> dict:
        """The ship Jack is actually in. The selector's list gives the full card; the file's own name
        is the fallback. A different ship from the locked one is a notice, never a block."""
        ship_id = h.get("ship_id")
        locked = self._locked_ship()
        ship = None
        if locked and locked.get("ship_id") == ship_id:
            ship = locked
        else:
            app = self.selectors[DEFAULT_TITLE].app
            if app is not None and ship_id is not None:
                try:
                    with app.lock:
                        found = app.ctl.ships.get(ship_id)
                    if found is not None:
                        card = found.to_card()
                        ship = {k: card.get(k) for k in ("ship_id", "name", "tier", "tier_roman",
                                                          "class_short", "nation_label")}
                except Exception:                    # the selector's list is a nicety, not a need
                    ship = None
        ship = ship or {"ship_id": ship_id, "name": h.get("ship_name") or "Unknown ship"}
        self.notices[:] = [n for n in self.notices if not n.startswith("Locked ")]
        if locked and self._ship_rule() != "pick" and locked.get("ship_id") != ship_id:
            self.notices.append(f"Locked {locked.get('name')}, but you're in {ship['name']}")
        return ship

    def _archive(self, record: dict) -> None:
        if self.store.archive(record) is None:
            self._error(self.store.last_error or "couldn't save the game to history")

    def _ship_rule(self) -> str:
        return ((self.session.game or {}).get("ships") or {}).get("rule", "spin")

    def _selector_quiet(self, cmd: str, payload: dict | None = None) -> str | None:
        """A quick selector command from the main loop; returns the problem instead of raising."""
        try:
            self.selector_command(cmd, payload or {})
        except (ValueError, LookupError) as exc:
            return str(exc)
        except Exception as exc:                      # the game must never be left half set up
            return f"{type(exc).__name__}: {exc}"
        return None

    def _set_up_selector(self, ships: dict) -> None:
        """New game: point the selector at the chosen pool. Only here, so changes Jack makes on
        the Ships tab during the game are left alone. "My pick" takes the old ship off screen."""
        if not self.title.spin:
            return
        if ships["rule"] == "pick":
            self._selector_quiet("clear")
            return
        if ships.get("preset"):
            if problem := self._selector_quiet("preset", {"name": ships["preset"]}):
                self.notices.append(f"{self.title.words['vehicle'].title()} pool not set ({problem}). "
                                    "The game has started anyway.")

    def _obs_scene(self, role: str) -> None:
        """Battle started or ended: ask OBS for the title's matching scene. Never blocks, never raises.
        Left alone when Jack has already gone to the other title's scene, and while a full-screen one is
        up: it stays until he switches back himself (Jack, 26 Dec)."""
        cfg = self.settings["obs"]
        if self.follower.scene in self._screen_scenes():
            return
        scene = scene_for(cfg, self.title, role)
        if cfg["enabled"] and scene and not (self.pending_title and self.pending_title[1] == "obs"):
            self.follower.switching(scene)
            self.obs.switch(scene)

    def _obs_status(self, status: dict) -> None:
        """From the OBS thread: a failed switch becomes one dashboard notice (not one per battle)."""
        if not self.settings["obs"]["follow"] and status.get("state") == "ok" and status.get("scene"):
            _title, role = scene_roles(self.settings["obs"]).get(status["scene"], (None, None))
            if role and role != self._last_scene:
                self._last_scene = role
                self.broadcast.capture("scene", scene=role)
        if status.get("state") == "error":
            text = f"OBS: {status.get('error')}"
            self.notices[:] = [n for n in self.notices if not n.startswith("OBS: ")] + [text]

    def _thanked(self) -> dict:
        """The supporters, marking any whose name is on the word list: the side panel leaves those out."""
        s = self.supporters.state()
        return {**s, "people": [{**p, "listed": self.alerts.words.found(p["name"])} for p in s["people"]]}

    def _read_words(self) -> str:
        """The words that hold back a message. Without the file, none do."""
        try:
            text = self.alert_words_path.read_text(encoding="utf-8")
            Words(text)
            return text
        except FileNotFoundError:
            return ""
        except (OSError, ValueError) as exc:
            self.notices.append(f"couldn't read the alerts' word list: {exc}")
            return ""

    def try_voice(self, payload: dict) -> dict:
        """The dashboard's "Hear it": only that page plays it. Runs on the server thread, which waits."""
        text = str(payload.get("text") or "")[:200]
        said = spoken(text)
        if said is None:
            raise ValueError("There's nothing in that to say")
        if self.voice is None:
            raise ValueError("The voice only runs in the full app")
        take = self.voice.ask(said)
        if not take.done.wait(2 * LIMIT) or not take.wav:
            raise ValueError("The voice isn't working")
        return {"wav": base64.b64encode(take.wav).decode(), "listed": self.alerts.words.found(text)}

    def obs_scenes(self) -> dict:
        """The scene names in OBS, for the dashboard's pickers (runs on the server thread)."""
        return self.obs.scenes()

    def obs_sources(self, payload: dict) -> dict:
        """Dashboard "Add missing sources": give each picked OBS scene the overlay sources it lacks
        (live/layout.py), and hide the old whole-screen page there. Never moves or deletes a source.
        Runs on the server thread; waits on OBS only."""
        cfg = self.settings["obs"]
        scenes: dict[tuple[str, str], str] = {}      # a scene both games use keeps the Warships places
        for t in TITLES.values():
            for role in ROLES:
                if cfg[t.scene_key(role)]:
                    scenes.setdefault((cfg[t.scene_key(role)], role), t.id)
        for name, screen in SCREENS.items():
            if cfg[screen["scene_key"]]:
                scenes[(cfg[screen["scene_key"]], name)] = DEFAULT_TITLE
        if not scenes:
            raise ValueError("Pick your OBS scenes first")
        base = f"http://localhost:{self.port}"
        added, hidden = [], []
        for (scene_name, which), title in scenes.items():
            done = self.obs.add_sources(scene_name, which, base, title)
            added += [f"{name} ({scene_name})" for name in done["added"]]
            hidden += [f"{name} ({scene_name})" for name in done["hidden"]]
        parts = [f"Added {', '.join(added)}." if added else "Every scene already has its sources."]
        if hidden:
            parts.append(f"Hid the old page: {', '.join(hidden)}. Delete it in OBS once "
                         f"you're happy with the new sources.")
        return {"message": " ".join(parts), "added": added, "hidden": hidden}

    def _locked_ship(self) -> dict | None:
        if not self.title.spin:
            return None
        state = self.feed.state("selector")
        locked = state.get("locked")
        if not isinstance(locked, dict):
            return None
        ship = {k: locked[k] for k in ("ship_id", "name", "tier", "tier_roman", "class_short",
                                       "nation_label") if k in locked}
        if self._ship_rule() != "pick":
            # Keep the method and challenge with this battle even if the selector changes later.
            meta = state.get("locked_meta") or {}
            ship["selection"] = f"{self.title.words['vehicle'].title()} spin"
            if meta.get("challenge"):
                ship["objective"] = meta["challenge"]
        return ship

    def state(self) -> dict:
        return {
            **self.session.snapshot(),
            "titles": [{"id": t.id, "name": t.name, "battle": t.scene_key("battle"),
                        "between": t.scene_key("between")} for t in TITLES.values()],
            "pending_title": self.pending_title[0] if self.pending_title else None,
            "broadcast": self.broadcast.state(),
            "monitor": self.monitor.state(),
            "settings": self.settings,
            "content": self.content.summary(),
            "modes": mode_list(self.content),
            "ship_rules": [{"value": k, "label": v.replace("ship", self.title.words["vehicle"])}
                           for k, v in SHIP_RULES.items()
                           if self.title.spin or k == "pick"],
            "between_options": [{"value": k, "label": v.replace("Ship", self.title.words["vehicle"].title())}
                                for k, v in BETWEEN.items()],
            "selector": self.selector.info(),
            "obs": {**self.obs.status, "password_set": bool(getattr(self.obs, "password", ""))},
            "replays": {**self.replays.status, "note": self.replay_note,
                        "types": [{"value": k, "label": v} for k, v in BATTLE_TYPES.items()]},
            "tanks": {**self.tanks.status, "note": self.tank_note},
            "grinds": self._grind_state(),
            "corner": self._corner(),
            "sky": self.sky,
            "screens": self.screens.state(),
            "commands": self.commands.state(),
            "predictions": {**self.predictions.state(), "typing": self.commands.on},
            "votes": self.votes.state(),
            "supporters": self._thanked(),
            "alerts": {**self.alerts.state(), "voice_problem": self.voice.problem if self.voice
                       else "The voice only runs in the full app."},
            "notices": list(self.notices),
            "save_error": self.store.last_error,
            "hotkeys": {k: h.text for k, h in self.hotkeys.items()},
            "headless": self.headless,
            "stage": list(STAGE),
            "sources": layout.title_sources(self.title_id),
            "last_stream": self.last_stream(),
            "replay_stats": self.replay_stats(),
            "game_box": layout.GAME_BOX,
        }

    def publish(self) -> None:
        self.feed.set_state("live", self.state())

    def chat_in(self, msg) -> None:
        """A chat message from Streamer.bot (any thread): shown by the chat element, never stored.
        Commands, our own answers to them and answers to an open vote aren't shown."""
        text = (msg.text or "").strip()
        if not text or self.commands.is_echo(msg.platform, text):
            return
        self.broadcast.message(msg.platform)
        if msg.platform in PLATFORMS and not text.startswith(CHAOS_POSTS):
            self.calls.put(("chat_seen", {"uid": msg.user_id, "platform": msg.platform}))
        if self.votes.reads(text) is not None:
            self.calls.put(("vote_cast", {"platform": msg.platform, "uid": msg.user_id, "text": text}))
            return
        name, rest = command_name(text), text.split(maxsplit=1)[1:]
        if name is None and self._plays_for_points(msg.platform) and self.commands.on and (
                bet := self.predictions.reads(text)):
            name, rest = "bet", [bet]                                      # "win", without the !bet
        if name:
            self.calls.put(("chat_command", {"platform": msg.platform, "name": name, "uid": msg.user_id,
                                             "user": msg.name, "rest": rest}))
            return
        with self.chat_lock:
            self.chat_lines.append({"platform": msg.platform, "name": msg.name, "text": text[:300],
                                    "at": time.time(), "uid": msg.user_id, "id": msg.message_id})
            self._show_chat()

    def _show_chat(self) -> None:
        """The lines as the stream's chat boxes get them: without anyone's IDs, or any with a word from the
        list. Call it with the lock."""
        listed = self.alerts.words.found
        self.feed.set_state("chat", {"lines": [{k: line[k] for k in ("platform", "name", "text", "at")}
                                               for line in self.chat_lines
                                               if not (listed(line["name"]) or listed(line["text"]))]})

    def _remove_chat(self, gone: Callable[[dict], bool]) -> None:
        with self.chat_lock:
            keep = [line for line in self.chat_lines if not gone(line)]
            if len(keep) < len(self.chat_lines):
                self.chat_lines.clear()
                self.chat_lines.extend(keep)
                self._show_chat()

    def _moderated(self, r: Removal) -> None:
        """Someone was banned, timed out or had a message deleted: the same goes from the stream."""
        def gone(line: dict) -> bool:
            if line["platform"] != r.platform:
                return False
            if r.message_id:
                return line["id"] == r.message_id
            if r.user_id:
                return line["uid"] == r.user_id
            return not r.name or line["name"].casefold() == r.name.casefold()
        self._remove_chat(gone)
        self.alerts.moderated(r.platform, r.user_id, r.name, r.message_id)

    def _chat_facts(self) -> dict:
        s, topic = self.session, self.settings["topic"]
        return {"live": s.snapshot(), "locked": self._locked_ship() if self._ship_rule() != "pick" else None,
                "grinds": self.grinds.rows() if self.title_id == "wot" and self.vehicles.rows else [],
                "builds": self.builds[self.title_id],
                "topic": topic["text"].rstrip(".") if topic["mode"] == "text" else "",
                "about": self.content.modes[s.mode_id].raw.get("description", "")}

    def _plays_for_points(self, platform: str) -> bool:
        return self.predictions.on and self.predictions.platforms["youtube"] and platform == "youtube"

    def _chat_command(self, p: dict) -> None:
        platform, name = p["platform"], p["name"]
        if self.post_chat is None or self.engine.dry_run:
            return
        points = self._plays_for_points(platform)
        if name in POINT_COMMANDS:
            text = self._point_command(name, p) if points and self.commands.on else None
        else:
            text = self.commands.ask(platform, name, lambda: {
                **self._chat_facts(), "extra": POINT_COMMANDS if points else ()})
        if text:
            self.post_chat(text, platform)
            if name == "build" and (more := self.commands.rest(platform, name, self._chat_facts())):
                self.post_chat(more, platform)

    # -- votes (live/votes.py) ----------------------------------------------------------------------
    def _post_vote(self, text: str) -> dict[str, bool]:
        """In both chats, even with the chat commands off: Jack pressed the button. Which ones took it."""
        if self.post_chat is None or self.engine.dry_run:
            return dict.fromkeys(PLATFORMS, False)
        return {p: bool(self.post_chat(self.commands.say(p, text), p)) for p in PLATFORMS}

    def _close_vote(self) -> None:
        if text := self.votes.close():
            self._post_vote(text)
        last = self.votes.last
        self.log({"tool": "live", "mode": self.mode_id, "type": "vote", "question": last["question"],
                  "options": last["options"], "voters": last["voters"], "by": last["by"]})

    # -- predictions (live/predictions.py) ---------------------------------------------------------
    def _point_command(self, name: str, p: dict) -> str | None:
        """YouTube only. A bet counts even when the bot has said too much lately to answer it."""
        preds, uid, user = self.predictions, p["uid"], p["user"]
        at = f"@{user.lstrip('@')} "
        if name == "bet":
            answer = preds.bet(uid, user, " ".join(p["rest"]))
            return self.commands.tell("youtube", lambda: at + answer)
        if name == "points":
            return self.commands.tell("youtube", lambda: at + preds.balance(uid, user), f"points {uid}")
        return self.commands.tell("youtube", preds.top, "top")

    def _supported(self, msg: dict) -> None:
        """A tip or a sub: listed for the side panel and thanked in chat, a Ko-fi one on both platforms."""
        event = read_event(msg)
        if event is None:
            return
        text = self.supporters.add(event)
        if event["source"] == "kofi":
            self.commands.tipped()
        if text and self.post_chat is not None and not self.engine.dry_run:
            for platform in PLATFORMS if event["source"] == "kofi" else ("twitch",):
                self.post_chat(self.commands.say(platform, text), platform)

    def _streamerbot(self, kind: str, data) -> None:
        preds = self.predictions
        if kind == "support":
            self._supported(data)
            self.alerts.arrives(data)
        elif kind == "removed":
            self._moderated(data)
        elif kind == "actions":
            preds.actions = data
        elif kind == "prediction":
            was = preds.twitch["state"]
            preds.twitch_event(data["event"], data["id"])
            if preds.twitch["state"] != was:
                self.log({"tool": "live", "type": "twitch_prediction", "state": preds.twitch["state"],
                          "has_id": bool(data["id"])})
            if data["event"] == "PredictionCompleted":           # never the name: only whether there was one
                self.log({"tool": "live", "type": "twitch_prediction_winner",
                          "had": self.alerts.twitch_won(data.get("data"), data["id"])})
            if preds.twitch["state"] == "open" and not any(map(preds.on_twitch, preds.going())):
                preds.twitch_ask(["cancel", {}])                 # over before Twitch answered
        elif kind == "action_failed" and data in ACTIONS.values():
            opening = data in (ACTIONS["open"], ACTIONS["damage"]) and not preds.twitch["todo"]
            preds.twitch_is("not opened" if opening else "not settled")

    def _watch_predictions(self) -> None:
        """Open one as a battle starts, and settle it from that battle's result, whenever it comes."""
        preds = self.predictions
        preds.tick()
        for c in preds.going():
            self._check_prediction(c)
        s, b = self.session, self.session.game["current"]
        if (preds.on and any(preds.platforms.values()) and s.phase == "battle"
                and not self.engine.dry_run and preds.seen != [s.title.id, s.game["id"], b["n"], b["t0"]]
                and s.clock() - b["t0"] < BET_FROM):
            self._open_prediction(s, b)
        self._ask_twitch(BET_FROM - (s.clock() - b["t0"]) if b else 0)

    def _check_prediction(self, c: dict) -> None:
        preds = self.predictions
        s = self.sessions[c["title"]]
        now = s.game["current"]
        b = next((b for b in ([now] if now else []) + s.battles
                  if (b["n"], b["started"]) == (c["n"], c["started"])), None) \
            if s.game["id"] == c["game"] else None
        if b is None:
            self._finish_prediction(None, "the battle was cancelled or deleted", which=c)
        elif c["kind"] == "damage" and (b.get("ship") or {}).get("ship_id") != c["vehicle_id"]:
            self._finish_prediction(None, f"it wasn't the {c['vehicle']} after all", which=c)
        elif c["kind"] == "damage" and b.get("replay"):
            damage = b["replay"].get("damage")
            side = None if damage is None else "over" if damage >= c["line"] else "under"
            why = "the replay had no damage figure" if side is None else ""
            self._finish_prediction(side, why, damage, which=c)
        elif c["kind"] == "result" and b["outcome"]:
            self._finish_prediction(b["outcome"], "a draw" if b["outcome"] == "draw" else "", which=c)
        elif now and now is not b and not (self._result_comes(b) and (       # it was never found out
                c["kind"] == "result" or c["title"] == "wot")):    # a Warships replay is read at once
            self._finish_prediction(None, "its result wasn't saved" if c["kind"] == "result"
                                    else "its damage couldn't be read", which=c)
        elif preds.clock() - c["at"] > LONGEST:
            self._finish_prediction(None, "no result came", which=c)

    def _open_prediction(self, s: Session, b: dict) -> None:
        preds = self.predictions
        line, ship = None, b.get("ship") or {}
        if preds.next_kind == "damage" and self._reads_damage(s.title.id):
            line = self._damage_line(s.title.id, ship.get("ship_id"))
            if line is None and not ship.get("ship_id") and s.clock() - b["t0"] < SHIP_KNOWN:
                return
        preds.open(s.title.id, s.game["id"], b["n"], len(s.battles) + 1, b["started"], b["t0"],
                   line, ship)
        preds.current["twitch_due"] = preds.platforms["twitch"]
        if preds.twitch["state"] == "not settled" and preds.twitch["todo"]:   # try the stuck one again
            preds.twitch_ask(preds.twitch["todo"])
            preds.twitch["tries"] = TWITCH_TRIES - 1
        if preds.platforms["youtube"] and preds.clock() - self.youtube_at < CHAT_AWAKE:
            self._announce(preds.opening())

    def _ask_twitch(self, left: float) -> None:
        """Settle ours, then open the next: Twitch takes one at a time. ``left``: seconds in which this
        battle can still get one."""
        preds = self.predictions
        if todo := preds.twitch_due():
            args = {**todo[1], **({"id": preds.twitch["id"]} if todo[0] == "cancel" else {})}
            if self.run_action is None or not self.run_action(ACTIONS[todo[0]], args):
                preds.twitch_is("not settled")
        c = preds.current
        if c is None or not c.get("twitch_due"):
            return
        if left <= 0 or not c["twitch"]:
            c["twitch_due"] = False
        elif not preds.twitch_busy:
            c["twitch_due"], preds.twitch["for"] = False, c["at"]
            action, args = ("damage", {"title": f"Over or under {c['line']:,} damage this battle?"}) \
                if c["line"] else ("open", {})
            ready = self.run_action is not None and preds.twitch_can_ask(c["kind"])
            sent = ready and self.run_action(ACTIONS[action], args)
            preds.twitch_is("asked" if sent else "not settled" if preds.twitch["todo"] else "not opened")

    def _reads_damage(self, title: str) -> bool:
        return self.settings["tanks" if title == "wot" else "replays"]["enabled"]

    def _damage_line(self, title: str, vehicle_id: int | None) -> int | None:
        """None when the vehicle isn't known, or there's nothing fair to go on: win or loss is asked then."""
        if vehicle_id is None:
            return None
        app, vehicles = self.selectors[title].app, {}
        if app is not None:
            with app.lock:
                vehicles = dict(app.ctl.ships)
        return self.averages.line(title, vehicle_id, vehicles)

    def _finish_prediction(self, outcome: str | None, why: str = "", damage: int | None = None,
                           which: dict | None = None) -> None:
        preds = self.predictions
        c = which or preds.current
        last = preds.settle(outcome, why, damage, which)
        sides = QUESTIONS[last["kind"]]
        # only one Twitch has confirmed as ours: settling would otherwise land on one Jack opened himself
        if preds.on_twitch(c) and preds.twitch["state"] in ("open", "locked"):
            preds.twitch_ask(["settle", {"winner": sides.index(outcome)}] if outcome in sides
                             else ["cancel", {}])
        if last["bets"]:
            self._announce(preds.result())
        if last["winners"]:
            self.alerts.won(*last["winners"][0])
        self.log({"tool": "live", "mode": self.mode_id, "type": "prediction", "battle": last["no"],
                  "asked": last["kind"], "line": last["line"], "damage": damage, "outcome": outcome,
                  "why": why, "bets": last["bets"], "right": last["right"]})

    def _prediction_by_hand(self, outcome) -> None:
        if self.predictions.current is None:
            raise ValueError("There's no prediction open")
        sides = QUESTIONS[self.predictions.current["kind"]]
        if outcome not in (*sides, None):
            raise ValueError(f"{sides[0].capitalize()}, {sides[1]}, or points back")
        if outcome and self.predictions.betting:
            raise ValueError("Betting is still open. Wait for it to close, or give the points back")
        self._finish_prediction(outcome, "" if outcome else "you gave the points back")

    def _announce(self, text: str, platform: str = "youtube") -> None:
        if self.post_chat is not None and self.commands.on and not self.engine.dry_run:
            self.post_chat(self.commands.say(platform, text), platform)

    def session_list(self) -> dict:
        """The Sessions tab: both games' current sessions, the past ones and the deleted ones. Runs on
        the server thread, so reading the files never holds up the main loop."""
        current = self.call("session_list")["current"]
        ids = {g["id"] for g in current}
        for g in current:
            g["is_current"] = True
        past = [g for g in self.store.history(limit=200) if g.get("id") not in ids]
        return {"sessions": sorted([*current, *past], key=lambda g: str(g.get("id")), reverse=True),
                "deleted": self.store.history(limit=200, deleted=True)}

    def last_stream(self) -> dict | None:
        """The latest finished game that had battles, for the port overlay before tonight's first battle.
        Cached on the history folder's file names, so publishing stays cheap."""
        d = self.store.history_dir
        names = tuple(sorted(p.name for p in d.glob("*.json"))) if d.is_dir() else ()
        key = (self.title_id, names)
        if getattr(self, "_last_stream_key", None) != key:
            games = [g for g in self.store.history() if game_title(g) == self.title_id]
            self._last_stream_key, self._last_stream = key, summarise_game(games)
        return self._last_stream

    def replay_stats(self) -> dict | None:
        """Most played this week, month and year, and this month's maps and classes, from the replays
        folder of the game being played (live/replays/stats.py, live/tanks/stats.py). None when replays
        are off or the folder can't be found."""
        if time.monotonic() - self._replay_stats_at < STATS_EVERY:
            return self._replay_stats
        self._replay_stats_at = time.monotonic()
        if self.title_id == "wot":
            root = self._tanks_root()
            self._replay_stats = None
            if root is not None and self.settings["tanks"]["enabled"]:
                self._replay_stats = self.tank_stats.summary(root, self.vehicles, datetime.now())
            return self._replay_stats
        cfg = self.settings["replays"]
        folder = (cfg.get("folder") or "").strip()
        root = Path(folder) if folder else find_replays_folder()
        if not cfg.get("enabled") or root is None or not root.is_dir():
            self._replay_stats = None
            return None
        try:
            battles = self.replay_stats_reader.battles(root, cfg.get("types") or [])
            self._replay_stats = summarise_replays(battles, datetime.now(), self._ship_name)
        except Exception as exc:                     # a nicety: never let it stop the app publishing
            self.log({"tool": "live", "mode": self.mode_id, "type": "replay_stats_failed", "error": str(exc)})
            self._replay_stats = None
        return self._replay_stats

    def _ship_name(self, ship_id) -> str | None:
        app = self.selectors[DEFAULT_TITLE].app
        if app is None or ship_id is None:
            return None
        try:
            with app.lock:
                found = app.ctl.ships.get(ship_id)
            return found.name if found is not None else None
        except Exception:
            return None

    # -- running ---------------------------------------------------------------------------------
    def stop(self) -> None:
        self._stop.set()

    def shutdown(self) -> None:
        self.monitor.stop.set()
        self.filt.clear()
        self.microphone.shutdown()
        if self.voice is not None:
            self.voice.close()
        for worker in self.selectors.values():
            worker.stop()
        self.obs.stop()
        self.scenes.stop()
        self.games.stop()
        self.replays.stop()
        self.tanks.stop()
        self.grind_thread.stop()
        self.month_reader.stop()
        for eid in list(self.engine.active):
            self.engine.end(eid, "shutdown")
        for title, session in self.sessions.items():
            if session.dirty:
                self.store.save(session.to_dict(), title)
        self.engine.emit("session_end")
        self.broadcast.close()
        self.log.close()

    def loop(self) -> None:
        """The headless main loop (Windows uses Tk's ``after`` instead)."""
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.step()
            except Exception as exc:
                print(f"tick error: {exc!r}", flush=True)
            self._stop.wait(max(0.0, TICK_SECONDS - (time.monotonic() - t0)))


# --- entry points ---------------------------------------------------------------------------------
def _selector_factory(enabled: bool):
    if not enabled:
        return None

    def make(**kwargs):
        from selector.app import SelectorApp
        return SelectorApp(**kwargs)
    return make


def _tank_selector_factory(enabled: bool):
    if not enabled:
        return None

    def make(**kwargs):
        from .tanks.spin import TankSelector
        return TankSelector(**kwargs)
    return make


def _banner(app: LiveApp, port: int) -> None:
    # the Windows console is cp1252: a character it lacks (an arrow, curly quotes in a notice) must not
    # stop the app starting
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    base = f"http://localhost:{port}"
    hk = app.hotkeys
    print(f"Live app running{' (HEADLESS: dry run, no hotkeys, no chat)' if app.headless else ''}")
    if app.engine.dry_run and not app.headless:
        print("  *** DRY RUN: effects show as red outlines and NOTHING is blocked. ***")
    print(f"  dashboard:     {base}/")
    print("  OBS sources:   one browser source per overlay part (dashboard: Settings, Overlay sources)")
    print(f"  preview:       {base}/preview")
    if not app.headless:
        print(f"  hotkeys: kill {hk['kill'].text}  start battle {hk['battle_start'].text}"
              f"  end battle {hk['battle_end'].text}  mark {hk['mark'].text}")
    for n in app.notices:
        print(f"  note: {n}")
    print(f"  event log: {app.log.path}")
    print("  Ctrl+C here to quit.")


def run(profile_name: str = "wows", headless: bool = False, dry_run: bool = False, port: int = PORT,
        allow_non_admin: bool = False, start: bool = False, selector: bool = True) -> int:
    from .server import start_server

    try:
        profile = load_profile(profile_name)
    except Exception as exc:
        print(f"Couldn't load the chaos profile: {exc}")
        return 2
    try:
        # OBS_WEBSOCKET_PASSWORD, STREAMERBOT_PASSWORD, WG_API_KEY
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    if headless:
        return _run_headless(profile, port, selector)
    if sys.platform != "win32":
        print("The live app blocks keys with Windows APIs; on this machine use --headless.")
        return 2
    return _run_windows(profile, port, dry_run, allow_non_admin, start, selector, start_server)


def _make(profile: Profile, **kwargs) -> LiveApp | None:
    try:
        return LiveApp(profile, **kwargs)
    except ContentError as exc:
        print(exc)
        print("Fix the file(s) above and start again.")
        return None
    except ValueError as exc:
        print(f"Couldn't start: {exc}")
        return None


def _run_headless(profile: Profile, port: int, selector: bool) -> int:
    from .server import start_server

    app = _make(profile, port=port, headless=True, selector_factory=_selector_factory(selector),
                tank_selector_factory=_tank_selector_factory(selector))
    if app is None:
        return 2
    try:
        server = start_server(app, port)
    except OSError as exc:
        print(f"Couldn't start the server on port {port}: {exc}")
        app.shutdown()
        return 2
    for worker in app.selectors.values():
        worker.start()
    app.obs.start()
    app.engine.emit("session_start", profile=profile.name, dry_run=True, headless=True)
    _banner(app, port)
    try:
        app.loop()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        server.shutdown()
        print(f"Stopped. Event log: {app.log.path}")
    return 0


def _run_windows(profile: Profile, port: int, dry_run: bool, allow_non_admin: bool, start: bool,
                 selector: bool, start_server) -> int:
    import os
    import tkinter as tk

    from chaos import win32
    from chaos.chat import StreamerBotClient
    from chaos.screen import MaskManager, use_brand_font
    from live import console

    console.guard()                   # a click in this window must never freeze the app
    win32.set_dpi_aware()
    if not win32.is_admin() and not allow_non_admin:
        print("The live app needs an elevated terminal (Run as administrator) so chaos effects can block\n"
              "keys even if WoWS runs as admin. Use start_live.bat, or pass --allow-non-admin.")
        return 2
    screen = win32.primary_screen_size()
    app = _make(profile, port=port, dry_run=dry_run, start=start, screen=screen,
                focus=win32.foreground_process, selector_factory=_selector_factory(selector),
                tank_selector_factory=_tank_selector_factory(selector))
    if app is None:
        return 2
    try:
        server = start_server(app, port)
    except OSError as exc:
        print(f"Couldn't start the server on port {port}: {exc}")
        app.shutdown()
        return 2
    hooks = win32.HookThread(app.filt)
    hooks.start()
    hooks.ready.wait(5)
    if hooks.error or not hooks.ready.is_set():
        print(f"Couldn't install input hooks: {hooks.error or 'timed out'}")
        server.shutdown()
        app.shutdown()
        return 2

    root = tk.Tk()
    root.withdraw()
    use_brand_font(root)
    used = {r for e in profile.effects.values() for r in e.regions}
    masks = MaskManager(root, {r: app.ctrl.regions[r] for r in used})
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    ctrl = app.ctrl
    def on_chat(msg):
        ctrl.chat_message(msg)
        app.chat_in(msg)

    chat = StreamerBotClient(profile.chat.url, on_chat, ctrl.set_chat_status,
                             password=os.environ.get("STREAMERBOT_PASSWORD", ""),
                             platforms=profile.chat.post_platforms, as_bot=profile.chat.post_as_bot,
                             on_post=ctrl.chat_post_result,
                             on_live=lambda kind, data: app.calls.put(
                                 ("streamerbot", {"kind": kind, "data": data})))
    app.run_action, app.list_actions = chat.run_action, chat.list_actions
    app.voice = Voice(log=app.log)
    app.ship_stats, app.ship_build = app._ship_stats, app._ship_build
    if profile.chat.post_messages:
        ctrl.post = chat.post
        app.post_chat = lambda text, platform: chat.post(text, (platform,))
    chat.start()
    for worker in app.selectors.values():
        worker.start()
    app.obs.start()
    app.games.start()
    app.scenes.start()
    app.replays.start()
    app.tanks.start()
    app.grind_thread.start()
    app.averages.start()
    app.month_reader.start()
    app.engine.emit("session_start", profile=profile.name, dry_run=app.engine.dry_run, headless=False,
                    screen=list(screen), admin=win32.is_admin())
    _banner(app, port)

    stopping = {"flag": False}

    def request_stop(*_args):
        stopping["flag"] = True

    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, request_stop)

    def tick():
        if stopping["flag"]:
            root.quit()
            return
        try:
            app.step()
            masks.apply(ctrl.mask_labels(), outline=app.engine.dry_run,
                        focused=app.engine.focused or profile.covers_when_unfocused)
        except Exception as exc:          # keep running; the watchdog stops blocking if we stall
            print(f"tick error: {exc!r}")
        root.after(int(TICK_SECONDS * 1000), tick)

    root.after(int(TICK_SECONDS * 1000), tick)
    try:
        root.mainloop()
    finally:
        hooks.stop()
        chat.stop()
        masks.hide_all()
        app.shutdown()
        masks.destroy()
        root.destroy()
        server.shutdown()
        print(f"Stopped. Event log: {app.log.path}")
    return 0
