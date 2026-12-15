"""Build the library from local selector data. Never refresh the game account on launch."""

import csv
import json
from pathlib import Path

import duckdb

from selector.data import account_id
from selector.owned import Overrides, apply_overrides
from selector.ships import Ship, load_records
from wows.config import get_wg_settings

HERE = Path(__file__).parent
SANTA_TITLE = "2026 Santa Crate Ship Tier List"
MAPS = """Archipelago|Big Race|Crash Zone Alpha|Estuary|Fault Line|Greece|Haven|Hotspot|Islands|
Islands of Ice|
Land of Fire|Loop|Mountain Range|Neighbors|New Dawn|North|Northern Lights|Northern Waters|Ocean|Okinawa|
Polar|Raider's Bay|Ring|Sea of Fortune|Seychelles|Shards|Shatter|Sleeping Giant|Solomon Islands|Strait|
Sunset Isles|Tears of the Desert|The Atlantic|The Faroe Islands|Trap|Trident|Two Brothers|Warrior's Path"""


def santa():
    with (HERE / "santa2026.csv").open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def library(root: Path):
    db = root / "razorwave.duckdb"
    folder = root / "selector"
    wg = get_wg_settings()
    cards, dates = {}, {}
    ships = {}
    if db.exists():
        try:
            account = account_id(db, wg.nickname, wg.region)
            ships, info = load_records(db, account or 0)
            if info["snapshot_at"]:
                dates["stats"] = str(info["snapshot_at"])[:10]
        except duckdb.Error as exc:
            print("Incomplete local ship data:", exc)
    owned = None
    cache = folder / "owned_cache.json"
    if ships and cache.exists():
        data = json.loads(cache.read_text(encoding="utf8"))
        if data["account_id"] == account:
            owned, warnings = apply_overrides(set(data["ids"]), ships, Overrides.load(folder / "owned.toml"))
            dates["owned"] = data["fetched_at"]
            for warning in warnings:
                print(warning)
    urls = {}
    for sid, ship in ships.items():
        if ship.test_ship:
            continue
        card = ship.to_card()
        card["owned"] = sid in owned if owned is not None else None
        url = ship.image
        if url and url.startswith("https://wows-gloss-icons.wgcdn.co/icons/vehicle/"):
            urls[str(sid)] = url
        card["image"] = f"/art/{sid}" if str(sid) in urls else None
        cards[str(sid)] = card
    for row in santa():
        if row["ship_id"] not in cards:
            fallback = Ship(
                int(row["ship_id"]),
                row["name"],
                int(row["tier"]),
                row["nation"],
                row["type"],
                is_premium=True,
            ).to_card()
            cards[row["ship_id"]] = dict(fallback, owned=None, battles=None)
    return cards, urls, dates


def templates(cards):
    lists = {
        SANTA_TITLE: [[r["ship_id"], r["category"]] for r in santa()],
        "Maps": [[name, "Maps"] for name in MAPS.replace("\n", "").split("|")],
    }
    for key, c in sorted(cards.items(), key=lambda pair: (pair[1].get("tier", 0), pair[1]["name"])):
        if c.get("kind") == "tech tree" and c["tier"] <= 10:
            lists.setdefault("Tech tree · " + c["nation_label"], []).append([key, "Tier " + c["tier_roman"]])
    return lists
