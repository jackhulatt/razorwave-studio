"""The tank spin: the ship selector (selector/) with Jack's World of Tanks garage in it.

His Tanks account is separate from his Warships one, on ASIA, so it has its own sign-in
(secrets/wot_token.json) and its own folder (data/selector-wot). Everything else is the selector's.
"""

from __future__ import annotations

import json
import os
import random
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from selector import owned
from selector.app import SelectorApp
from selector.controller import SelectorController, load_presets
from selector.ships import Ship, Words, rate
from wows.client import WGClient
from wows.config import get_wg_settings

from ..store import write_json_atomic
from .stats import TankStats
from .vehicles import API, CLASSES, NATIONS, ROMAN, Vehicles

REGION = "asia"
NICKNAME = "RazorwaveTV"
DATA_DIR = Path("data") / "selector-wot"
TOKEN_PATH = Path("secrets") / "wot_token.json"
PRESETS = Path(__file__).with_name("presets.toml")
GOALS = (("grinding", "still grinding"), ("targets", "my grind targets"), ("unplayed", "never played"),
         ("no_ace", "no Ace Tanker yet"), ("under_50", "under 50% wins"))
TANK_WORDS = Words("tank", "tanks", "garage", tuple(CLASSES.items()), no_dates=True, goals=GOALS)
ACE = 4                                   # Wargaming's mark_of_mastery
NO_FACTS = {"targets": frozenset(), "played": frozenset(), "aces": frozenset()}
CLASS_LABELS = {"lightTank": "light tank", "mediumTank": "medium tank", "heavyTank": "heavy tank",
                "AT-SPG": "tank destroyer", "SPG": "SPG"}
FIELDS = ("battles", "wins", "damage_dealt", "frags", "survived_battles")


@dataclass(frozen=True)
class Tank(Ship):
    """A tank, in the selector's shape: `ship_id` is its tank id."""

    @property
    def test_ship(self) -> bool:
        return False

    def to_card(self) -> dict:
        card = super().to_card()
        kills = card["avg_kills"]
        return {**card, "tier_roman": ROMAN[self.tier] if 0 < self.tier < len(ROMAN) else str(self.tier),
                "nation_label": NATIONS.get(self.nation, self.nation.title()),
                "class_label": CLASS_LABELS.get(self.type, self.type),
                "class_short": CLASSES.get(self.type, "?"),
                # in place of "Last played", which Wargaming doesn't give for tanks
                "fourth": ["Avg kills", "–" if kills is None else f"{kills:.1f}"]}


def fetch_garage(client: WGClient, token: owned.Token) -> set[int]:
    """Every tank in the garage, played or not (needs a valid token)."""
    data = client.get("account/info", account_id=token.account_id, access_token=token.access_token,
                      extra="private.garage", fields="private.garage")
    private = ((data or {}).get(str(token.account_id)) or {}).get("private") or {}
    return {int(i) for i in private.get("garage") or []}


def build(rows: dict[int, dict], stats: list[dict], played: dict[str, datetime]) -> dict[int, Tank]:
    """Every tank in the game, with Jack's random battles in the ones he has played. `played`: when his
    replays last show each one, by the game's own name for it."""
    out = {}
    for tid, t in rows.items():
        out[tid] = Tank(tid, t["name"], t["tier"], t["nation"], t["type"], bool(t.get("is_premium")),
                        last_battle=played.get(t["tag"]), image=f"/live/tank-picture/{tid}.png")
    for s in stats:
        if s["tank_id"] in out:
            r = s.get("random") or {}
            battles, wins, damage, frags, survived = (int(r.get(k) or 0) for k in FIELDS)
            out[s["tank_id"]] = replace(out[s["tank_id"]], battles=battles, wins=wins, damage=damage,
                                        frags=frags, survived=survived)
    return rate(out)


def add_goals(tanks: dict[int, Tank], rows: dict[int, dict], owned_ids: set[int], stats: list[dict],
              facts: dict) -> dict[int, Tank]:
    """What is left to do in each tank. Wargaming doesn't say which tanks are researched, so one counts as
    unlocked when it's in the garage or has ever been played. `facts`: what the live app has seen since."""
    had = owned_ids | {s["tank_id"] for s in stats} | facts["played"] | {
        i for i, t in tanks.items() if t.last_battle}
    aces = {s["tank_id"]: s.get("mark_of_mastery", ACE) for s in stats}      # not in stats saved before this
    out = {}
    for tid, t in tanks.items():
        leads = {int(n) for n in rows[tid].get("next_tanks") or {}} & rows.keys()
        fits = {"grinding": bool(leads - had),
                "targets": tid in facts["targets"],
                "unplayed": not t.battles and not t.last_battle and tid not in facts["played"],
                "no_ace": aces.get(tid, 0) < ACE and tid not in facts["aces"],
                "under_50": t.win_rate is not None and t.win_rate < 50}
        out[tid] = replace(t, goals=frozenset(k for k, fit in fits.items() if fit))
    return out


class TankSelector(SelectorApp):
    words = TANK_WORDS

    def __init__(self, port: int, log: Callable[[dict], None], hub, vehicles: Vehicles,
                 root: Callable[[], Path | None], quiet: bool = True, seed: int | None = None,
                 data_dir: Path = DATA_DIR, token_path: Path = TOKEN_PATH, client: WGClient | None = None,
                 facts: Callable[[], dict] = lambda: NO_FACTS):
        settings = get_wg_settings()
        self.wg = replace(settings, region=REGION, nickname=os.getenv("WOT_NICKNAME") or NICKNAME)
        self.port, self.log, self.hub, self.quiet = port, log, hub, quiet
        self.vehicles, self.root, self.data_dir = vehicles, root, data_dir
        self.facts, self._facts = facts, NO_FACTS
        self.lock = threading.RLock()
        self.client = client or (WGClient(settings.application_id, API) if settings.application_id else None)
        self.replays = TankStats()
        self.saved = self._read()
        self.account_id = self.saved.get("account_id")
        self.store = owned.OwnedStore(token_path, data_dir / "owned_cache.json", data_dir / "owned.toml",
                                      settings.application_id, REGION, self.account_id,
                                      fetch_ids=fetch_garage, words=TANK_WORDS)
        self.store.ensure_overrides_file()
        user = data_dir / "presets.json"
        self.ctl = SelectorController(load_presets(PRESETS, user), self.emit, user_presets_path=user,
                                      rng=random.Random(seed), words=TANK_WORDS)

    def _read(self) -> dict:
        try:
            d = json.loads((self.data_dir / "stats.json").read_text(encoding="utf-8"))
            return d if d["nickname"] == self.wg.nickname and d["account_id"] and d["tanks"] else {}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _fetch(self) -> None:
        """Jack's battles in each tank, kept for when Wargaming can't be reached."""
        account = self.account_id
        if account is None:
            found = self.client.get("account/list", search=self.wg.nickname, type="exact") or []
            if not found:
                raise ValueError(f"No World of Tanks account called {self.wg.nickname} on {REGION.upper()}")
            account = found[0]["account_id"]
        fields = ["tank_id", "mark_of_mastery", *(f"random.{k}" for k in FIELDS)]
        rows = (self.client.get("tanks/stats", account_id=account, extra="random", fields=fields)
                or {}).get(str(account))
        self.account_id = self.store.account_id = account
        self.saved = {"nickname": self.wg.nickname, "account_id": account, "tanks": rows or [],
                      "at": datetime.now(UTC).isoformat(timespec="seconds")}
        self.data_dir.mkdir(parents=True, exist_ok=True)
        write_json_atomic(self.data_dir / "stats.json", self.saved)

    def _last_played(self) -> dict[str, datetime]:
        root, out = self.root(), {}
        for h in self.replays.scan(root) if root else []:
            if h["random"]:
                when = datetime.fromtimestamp(h["at"])
                out[h["vehicle"]] = max(when, out.get(h["vehicle"], when))
        return out

    def sync(self) -> None:
        """Called all the time: the goals follow Jack's grind targets and the battles he plays."""
        facts = self.facts()
        if facts == self._facts or not self.ctl.ships:
            return
        with self.lock:
            self._facts = facts
            self.ctl.ships = add_goals(self.ctl.ships, self.vehicles.rows, self.ctl.owned_ids,
                                       self.saved["tanks"], facts)
        self.publish_state()

    def refresh(self, fetch: bool = True, snapshot: bool = False) -> dict:
        notes = [problem] if (problem := self.vehicles.load()) else []
        if not self.vehicles.rows:
            raise ValueError(problem or "no list of tanks yet")
        if fetch and self.client:
            try:
                self._fetch()
            except Exception as exc:
                if not self.saved:
                    raise
                notes.append(f"using stored stats ({type(exc).__name__})")
        if not self.saved:
            raise ValueError("no stats for your Tanks account yet: the app needs to reach Wargaming once")
        tanks = build(self.vehicles.rows, self.saved["tanks"], self._last_played())
        result = self.store.resolve(tanks, {s["tank_id"] for s in self.saved["tanks"]},
                                    self.client if fetch else None, fetch=fetch)
        with self.lock:
            self._facts = self.facts()
            tanks = add_goals(tanks, self.vehicles.rows, set(result.ids), self.saved["tanks"], self._facts)
            self.ctl.set_data(tanks, result.ids, result.summary(), {"snapshot_at": self.saved["at"]})
        event = {"type": "ship_refresh", "owned_count": len(result.ids), "owned_source": result.source,
                 "note": "; ".join(notes + result.problems)}
        self.emit(event)
        self.publish_state()
        return event
