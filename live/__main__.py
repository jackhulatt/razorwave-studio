"""Command line: python -m live <command>

  run [--dry-run] [--start] [--no-selector] [--profile wows] [--port 8765]
        start the stream app: dashboard at http://localhost:8765/ (admin terminal on Windows)
  run --headless
        no hooks, masks or game: serves the pages with chaos in dry run (for checking pages, e.g. /preview)
  check
        load the content files and report any problems
  replay FILE [--results]
        what the app reads from a .wowsreplay or tempArenaInfo.json (ship, map, battle type);
        --results also reads result, survived, damage, kills, spotting, potential, assists, captures
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="live", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="start the stream app")
    run_p.add_argument("--profile", default="wows")
    run_p.add_argument("--dry-run", action="store_true",
                       help="chaos logs and shows effects but blocks nothing")
    run_p.add_argument("--start", action="store_true", help="start chaos running straight away (skip READY)")
    run_p.add_argument("--headless", action="store_true", help="pages only: no hooks, masks or game")
    run_p.add_argument("--no-selector", action="store_true", help="don't start the ship selector")
    run_p.add_argument("--port", type=int, default=8765)
    run_p.add_argument("--allow-non-admin", action="store_true")
    check_p = sub.add_parser("check", help="check the content files")
    check_p.add_argument("--profile", default="wows")
    replay_p = sub.add_parser("replay", help="show what the app reads from a replay")
    replay_p.add_argument("file")
    replay_p.add_argument("--results", action="store_true", help="also read the battle's results")
    replay_p.add_argument("--defs", default="", help="game definitions folder (default wows-defs/res)")
    replay_p.add_argument("--json", action="store_true", help="one line of JSON (for the app)")
    args = parser.parse_args(argv)

    if args.command == "replay":
        from pathlib import Path

        from .replays.header import HeaderError, read_arena_info, read_replay_header
        path = Path(args.file)
        if args.results:
            import json

            from .replays.reader import ReadError, read_here
            try:
                out = read_here(path, args.defs)
            except ReadError as exc:
                out = {"error": str(exc)}
            if args.json:
                print(json.dumps(out))
            else:
                for k, v in out.items():
                    print(f"  {k:12} {v}")
            return 0 if "error" not in out else 1
        try:
            h = read_arena_info(path) if path.suffix == ".json" else read_replay_header(path)
        except HeaderError as exc:
            print(exc)
            return 1
        for k, v in h.items():
            print(f"  {k:12} {v}")
        return 0

    if args.command == "run":
        from .app import run
        return run(args.profile, headless=args.headless, dry_run=args.dry_run, port=args.port,
                   allow_non_admin=args.allow_non_admin, start=args.start, selector=not args.no_selector)

    if args.command == "check":
        from chaos.config import load_profile

        from .content import ContentError, chaos_effect_info, load_content
        try:
            content = load_content(chaos_effects=chaos_effect_info(load_profile(args.profile)))
        except ContentError as exc:
            print("Problems in the content files:")
            for p in exc.problems:
                print("  - " + p)
            return 1
        s = content.summary()
        print(f"OK: {s['objectives']} objectives, {s['handicaps']} handicap cards, "
              f"modes: {', '.join(s['modes'])}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
