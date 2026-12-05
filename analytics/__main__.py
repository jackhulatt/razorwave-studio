"""Command line: python -m analytics <command>

  auth        One-time Google sign-in; writes secrets/token.json
  backfill    Pull full channel history (first run)
  daily       Refresh the recent window (what the scheduler runs)
  schedule    Run `daily` (+ the Wargaming snapshot) every day at RW_SCHEDULE_UTC_HOUR
  reclassify  Re-apply format/game title rules without calling the API
  import-reach FILE  Load thumbnail impressions/CTR exported from Studio (JSON)
  export      Write all tables to data/exports/*.parquet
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


def _schedule(settings) -> None:
    from .pipeline import run

    log = logging.getLogger("scheduler")
    while True:
        now = datetime.now(UTC)
        nxt = now.replace(hour=settings.schedule_utc_hour, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        log.info("Next run at %s UTC", nxt.isoformat(timespec="minutes"))
        time.sleep((nxt - now).total_seconds())
        try:
            run(settings, "daily")
        except Exception:  # keep the container alive; the error is logged in pipeline_runs
            log.exception("Daily run failed")
        try:
            from wows.jobs import daily_snapshot

            daily_snapshot()  # Wargaming per-ship stats; skipped if no WG key is set
        except Exception:
            log.exception("Wargaming snapshot failed")


def _status(settings) -> None:
    from .db import connect

    path = settings.db_path if settings.db_path.exists() else settings.demo_db_path
    if not path.exists():
        print("No database yet. Run `backfill` (or `demo`).")
        return
    print(f"Database: {path}\n")
    con = connect(path, read_only=True)
    for table in ["channel_snapshots", "videos", "channel_daily", "channel_daily_by_type",
                  "video_daily", "video_retention", "video_traffic", "video_reach"]:
        n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]
        print(f"{table:24} {n:>8} rows")
    last = con.execute("SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 3").fetchall()
    print("\nLast runs:", *last, sep="\n  ")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="analytics", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["auth", "backfill", "daily", "schedule", "reclassify",
                                            "export", "demo", "status", "import-reach"])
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
    elif args.command == "import-reach":
        if not args.file:
            parser.error("import-reach needs a FILE")
        from .pipeline import import_reach
        print(f"Imported reach for {import_reach(settings, args.file)} videos")
    elif args.command == "export":
        from .pipeline import export
        print("Exported:", ", ".join(export(settings)))
    elif args.command == "demo":
        from .demo import build_demo
        print(f"Demo database written to {build_demo(settings)}")
    elif args.command == "status":
        _status(settings)


if __name__ == "__main__":
    sys.exit(main())
