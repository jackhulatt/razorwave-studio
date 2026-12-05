"""Entry points for schedulers."""

from __future__ import annotations

import logging

from analytics.config import get_settings

from .config import get_wg_settings


def daily_snapshot() -> None:
    """Called by the analytics scheduler. Skips quietly when no Wargaming key is configured."""
    wg = get_wg_settings()
    if not wg.application_id:
        logging.getLogger("wows").info("No WG_APPLICATION_ID set; skipping the Wargaming snapshot")
        return
    from . import sync
    from .db import connect

    con = connect(get_settings().db_path)
    try:
        from .client import WGClient

        client = WGClient(wg.application_id, wg.base_url)
        account_id = sync.ensure_account(con, client, wg.nickname, wg.region)
        sync.snapshot_account(con, client, account_id, kind="daily")
    finally:
        con.close()
