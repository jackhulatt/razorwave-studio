"""Command line: python -m selector <command>

  run [--port 8766]     start the ship selector (control panel at http://127.0.0.1:8766/selector)
  pools [PRESET]        print what each preset would pick from right now (no server)
  sync-images           store ship pictures for the spin and ship card (also done on first run)
"""

from __future__ import annotations

import argparse
import logging
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="selector", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="start the selector")
    run_p.add_argument("--port", type=int, default=8766)
    run_p.add_argument("--seed", type=int, default=None, help=argparse.SUPPRESS)
    pools_p = sub.add_parser("pools", help="show each preset's candidates")
    pools_p.add_argument("preset", nargs="?")
    pools_p.add_argument("--offline", action="store_true", help="don't ask Wargaming for the port list")
    sub.add_parser("sync-images", help="store ship pictures")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    from .app import SelectorApp
    if args.command == "run":
        return SelectorApp(port=args.port, seed=args.seed).run()

    app = SelectorApp()
    if args.command == "sync-images":
        if not app.client:
            print("No Wargaming key in .env (WG_API_KEY)")
            return 2
        from . import data
        print(f"Stored pictures for {data.sync_images(app.db_path, app.client)} ships")
        return 0

    app.refresh(fetch=not args.offline)
    ctl = app.ctl
    print(f"Owned ships: {len(ctl.owned_ids)} ({ctl.owned_info.get('source')}: {ctl.owned_info.get('note')})")
    for problem in ctl.owned_info.get("problems", []):
        print(f"! {problem}")
    names = [args.preset] if args.preset else list(ctl.presets)
    for name in names:
        if name not in ctl.presets:
            print(f"No preset {name!r}; presets: {', '.join(ctl.presets)}")
            return 2
        pool = ctl.candidates(ctl.presets[name])
        shown = ", ".join(f"{s.name} ({s.tier})" for s in sorted(pool, key=lambda s: (-s.tier, s.name))[:12])
        more = " ..." if len(pool) > 12 else ""
        print(f"\n{ctl.presets[name].label} [{name}]: {len(pool)} ships\n  {shown}{more}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
