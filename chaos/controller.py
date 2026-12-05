"""Glue between triggers, the engine, chat votes, the input filter and the overlay. No Windows APIs.

The Windows app calls ``step()`` every 50 ms on the main thread. Commands from hotkeys (hook
thread), the control page (HTTP threads) and chat (Streamer.bot thread) arrive on queues and are
only acted on here, so the engine is only ever touched by one thread.

Modes:
- random: the timer and the spin hotkey roll the CHAOS ROLL reel over every eligible effect.
- chat:   they open a vote between ``chat.options`` effects instead; when it closes, the reel rolls
          between those options and lands on a pick weighted by the votes (or a random pick if
          fewer than ``chat.min_voters`` people voted).
"""

from __future__ import annotations

import queue
import time
from collections.abc import Callable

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
                 log_path: str = ""):
        self.engine, self.timer, self.wheel, self.filt = engine, timer, wheel, filt
        self.timer.fire = lambda: self.roll("timer")
        self.focus = focus
        self.regions = regions
        self.screen = screen
        self.log_path = log_path
        self.chat_settings = engine.profile.chat
        self.mode = self.chat_settings.mode
        self.vote: Vote | None = None
        self.chat_status = "off"
        self.commands: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.chat_inbox: queue.SimpleQueue[ChatMessage] = queue.SimpleQueue()
        self.foreground = ""
        self._next_focus_poll = 0.0
        self.post: Callable[[str], object] | None = None    # set by the app when chat posting is on
        engine.add_listener(self._announce)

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

    def set_chat_status(self, status: str) -> None:
        self.commands.put(f"chat-status/{status}")

    # -- rolling ---------------------------------------------------------------------------------
    def roll(self, source: str) -> bool:
        """Start a roll (random mode) or a vote (chat mode). False if nothing could start."""
        if self.wheel.pending or self.vote:
            return False
        if self.mode == "chat" and (source == "timer" or self.chat_settings.vote_on_spin):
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
    def _handle(self, cmd: str) -> None:
        eng = self.engine
        if cmd == "kill":
            self.wheel.cancel()
            if self.vote:
                eng.emit("vote_cancelled", options=[o.id for o in self.vote.options])
                self.vote = None
            eng.kill(source="kill")
            self.timer.schedule()            # a fresh full interval after a kill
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
        if self.vote and self.engine.clock() >= self.vote.ends_at:
            self._close_vote()
        self.engine.tick()
        self.wheel.tick()
        self.timer.tick()
        keys, mouse = self.engine.block_sets()
        self.filt.publish(keys, mouse, self.engine.enforcing)   # also feeds the watchdog
        return self.state()

    def mask_labels(self) -> dict[str, tuple[str, str]]:
        """Region → (effect name, style) for every cover that should be visible right now."""
        now = self.engine.clock()
        out: dict[str, tuple[str, str]] = {}
        for a in self.engine.active.values():
            style = a.style_at(now)
            if a.region and style:
                out[a.region] = (a.effect.name, style)
        return out

    def state(self) -> dict:
        snap = self.engine.snapshot()
        vote = None
        if self.vote:
            v = self.vote
            vote = {"options": [{"id": o.id, "name": o.name} for o in v.options], "counts": v.counts(),
                    "odds": [round(x, 3) for x in v.odds()], "voters": v.voters, "min_voters": v.min_voters,
                    "remaining": round(max(0.0, v.ends_at - self.engine.clock()), 1)}
        snap.update({
            "mode": self.mode,
            "covers_when_unfocused": self.engine.profile.covers_when_unfocused,
            "chat_status": self.chat_status,
            "vote": vote,
            "timer_remaining": None if self.timer.remaining() is None else round(self.timer.remaining(), 1),
            "spinning": self.wheel.pending is not None,
            "screen": list(self.screen),
            "regions": {k: list(v) for k, v in self.regions.items()},
            "effects": [{"id": e.id, "name": e.name} for e in self.engine.effects.values()],
            "foreground": self.foreground,
            "log": self.log_path,
            "time": round(time.time(), 1),
        })
        return snap
