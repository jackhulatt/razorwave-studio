"""Command line: python -m analytics <command>

  auth        One-time Google sign-in; writes secrets/token.json
  backfill    Pull full channel history (first run)
  daily       Refresh the recent window (what the scheduler runs)
  schedule    Every day at RW_SCHEDULE_UTC_HOUR: `daily`, the Wargaming snapshot, then `copy-db`
  reclassify  Re-apply format/game title rules without calling the API
  reach-ids   Print the public long-form video IDs to request CTR for (docs/CTR-REFRESH.md)
  import-reach FILE  Load thumbnail impressions/CTR exported from Studio (JSON)
  export      Write all tables to data/exports/*.parquet
  copy-db     Write a consistent copy to data/copy/razorwave.duckdb (the scheduler does this daily)
  demo        Build a database of synthetic data for trying the dashboard
  status      Show what's in the database
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import UTC, datetime, timedelta

from .config import get_settings


def _wait(settings, until, last_run, poll=60.0) -> bool:
    """Sleep until the scheduled time. Return True early when Studio asks for a refresh."""
    from . import live_events, refresh_request

    while (now := datetime.now(UTC)) < until:
        try:
            live_events.drain(settings)
        except Exception:
            logging.getLogger("scheduler").exception("Live sync deferred")
        now = datetime.now(UTC)
        if now >= until:
            return False
        try:
            if refresh_request.take(settings.data_dir, now, last_run):
                return True
        except OSError:  # a misconfigured folder must never stop the daily schedule
            logging.getLogger("scheduler").warning("Cannot read refresh requests", exc_info=True)
            poll = max(poll, 3600.0)
        time.sleep(min(poll, (until - now).total_seconds()))
    return False


def _refresh(settings, *, wargaming: bool) -> None:
    from .pipeline import run

    log = logging.getLogger("scheduler")
    try:
        run(settings, "daily")
    except Exception:  # keep the container alive; the error is logged in pipeline_runs
        log.exception("Daily run failed")
    try:
        from .strategy import scheduled

        scheduled(settings, daily=wargaming)
    except (Exception, SystemExit):
        log.exception("Search refresh failed")
    if wargaming:  # one daily snapshot, so day-on-day comparisons stay even
        try:
            from wows.jobs import daily_snapshot

            daily_snapshot()  # Wargaming per-ship stats; skipped if no WG key is set
        except Exception:
            log.exception("Wargaming snapshot failed")
    try:
        from .pipeline import copy_db

        log.info("Database copy written to %s", copy_db(settings))
    except Exception:
        log.exception("Database copy failed")


def _schedule(settings) -> None:
    from . import refresh_request

    log = logging.getLogger("scheduler")
    try:
        refresh_request.clear_stale(settings.data_dir)
    except OSError:
        log.warning("Cannot clear the refresh marker", exc_info=True)
    last_run = None
    while True:
        now = datetime.now(UTC)
        nxt = now.replace(hour=settings.schedule_utc_hour, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        log.info("Next run at %s UTC", nxt.isoformat(timespec="minutes"))
        manual = _wait(settings, nxt, last_run)
        if manual:
            log.info("Studio requested a refresh")
        last_run = datetime.now(UTC)
        try:
            _refresh(settings, wargaming=not manual)
        finally:
            # Scheduled runs count too, so Studio shows the cool-down after 03:00.
            try:
                refresh_request.finish(settings.data_dir, datetime.now(UTC))
            except OSError:
                log.warning("Cannot record the refresh time", exc_info=True)


def _status(settings) -> None:
    from .db import connect

    path = settings.db_path if settings.db_path.exists() else settings.demo_db_path
    if not path.exists():
        print("No database yet. Run `backfill` (or `demo`).")
        return
    print(f"Database: {path}\n")
    con = connect(path)  # not read-only, so older databases get the new columns first
    engaged = con.execute("SELECT COUNT(DISTINCT video_id) FILTER (WHERE engaged_views IS NOT NULL), "
                          "COUNT(DISTINCT video_id) FROM video_daily").fetchall()[0]
    reach = con.execute("SELECT COUNT(*), MAX(imported_at) FROM video_reach").fetchall()[0]
    for table in ["channel_snapshots", "videos", "channel_daily", "channel_daily_by_type",
                  "video_daily", "video_retention", "video_traffic", "video_playback_daily", "video_reach"]:
        n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]
        print(f"{table:24} {n:>8} rows")
    count, latest = con.execute(
        "SELECT count(DISTINCT video_id), max(day) FROM video_playback_daily").fetchone()
    print(f"Playback locations for {count} videos, latest reported Pacific day {latest or 'none'}")
    print(f"\nEngaged views stored for {engaged[0]} of {engaged[1]} videos")
    print(f"CTR/impressions for {reach[0]} videos, last imported {reach[1] or 'never'}")
    last = con.execute("SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 3").fetchall()
    print("\nLast runs:", *last, sep="\n  ")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="analytics", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["auth", "backfill", "daily", "schedule", "reclassify",
                                            "export", "copy-db", "demo", "status", "reach-ids",
                                            "import-reach"])
    parser.add_argument("file", nargs="?", help="input file for import-reach")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()

    if args.command == "auth":
        from .auth import run_auth_flow
        run_auth_flow(settings)
        print(f"Saved {settings.token_path}")
    elif args.command in ("backfill", "daily"):
        from .pipeline import run
        run(settings, args.command)
    elif args.command == "schedule":
        _schedule(settings)
    elif args.command == "reclassify":
        from .pipeline import reclassify
        print(f"Reclassified {reclassify(settings)} videos")
    elif args.command == "reach-ids":
        import json

        from .db import connect
        con = connect(settings.db_path, read_only=True)
        rows = con.execute("SELECT video_id, CAST(published_at AS DATE) FROM videos "
                           "WHERE content_type = 'long' AND privacy = 'public' "
                           "ORDER BY published_at").fetchall()
        con.close()
        start = str(rows[0][1]) if rows else None
        ids = [r[0] for r in rows]
        # vidIQ's thumbnail_ctr report takes up to 50 IDs per call
        print(json.dumps({"startDate": start, "videoIds": ids,
                          "batches": [ids[i:i + 50] for i in range(0, len(ids), 50)]}, indent=2))
    elif args.command == "import-reach":
        if not args.file:
            parser.error("import-reach needs a FILE")
        from .pipeline import import_reach
        print(f"Imported reach for {import_reach(settings, args.file)} videos")
    elif args.command == "export":
        from .pipeline import export
        print("Exported:", ", ".join(export(settings)))
    elif args.command == "copy-db":
        from .pipeline import copy_db
        print(f"Copy written to {copy_db(settings)}")
    elif args.command == "demo":
        from .demo import build_demo
        print(f"Demo database written to {build_demo(settings)}")
    elif args.command == "status":
        _status(settings)


if __name__ == "__main__":
    sys.exit(main())
