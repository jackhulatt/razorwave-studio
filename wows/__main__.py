"""Command line: python -m wows <command>

  sync-encyclopedia   Refresh ship list + default-profile stats (wg_ships, wg_ship_profiles)
  snapshot-account    Store Razorwave's per-ship random-battle totals (what the daily scheduler runs)
  session-start [LABEL]  Snapshot before a stream
  session-end [ID]    Snapshot after a stream and print the diff (re-run if Wargaming lags)
  session-diff [ID]   Re-print a finished session's diff
  ship NAME           Readable stat card for guide research
"""

from __future__ import annotations

import argparse
import logging
import sys

from analytics.config import get_settings

from .config import get_wg_settings


def _client(wg):
    from .client import WGClient
    return WGClient(wg.application_id, wg.base_url)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="wows", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["sync-encyclopedia", "snapshot-account", "session-start",
                                            "session-end", "session-diff", "ship"])
    parser.add_argument("arg", nargs="*", help="LABEL, session ID or ship NAME")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from .db import connect

    settings, wg = get_settings(), get_wg_settings()
    con = connect(settings.db_path)
    try:
        _run(parser, args, con, wg)
    finally:
        con.close()


def _run(parser, args, con, wg) -> None:
    from . import report, sync

    text = " ".join(args.arg).strip()

    if args.command == "sync-encyclopedia":
        print(f"Synced {sync.sync_encyclopedia(con, _client(wg))} ships")
        return
    if args.command == "ship":
        if not text:
            parser.error("ship needs a NAME")
        if con.execute("SELECT COUNT(*) FROM wg_ships").fetchall()[0][0] == 0:
            print("Ship list is empty; syncing the encyclopedia first...")
            sync.sync_encyclopedia(con, _client(wg))
        hits = report.find_ships(con, text)
        if hits.empty:
            print(f"No ship matching {text!r}")
            return
        if len(hits) > 1 and hits["name"].str.lower().nunique() > 1:
            print(f"{len(hits)} ships match {text!r}:")
            for r in hits.itertuples():
                print(f"  {r.name} (tier {r.tier} {r.nation} {r.type})")
            return
        ship = hits.iloc[0]
        mine = con.execute("""
            SELECT st.* FROM wg_account_ship_stats_snapshots st JOIN wg_account a USING (account_id)
            WHERE st.ship_id = ? AND lower(a.nickname) = lower(?)
            ORDER BY snapshot_at DESC LIMIT 1""", [int(ship["ship_id"]), wg.nickname]).df()
        print(report.ship_card(ship, mine.iloc[0] if not mine.empty else None))
        return

    client = _client(wg)
    account_id = sync.ensure_account(con, client, wg.nickname, wg.region)
    if args.command == "snapshot-account":
        snap = sync.snapshot_account(con, client, account_id, kind="manual")
        print(f"Snapshot stored at {snap:%Y-%m-%d %H:%M:%S} UTC")
    elif args.command == "session-start":
        sid = sync.session_start(con, client, account_id, label=text or None)
        print(f"Session {sid} started. Run `python -m wows session-end` when you finish.")
    elif args.command in ("session-end", "session-diff"):
        sid = int(text) if text else None
        if args.command == "session-end":
            sid = sync.session_end(con, client, account_id, sid)
        sid = sid or sync.latest_session_id(con, account_id)
        diff, totals, info = sync.load_session_diff(con, sid)
        print(report.session_report(diff, totals, info))


if __name__ == "__main__":
    sys.exit(main())
