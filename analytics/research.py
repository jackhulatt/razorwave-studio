"""Bounded public YouTube sample. Only successful, complete lookups replace a ship."""

import argparse
import json
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from .auth import build_clients
from .config import get_settings
from .db import connect
from .search import SCHEMA as SEARCH_SCHEMA
from .search import collect, normalise, ship_matcher, sunday
from .youtube import parse_iso_duration

PILOT = (
    "Ohio",
    "Stalingrad",
    "Shikishima",
    "Slava",
    "Ragnar",
    "Libertad",
    "Montana",
    "Des Moines",
    "Marseille",
    "Thunderer",
    "Gato",
    "Mecklenburg",
    "Austin",
    "Svea",
    "Druid",
    "Vampire II",
    "Sicilia",
    "Illinois",
    "Marceau",
    "Salem",
    "Moskva",
    "Yoshino",
    "Brisbane",
    "Shimakaze",
    "Kremlin",
    "Rhode Island",
    "Incheon",
    "Lüshun",
    "Latouche-Tréville",
    "Hawaii",
    "Hildebrand",
    "Kléber",
    "Venezia",
    "Monmouth",
    "Conte Verde",
    "Prins van Oranje",
    "Tromp",
    "Smolensk",
    "Malta",
    "Yueyang",
    "Thor",
    "Bremen",
    "Sibir",
    "Halland",
    "Gouden Leeuw",
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS research_checks(
 ship VARCHAR PRIMARY KEY, checked DATE, results INT, guide_checked DATE);
CREATE TABLE IF NOT EXISTS research_videos(
 ship VARCHAR, video_id VARCHAR, title VARCHAR, creator VARCHAR, published DATE,
 views BIGINT, guide BOOLEAN, extra BOOLEAN, PRIMARY KEY(ship,video_id));
CREATE TABLE IF NOT EXISTS research_history(
 ship VARCHAR, video_id VARCHAR, title VARCHAR, creator VARCHAR, published DATE,
 views BIGINT, guide BOOLEAN, extra BOOLEAN, checked DATE, PRIMARY KEY(ship,video_id,checked));
CREATE TABLE IF NOT EXISTS creator_checks(
 ref VARCHAR, checked DATE, channel_id VARCHAR, creator VARCHAR, status VARCHAR,
 PRIMARY KEY(ref,checked));
CREATE TABLE IF NOT EXISTS creator_uploads(
 channel_id VARCHAR, checked DATE, video_id VARCHAR, title VARCHAR, published DATE, duration_s INT,
 views BIGINT, ship VARCHAR, PRIMARY KEY(channel_id,checked,video_id));
CREATE TABLE IF NOT EXISTS research_calls(day DATE, bucket VARCHAR, calls INT, PRIMARY KEY(day,bucket));
"""
GUIDE = re.compile(r"\b(guide|review|builds?|tips|how to|worth it|should you|tutorial|masterclass)\b")
LIMITS = {"search": 20, "other": 60}
CREATORS = {
    "UCBFA9P66jbOH-tHY7azdr3w": "Potato Quality",
    "UCQuM33APwVm-ll-OyJ7mYaQ": "Hagostaeldmann",
    "UCt0PMc663MwmIX0QmodPYQg": "Trenlass",
    "UCQFvOItBARa26bTgzuMIoNQ": "UrAvgWarGamer",
    "UCN2mMh6Pmtf_Xg97R8-rDzA": "Teamkrado",
}
LOCK = Lock()
PACIFIC = ZoneInfo("America/Los_Angeles")


def validate_refs(refs):
    if (
        not isinstance(refs, list)
        or len(refs) > 12
        or any(
            not isinstance(r, str) or not re.fullmatch(r"UC[\w-]{22}|@[\w.-]{3,30}", r, re.ASCII)
            for r in refs
        )
        or len({r.lower() if r.startswith("@") else r for r in refs}) != len(refs)
    ):
        raise ValueError("Use up to 12 distinct channel IDs or handles")
    return refs


def creator_path(settings, demo=False):
    return settings.data_dir / "requests" / ("creators-demo.json" if demo else "creators.json")


def tracked(settings, demo=False):
    path = creator_path(settings, demo)
    if path.is_file():
        return validate_refs(json.loads(path.read_text(encoding="utf8")))
    return [] if demo else list(CREATORS)


def save_creators(settings, demo, edit):
    if not isinstance(edit, dict) or edit.get("demo") is not demo:
        raise ValueError
    refs = validate_refs(edit.get("refs"))
    path = creator_path(settings, demo)
    with LOCK:
        if edit.get("previous") != tracked(settings, demo):
            raise ValueError("Stale creator list")
        path.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
            json.dump(refs, f)
        os.chmod(f.name, 0o644)
        Path(f.name).replace(path)


class Budget:
    """Reserve each request before sending. A failed call still consumes quota."""

    def __init__(self, con):
        self.con = con

    def remaining(self, bucket):
        day = datetime.now(PACIFIC).date()
        used = self.con.execute(
            "SELECT calls FROM research_calls WHERE day=? AND bucket=?", [day, bucket]
        ).fetchone()
        return LIMITS[bucket] - (used[0] if used else 0)

    def fetch(self, request, bucket="other"):
        if self.remaining(bucket) <= 0:
            raise RuntimeError("Research daily budget reached")
        self.con.execute(
            """INSERT INTO research_calls VALUES (?,?,1)
            ON CONFLICT(day,bucket) DO UPDATE SET calls=research_calls.calls+1""",
            [datetime.now(PACIFIC).date(), bucket],
        )
        return request.execute()


def sample(client, ship, own, budget, suffix=""):
    response = budget.fetch(
        client.search().list(
            part="id",
            type="video",
            q=f"wows {ship}{suffix}",
            relevanceLanguage="en",
            maxResults=50,
            order="relevance",
        ),
        "search",
    )
    ids = list(dict.fromkeys(item["id"]["videoId"] for item in response["items"]))
    if not ids:
        return 0, []
    videos = budget.fetch(
        client.videos().list(part="snippet,contentDetails,statistics,liveStreamingDetails", id=",".join(ids))
    )["items"]
    rows = []
    for item in videos:
        info = item["snippet"]
        title = normalise(info["title"])
        if (
            info["channelId"] == own
            or "liveStreamingDetails" in item
            or parse_iso_duration(item["contentDetails"]["duration"]) <= 180
            or f" {normalise(ship)} " not in f" {title} "
            or re.search(r"\b(legends|wowsl|blitz|mobile)\b", title)
            or not re.search(r"\b(wows|world of warships)\b", title + " " + normalise(info["description"]))
        ):
            continue
        rows.append(
            (
                ship,
                item["id"],
                info["title"],
                info["channelTitle"],
                info["publishedAt"][:10],
                item.get("statistics", {}).get("viewCount"),
                bool(GUIDE.search(title)),
            )
        )
    return len(ids), rows


def refresh(con, client, today, ships=PILOT, limit=10):
    con.execute(SCHEMA)
    budget = Budget(con)
    con.execute("""INSERT INTO research_history SELECT v.*,c.checked
        FROM research_videos v JOIN research_checks c USING(ship)
        WHERE c.checked IS NOT NULL ON CONFLICT DO NOTHING""")
    channel = con.execute(
        "SELECT channel_id FROM channel_snapshots ORDER BY snapshot_date DESC LIMIT 1"
    ).fetchone()
    if not channel or not channel[0]:
        raise ValueError("Run the channel backfill first")
    catalogue = {
        normalise(name): " ".join(name.split())
        for (name,) in con.execute(
            "SELECT DISTINCT name FROM wg_ships WHERE name IS NOT NULL AND name NOT LIKE '[%' ORDER BY name"
        ).fetchall()
    }
    targets = list(dict.fromkeys(catalogue[normalise(s)] for s in ships if normalise(s) in catalogue))
    if not targets:
        raise ValueError("No matching ships in wg_ships")
    checked = dict(
        con.execute("SELECT ship,checked FROM research_checks WHERE guide_checked=checked").fetchall()
    )
    refreshed = 0
    for ship in sorted(targets, key=lambda s: checked.get(s, today - timedelta(days=36500))):
        if refreshed >= limit:
            break
        if ship in checked and today - checked[ship] < timedelta(days=7):
            continue
        if min(budget.remaining("search"), budget.remaining("other")) < 2:
            break
        count, rows = sample(client, ship, channel[0], budget)
        _, focused = sample(client, ship, channel[0], budget, " guide")
        seen = {r[1] for r in rows}
        batch = [(*r, False) for r in rows] + [(*r, True) for r in focused if r[1] not in seen and r[-1]]
        con.begin()
        try:
            con.execute("DELETE FROM research_videos WHERE ship=?", [ship])
            if batch:
                con.executemany("INSERT INTO research_videos VALUES (?,?,?,?,?,?,?,?)", batch)
                con.execute(
                    """INSERT INTO research_history SELECT *,? FROM research_videos
                    WHERE ship=? ON CONFLICT DO NOTHING""",
                    [today, ship],
                )
            con.execute(
                "INSERT OR REPLACE INTO research_checks VALUES (?,?,?,?)", [ship, today, count, today]
            )
            con.commit()
        except Exception:
            con.rollback()
            raise
        refreshed += 1
    return f"{refreshed} ships refreshed"


def collect_creator(con, client, today, ref, own, match):
    budget = Budget(con)
    if budget.remaining("other") < 3:
        raise RuntimeError("Research daily budget reached")
    selector = {"forHandle": ref} if ref.startswith("@") else {"id": ref}
    channels = budget.fetch(client.channels().list(part="snippet,contentDetails", **selector))["items"]
    if len(channels) != 1 or channels[0]["id"] == own:
        raise ValueError("Unknown or own channel")
    channel = channels[0]
    cid = channel["id"]
    playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    items = budget.fetch(
        client.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50)
    )
    ids = [i["contentDetails"]["videoId"] for i in items["items"]]
    videos = (
        budget.fetch(
            client.videos().list(
                part="snippet,contentDetails,statistics,liveStreamingDetails,status", id=",".join(ids)
            )
        )["items"]
        if ids
        else []
    )
    batch = []
    for item in videos:
        info = item["snippet"]
        duration = parse_iso_duration(item["contentDetails"]["duration"])
        if (
            info["channelId"] != cid
            or item["status"]["privacyStatus"] != "public"
            or "liveStreamingDetails" in item
            or duration <= 180
        ):
            continue
        title = info["title"]
        batch.append(
            (
                cid,
                today,
                item["id"],
                title,
                info["publishedAt"][:10],
                duration,
                item.get("statistics", {}).get("viewCount"),
                match(title),
            )
        )
    con.begin()
    try:
        if batch:
            con.executemany("INSERT OR REPLACE INTO creator_uploads VALUES (?,?,?,?,?,?,?,?)", batch)
        con.execute(
            "INSERT OR REPLACE INTO creator_checks VALUES (?,?,?,?,?)",
            [ref, today, cid, channel["snippet"]["title"], "ok"],
        )
        con.commit()
    except Exception:
        con.rollback()
        raise


def run(con, settings, ships=PILOT, limit=10):
    today = datetime.now(UTC).date()
    con.execute(SEARCH_SCHEMA)
    con.execute(SCHEMA)
    client, analytics = build_clients(settings)
    failures = []
    own = con.execute(
        "SELECT channel_id FROM channel_snapshots ORDER BY snapshot_date DESC LIMIT 1"
    ).fetchone()
    if not own or not own[0]:
        raise ValueError("Run the channel backfill first")
    refs = tracked(settings)
    match = ship_matcher(
        [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT name FROM wg_ships WHERE name IS NOT NULL "
                "AND name NOT LIKE '[%' ORDER BY name"
            ).fetchall()
        ]
    )
    for ref in refs:
        if con.execute(
            "SELECT 1 FROM creator_checks WHERE ref=? AND checked=? AND status='ok'", [ref, today]
        ).fetchone():
            continue
        try:
            collect_creator(con, client, today, ref, own[0], match)
        except Exception as exc:
            failures.append(type(exc).__name__)
            con.execute(
                "INSERT OR REPLACE INTO creator_checks VALUES (?,?,NULL,NULL,?)",
                [ref, today, type(exc).__name__],
            )
    try:
        detail = refresh(con, client, today, ships, limit)
    except Exception as exc:
        failures.append(type(exc).__name__)
        detail = "Ship collection interrupted"
    end = sunday(today - timedelta(days=3))
    for days in (30, 90, 365):
        first = end - timedelta(days=days - 1)
        if not con.execute(
            "SELECT 1 FROM search_windows WHERE origin='research' AND first_day=? AND last_day=?",
            [first, end],
        ).fetchone():
            try:
                collect(con, analytics, "", first, end, origin="research")
            except Exception as exc:
                failures.append(type(exc).__name__)
                break
    if failures:
        raise ResearchError(", ".join(sorted(set(failures))))
    return f"{detail}, {len(refs)} creators tracked"


class ResearchError(RuntimeError):
    """Only exception class names are safe for the scheduler log."""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, choices=range(1, 31))
    parser.add_argument("ships", nargs="*", help="Exact catalogue names, default 45-ship pilot")
    args = parser.parse_args()
    if len(args.ships) > 30:
        parser.error("Use at most 30 ships per run")
    settings = get_settings()
    with connect(settings.db_path) as con:
        print(run(con, settings, args.ships or PILOT, args.limit))


if __name__ == "__main__":
    main()
