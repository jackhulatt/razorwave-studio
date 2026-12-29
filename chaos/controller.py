"""Glue between triggers, the engine, chat votes, the input filter and the overlay. No Windows APIs.

The Windows app calls ``step()`` every 50 ms on the main thread. Commands from hotkeys (hook
thread), the control page (HTTP threads) and chat (Streamer.bot thread) arrive on queues and are
only acted on here, so the engine is only ever touched by one thread.

Modes:
- random: the timer and the spin hotkey roll the CHAOS ROLL reel over every eligible effect.
- chat:   they open a vote between ``chat.options`` effects instead; when it closes, the reel rolls
          between those options and lands on a pick weighted by the votes (or a random pick if
          fewer than ``chat.min_voters`` people voted).

Session: starts "killed" (off, overlay hidden) unless started straight away; "stopped" (READY: nothing
rolls; manual fires still work for testing) → Start → "running"
→ Pause → "paused" (nothing enforced, every clock frozen: effect countdowns, cooldowns, the timer,
an open vote, a spinning reel) → Resume picks up exactly where it left off. Stop clears everything
and goes back to stopped; Reset clears effects and cooldowns and restarts the timer, keeping the state.
"""

from __future__ import annotations

import queue
import time
from collections.abc import Callable

from . import settings as settings_mod
from .chat import ChatMessage, roll_message, vote_message
from .config import Box
from .engine import Engine
from .inputs import InputFilter
from .triggers import RandomTimer, Wheel
from .vote import Vote

FOCUS_POLL_SECONDS = 0.2
ROLL_SOURCES = {"timer", "wheel_hotkey", "chat_vote", "vote_random"}


class Controller:
    def __init__(self, engine: Engine, timer: RandomTimer, wheel: Wheel, filt: InputFilter,
                 focus: Callable[[], str], regions: dict[str, Box], screen: tuple[int, int],
                 log_path: str = "", settings: dict | None = None, settings_path=None,
                 start: bool = False):
        self.engine, self.timer, self.wheel, self.filt = engine, timer, wheel, filt
        self.timer.fire = lambda: self.roll("timer")
        self.focus = focus
        self.regions = regions
        self.screen = screen
        self.log_path = log_path
        self.chat_settings = engine.profile.chat
        self.mode = self.chat_settings.mode
        self.vote: Vote | None = None
        self.chat_busy = False           # chat is answering a vote of the live app's: roll without asking it
        self.timer_waits = False         # an alert of the live app's is up, where the reel goes
        self.chat_status = "off"
        self.commands: queue.SimpleQueue = queue.SimpleQueue()   # str commands, or ("settings", dict)
        self.chat_inbox: queue.SimpleQueue[ChatMessage] = queue.SimpleQueue()
        self.foreground = ""
        self._next_focus_poll = 0.0
        self.post: Callable[[str], object] | None = None    # set by the app when chat posting is on
        engine.add_listener(self._announce)
        self.run_state = "running" if start else "killed"   # off and hidden until Start (Jack, 10 Dec)
        self.paused_at: float | None = None
        self.base_profile = engine.profile
        self.settings_path = settings_path
        self.settings: dict = {}
        if settings:
            try:
                self._apply_settings(settings_mod.validate(settings, self.base_profile), persist=False)
            except settings_mod.SettingsError as exc:
                engine.emit("settings_error", error=f"saved settings ignored: {exc}")

    # -- settings ----------------------------------------------------------------------------------
    def update_settings(self, raw: dict) -> None:
        """Thread-safe: validate now (raises SettingsError for the caller), apply on the main loop."""
        clean = settings_mod.validate(raw, self.base_profile)
        self.commands.put(("settings", clean))

    def _apply_settings(self, new: dict, persist: bool = True, replace_all: bool = False) -> None:
        self.settings = new if replace_all else settings_mod.merge(self.settings, new)
        profile = settings_mod.apply(self.base_profile, self.settings)
        eng = self.engine
        eng.profile = profile
        eng.effects.update(profile.effects)
        self.timer.min_interval, self.timer.max_interval = profile.timer_min, profile.timer_max
        if self.timer.remaining() is not None and self.timer.remaining() > profile.timer_max:
            self.timer.schedule()                     # don't sit out an old, longer interval
        self.wheel.spin_seconds = profile.spin_seconds
        self.chat_settings = profile.chat
        if persist and self.settings_path is not None:
            settings_mod.save(self.settings, self.settings_path)
        eng.emit("settings_changed", settings=self.settings)

    # -- session -----------------------------------------------------------------------------------
    def _set_state(self, state: str) -> None:
        self.run_state = state
        self.engine.emit("session_state", state=state)

    def _clear(self, source: str) -> None:
        self.wheel.cancel()
        if self.vote:
            self.engine.emit("vote_cancelled", options=[o.id for o in self.vote.options])
            self.vote = None
        self.engine.kill(source=source)

    def _start(self) -> None:
        if self.run_state == "paused":
            return self._resume()
        if self.run_state in ("stopped", "killed"):
            self.timer.schedule()
            self._set_state("running")

    def _pause(self) -> None:
        if self.run_state == "running":
            self.paused_at = self.engine.clock()
            self._set_state("paused")

    def _resume(self) -> None:
        if self.run_state != "paused":
            return
        dt = self.engine.clock() - (self.paused_at or self.engine.clock())
        self.engine.shift(dt)
        self.timer.next_at += dt
        if self.vote:
            self.vote.ends_at += dt
        if self.wheel.pending:
            self.wheel.pending.lands_at += dt
        self.paused_at = None
        self._set_state("running")

    # -- chat announcements ------------------------------------------------------------------------
    def _say(self, text: str) -> None:
        if self.post is None or self.engine.dry_run:
            return
        try:
            self.post(text)
        except Exception:
            pass

    def _announce(self, event: dict) -> None:
        if event["type"] == "effect_start" and event.get("source") in ROLL_SOURCES:
            effect = self.engine.effects[event["effect"]]
            self._say(roll_message(effect.name, effect.description, event["duration"]))

    # -- thread-safe entry points ----------------------------------------------------------------
    def command(self, cmd: str) -> None:
        self.commands.put(cmd)

    def chat_message(self, msg: ChatMessage) -> None:
        self.chat_inbox.put(msg)

    def chat_post_result(self, info: dict) -> None:
        self.commands.put(("chat-post", info))

    def set_chat_status(self, status: str) -> None:
        self.commands.put(f"chat-status/{status}")

    # -- rolling ---------------------------------------------------------------------------------
    def roll(self, source: str) -> bool:
        """Start a roll (random mode) or a vote (chat mode). False if nothing could start."""
        if self.run_state != "running":
            self.engine.emit("spin_failed", source=source,
                             reason="paused" if self.run_state == "paused" else "not started: press Start")
            return False
        if self.wheel.pending or self.vote:
            return False
        ask = self.mode == "chat" and not self.chat_busy
        if ask and (source == "timer" or self.chat_settings.vote_on_spin):
            options = self.engine.pick_options(self.chat_settings.options)
            if len(options) >= 2:
                self.vote = Vote(options, self.engine.clock() + self.chat_settings.vote_seconds,
                                 self.chat_settings.min_voters, source)
                self.engine.emit("vote_start", source=source, options=[o.id for o in options],
                                 seconds=self.chat_settings.vote_seconds,
                                 min_voters=self.chat_settings.min_voters)
                self._say(vote_message([o.name for o in options], self.chat_settings.vote_seconds,
                                       self.chat_settings.min_voters))
                return True
            if not options:
                self.engine.emit("spin_failed", source=source, reason="nothing eligible")
                return False
        if source == "timer":
            self.engine.emit("trigger", source="timer")
        return self.wheel.spin(source) is not None

    def _close_vote(self) -> None:
        vote, self.vote = self.vote, None
        index, decided_by = vote.decide(self.engine.rng)
        result = vote.options[index]
        self.engine.emit("vote_end", options=[o.id for o in vote.options], counts=vote.counts(),
                         voters=vote.voters, decided_by=decided_by, result=result.id)
        self.wheel.spin("chat_vote" if decided_by == "chat" else "vote_random", result=result,
                        options=vote.options)

    # -- commands --------------------------------------------------------------------------------
    def _handle(self, cmd) -> None:
        eng = self.engine
        if isinstance(cmd, tuple) and cmd[0] == "chat-post":
            self.engine.emit("chat_post", **cmd[1])
            return
        if isinstance(cmd, tuple) and cmd[0] == "settings":
            self._apply_settings(cmd[1])
            return
        if cmd == "settings-reset":
            self._apply_settings({}, replace_all=True)
        elif cmd.startswith("preset/"):
            name = cmd.split("/", 1)[1]
            if name in settings_mod.PRESETS:
                self._apply_settings(settings_mod.PRESETS[name])
                eng.emit("preset", name=name)
        elif cmd == "start":
            self._start()
        elif cmd == "pause":
            self._resume() if self.run_state == "paused" else self._pause()
        elif cmd == "session":                    # one hotkey: start / pause / resume
            self._pause() if self.run_state == "running" else self._start()
        elif cmd == "stop":
            self._clear("stop")
            self.paused_at = None
            self._set_state("stopped")
        elif cmd == "reset":
            self._clear("reset")
            eng.cooldown_until.clear()
            self.timer.schedule()
            eng.emit("reset")
            if self.run_state == "paused":        # nothing left to freeze
                self.paused_at = eng.clock()
        elif cmd == "kill":
            # everything clears and chaos stays off (the overlay hides) until Jack presses Start
            self._clear("kill")
            self.paused_at = None
            self._set_state("killed")
        elif cmd == "spin":
            self.roll("wheel_hotkey")
        elif cmd == "timer":
            self.timer.set_enabled(not self.timer.enabled)
        elif cmd in ("dry-run", "dry_run"):
            eng.dry_run = not eng.dry_run
            eng.emit("dry_run_toggle", dry_run=eng.dry_run)
        elif cmd == "mode":
            self.mode = "chat" if self.mode == "random" else "random"
            eng.emit("mode_change", mode=self.mode)
        elif cmd.startswith("effect/"):
            if self.run_state == "paused":
                eng.emit("effect_skipped", effect=cmd.split("/", 1)[1], source="manual", reason="paused")
            else:
                eng.activate(cmd.split("/", 1)[1], "manual", force=True)   # testing: no limit, no cooldown
        elif cmd.startswith("chat-status/"):
            self.chat_status = cmd.split("/", 1)[1]
            eng.emit("chat_status", status=self.chat_status)

    def _poll_focus(self) -> None:
        now = self.engine.clock()
        if now < self._next_focus_poll:
            return
        self._next_focus_poll = now + FOCUS_POLL_SECONDS
        try:
            self.foreground = self.focus()
        except Exception:
            self.foreground = ""
        focused = self.foreground in self.engine.profile.processes
        if focused != self.engine.focused:
            self.engine.focused = focused
            self.engine.emit("focus_change", focused=focused, process=self.foreground)

    def _read_chat(self) -> None:
        while True:
            try:
                msg = self.chat_inbox.get_nowait()
            except queue.Empty:
                return
            if self.vote is None:
                continue
            index = self.vote.cast(msg.user_key, msg.text)
            if index is not None:
                self.engine.emit("vote_cast", platform=msg.platform, user=msg.name,
                                 option=self.vote.options[index].id)

    def step(self) -> dict:
        while True:
            try:
                self._handle(self.commands.get_nowait())
            except queue.Empty:
                break
        self._poll_focus()
        self._read_chat()
        if self.run_state != "paused":               # paused: every clock is frozen
            if self.vote and self.engine.clock() >= self.vote.ends_at:
                self._close_vote()
            self.engine.tick()
            self.wheel.tick()
            if self.run_state == "running" and not self.timer_waits:
                self.timer.tick()
        keys, mouse = self.engine.block_sets()
        enforce = self.engine.enforcing and self.run_state != "paused"
        self.filt.publish(keys, mouse, enforce)     # also feeds the watchdog
        return self.state()

    def mask_labels(self) -> dict[str, tuple[str, str, str]]:
        """Region → (effect name, style, caption) for every cover that should be visible right now."""
        if self.run_state == "paused":
            return {}
        now = self.engine.clock()
        out: dict[str, tuple[str, str, str]] = {}
        for a in self.engine.active.values():
            style = a.style_at(now)
            if a.region and style:
                out[a.region] = (a.effect.name, style, a.effect.caption)
        return out

    def state(self) -> dict:
        frozen = self.run_state == "paused" and self.paused_at is not None
        now = self.paused_at if frozen else self.engine.clock()
        snap = self.engine.snapshot(now)
        if self.run_state == "paused":
            snap["masks"], snap["mask_styles"], snap["mask_captions"], snap["mask_labels"] = [], {}, {}, {}
        vote = None
        if self.vote:
            v = self.vote
            vote = {"options": [{"id": o.id, "name": o.name} for o in v.options], "counts": v.counts(),
                    "odds": [round(x, 3) for x in v.odds()], "voters": v.voters, "min_voters": v.min_voters,
                    "remaining": round(max(0.0, v.ends_at - now), 1)}
        snap.update({
            "mode": self.mode,
            "covers_when_unfocused": self.engine.profile.covers_when_unfocused,
            "chat_status": self.chat_status,
            "vote": vote,
            "run_state": self.run_state,
            "timer_enabled": self.timer.enabled,
            "timer_min": self.timer.min_interval, "timer_max": self.timer.max_interval,
            "timer_remaining": (round(max(0.0, self.timer.next_at - now), 1)
                                if self.timer.enabled and self.run_state in ("running", "paused") else None),
            "spinning": self.wheel.pending is not None,
            "screen": list(self.screen),
            "regions": {k: list(v) for k, v in self.regions.items()},
            "effects": [{"id": e.id, "name": e.name} for e in self.engine.effects.values()],
            "settings": settings_mod.describe(self.engine.profile, self.base_profile, self.settings),
            "foreground": self.foreground,
            "log": self.log_path,
            "time": round(time.time(), 1),
        })
        return snap
