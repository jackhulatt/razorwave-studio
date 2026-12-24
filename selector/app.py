"""Run the ship selector: server + hotkeys + tick loop around SelectorController."""

from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path

from analytics.config import get_settings
from chaos.eventlog import EventLog
from streamui.hub import OverlayHub
from wows.client import WGClient, WGError
from wows.config import get_wg_settings

from . import data, owned
from .controller import SelectorController, filters_from_form, load_presets
from .hotkeys import HotkeyThread, describe
from .server import start_server
from .ships import SHIP_WORDS, load_records

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
PKG = Path(__file__).resolve().parent
DATA_DIR = Path("data") / "selector"
TOKEN_PATH = Path("secrets") / "wg_token.json"
PORT = 8766

PUSHED = {"ship_spin_start", "ship_spin_result", "ship_locked", "ship_cleared", "ship_session_reset",
          "ship_preset", "ship_refresh", "ship_error"}


def console_line(e: dict) -> None:
    t = e["type"]
    text = {
        "ship_spin_start": lambda: f"spin{' (reroll)' if e['reroll'] else ''}: {e['label']}, "
                                   f"{e['pool_size']} ships, via {e['source']}",
        "ship_spin_result": lambda: f"  -> {e['ship']} (tier {e['tier']} {e['class']})",
        "ship_locked": lambda: f"locked in: {e['ship']}",
        "ship_cleared": lambda: "banner cleared",
        "ship_session_reset": lambda: "new session: no-repeat list cleared",
        "ship_preset": lambda: f"preset: {e['label']}" + (" (saved)" if e.get("saved") else ""),
        "ship_refresh": lambda: f"refresh: {e.get('owned_count')} owned ships ({e.get('owned_source')})"
                                + (f"; {e['note']}" if e.get("note") else ""),
        "ship_error": lambda: f"! {e['error']}",
    }.get(t)
    if text:
        print("  " + text(), flush=True)


class SelectorApp:
    words = SHIP_WORDS

    def __init__(self, port: int = PORT, seed: int | None = None, log=None, hub=None, quiet: bool = False):
        """``log`` / ``hub``: share another app's event log and live feed (the live app does);
        by default the selector keeps its own, as when it runs on its own."""
        self.settings, self.wg = get_settings(), get_wg_settings()
        self.db_path = Path(self.settings.db_path)
        self.port = port
        self.lock = threading.RLock()
        self.hub = hub if hub is not None else OverlayHub(PUSHED)
        self.log = log if log is not None else EventLog.for_session(DATA_DIR / "logs")
        self.quiet = quiet
        self.client = WGClient(self.wg.application_id, self.wg.base_url) if self.wg.application_id else None
        self.account_id = data.account_id(self.db_path, self.wg.nickname, self.wg.region)
        if self.account_id is None and self.client:
            self.account_id = data.ensure_account(self.db_path, self.client, self.wg.nickname,
                                                  self.wg.region)
        if self.account_id is None:
            raise SystemExit("No Wargaming account in the database yet: "
                             "run `python -m wows snapshot-account`")
        self.store = owned.OwnedStore(TOKEN_PATH, DATA_DIR / "owned_cache.json", DATA_DIR / "owned.toml",
                                      self.wg.application_id, self.wg.region, self.account_id)
        self.store.ensure_overrides_file()
        presets = load_presets(PKG / "presets.toml", DATA_DIR / "presets.json")
        self.ctl = SelectorController(presets, self.emit, user_presets_path=DATA_DIR / "presets.json",
                                      rng=random.Random(seed))
        self._stop = threading.Event()

    # --- events --------------------------------------------------------------------------------
    def emit(self, event: dict) -> None:
        record = {"tool": "selector", **event}
        self.log(record)
        self.hub.publish_event(event)
        if not self.quiet:
            console_line(event)

    def publish_state(self) -> None:
        self.hub.set_state(self.ctl.snapshot())

    # --- data ----------------------------------------------------------------------------------
    def refresh(self, fetch: bool = True, snapshot: bool = False) -> dict:
        """Reload ships and the owned list. fetch: ask Wargaming for the port list (token).
        snapshot: also store fresh stats first (as before a stream)."""
        notes = []
        if snapshot and self.client:
            try:
                at = data.take_snapshot(self.db_path, self.client, self.account_id)
                notes.append(f"new stats snapshot {at}")
            except (WGError, OSError, PermissionError) as exc:
                notes.append(f"snapshot failed: {exc}")
            except Exception as exc:                     # e.g. DuckDB file locked by another program
                notes.append(f"snapshot failed ({type(exc).__name__}): {exc}")
        if fetch and self.client and not data.has_images(self.db_path):
            try:
                data.sync_images(self.db_path, self.client)
            except Exception as exc:                     # pictures are a nice-to-have
                log.warning("Ship pictures not synced: %s", exc)
        ships, info = load_records(self.db_path, self.account_id)
        result = self.store.resolve(ships, info["stats_ship_ids"], self.client if fetch else None,
                                    fetch=fetch)
        data_info = {"snapshot_at": info["snapshot_at"], "snapshot_kind": info["snapshot_kind"]}
        with self.lock:
            self.ctl.set_data(ships, result.ids, result.summary(), data_info)
        event = {"type": "ship_refresh", "owned_count": len(result.ids), "owned_source": result.source,
                 "note": "; ".join(notes + result.problems)}
        self.emit(event)
        self.publish_state()
        return event

    # --- auth ----------------------------------------------------------------------------------
    def login_url(self) -> str:
        if not self.wg.application_id:
            raise ValueError("No Wargaming application ID in .env (WG_API_KEY)")
        # "localhost", not "127.0.0.1": Wargaming's web firewall blocks sign-in links whose
        # return address contains 127.0.0.1 ("Sorry, you have been blocked").
        return owned.login_url(self.wg.application_id, self.wg.region,
                               f"http://localhost:{self.port}/auth/callback")

    def auth_callback(self, query: str) -> tuple[bool, str]:
        try:
            token = owned.token_from_callback(query, self.account_id)
        except ValueError as exc:
            return False, str(exc)
        owned.save_token(self.store.token_path, token)
        self.emit({"type": "ship_auth", "nickname": token.nickname, "days": round(token.days_left(), 1)})
        try:
            ev = self.refresh(fetch=True)
        except Exception as exc:
            return True, f"Signed in as {token.nickname}, but loading the {self.words.place} failed: {exc}"
        return True, (f"Signed in as {token.nickname}. The spin now uses your exact {self.words.place} "
                      f"({ev['owned_count']} {self.words.vehicles}, source: {ev['owned_source']}).")

    # --- commands ------------------------------------------------------------------------------
    def command(self, cmd: str, payload: dict) -> dict:
        if cmd in ("refresh", "refresh_snapshot"):
            ev = self.refresh(fetch=True, snapshot=cmd == "refresh_snapshot")
            return {"message": f"{ev['owned_count']} owned {self.words.vehicles} ({ev['owned_source']})"
                    + (f". {ev['note']}" if ev["note"] else "")}
        with self.lock:
            if cmd == "spin":
                if not self.ctl.spin(payload.get("source") or "Jack (control panel)"):
                    raise ValueError("Can't spin right now (already spinning, or nothing matches)")
            elif cmd == "lock":
                if not self.ctl.lock():
                    raise ValueError("Nothing to lock in: spin first")
            elif cmd == "clear":
                self.ctl.clear()
            elif cmd == "new_session":
                self.ctl.new_session()
            elif cmd == "preset":
                self.ctl.select_preset(str(payload.get("name", "")))
            elif cmd == "update":
                changes = {k: payload[k] for k in ("pool", "count", "weighting", "no_repeat", "joke",
                                                   "challenge", "label") if k in payload}
                if "count" in changes:
                    changes["count"] = int(changes["count"])
                if "filters" in payload:
                    changes["filters"] = filters_from_form(payload["filters"])
                self.ctl.update_preset(changes)
            elif cmd == "save_preset":
                self.ctl.save_preset(str(payload.get("name", "")), payload.get("label") or None)
            else:
                raise LookupError(f"Unknown command {cmd!r}")
        self.publish_state()
        return {}

    def on_hotkey(self, action: str) -> None:
        with self.lock:
            if action == "spin":
                self.ctl.spin("Jack (hotkey)")
            elif action == "lock":
                self.ctl.lock()
        self.publish_state()

    # --- main loop -----------------------------------------------------------------------------
    def run(self) -> int:
        self.refresh(fetch=True)
        server = start_server(self.hub, self.command, self.login_url, self.auth_callback, self.port)
        hk = HotkeyThread(self.on_hotkey)
        hk.start_and_wait()
        base = f"http://127.0.0.1:{self.port}"
        print(f"Ship selector running. Control panel: {base}/selector")
        print(f"OBS browser sources: {base}/spin  {base}/card  {base}/banner")
        if hk.registered:
            print(f"Hotkeys: {describe()}")
        if hk.failed:
            print(f"! Couldn't register {', '.join(hk.failed)} (another program owns it); "
                  "use the control panel")
        print("Ctrl+C to quit.")
        try:
            while not self._stop.is_set():
                with self.lock:
                    before = self.ctl.state
                    self.ctl.tick()
                    changed = self.ctl.state != before
                if changed:
                    self.publish_state()
                time.sleep(0.1)
        except KeyboardInterrupt:
            pass
        finally:
            hk.stop()
            server.shutdown()
            self.log.close()
        return 0
