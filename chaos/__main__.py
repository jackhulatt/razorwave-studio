"""Command line: python -m chaos <command>

  run [--dry-run] [--no-timer] [--start] [--profile wows] [--port 8765]   start the engine (admin terminal)
  calibrate REGION      draw the box for a screen region (minimap, crosshair, ...)
  list                  show the profile's effects, hotkeys and resolved regions
  focus                 print the focused window's process for 10 s (to check profile.processes)
"""

from __future__ import annotations

import argparse
import sys
import time


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chaos", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="start the chaos engine")
    run_p.add_argument("--profile", default="wows")
    run_p.add_argument("--dry-run", action="store_true", help="log + overlay only; no blocking")
    run_p.add_argument("--no-timer", action="store_true", help="start with the random timer off")
    run_p.add_argument("--start", action="store_true", help="start running straight away (skip READY)")
    run_p.add_argument("--port", type=int, default=8765)
    run_p.add_argument("--allow-non-admin", action="store_true")
    cal = sub.add_parser("calibrate", help="draw a screen region")
    cal.add_argument("region")
    cal.add_argument("--profile", default="wows")
    lst = sub.add_parser("list", help="show effects, hotkeys and regions")
    lst.add_argument("--profile", default="wows")
    sub.add_parser("focus", help="print the focused process for 10 seconds")
    args = parser.parse_args(argv)

    from .config import load_calibration, load_profile, resolve_regions, save_calibration

    if args.command == "run":
        from .app import run
        return run(args.profile, dry_run=args.dry_run, timer=False if args.no_timer else None,
                   port=args.port, allow_non_admin=args.allow_non_admin, start=args.start)

    if args.command == "calibrate":
        profile = load_profile(args.profile)
        if args.region not in profile.regions:
            print(f"Unknown region {args.region!r}; the profile has: {', '.join(profile.regions)}")
            return 2
        from .screen import calibrate
        box = calibrate(args.region)
        if box is None:
            print("Cancelled; nothing saved.")
            return 1
        save_calibration(args.region, box)
        print(f"Saved {args.region} = {box} (x, y, w, h in pixels) to data/chaos/regions.json")
        return 0

    if args.command == "list":
        profile = load_profile(args.profile)
        print(f"{profile.name} ({profile.source})")
        for e in profile.effects.values():
            what = e.region or ", ".join(filter(None, [f"{len(e.keys)} key codes" if e.keys else "",
                                                       "+".join(sorted(e.mouse))]))
            print(f"  {e.id:16} {e.kind:6} {e.duration:5.0f}s  weight {e.weight:<4}  {e.name}  [{what}]")
        print("hotkeys: " + "   ".join(f"{k} = {v.text}" for k, v in profile.hotkeys.items()))
        size = (1920, 1080)
        if sys.platform == "win32":
            from . import win32
            win32.set_dpi_aware()
            size = win32.primary_screen_size()
        for name, box in resolve_regions(profile, *size, load_calibration()).items():
            print(f"  region {name:11} {box}")
        return 0

    if args.command == "focus":
        if sys.platform != "win32":
            print("Windows only.")
            return 2
        from . import win32
        for _ in range(10):
            print(win32.foreground_process() or "(unknown)")
            time.sleep(1)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
