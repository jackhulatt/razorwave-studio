"""Which ships Jack owns right now.

Order of sources (agreed with Jack, 6 Dec 2026):
1. **token**: Wargaming ID login token (OpenID) → `ships/stats?in_garage=1` = his exact port.
   The token is saved in secrets/wg_token.json (git-ignored), lasts 14 days and is renewed
   (`auth/prolongate`) whenever it has less than 7 days left.
2. **cache**: the last port list fetched with a token (data/selector/owned_cache.json), if the token
   has lapsed. Its age is shown in the control panel.
3. **public**: every ship in his stats snapshot (no login needed). This includes ships he has sold
   and misses ships he has never played in any mode.
Then data/selector/owned.toml is applied in every mode:
    add = ["Thor"]          # owned but missing (e.g. never played)
    remove = ["Montana"]    # sold, or ships to keep out of the selector

Wargaming's auth methods live on the World of Tanks API host (one Wargaming ID for every game).
"""

from __future__ import annotations

import json
import logging
import time
import tomllib
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from wows.client import WGClient, WGError

from .ships import SHIP_WORDS, Ship, Words, find_by_name

log = logging.getLogger(__name__)

AUTH_BASES = {"eu": "https://api.worldoftanks.eu/wot/", "na": "https://api.worldoftanks.com/wot/",
              "asia": "https://api.worldoftanks.asia/wot/"}
TOKEN_DAYS = 14
RENEW_WHEN_DAYS_LEFT = 7
CACHE_MAX_AGE_DAYS = 30


@dataclass
class Token:
    access_token: str
    account_id: int
    nickname: str
    expires_at: int            # unix seconds

    def days_left(self, now: float | None = None) -> float:
        return (self.expires_at - (now or time.time())) / 86400


def load_token(path: Path) -> Token | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return Token(d["access_token"], int(d["account_id"]), d.get("nickname", ""), int(d["expires_at"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_token(path: Path, token: Token) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(token.__dict__, indent=2), encoding="utf-8")


def login_url(application_id: str, region: str, redirect_uri: str, now: float | None = None) -> str:
    """Where to send the browser: Wargaming's sign-in page, which comes back to redirect_uri."""
    q = {"application_id": application_id, "redirect_uri": redirect_uri,
         "expires_at": int((now or time.time()) + TOKEN_DAYS * 86400)}
    return f"{AUTH_BASES[region]}auth/login/?{urllib.parse.urlencode(q)}"


def token_from_callback(query: str, expected_account_id: int | None = None) -> Token:
    """Parse Wargaming's redirect (?status=ok&access_token=..&nickname=..&account_id=..&expires_at=..)."""
    q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
    if q.get("status") != "ok":
        why = q.get("message") or q.get("status") or "no status"
        raise ValueError(f"Wargaming sign-in didn't complete ({why})")
    try:
        token = Token(q["access_token"], int(q["account_id"]), q.get("nickname", ""), int(q["expires_at"]))
    except (KeyError, ValueError) as exc:
        raise ValueError("Wargaming's reply was missing the token details") from exc
    if expected_account_id and token.account_id != expected_account_id:
        raise ValueError(f"Signed in as {token.nickname or token.account_id}, not the channel's account "
                         f"({expected_account_id}). Sign out on wargaming.net and try again.")
    return token


def _post_json(url: str, data: dict, timeout: float = 30) -> dict:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "razorwave-studio"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def renew(token: Token, application_id: str, region: str,
          post: Callable[[str, dict], dict] = _post_json, now: float | None = None) -> Token:
    """Extend the token by another TOKEN_DAYS (auth/prolongate). Raises WGError if it's no longer valid."""
    now = now or time.time()
    body = post(f"{AUTH_BASES[region]}auth/prolongate/",
                {"application_id": application_id, "access_token": token.access_token,
                 "expires_at": int(now + TOKEN_DAYS * 86400)})
    if body.get("status") != "ok":
        raise WGError("auth/prolongate", body.get("error") or {})
    d = body["data"]
    return Token(d["access_token"], int(d.get("account_id") or token.account_id), token.nickname,
                 int(d["expires_at"]))


def fetch_port(client: WGClient, token: Token) -> set[int]:
    """Ship IDs in Jack's port (needs a valid token; without one Wargaming ignores in_garage)."""
    data = client.get("ships/stats", account_id=token.account_id, access_token=token.access_token,
                      in_garage="1", fields="ship_id")
    return {r["ship_id"] for r in (data or {}).get(str(token.account_id)) or []}


# --- overrides ----------------------------------------------------------------------------------

@dataclass
class Overrides:
    add: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> Overrides:
        if not path.exists():
            return cls()
        with path.open("rb") as fh:
            d = tomllib.load(fh)
        return cls(add=[str(x) for x in d.get("add", [])], remove=[str(x) for x in d.get("remove", [])])


OVERRIDES_TEMPLATE = """# Ship selector: fix the owned-ships list by hand. Names are case/accent-insensitive.
# add:    ships you own that the list misses (e.g. never played in any mode)
# remove: ships you've sold, or never want the selector to pick
add = []
remove = []
"""


def apply_overrides(ids: set[int], ships: dict[int, Ship], ov: Overrides,
                    words: Words = SHIP_WORDS) -> tuple[set[int], list[str]]:
    """Return (owned ids, problems). Ambiguous or unknown names are reported, never guessed."""
    ids, problems = set(ids), []
    for names, adding in ((ov.add, True), (ov.remove, False)):
        for name in names:
            found = find_by_name(ships, name)
            exact = [s for s in found if s.name.lower() == name.strip().lower()] or found
            if len(exact) != 1:
                what = (f"no {words.vehicle} called" if not exact
                        else f"more than one {words.vehicle} matches")
                problems.append(f"owned.toml: {what} {name!r}"
                                + (f" ({', '.join(s.name for s in exact[:5])})" if exact else ""))
                continue
            (ids.add if adding else ids.discard)(exact[0].ship_id)
    return ids, problems


# --- resolution ---------------------------------------------------------------------------------

@dataclass
class Owned:
    ids: set[int]
    source: str                 # token / cache / public
    note: str = ""
    problems: list[str] = field(default_factory=list)
    token_days_left: float | None = None
    fetched_at: float | None = None

    def summary(self) -> dict:
        return {"count": len(self.ids), "source": self.source, "note": self.note, "problems": self.problems,
                "token_days_left": None if self.token_days_left is None else round(self.token_days_left, 1),
                "fetched_at": self.fetched_at}


@dataclass
class OwnedStore:
    token_path: Path
    cache_path: Path
    overrides_path: Path
    application_id: str
    region: str
    account_id: int
    post: Callable[[str, dict], dict] = _post_json
    clock: Callable[[], float] = time.time
    fetch_ids: Callable[[WGClient, Token], set[int]] = fetch_port
    words: Words = SHIP_WORDS

    def _cache(self) -> tuple[set[int], float] | None:
        try:
            d = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return set(d["ids"]), float(d["fetched_at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save_cache(self, ids: set[int]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps({"fetched_at": self.clock(), "account_id": self.account_id,
                                               "ids": sorted(ids)}), encoding="utf-8")

    def ensure_overrides_file(self) -> None:
        if not self.overrides_path.exists():
            self.overrides_path.parent.mkdir(parents=True, exist_ok=True)
            text = OVERRIDES_TEMPLATE.replace("Ship ", f"{self.words.vehicle.title()} ")
            self.overrides_path.write_text(text.replace("ships", self.words.vehicles), encoding="utf-8")

    def resolve(self, ships: dict[int, Ship], public_ids: set[int], client: WGClient | None,
                fetch: bool = True) -> Owned:
        """Work out the owned list. `fetch=False` uses the cache instead of calling Wargaming."""
        now = self.clock()
        owned: Owned | None = None
        token = load_token(self.token_path)
        if token and token.account_id != self.account_id:
            token = None
        if token and fetch and client is not None:
            try:
                if token.days_left(now) < RENEW_WHEN_DAYS_LEFT:
                    token = renew(token, self.application_id, self.region, self.post, now)
                    save_token(self.token_path, token)
                ids = self.fetch_ids(client, token)
                if ids:
                    self._save_cache(ids)
                    owned = Owned(ids, "token", f"exact {self.words.place} list from Wargaming",
                                  token_days_left=token.days_left(now), fetched_at=now)
            except (WGError, OSError) as exc:
                log.warning("Owned ships via token failed: %s", exc)
                if isinstance(exc, WGError) and exc.message == "INVALID_ACCESS_TOKEN":
                    token = None
        if owned is None and (cached := self._cache()):
            ids, at = cached
            age = (now - at) / 86400
            if age <= CACHE_MAX_AGE_DAYS:
                why = ("sign in again to refresh it" if token is None
                       else "press Refresh to update it" if not fetch or client is None
                       else "Wargaming didn't answer")
                owned = Owned(ids, "cache", f"{self.words.place} list from {age:.0f} day(s) ago ({why})",
                              token_days_left=token.days_left(now) if token else None, fetched_at=at)
        if owned is None:
            v = self.words
            note = (f"no Wargaming sign-in: every {v.vehicle} you have stats for (includes sold "
                    f"{v.vehicles}, misses never-played ones)")
            owned = Owned(set(public_ids), "public", note)
        owned.ids, owned.problems = apply_overrides(owned.ids, ships, Overrides.load(self.overrides_path),
                                                    self.words)
        owned.ids &= set(ships)                     # only ships still in the encyclopedia
        return owned
