"""The Windows app: hooks + screen covers + overlay server around the Controller."""

from __future__ import annotations

import os
import signal
import sys
import tkinter as tk

from .config import DATA_DIR, load_calibration, load_profile, resolve_regions
from .controller import Controller
from .engine import Engine
from .eventlog import EventLog
from .inputs import InputFilter
from .server import OverlayHub, start_server
from .triggers import RandomTimer, Wheel

TICK_MS = 50


def run(profile_name: str = "wows", dry_run: bool = False, timer: bool | None = None,
        port: int = 8765, allow_non_admin: bool = False) -> int:
    if sys.platform != "win32":
        print("The chaos engine enforces effects with Windows APIs; run it on the Windows PC.")
        return 2
    from . import win32
    from .screen import MaskManager

    win32.set_dpi_aware()
    if not win32.is_admin() and not allow_non_admin:
        print("Chaos engine needs an elevated terminal (Run as administrator), so it can block keys\n"
              "even if WoWS runs as admin. Re-open the terminal as admin, or pass --allow-non-admin.")
        return 2

    profile = load_profile(profile_name)
    engine = Engine(profile)
    engine.dry_run = dry_run
    log = EventLog.for_session(DATA_DIR / "logs")
    engine.add_listener(log)
    hub = OverlayHub()
    engine.add_listener(hub.publish_event)

    rtimer = RandomTimer(engine, profile.timer_min, profile.timer_max,
                         enabled=profile.timer_enabled if timer is None else timer)
    wheel = Wheel(engine, profile.spin_seconds)
    screen = win32.primary_screen_size()
    regions = resolve_regions(profile, *screen, load_calibration())

    ctrl: Controller | None = None
    filt = InputFilter(profile.hotkeys, lambda name: ctrl and ctrl.command(name))
    ctrl = Controller(engine, rtimer, wheel, filt, win32.foreground_process, regions, screen, str(log.path))

    try:
        server = start_server(hub, ctrl.command, port)
    except OSError as exc:
        print(f"Couldn't start the overlay server on port {port}: {exc}")
        return 2

    hooks = win32.HookThread(filt)
    hooks.start()
    hooks.ready.wait(5)
    if hooks.error or not hooks.ready.is_set():
        print(f"Couldn't install input hooks: {hooks.error or 'timed out'}")
        server.shutdown()
        return 2

    root = tk.Tk()
    root.withdraw()
    used = {r for e in profile.effects.values() for r in e.regions}
    masks = MaskManager(root, {r: regions[r] for r in used})

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from .chat import StreamerBotClient
    chat = StreamerBotClient(profile.chat.url, ctrl.chat_message, ctrl.set_chat_status,
                             password=os.environ.get("STREAMERBOT_PASSWORD", ""),
                             platforms=profile.chat.post_platforms, as_bot=profile.chat.post_as_bot)
    if profile.chat.post_messages:
        ctrl.post = chat.post
    chat.start()

    engine.emit("session_start", profile=profile.name, dry_run=dry_run, timer=rtimer.enabled, mode=ctrl.mode,
                screen=list(screen), regions={r: list(regions[r]) for r in used}, admin=win32.is_admin())
    hk = profile.hotkeys
    print(f"Chaos engine running ({profile.name}){'  [DRY RUN]' if dry_run else ''}")
    print(f"  kill switch: {hk['kill'].text}   spin: {hk.get('spin').text if 'spin' in hk else '-'}"
          f"   timer: {hk['timer'].text if 'timer' in hk else '-'}"
          f"   dry run: {hk['dry_run'].text if 'dry_run' in hk else '-'}"
          f"   mode: {hk['mode'].text if 'mode' in hk else '-'}")
    print(f"  mode: {ctrl.mode}   chat: Streamer.bot at {profile.chat.url}"
          f" (votes need {profile.chat.min_voters}+ voters)")
    print(f"  OBS HUD:   http://localhost:{port}/        (browser source 1920x1080)")
    print(f"  covers:    http://localhost:{port}/masks   (only needed with Game Capture)")
    print(f"  control:   http://localhost:{port}/control")
    print(f"  event log: {log.path}")
    print("  Ctrl+C here to quit.")

    stopping = {"flag": False}

    def request_stop(*_args):
        stopping["flag"] = True

    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, request_stop)

    def tick():
        if stopping["flag"]:
            root.quit()
            return
        try:
            state = ctrl.step()
            masks.apply(ctrl.mask_labels(), outline=engine.dry_run, focused=engine.focused)
            hub.set_state(state)
        except Exception as exc:          # keep running; the watchdog stops blocking if we stall
            print(f"tick error: {exc!r}")
        root.after(TICK_MS, tick)

    root.after(TICK_MS, tick)
    try:
        root.mainloop()
    finally:
        filt.clear()
        hooks.stop()
        chat.stop()
        masks.hide_all()
        for eid in list(engine.active):
            engine.end(eid, "shutdown")
        engine.emit("session_end")
        log.close()
        masks.destroy()
        root.destroy()
        server.shutdown()
        print(f"Stopped. Event log: {log.path}")
    return 0
