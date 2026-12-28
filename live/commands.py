"""Chat commands: a viewer types ``!ship`` on Twitch or YouTube and the bot answers there, and only there.

Two kinds, both on the dashboard's Commands tab and saved in ``data/live/commands.json``:
- game commands (``GAME``), answered from the game being played
- replies: Jack's own words (links, FAQs). One without words is off, so nothing half-finished is posted

``Commands`` decides what to say and how often. The app hands it the facts and does the posting, on the
main loop. Nobody typing a command changes nothing. The one thing posted unasked is a reminder (the donate
link or the Prime sub), every so often on each platform while people are chatting there (``reminder``), in
a few wordings taking turns.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable

from chaos.chat import MESSAGE_MAX

from .predictions import COMMANDS as POINT_COMMANDS
from .titles import TITLES

# name → (other names, what it answers)
GAME = {
    "ship": (("tank",), "The ship or tank being played, and how it was picked"),
    "tonight": ((), "Battles and wins this session, and the best damage"),
    "last": ((), "The last battle"),
    "grind": ((), "XP towards the next tank (Tanks only)"),
    "build": ((), "What's on the ship or tank being played, and its captain or crew's skills"),
    "challenge": ((), "The mode or challenge being played"),
    "commands": ((), "The list of commands"),
}
ALIASES = {alias: name for name, (others, _) in GAME.items() for alias in others}
TAKEN = {*GAME, *ALIASES, *POINT_COMMANDS, "vote"}      # !vote answers an open vote
STARTER = ("discord", "youtube", "twitch", "socials", "subscribe", "prime", "donate", "faq", "schedule",
           "server", "mods", "settings", "pc", "newplayer", "lurk")

# other names for one of Jack's replies, unless he has written one under that name
REPLY_ALIASES = {"tip": "donate", "kofi": "donate"}

TEXT_MAX = MESSAGE_MAX["youtube"]              # the shorter limit: what fits in both chats
MAX_REPLIES = 40
COOLDOWN = 20                                  # seconds before the same command answers again there
BURST, BURST_SECONDS = 5, 20.0                 # and at most this many answers per platform in that time
ECHO_SECONDS = 60.0
REMIND = 60                                    # minutes between the unasked posts, per platform
PLATFORMS = ("youtube", "twitch")
MAX_LINES = 5                                  # wordings besides the !donate reply, which goes first
REMIND_TWITCH = (                              # only there, and straight after the !donate reply
    "💜 Got Prime? You might have a free Twitch sub sitting around doing absolutely nothing. "
    "Consider putting it towards my next terrible financial decision. "
    "https://www.twitch.tv/subs/razorwavetv",
)
REMIND_LINES = (
    "Enjoying the stream? There's a Ko-fi if you fancy chipping in, and no worries if not: "
    "https://ko-fi.com/razorwavetv",
    "Thanks for watching. If tonight's been worth a repair bill there's a Ko-fi, and if not, fair enough: "
    "https://ko-fi.com/razorwavetv",
)

COMMAND = re.compile(r"!([^\W\d_]\w*)(?=\s|$)")
NAME = re.compile(r"[a-z][a-z0-9]{1,19}")
CLASSES = {"DD": "destroyer", "CA": "cruiser", "BB": "battleship", "CV": "aircraft carrier",
           "SS": "submarine", "LT": "light tank", "MT": "medium tank", "HT": "heavy tank",
           "TD": "tank destroyer", "SPG": "SPG"}


def command_name(text: str) -> str | None:
    """The command a chat message starts with. "!!!" and "nice !ship" aren't commands."""
    m = COMMAND.match(text.strip())
    return m[1].lower() if m else None


def _clip(text: str, most: int = TEXT_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _fit(parts: list[str], sep: str, most: int = TEXT_MAX) -> str:
    """As many whole parts as a chat message holds."""
    out = parts[0]
    for part in parts[1:]:
        if len(out) + len(sep) + len(part) > most:
            break
        out += sep + part
    return _clip(out, most)


def _count(n: int, word: str, plural: str = "") -> str:
    return f"{n:,} {word if n == 1 else plural or word + 's'}"


# -- game answers --------------------------------------------------------------------------------
# f: "live" (Session.snapshot), "locked" (the spin's pick), "grinds" (rows), "topic" (Jack's own
# activity text), "about" (the mode's description), "builds" (ship or tank → what's on it)

def _playing(f: dict) -> tuple[dict | None, str]:
    """The ship or tank being played, else the next one, else the last one, and which of those it is."""
    live = f["live"]
    if live["current"]:
        return live["current"].get("ship"), ""
    if f["locked"]:
        return f["locked"], "Next up: "
    return next((b["ship"] for b in reversed(live["battles"]) if b.get("ship")), None), "Last played: "


def _ship(f: dict) -> str:
    word = f["live"]["words"]["vehicle"]
    ship, lead = _playing(f)
    if not ship or not ship.get("name"):
        return f"No {word} picked yet."
    tier = ship.get("tier_roman")
    kind = CLASSES.get(ship.get("class_short"), "")
    text = lead + ", ".join(x for x in (ship["name"], " ".join(
        x for x in (f"tier {tier}" if tier else "", kind) if x)) if x) + "."
    if ship.get("selection") and not lead.startswith("Last"):
        text += f" Picked by the {word} spin."
    return text


def _tonight(f: dict) -> str:
    done = [b for b in f["live"]["battles"] if b.get("outcome")]
    if not done:
        return "No battles finished yet."
    won, lost, drawn = (sum(b["outcome"] == o for b in done) for o in ("win", "loss", "draw"))
    parts = [_count(won, "win"), _count(lost, "loss", "losses")] + ([_count(drawn, "draw")] if drawn else [])
    text = f"{_count(len(done), 'battle')}: {', '.join(parts)}."
    best = max(((b.get("replay") or {}).get("damage") or 0 for b in done), default=0)
    return text + (f" Best damage: {best:,}." if best else "")


def _last(f: dict) -> str:
    if not f["live"]["battles"]:
        return "No battles finished yet."
    b = f["live"]["battles"][-1]
    text = {"win": "Win", "loss": "Loss", "draw": "Draw"}.get(b.get("outcome"), "Result still to come")
    if b.get("map"):
        text += f" on {b['map']}"
    if (b.get("ship") or {}).get("name"):
        text += f" in the {b['ship']['name']}"
    r = b.get("replay") or {}
    facts = ([f"{r['damage']:,} damage"] if r.get("damage") is not None else []) + (
        [_count(r["kills"], "kill")] if r.get("kills") is not None else [])
    return text + (f": {', '.join(facts)}." if facts else ".")


def _grind(f: dict) -> str:
    if not f["grinds"]:
        return "No grind being tracked right now."
    playing = ((f["live"]["current"] or {}).get("ship") or {}).get("ship_id")
    parts = []
    for r in sorted(f["grinds"], key=lambda r: (r["tank_id"] != playing, r["researched"])):
        name = r["name"] + (f" to {r['next']}" if r["next"] else "")
        if r["researched"]:
            parts.append(f"{name}: researched")
        elif r["ready"]:
            parts.append(f"{name}: enough XP to research it")
        elif not r.get("known", True):               # what was on it before isn't known yet
            parts.append(f"{name}: {r['xp']:,} XP earned lately")
        elif r["need"] is None:
            parts.append(f"{name}: {r['xp']:,} XP so far")
        else:
            parts.append(f"{name}: {r['xp']:,} of {r['need']:,} XP, {r['need'] - r['xp']:,} to go")
    return _fit(parts, " · ")


def _build(f: dict, most: int) -> list[str]:
    """One message, or two when it's too long: what's fitted, then the skills, as many of each as fit. A
    tank's most shared skills go first, and a ship's most expensive ones."""
    tanks, (ship, _) = f["live"]["title"] == "wot", _playing(f)
    if not ship or not ship.get("name"):
        return [f"No {f['live']['words']['vehicle']} picked yet."]
    build, name = f["builds"].get(ship.get("ship_id")), ship["name"]
    if build is None:
        return [f"No build saved for the {name} yet."]
    fitted = build["equipment"] or ["no equipment" if tanks else "no upgrades"]
    skills, who = build["skills"], "crew" if tanks else "captain"
    one = f"{name}: {', '.join(fitted)}." + (f" {who.capitalize()}: {', '.join(skills)}." if skills else "")
    if len(one) <= most:
        return [one]
    return [_fit([f"{name}: {fitted[0]}", *fitted[1:]], ", ", most)] + (
        [_fit([f"{name} {who}: {skills[0]}", *skills[1:]], ", ", most)] if skills else [])


def _challenge(f: dict) -> str:
    live, word = f["live"], f["live"]["words"]["vehicle"]
    parts = [f"Playing: {f['topic']}."] if f["topic"] else []
    ship = (live["current"] or {}).get("ship") if live["current"] else f["locked"]
    if live["mode"] != "freeplay":
        parts.append(f"{live['mode_name']}: {f['about']}" if f["about"] else f"{live['mode_name']}.")
    if ship and ship.get("objective"):
        parts.append(f"Challenge: {ship['objective']}.")
    rule = live["ships"].get("rule")
    if rule == "spin":
        parts.append(f"A spin picks the {word} for every battle.")
    elif rule == "keep":
        parts.append(f"A spin picked the {word}, and it stays until the next spin.")
    return _fit(parts, " ") if parts else "No challenge right now."


ANSWERS = {"ship": _ship, "tonight": _tonight, "last": _last, "grind": _grind, "challenge": _challenge}


# -- what Jack sets ------------------------------------------------------------------------------
def _reply(raw) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Each command needs a name and a reply")
    name = str(raw.get("name", "")).strip().removeprefix("!").lower()
    if not NAME.fullmatch(name):
        raise ValueError(f"!{name}: 2 to 20 letters and numbers, starting with a letter")
    if name in TAKEN:
        raise ValueError(f"!{name} is already used by the app")
    text = " ".join(str(raw.get("text") or "").split())
    chat = str(raw.get("chat") or "")
    if chat and chat not in PLATFORMS:
        raise ValueError(f"!{name}: pick YouTube, Twitch or both chats")
    most = MESSAGE_MAX.get(chat, TEXT_MAX)
    if len(text) > most:
        raise ValueError(f"!{name}: {most} characters at most"
                         + ("" if chat else f", or {MESSAGE_MAX['twitch']} if it's only for Twitch"))
    if text[:1] in ("!", "/"):                 # would set off another command
        raise ValueError(f"!{name}: a reply can't start with {text[0]}")
    title = str(raw.get("title") or "")
    if title and title not in TITLES:
        raise ValueError(f"!{name}: pick one of the games, or both")
    on = raw.get("on", True)
    if type(on) is not bool:
        raise ValueError("Expected an on/off setting")
    return {"name": name, "text": text, "title": title, "chat": chat, "on": on}


def _replies(raw) -> list[dict]:
    if not isinstance(raw, list) or len(raw) > MAX_REPLIES:
        raise ValueError(f"{MAX_REPLIES} commands of your own at most")
    out: list[dict] = []
    for r in map(_reply, raw):
        if any(o["name"] == r["name"] and all(not o[k] or not r[k] or o[k] == r[k] for k in ("title", "chat"))
               for o in out):
            raise ValueError(f"!{r['name']} is there twice. Two are fine if one is for each game or chat")
        out.append(r)
    return out


def _cooldown(raw) -> int:
    if type(raw) is not int or not 5 <= raw <= 600:
        raise ValueError("The wait between answers is 5 to 600 seconds")
    return raw


def _minutes(raw) -> int:
    if type(raw) is not int or not 15 <= raw <= 240:
        raise ValueError("The donate link can go out every 15 to 240 minutes")
    return raw


def _lines(raw, most: int = TEXT_MAX) -> list[str]:
    if not isinstance(raw, list) or any(not isinstance(x, str) for x in raw):
        raise ValueError("Expected the reminders, one per line")
    out = [line for x in raw if (line := " ".join(x.split()))]
    if len(out) > MAX_LINES:
        raise ValueError(f"{MAX_LINES} reminders at most, besides the !donate reply")
    for line in out:
        if len(line) > most:
            raise ValueError(f"Each reminder can be {most} characters at most")
        if line[0] in "!/":
            raise ValueError(f"A reminder can't start with {line[0]}")
    return out


def _remind_in(raw, base: dict[str, bool]) -> dict[str, bool]:
    if not isinstance(raw, dict) or any(k not in PLATFORMS or type(v) is not bool for k, v in raw.items()):
        raise ValueError("Expected an on/off setting")
    return {**base, **raw}


class Commands:
    def __init__(self, saved: dict | None = None, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.dirty = False
        self.on, self.cooldown = True, COOLDOWN
        self.remind, self.remind_minutes = True, REMIND
        self.remind_in = dict.fromkeys(PLATFORMS, True)
        self.remind_lines, self.remind_twitch = list(REMIND_LINES), list(REMIND_TWITCH)
        self.seen_at: dict[str, float] = {}    # platform → its last message
        self.remind_from = dict.fromkeys(PLATFORMS, 0.0)      # its next donate post waits from here
        self.turn = dict.fromkeys(PLATFORMS, 0)               # which wording is next there
        self.game = dict.fromkeys(GAME, True)
        self.replies = _replies([{"name": n} for n in STARTER])
        self.answered: dict[tuple[str, str], float] = {}      # (platform, command) → when
        self.recent: dict[str, deque[float]] = {}
        self.posted: deque[tuple[float, str, str]] = deque(maxlen=20)
        saved = saved if isinstance(saved, dict) else {}
        for key in ("on", "cooldown", "remind", "remind_minutes", "remind_in", "remind_lines",
                    "remind_twitch", "game", "replies"):
            if key in saved:
                try:
                    self.set({key: saved[key]})
                except ValueError:             # a hand-edited value: that part keeps its default
                    if key == "replies" and isinstance(saved[key], list):
                        self.replies = self._sound(saved[key])
        self.dirty = False

    @staticmethod
    def _sound(rows: list) -> list[dict]:
        """Every reply that's fine by itself: one bad row (say, a name the app has since taken) never
        costs Jack the others."""
        out: list[dict] = []
        for row in rows[:MAX_REPLIES]:
            try:
                out = _replies([*out, row])
            except ValueError:
                pass
        return out

    def set(self, p: dict) -> None:
        """From the dashboard: everything is checked before anything changes."""
        on, game, remind = p.get("on", self.on), p.get("game", {}), p.get("remind", self.remind)
        if (type(on) is not bool or type(remind) is not bool or not isinstance(game, dict)
                or any(k not in GAME or type(v) is not bool for k, v in game.items())):
            raise ValueError("Expected an on/off setting")
        cooldown = _cooldown(p.get("cooldown", self.cooldown))
        minutes = _minutes(p.get("remind_minutes", self.remind_minutes))
        replies = _replies(p["replies"]) if "replies" in p else self.replies
        remind_in = _remind_in(p.get("remind_in", {}), self.remind_in)
        lines = _lines(p["remind_lines"]) if "remind_lines" in p else self.remind_lines
        twitch = (_lines(p["remind_twitch"], MESSAGE_MAX["twitch"]) if "remind_twitch" in p
                  else self.remind_twitch)
        for k in PLATFORMS:                    # just switched on: a full wait first
            if remind and remind_in[k] and not (self.remind and self.remind_in[k]):
                self.remind_from[k] = self.clock()
        self.remind, self.remind_minutes = remind, minutes
        self.remind_in, self.remind_lines, self.remind_twitch = remind_in, lines, twitch
        self.on, self.cooldown, self.replies = on, cooldown, replies
        self.game.update(game)
        self.dirty = True

    def to_dict(self) -> dict:
        return {"on": self.on, "cooldown": self.cooldown, "remind": self.remind,
                "remind_minutes": self.remind_minutes, "remind_in": dict(self.remind_in),
                "remind_lines": list(self.remind_lines), "remind_twitch": list(self.remind_twitch),
                "game": dict(self.game),
                "replies": [dict(r) for r in self.replies]}

    def state(self) -> dict:
        return {**self.to_dict(), "about": {k: {"names": [k, *others], "about": about}
                                            for k, (others, about) in GAME.items()}}

    # -- answering --------------------------------------------------------------------------------
    @staticmethod
    def _fits(r: dict, title: str, platform: str) -> bool:
        """This reply is on, for this game and this chat. The dashboard's test box names no chat."""
        return bool(r["on"] and r["text"] and r["title"] in ("", title)
                    and (not platform or r["chat"] in ("", platform)))

    def _listed(self, facts: dict, platform: str) -> list[str]:
        """The commands that would answer now, by the names that fit the game."""
        title = facts["live"]["title"]
        names = [TITLES[title].words["vehicle"] if k == "ship" else k for k, on in self.game.items()
                 if on and k != "commands" and not (k == "grind" and title != "wot")
                 and (k != "build" or facts.get("builds"))]
        return names + [r["name"] for r in self.replies if self._fits(r, title, platform)]

    def _known_as(self, name: str) -> str:
        """The command behind another name for it."""
        if name in REPLY_ALIASES and not any(r["name"] == name for r in self.replies):
            return REPLY_ALIASES[name]
        return ALIASES.get(name, name)

    def answer(self, name: str, facts: dict, platform: str = "") -> str | None:
        """What to say, or None for a command that's off, empty or not ours."""
        title = facts["live"]["title"]
        name = self._known_as(name)
        if name in GAME:
            if not self.game[name] or name == "build" and not facts.get("builds"):
                return None
            if name == "commands":
                listed = [f"!{n}" for n in [*self._listed(facts, platform), *facts.get("extra", ())]]
                return _fit(["Commands: " + listed[0], *listed[1:]], " ") if listed else None
            if name == "build":
                return _build(facts, MESSAGE_MAX.get(platform, MESSAGE_MAX["twitch"]))[0]
            return _clip(ANSWERS[name](facts))
        return next((r["text"] for r in self.replies if r["name"] == name
                     and self._fits(r, title, platform)), None)

    def ask(self, platform: str, name: str, facts: Callable[[], dict]) -> str | None:
        """A viewer's command: the answer to post, unless it's off or was answered there just now."""
        name = self._known_as(name)
        return self.tell(platform, lambda: self.answer(name, facts(), platform), name)

    def rest(self, platform: str, name: str, facts: dict) -> str | None:
        """The second message, straight after an answer that needs two: !build on YouTube."""
        more = _build(facts, MESSAGE_MAX[platform])[1:] if name == "build" else []
        return self.say(platform, more[0]) if more else None

    def tell(self, platform: str, make: Callable[[], str | None], key: str = "") -> str | None:
        """An answer within the limits, or None. The same ``key`` waits its turn; no key, no wait."""
        now = self.clock()
        if not self.on or key and now - self.answered.get((platform, key), float("-inf")) < self.cooldown:
            return None
        recent = self.recent.setdefault(platform, deque(maxlen=BURST))
        if len(recent) == BURST and now - recent[0] < BURST_SECONDS:
            return None
        text = make()
        if text is None:
            return None
        if key:
            self.answered[platform, key] = now
        recent.append(now)
        return self.say(platform, text)

    def seen(self, platform: str) -> None:
        """Someone wrote in that platform's chat. The first message after a long gap is a new stream: the
        wait for the donate link starts again, so it never greets the first viewer."""
        now, last = self.clock(), self.seen_at.get(platform)
        if last is None or now - last >= self.remind_minutes * 60:
            self.remind_from[platform] = now
        self.seen_at[platform] = now

    def tipped(self) -> None:
        """Someone has just tipped: not the moment to ask for another. Every platform waits again."""
        self.remind_from = dict.fromkeys(PLATFORMS, self.clock())

    def reminder(self, platform: str, title: str, awake: float) -> str | None:
        """The next reminder when it's due there: only while someone has written in the last ``awake``
        seconds, and a viewer's own !donate starts the wait again. The !donate reply and Jack's other
        wordings take turns. No !donate reply, no reminders."""
        now, last = self.clock(), self.seen_at.get(platform)
        if not (self.on and self.remind and self.remind_in[platform]) or last is None or now - last >= awake:
            return None
        since = max(self.remind_from[platform], self.answered.get((platform, "donate"), 0.0))
        if now - since < self.remind_minutes * 60:
            return None
        first = self.answer("donate", {"live": {"title": title}}, platform)
        if first is None:
            return None
        lines = [first, *(self.remind_twitch if platform == "twitch" else ()), *self.remind_lines]
        text = lines[self.turn[platform] % len(lines)]
        self.turn[platform] += 1
        self.remind_from[platform] = self.answered[platform, "donate"] = now
        return text

    def say(self, platform: str, text: str) -> str:
        """Remember a line the app is about to post, so the on-stream chat box leaves it out."""
        text = _clip(text, MESSAGE_MAX[platform])
        self.posted.append((self.clock(), platform, text))
        return text

    def is_echo(self, platform: str, text: str) -> bool:
        """Our own answer coming back as a chat message."""
        now, text = self.clock(), " ".join(text.split())
        return any(p == platform and t == text and now - at < ECHO_SECONDS
                   for at, p, t in list(self.posted))
