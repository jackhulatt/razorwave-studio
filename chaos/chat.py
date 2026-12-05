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


@dataclass(frozen=True)
class ChatMessage:
    platform: str          # "twitch" / "youtube"
    user_id: str
    name: str
    text: str

    @property
    def user_key(self) -> str:
        return f"{self.platform}:{self.user_id}"


def auth_string(password: str, salt: str, challenge: str) -> str:
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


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
    return ChatMessage(platform, _s(uid), _s(name or uid), _s(text))


class StreamerBotClient(threading.Thread):
    def __init__(self, url: str, on_message: Callable[[ChatMessage], None],
                 on_status: Callable[[str], None] = lambda s: None, password: str = ""):
        super().__init__(name="chaos-chat", daemon=True)
        self.url, self.on_message, self.on_status, self.password = url, on_message, on_status, password
        self._stop = threading.Event()
        self._ws = None
        self.status = "connecting"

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
                    self._set("connected")
                    delay = 2.0
                    for raw in ws:
                        if self._stop.is_set():
                            break
                        try:
                            msg = json.loads(raw)
                        except (TypeError, ValueError):
                            continue
                        chat = parse_chat(msg)
                        if chat:
                            self.on_message(chat)
            except Exception as exc:
                if self._stop.is_set():
                    break
                self._set("auth failed" if "auth" in str(exc).lower() else "disconnected")
            self._ws = None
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
