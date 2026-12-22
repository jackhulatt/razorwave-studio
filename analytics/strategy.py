"""Run additional analytics independently of catalogue updates."""

import argparse
import json
import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import bulk, playback, search
from .auth import build_clients
from .config import get_settings
from .db import connect, log_run


def record(con, path):
    entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    values = []
    for entry in entries:
        variants = entry["variants"]
        if not isinstance(variants, list) or len(variants) < 2:
            raise ValueError("Provide two or more variants")
        values.append(
            [
                entry["name"],
                date.fromisoformat(entry["recorded"]),
                entry["status"],
                " | ".join(variants),
                entry.get("result"),
            ]
        )
    if values:
        con.executemany("INSERT OR REPLACE INTO experiments VALUES (?,?,?,?,?)", values)


def weekly(con, folder, end):
    start = end - timedelta(days=6)
    previous = start - timedelta(days=7)
    lines = [
        f"# Razorwave · {start} to {end}",
        "",
        "Captured traffic only. Observations cannot establish a title or thumbnail effect.",
        "Missing rows are unknown. Small samples and delayed or hidden data can change rankings.",
    ]

    def section(title, sql, params=()):
        result = con.execute(sql, params)
        rows = result.fetchall()
        lines.extend(["", f"## {title}", ""])
        if not rows:
            lines.append("Insufficient evidence or no matching records.")
            return rows
        lines.extend(
            [" | ".join(col[0] for col in result.description), " | ".join(["---"] * len(result.description))]
        )
        for row in rows:
            lines.append(
                " | ".join(
                    "—"
                    if v is None
                    else str(v)
                    .replace("|", r"\|")
                    .replace("\n", " ")
                    .replace("<", "&lt;")
                    .replace("[", r"\[")
                    for v in row
                )
            )
        return rows

    coverage = section(
        "Collection and coverage",
        """
        SELECT max(day) AS latest, count(distinct day) AS days_of_14,
        count(distinct video_id) AS videos FROM video_daily WHERE day BETWEEN ? AND ?""",
        [previous, end],
    )
    if coverage[0][1] < 14:
        lines.append("\n**Incomplete daily data.** Changes require all 14 days.")
    section(
        "Search sampling · compare with catalogue size",
        """
        SELECT last_day,count(*) as video_requests,(SELECT count(*) FROM videos) AS catalogue
        FROM search_windows WHERE origin='analytics' AND scope<>'' AND last_day BETWEEN ? AND ?
        GROUP BY 1 ORDER BY 1""",
        [previous, end],
    )
    section(
        "Channel sources · home and subscription feeds approximate browse",
        """
        SELECT last_day,CASE source WHEN 'SUBSCRIBER' THEN 'Home and subscriptions'
        WHEN 'YT_SEARCH' THEN 'Search' ELSE 'Suggested' END AS referral,
        views,round(minutes,1) AS minutes FROM search_rows
        WHERE origin='analytics' AND scope='' AND term IS NULL AND last_day BETWEEN ? AND ?
        AND source IN ('SUBSCRIBER','YT_SEARCH','RELATED_VIDEO','YT_RELATED') ORDER BY 1,2""",
        [previous, end],
    )
    section("Recent job status", "SELECT run_at,mode,status FROM pipeline_runs ORDER BY run_at DESC LIMIT 6")
    section(
        "Reporting versus ranked search · channel",
        bulk.COMPARISON + " WHERE files.last_day BETWEEN ? AND ? ORDER BY 1",
        [previous, end],
    )
    lines.append(
        "\nBulk search figures require seven daily traffic files. A dash means unavailable. "
        "The two sources overlap. Compare disclosed views against each source's own total."
    )
    section(
        "Search coverage · channel, ranked Analytics weeks",
        """
        SELECT w.last_day, count(r.term) AS terms, sum(r.views) FILTER (r.term IS NOT NULL) AS disclosed,
        sum(r.views) FILTER (r.term IS NULL) AS total
        FROM search_windows w LEFT JOIN (SELECT * FROM search_rows WHERE source='YT_SEARCH') r
        USING(origin,scope,first_day,last_day)
        WHERE w.origin='analytics' AND w.scope='' AND w.last_day IN (?,?)
        GROUP BY 1 ORDER BY 1""",
        [start - timedelta(days=1), end],
    )
    section(
        "Playback location · public long-form videos, reported Pacific days",
        f"""SELECT title, p.* EXCLUDE(video_id)
            FROM ({playback.SUMMARY}) p JOIN videos USING(video_id)
            WHERE privacy='public' AND content_type='long'
            ORDER BY published_at DESC, views DESC""",
        [start, end],
    )
    lines.append("Engaged % divides engaged views by views. Watch share uses each video's reported "
                 "minutes. Location cannot distinguish autoplay from clicks. Missing days are unknown.")
    comparison = """
        WITH stats AS (
          SELECT video_id, sum(views) FILTER(day>=?) AS current_views,
          sum(views) FILTER(day<?) AS prior_views,
          round(sum(minutes_watched) FILTER(day>=?)/60,1) AS hours,
          count(distinct day) AS days FROM video_daily WHERE day BETWEEN ? AND ? GROUP BY 1)
        SELECT title,current_views,prior_views,current_views-prior_views AS change,hours,days
        FROM stats JOIN videos USING(video_id) WHERE days=14 AND prior_views+current_views>=50
        """
    for label, order, op in [("Rising", "DESC", ">"), ("Declining", "ASC", "<")]:
        section(
            label + " · all traffic, 14 reported days, ≥50 views",
            comparison + f" AND current_views{op}prior_views ORDER BY change {order} LIMIT 5",
            [start, start, start, previous, end],
        )
    section(
        "Emerging or rising terms · absent prior rank means unknown",
        """
        WITH terms AS (SELECT last_day,normalised,sum(views) AS n,round(sum(minutes),1) AS minutes
        FROM search_rows WHERE origin='analytics' AND scope='' AND term IS NOT NULL GROUP BY 1,2)
        SELECT a.normalised,a.n AS views,b.n AS prior,a.minutes FROM terms a LEFT JOIN terms b
        ON a.normalised=b.normalised AND a.last_day=b.last_day+7
        WHERE a.last_day=? AND (a.n>b.n OR b.n IS NULL) ORDER BY a.n DESC LIMIT 10""",
        [end],
    )
    section(
        "Evergreen · at least 180 days old, search totals",
        """
        SELECT title,views,round(minutes,1) AS minutes FROM search_rows JOIN videos ON scope=video_id
        WHERE origin='analytics' AND source='YT_SEARCH' AND term IS NULL AND last_day=?
        AND published_at::DATE<=first_day-180 ORDER BY views DESC LIMIT 5""",
        [end],
    )
    names = []
    if con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name='wg_ships'").fetchone()[
        0
    ]:
        names = [
            r[0] for r in con.execute("SELECT DISTINCT name FROM wg_ships WHERE name IS NOT NULL").fetchall()
        ]
    match = search.ship_matcher(names)
    guides = {
        match(r[0])
        for r in con.execute(
            "SELECT title FROM videos WHERE format IN ('idiots_guide','buyers_guide') AND title IS NOT NULL"
        ).fetchall()
    }
    lines.extend(["", "## Topics to investigate", ""])
    candidates = con.execute(
        """
        SELECT normalised,sum(views),round(sum(minutes),1) FROM search_rows
        WHERE origin='analytics' AND scope='' AND last_day=? AND term IS NOT NULL
        GROUP BY 1 HAVING sum(views)>=10 ORDER BY 2 DESC LIMIT 5""",
        [end],
    ).fetchall()
    if not candidates:
        lines.append("No disclosed term reached ten views.")
    for term, views, minutes in candidates:
        ship = match(term)
        action = (
            "Check the existing guide for a follow-up angle"
            if ship and ship in guides
            else "Check for a missing guide before scripting"
            if ship
            else "Review matching uploads"
        )
        lines.append(f"- {action} for **{term}** ({views} views, {minutes} minutes).")
    section("Packaging and exposure · game, series and format medians", search.PACKAGING)
    lines.append(
        "\nAt least five peers with 1,000 impressions each. Reach uses the last Studio snapshot "
        "and lifetime engagement. Missing import dates mean unknown freshness. Confirm dates in Studio "
        "before testing one change. Check rising queries against watch time before planning a guide."
    )
    section("Experiment log", "SELECT * FROM experiments ORDER BY recorded DESC LIMIT 10")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"weekly-{end}.md"
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def scheduled(settings, *, daily=True):
    today = datetime.now(UTC).date()
    with connect(settings.db_path) as con:
        tasks = {"search": lambda: search.refresh(con, build_clients(settings)[1], today)}
        if os.getenv("RW_BULK") == "1":
            tasks["bulk"] = lambda: bulk.sync(con, settings)
        if daily and os.getenv("RW_RESEARCH") == "1":
            from . import research

            tasks["research"] = lambda: research.run(con, settings)
        for name, task in tasks.items():
            try:
                detail = task() or ""
                log_run(con, name, "ok", detail)
                if detail:
                    logging.info("%s", detail)
            except (Exception, SystemExit) as exc:
                logging.warning("%s failed (%s)", name, type(exc).__name__)
                log_run(con, name, "error", type(exc).__name__)
        weekly(con, settings.data_dir / "reports", search.sunday(today - timedelta(days=3)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    collect = commands.add_parser("collect")
    collect.add_argument("--budget", type=int, default=48, help="maximum two-call windows")
    commands.add_parser("bulk")
    commands.add_parser("weekly")
    commands.add_parser("experiments").add_argument("path")
    studio = commands.add_parser("studio")
    studio.add_argument("path")
    studio.add_argument("first", type=date.fromisoformat)
    studio.add_argument("last", type=date.fromisoformat)
    studio.add_argument("--video", default="")
    args = parser.parse_args()
    settings = get_settings()
    today = datetime.now(UTC).date()
    with connect(settings.db_path) as con:
        if args.action == "collect":
            if args.budget < 1:
                parser.error("Budget must be positive")
            search.refresh(con, build_clients(settings)[1], today, args.budget)
        elif args.action == "bulk":
            print(bulk.sync(con, settings))
        elif args.action == "weekly":
            print(weekly(con, settings.data_dir / "reports", search.sunday(today - timedelta(days=3))))
        elif args.action == "experiments":
            record(con, args.path)
        else:
            search.studio(con, args.path, args.video, args.first, args.last)


if __name__ == "__main__":
    main()
