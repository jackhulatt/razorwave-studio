"""Command line: python -m live <command>

  run [--dry-run] [--start] [--no-selector] [--profile wows] [--port 8765]
        start the stream app: dashboard at http://localhost:8765/ (admin terminal on Windows)
  run --headless
        no hooks, masks or game: serves the pages with chaos in dry run (for checking pages, e.g. /preview)
  check
        load the content files and report any problems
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
    args = parser.parse_args(argv)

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
