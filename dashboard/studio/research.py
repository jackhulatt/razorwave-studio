"""Dated public comparisons from the scheduler's published copy. No API calls here."""

import json
import os
from collections import defaultdict
from datetime import UTC, datetime
from statistics import median

import pandas as pd

from analytics.db import connect
from analytics.guide_ranking import rank
from analytics.research import CREATORS, LIMITS, PACIFIC, tracked
from analytics.search import ship_matcher
from dashboard.studio.formats import studio_database
from dashboard.studio.journal import read_entries


def rows(con, query, params=()):
    result = con.execute(query, params)
    return [dict(zip([c[0] for c in result.description], row, strict=True)) for row in result.fetchall()]


def compare(history):
    """One closest-age reading per OTHER upload, excluding missing counts."""
    samples = defaultdict(list)
    for row in history:
        row["age"] = (row["checked"] - row["published"]).days
        samples[row["video_id"]].append(row)
    latest = max((r["checked"] for r in history), default=None)
    output = []
    for vid, readings in samples.items():
        readings.sort(key=lambda r: r["checked"])
        current = readings[-1]
        if current["checked"] != latest:
            continue
        age = current["age"]
        tolerance = max(1, min(14, age // 5))
        peers = []
        for other, points in samples.items():
            if other == vid:
                continue
            eligible = [
                p
                for p in points
                if p["views"] is not None and p["age"] >= 0 and abs(p["age"] - age) <= tolerance
            ]
            if eligible:
                peers.append(min(eligible, key=lambda p: abs(p["age"] - age)))
        baseline = median(p["views"] for p in peers) if len(peers) >= 3 and age >= 1 else None
        prev = readings[-2] if len(readings) > 1 else None
        views = current["views"]
        delta = views - prev["views"] if prev and prev["views"] is not None and views is not None else None
        output.append(
            dict(
                **current,
                baseline=baseline,
                peers=len(peers),
                tolerance=tolerance,
                ratio=round(views / baseline, 2) if baseline and views is not None else None,
                delta=delta,
                previous=prev["checked"] if prev else None,
            )
        )
    return sorted(output, key=lambda v: v["published"], reverse=True)


def creators(con, tables, refs):
    results = []
    for ref in refs:
        creator = dict(ref=ref, creator=CREATORS.get(ref, ref), status="Pending", uploads=[])
        if {"creator_checks", "creator_uploads"} <= tables:
            checks = rows(
                con, "SELECT * FROM creator_checks WHERE ref=? ORDER BY checked DESC LIMIT 1", [ref]
            )
            if checks:
                creator.update(status=checks[0]["status"], attempt=checks[0]["checked"])
            good = rows(
                con,
                """SELECT channel_id,creator,checked FROM creator_checks
                WHERE ref=? AND status='ok' ORDER BY checked DESC LIMIT 1""",
                [ref],
            )
            if good:
                creator.update(good[0])
                history = rows(
                    con,
                    """SELECT * FROM creator_uploads WHERE channel_id=?
                    AND checked BETWEEN ?::DATE-90 AND ?::DATE""",
                    [creator["channel_id"], creator["checked"], creator["checked"]],
                )
                uploads = [u for u in compare(history) if u["checked"] == creator["checked"]]
                dates = [u["published"] for u in uploads]
                gaps = [(a - b).days for a, b in zip(dates, dates[1:], strict=False)]
                creator.update(uploads=uploads, cadence=median(gaps) if gaps else None)
        results.append(creator)
    return results


def research(settings, demo):
    today = datetime.now(UTC).date()
    refs = tracked(settings, demo)
    entries = read_entries(settings, demo)["entries"]
    out = dict(
        demo=demo,
        enabled=not demo and os.getenv("RW_RESEARCH") == "1",
        today=today,
        limits=LIMITS,
        usage={},
        day=datetime.now(PACIFIC).date(),
        ships=[],
        queries=[],
        creators=creators(None, set(), refs),
        refs=refs,
        run=None,
        leads=[e for e in entries if e["kind"] == "Research lead"],
    )
    path = studio_database(settings, demo)
    if not path.is_file():
        return out
    with connect(path, read_only=True, lock_timeout_s=4) as con:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        out["creators"] = creators(con, tables, refs)
        if "pipeline_runs" in tables:
            runs = rows(
                con,
                """SELECT run_at,status FROM pipeline_runs WHERE mode='research'
                ORDER BY run_at DESC LIMIT 1""",
            )
            out["run"] = runs[0] if runs else None
        if "research_calls" in tables:
            out["usage"] = dict(
                con.execute("SELECT bucket,calls FROM research_calls WHERE day=?", [out["day"]]).fetchall()
            )
        if not {"research_videos", "research_checks"} <= tables:
            return out
        discovery = rows(
            con,
            """SELECT creator,count(DISTINCT video_id) AS videos,
            count(DISTINCT ship) AS subjects, count(DISTINCT video_id) FILTER(guide) AS guides,
            min(checked) AS first_check,max(checked) AS last_check
            FROM research_videos JOIN research_checks USING(ship)
            WHERE checked-published BETWEEN 0 AND 364 GROUP BY creator""",
        )
        by_name = {d["creator"]: d for d in discovery}
        for creator in out["creators"]:
            creator["discovery"] = by_name.get(creator["creator"])
        checks = con.execute("SELECT ship,checked,guide_checked FROM research_checks").df()
        if checks.empty:
            return out
        names = checks.ship.tolist()
        match = ship_matcher(names)
        coverage = {}
        for title, published, vid in con.execute("""SELECT title,published_at,video_id FROM videos
            WHERE privacy='public' AND content_type='long' AND published_at IS NOT NULL
            ORDER BY published_at DESC""").fetchall():
            ship = match(title or "")
            if ship:
                coverage.setdefault(
                    ship,
                    dict(
                        title=title, published=published.date(), id=vid, age=(today - published.date()).days
                    ),
                )
        queries = defaultdict(list)
        if {"search_rows", "search_windows"} <= tables:
            out["queries"] = rows(
                con,
                """WITH latest AS (
                SELECT first_day,last_day FROM search_windows WHERE origin='research' AND scope=''
                QUALIFY row_number() OVER(PARTITION BY last_day-first_day ORDER BY last_day DESC)=1)
                SELECT term,views,first_day,last_day,last_day-first_day+1 AS days
                FROM search_rows JOIN latest USING(first_day,last_day)
                WHERE origin='research' AND scope='' AND source='YT_SEARCH' AND term IS NOT NULL
                ORDER BY days,views DESC""",
            )
            for q in out["queries"]:
                q["ship"] = match(q["term"])
                if q["days"] == 90 and q["ship"]:
                    queries[q["ship"]].append(q)
        ships = pd.DataFrame(
            {
                "ship": names,
                "search_views": [
                    sum(q["views"] or 0 for q in queries[s]) if queries[s] else None for s in names
                ],
            }
        )
        videos = con.execute("SELECT * FROM research_videos").df()
        if videos.empty:
            out["ships"] = [dict(ship=s, status="Empty sample", examples=[]) for s in names]
            return out
        ranked = rank(ships, checks, videos, 365, pd.Timestamp(today))
        examples = defaultdict(list)
        for v in rows(
            con,
            """SELECT v.* FROM research_videos v JOIN research_checks c USING(ship)
            WHERE checked-published BETWEEN 0 AND 364 ORDER BY extra,views DESC NULLS LAST""",
        ):
            examples[v["ship"]].append(v)
        movement = {}
        signals = defaultdict(list)
        if "live_events_v1" in tables:
            for marker in rows(
                con,
                """SELECT session_id, at_utc, payload->>'ship' AS ship
                FROM live_events_v1 WHERE kind='marker' AND (payload->>'category')='Community insight'
                AND (payload->>'ship') IS NOT NULL
                AND coalesce(payload->>'game', '') NOT LIKE '%-wot' ORDER BY at_utc DESC""",
            ):
                signals[marker["ship"]].append(marker)
        for entry in entries:
            if entry["target"] == "Ship" and entry["kind"] in ("Note", "Hypothesis"):
                signals[entry["ref"]].append(dict(at_utc=entry["created"], text=entry["fields"]["Text"]))
        if "research_history" in tables:
            movement = {
                r["ship"]: r
                for r in rows(
                    con,
                    """WITH previous AS (
                SELECT h.ship,max(h.checked) AS prior FROM research_history h
                JOIN research_checks c USING(ship) WHERE h.checked<c.checked GROUP BY h.ship)
                SELECT v.ship,p.prior,count(*) AS matched,median(v.views-h.views) AS growth
                FROM research_videos v JOIN previous p USING(ship)
                JOIN research_history h ON h.ship=v.ship AND h.video_id=v.video_id AND h.checked=p.prior
                WHERE v.views IS NOT NULL AND h.views IS NOT NULL AND NOT v.extra AND NOT h.extra
                GROUP BY v.ship,p.prior HAVING count(*)>=3""",
                )
            }
        for row in json.loads(ranked.to_json(orient="records", date_format="iso")):
            ship = row["ship"]
            row.update(
                coverage=coverage.get(ship),
                signals=signals[ship][:10],
                examples=examples[ship],
                terms=queries[ship],
                movement=movement.get(ship),
            )
            out["ships"].append(row)
    return out
