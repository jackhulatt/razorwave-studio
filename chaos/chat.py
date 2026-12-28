"""Streamer.bot WebSocket client: chat messages from Twitch and YouTube, merged by Streamer.bot.

Protocol (docs.streamer.bot/api/websocket): on connect the server sends a Hello; if it contains an
``authentication`` object we answer with an Authenticate request (password + salt → SHA-256 →
base64 = secret; secret + challenge → SHA-256 → base64). Then we Subscribe to Twitch.ChatMessage and
YouTube.Message. Events arrive as {"timeStamp", "event": {"source", "type"}, "data": {...}}.

Runs on its own thread and reconnects forever with backoff, so Streamer.bot can be started after
the chaos engine, or restarted mid-stream. If it never connects, chat mode simply has no voters and
falls back to random picks.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

SUBSCRIBE = {"request": "Subscribe", "id": "chaos-subscribe",
             "events": {"Twitch": ["ChatMessage"], "YouTube": ["Message"]}}
PREDICTION_EVENTS = ("PredictionCreated", "PredictionLocked", "PredictionCompleted", "PredictionCanceled")
# people supporting the stream, for the live app's thank-yous (live/supporters.py)
MESSAGE_MAX = {"youtube": 200, "twitch": 500}             # characters in one chat message
SUPPORT_EVENTS = {"Twitch": ("Sub", "ReSub", "GiftSub", "GiftBomb"),
                  "Kofi": ("Donation", "Subscription", "Resubscription", "ShopOrder", "Commission")}
# more that only gets a card on stream (live/alerts.py)
ALERT_EVENTS = {"Twitch": ("Follow", "Cheer", "Raid"),
                "YouTube": ("NewSponsor", "MemberMileStone", "MembershipGift", "SuperChat", "SuperSticker")}
# someone banned, timed out or deleted: their messages come off the stream too
MOD_EVENTS = {"Twitch": ("UserBanned", "UserTimedOut", "ChatMessageDeleted", "ChatCleared"),
              "YouTube": ("UserBanned", "UserTimedout", "MessageDeleted")}
THANKED = {(source.lower(), kind) for events in (SUPPORT_EVENTS, ALERT_EVENTS)
           for source, kinds in events.items() for kind in kinds}
READ_ONLY = "connected (read-only: turn on WebSocket auth to post)"


@dataclass(frozen=True)
class ChatMessage:
    platform: str          # "twitch" / "youtube"
    user_id: str
    name: str
    text: str
    message_id: str = ""

    @property
    def user_key(self) -> str:
        return f"{self.platform}:{self.user_id}"


@dataclass(frozen=True)
class Removal:
    """What a moderator took down: one message, everything from one person, or (neither) the whole chat."""
    platform: str
    user_id: str = ""
    name: str = ""         # only when there's no user_id to go by
    message_id: str = ""


def auth_string(password: str, salt: str, challenge: str) -> str:
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def roll_message(name: str, description: str, duration: float) -> str:
    return f"CHAOS ROLL: {name} ({round(duration)}s). {description}."


def vote_message(names: list[str], seconds: float, min_voters: int) -> str:
    choices = [f"{i} for {n}" for i, n in enumerate(names, 1)]
    listed = ", ".join(choices[:-1]) + f" or {choices[-1]}" if len(choices) > 1 else choices[0]
    return (f"CHAOS VOTE ({round(seconds)}s): type {listed}. "
            f"Needs {min_voters}+ voters, otherwise it's a random pick.")


def _s(value) -> str:
    return "" if value is None else str(value)


def parse_chat(msg: dict) -> ChatMessage | None:
    """A chat message from a Streamer.bot event, or None. Tolerates older and newer payload shapes."""
    event = msg.get("event") or {}
    source, kind = event.get("source"), event.get("type")
    data = msg.get("data") or {}
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    legacy = data.get("message") if isinstance(data.get("message"), dict) else {}
    if (source, kind) == ("Twitch", "ChatMessage"):
        text = data.get("text")
        if text is None:
            text = legacy.get("message")
        uid = user.get("id") or user.get("login") or legacy.get("userId") or legacy.get("username")
        name = user.get("name") or user.get("login") or legacy.get("displayName") or legacy.get("username")
        platform = "twitch"
    elif (source, kind) == ("YouTube", "Message"):
        text = data.get("message") if isinstance(data.get("message"), str) else legacy.get("message")
        uid = user.get("id") or user.get("name") or legacy.get("userId")
        name = user.get("name") or legacy.get("displayName") or legacy.get("username")
        platform = "youtube"
    else:
        return None
    if not text or not uid:
        return None
    mid = data.get("messageId") or legacy.get("msgId") if platform == "twitch" else data.get("eventId")
    return ChatMessage(platform, _s(uid), _s(name or uid), _s(text), _s(mid))


def parse_removal(msg: dict) -> Removal | None:
    """What a ban, timeout, deleted message or cleared chat takes down, or None. Never guesses: an event
    that doesn't say who or which message removes nothing."""
    event = msg.get("event") or {}
    source, kind = event.get("source"), event.get("type")
    if kind not in MOD_EVENTS.get(source, ()):
        return None
    data, platform = msg.get("data") or {}, source.lower()
    if kind == "ChatCleared":
        return Removal(platform)
    if kind.endswith("MessageDeleted"):
        mid = _s(data.get("messageId") or data.get("targetMessageId") or data.get("eventId"))
        return Removal(platform, message_id=mid) if mid else None
    who = data.get("targetUser") if isinstance(data.get("targetUser"), dict) else {}
    uid = _s(who.get("id") or data.get("target_user_id"))
    if uid:
        return Removal(platform, uid)
    name = _s(who.get("name") or who.get("login") or data.get("target_user_login"))
    return Removal(platform, name=name) if name else None


class StreamerBotClient(threading.Thread):
    def __init__(self, url: str, on_message: Callable[[ChatMessage], None],
                 on_status: Callable[[str], None] = lambda s: None, password: str = "",
                 platforms: tuple[str, ...] = ("twitch", "youtube"), as_bot: bool = True,
                 on_post: Callable[[dict], None] = lambda info: None,
                 on_live: Callable[[str, object], None] | None = None):
        super().__init__(name="chaos-chat", daemon=True)
        self.url, self.on_message, self.on_status, self.password = url, on_message, on_status, password
        self.platforms, self.as_bot, self.on_post = platforms, as_bot, on_post
        # the live app's extras: Twitch prediction events, the names of Streamer.bot's actions ("actions"),
        # an action that couldn't run ("action_failed"), a tip, a sub, a follow... ("support", as it came),
        # and messages a moderator took down ("removed", a Removal)
        self.on_live = on_live
        self._stop = threading.Event()
        self._ws = None
        self._msg_id = 0
        self._send_lock = threading.Lock()
        self.can_post = False            # SendMessage only works on an authenticated connection
        self.status = "connecting"

    def post(self, text: str, platforms: tuple[str, ...] | None = None) -> bool:
        """Post a message in the broadcaster's chat, on every configured platform unless ``platforms``
        picks from them. Thread-safe."""
        ws = self._ws
        if not (ws and self.can_post):
            self._report(stage="skipped", reason="not connected" if ws is None else "read-only connection")
            return False
        with self._send_lock:
            try:
                for platform in self.platforms:
                    if platforms is not None and platform not in platforms:
                        continue
                    self._msg_id += 1
                    msg_id = f"chaos-msg-{self._msg_id}"
                    ws.send(json.dumps({"request": "SendMessage", "id": msg_id,
                                        "platform": platform, "bot": self.as_bot, "internal": False,
                                        "message": text[:MESSAGE_MAX.get(platform, 200)]}))
                    self._report(stage="sent", id=msg_id, platform=platform, bot=self.as_bot, text=text[:80])
            except Exception as exc:
                self._report(stage="send_error", error=str(exc))
                return False
        return True

    def run_action(self, name: str, args: dict | None = None) -> bool:
        """Run one of Jack's Streamer.bot actions by name. Thread-safe."""
        return self._ask({"request": "DoAction", "id": f"live-action-{name}", "action": {"name": name},
                          "args": args or {}})

    def list_actions(self) -> bool:
        return self._ask({"request": "GetActions", "id": "live-actions"})

    def _ask(self, request: dict) -> bool:
        ws = self._ws
        if ws is None:
            return False
        try:
            with self._send_lock:
                ws.send(json.dumps(request))
        except Exception as exc:
            print(f"chat: Streamer.bot request failed: {exc}")
            return False
        return True

    def _live_message(self, msg: dict) -> bool:
        """The live app's own replies and events. True when this message was one of them."""
        if self.on_live is None:
            return False
        rid, event = str(msg.get("id", "")), msg.get("event") or {}
        if rid == "live-actions":
            self.on_live("actions", [a.get("name") for a in msg.get("actions") or []
                                     if a.get("enabled", True)])
        elif rid.startswith("live-action-"):
            if msg.get("status") != "ok":
                self.on_live("action_failed", rid.removeprefix("live-action-"))
        elif event.get("source") == "Twitch" and str(event.get("type")).startswith("Prediction"):
            data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
            inner = data.get("prediction") if isinstance(data.get("prediction"), dict) else {}
            heard = {"event": event["type"], "id": str(data.get("id") or data.get("Id") or inner.get("id")
                                                       or inner.get("Id") or "")}
            if event["type"] == "PredictionCompleted":
                heard["data"] = data                             # who won, for the alerts
            self.on_live("prediction", heard)
        elif (str(event.get("source")).lower(), event.get("type")) in THANKED:
            self.on_live("support", msg)
        elif event.get("type") in MOD_EVENTS.get(event.get("source"), ()):
            if removal := parse_removal(msg):
                self.on_live("removed", removal)
        else:
            return False
        return True

    def _report(self, **info) -> None:
        try:
            self.on_post(info)
        except Exception:
            pass

    def _set(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self.on_status(status)

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._ws is not None:
                self._ws.close()
        except Exception:
            pass

    def run(self) -> None:
        from websockets.sync.client import connect

        delay = 2.0
        while not self._stop.is_set():
            try:
                with connect(self.url, open_timeout=5, close_timeout=2) as ws:
                    self._ws = ws
                    self._handshake(ws)
                    if self.on_live is not None:
                        self.list_actions()
                    self._set("connected" if self.can_post else READ_ONLY)
                    delay = 2.0
                    for raw in ws:
                        if self._stop.is_set():
                            break
                        try:
                            msg = json.loads(raw)
                        except (TypeError, ValueError):
                            continue
                        if isinstance(msg, dict) and str(msg.get("id", "")).startswith("chaos-msg-"):
                            self._report(stage="reply", id=msg.get("id"), status=msg.get("status"),
                                         error=msg.get("error"), raw=json.dumps(msg)[:400])
                            if msg.get("status") != "ok":
                                print(f"chat: Streamer.bot couldn't post a message: {msg.get('error', msg)}")
                            continue
                        if isinstance(msg, dict) and self._live_message(msg):
                            continue
                        chat = parse_chat(msg)
                        if chat:
                            self.on_message(chat)
            except Exception as exc:
                if self._stop.is_set():
                    break
                self._set("auth failed" if "auth" in str(exc).lower() else "disconnected")
            self._ws = None
            self.can_post = False
            self._stop.wait(delay)
            delay = min(delay * 2, 30.0)

    def _handshake(self, ws) -> None:
        hello = json.loads(ws.recv(timeout=5))
        auth = hello.get("authentication") if isinstance(hello, dict) else None
        if auth:
            if not self.password:
                raise RuntimeError("Streamer.bot wants auth: set STREAMERBOT_PASSWORD in .env")
            token = auth_string(self.password, auth["salt"], auth["challenge"])
            ws.send(json.dumps({"request": "Authenticate", "id": "chaos-auth", "authentication": token}))
            self._await_ok(ws, "chaos-auth", "auth rejected by Streamer.bot")
        self.can_post = bool(auth)
        if self.on_live is not None:
            twitch = ["ChatMessage", *PREDICTION_EVENTS]
            thanks = {**SUBSCRIBE["events"], "Twitch": [*twitch, *SUPPORT_EVENTS["Twitch"]],
                      "Kofi": list(SUPPORT_EVENTS["Kofi"])}
            wanted = {**thanks, "Twitch": [*thanks["Twitch"], *ALERT_EVENTS["Twitch"]],
                      "YouTube": [*thanks["YouTube"], *ALERT_EVENTS["YouTube"]]}
            moderated = {**wanted, **{p: [*wanted[p], *kinds] for p, kinds in MOD_EVENTS.items()}}
            missing = ("bans or deleted messages, so those stay on the stream's chat until they scroll off",
                       "follows, bits, raids or YouTube members, so those get no alert",
                       "Ko-fi tips or Twitch subs, so there are no automatic thank-yous")
            # an older Streamer.bot can refuse the lot over one event it doesn't know: ask for less each time
            least = {**SUBSCRIBE["events"], "Twitch": twitch}
            for n, events in enumerate((moderated, wanted, thanks, least)):
                rid = f"live-subscribe-{n}"
                ws.send(json.dumps({**SUBSCRIBE, "id": rid, "events": events}))
                try:
                    self._await_ok(ws, rid, "refused")
                    return
                except RuntimeError:
                    if n < len(missing):
                        print(f"chat: this Streamer.bot won't send {missing[n]}")
        ws.send(json.dumps(SUBSCRIBE))
        self._await_ok(ws, "chaos-subscribe", "Streamer.bot refused the subscription")

    def _await_ok(self, ws, request_id: str, error: str) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            msg = json.loads(ws.recv(timeout=max(0.1, deadline - time.monotonic())))
            if isinstance(msg, dict) and msg.get("id") == request_id:
                if msg.get("status") != "ok":
                    raise RuntimeError(error)
                return
        raise RuntimeError(f"no reply to {request_id}")
