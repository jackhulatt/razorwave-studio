"""Database chores for the selector: account lookup, a fresh stats snapshot, ship pictures.

Writes open DuckDB read-write only for the moment they need it (the dashboard or the daily job may
want the file too); everything else reads with read_only=True.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from analytics.db import upsert
from wows import sync
from wows.client import WGClient
from wows.db import connect as wg_connect

IMAGES_SCHEMA = """
CREATE TABLE IF NOT EXISTS wg_ship_images (
    ship_id BIGINT PRIMARY KEY, small VARCHAR, medium VARCHAR, large VARCHAR, contour VARCHAR,
    fetched_at TIMESTAMP
);
"""


def account_id(db_path: Path, nickname: str, region: str) -> int | None:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT account_id FROM wg_account "
                           "WHERE lower(nickname) = lower(?) AND region = ?", [nickname, region]).fetchall()
    finally:
        con.close()
    return rows[0][0] if rows else None


def ensure_account(db_path: Path, client: WGClient, nickname: str, region: str) -> int:
    con = wg_connect(db_path)
    try:
        return sync.ensure_account(con, client, nickname, region)
    finally:
        con.close()


def take_snapshot(db_path: Path, client: WGClient, account: int) -> str:
    """A fresh per-ship stats snapshot (kind 'selector'), the same data the daily job stores."""
    con = wg_connect(db_path)
    try:
        return sync.snapshot_account(con, client, account, kind="selector").isoformat(timespec="seconds")
    finally:
        con.close()


def has_images(db_path: Path) -> bool:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return bool(con.execute("SELECT count(*) FROM information_schema.tables "
                                "WHERE table_name = 'wg_ship_images'").fetchall()[0][0])
    finally:
        con.close()


def sync_images(db_path: Path, client: WGClient) -> int:
    """Store each ship's picture URLs (Wargaming CDN) for the spin and ship card. ~11 requests."""
    now = sync.utcnow()
    rows = []
    for page in client.paginate("encyclopedia/ships", fields="ship_id,images"):
        for ship in page.values():
            img = (ship or {}).get("images") or {}
            if ship and img:
                rows.append({"ship_id": ship["ship_id"], "small": img.get("small"),
                             "medium": img.get("medium"), "large": img.get("large"),
                             "contour": img.get("contour"), "fetched_at": now})
    con = wg_connect(db_path)
    try:
        con.execute(IMAGES_SCHEMA)
        if rows:
            upsert(con, "wg_ship_images", pd.DataFrame(rows))
    finally:
        con.close()
    return len(rows)
