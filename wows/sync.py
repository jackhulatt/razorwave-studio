"""Pull the encyclopedia and account stats from Wargaming into DuckDB, and diff stream sessions."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

import duckdb
import pandas as pd

from analytics.db import upsert

from .client import WGClient

log = logging.getLogger(__name__)


def _first(rows: list) -> tuple | None:
    return rows[0] if rows else None


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _ts(epoch: int | None) -> datetime | None:
    return datetime.fromtimestamp(epoch, UTC).replace(tzinfo=None) if epoch else None


def _slots(section: dict | None) -> str | None:
    slots = (section or {}).get("slots") or {}
    parts = [f"{s.get('guns')}x{s.get('barrels')} {s.get('name')}" for s in slots.values() if s]
    return " + ".join(parts) or None


# --- Encyclopedia -------------------------------------------------------------------------------

def flatten_ship(ship: dict, game_version: str | None, fetched_at: datetime) -> dict:
    return {
        "ship_id": ship["ship_id"], "name": ship.get("name"), "tier": ship.get("tier"),
        "nation": ship.get("nation"), "type": ship.get("type"),
        "is_premium": ship.get("is_premium"), "is_special": ship.get("is_special"),
        "price_credit": ship.get("price_credit"), "price_gold": ship.get("price_gold"),
        "description": ship.get("description"), "game_version": game_version, "fetched_at": fetched_at,
    }


def flatten_profile(ship_id: int, p: dict, fetched_at: datetime) -> dict:
    hull, mob, conc = p.get("hull") or {}, p.get("mobility") or {}, p.get("concealment") or {}
    art, torp, atbas = p.get("artillery") or {}, p.get("torpedoes") or {}, p.get("atbas") or {}
    shells = art.get("shells") or {}
    he, ap = shells.get("HE") or {}, shells.get("AP") or {}
    reload_s = art.get("shot_delay") or (round(60 / art["gun_rate"], 2) if art.get("gun_rate") else None)
    return {
        "ship_id": ship_id,
        "health": hull.get("health"),
        "max_speed_kn": mob.get("max_speed"), "rudder_time_s": mob.get("rudder_time"),
        "turning_radius_m": mob.get("turning_radius"),
        "detect_ship_km": conc.get("detect_distance_by_ship"),
        "detect_plane_km": conc.get("detect_distance_by_plane"),
        "main_battery": _slots(art), "main_reload_s": reload_s,
        "main_range_km": art.get("distance"), "main_traverse_s": art.get("rotation_time"),
        "he_damage": he.get("damage"), "he_fire_pct": he.get("burn_probability"),
        "ap_damage": ap.get("damage"),
        "shell_velocity": he.get("bullet_speed") or ap.get("bullet_speed"),
        "torp_launchers": _slots(torp), "torp_reload_s": torp.get("reload_time"),
        "torp_range_km": torp.get("distance"), "torp_damage": torp.get("max_damage"),
        "torp_speed_kn": torp.get("torpedo_speed"), "torp_detect_km": torp.get("visibility_dist"),
        "secondary_range_km": atbas.get("distance") if atbas.get("slots") else None,
        "aa_defense": (p.get("anti_aircraft") or {}).get("defense"),
        "battle_tier_min": p.get("battle_level_range_min"),
        "battle_tier_max": p.get("battle_level_range_max"),
        "raw_json": json.dumps(p, ensure_ascii=False), "fetched_at": fetched_at,
    }


def sync_encyclopedia(con: duckdb.DuckDBPyConnection, client: WGClient) -> int:
    """Refresh wg_ships and wg_ship_profiles (default profiles come with the ship list: ~11 requests)."""
    now = utcnow()
    version = (client.get("encyclopedia/info", fields="game_version") or {}).get("game_version")
    ships, profiles = [], []
    for page in client.paginate("encyclopedia/ships"):
        for ship in page.values():
            if not ship:
                continue
            ships.append(flatten_ship(ship, version, now))
            if ship.get("default_profile"):
                profiles.append(flatten_profile(ship["ship_id"], ship["default_profile"], now))
    upsert(con, "wg_ships", pd.DataFrame(ships))
    upsert(con, "wg_ship_profiles", pd.DataFrame(profiles))
    log.info("Synced %d ships (game version %s)", len(ships), version)
    return len(ships)


# --- Account ------------------------------------------------------------------------------------

def ensure_account(con: duckdb.DuckDBPyConnection, client: WGClient, nickname: str, region: str) -> int:
    """Return the stored account_id for `nickname`, looking it up once if needed."""
    row = _first(con.execute("SELECT account_id FROM wg_account WHERE lower(nickname) = lower(?) "
                             "AND region = ?", [nickname, region]).fetchall())
    if row:
        return row[0]
    found = client.get("account/list", search=nickname, type="exact") or []
    if not found:
        raise LookupError(f"No {region.upper()} account named {nickname!r}")
    account_id = found[0]["account_id"]
    info = (client.get("account/info", account_id=account_id) or {}).get(str(account_id)) or {}
    upsert(con, "wg_account", pd.DataFrame([{
        "account_id": account_id, "nickname": found[0]["nickname"], "region": region,
        "created_at": _ts(info.get("created_at")), "hidden_profile": info.get("hidden_profile"),
        "fetched_at": utcnow(),
    }]))
    return account_id


def flatten_ship_stats(row: dict, snapshot_at: datetime) -> dict:
    pvp = row.get("pvp") or {}
    mb, tp = pvp.get("main_battery") or {}, pvp.get("torpedoes") or {}
    return {
        "snapshot_at": snapshot_at, "account_id": row["account_id"], "ship_id": row["ship_id"],
        "battles": pvp.get("battles", 0), "wins": pvp.get("wins", 0), "losses": pvp.get("losses", 0),
        "draws": pvp.get("draws", 0), "survived_battles": pvp.get("survived_battles", 0),
        "survived_wins": pvp.get("survived_wins", 0), "damage_dealt": pvp.get("damage_dealt", 0),
        "frags": pvp.get("frags", 0), "xp": pvp.get("xp", 0), "planes_killed": pvp.get("planes_killed", 0),
        "spotting_damage": pvp.get("damage_scouting", 0),
        "potential_damage": (pvp.get("art_agro") or 0) + (pvp.get("torpedo_agro") or 0),
        "ships_spotted": pvp.get("ships_spotted", 0),
        "main_shots": mb.get("shots", 0), "main_hits": mb.get("hits", 0),
        "torp_shots": tp.get("shots", 0), "torp_hits": tp.get("hits", 0),
        "max_damage": pvp.get("max_damage_dealt", 0), "max_frags": pvp.get("max_frags_battle", 0),
        "max_xp": pvp.get("max_xp", 0), "last_battle_time": _ts(row.get("last_battle_time")),
    }


def snapshot_account(con: duckdb.DuckDBPyConnection, client: WGClient, account_id: int,
                     kind: str = "manual") -> datetime:
    """Store per-ship random-battle totals for the account; return the snapshot timestamp."""
    snapshot_at = utcnow()
    info = (client.get("account/info", account_id=account_id, fields="hidden_profile,stats_updated_at")
            or {}).get(str(account_id)) or {}
    if info.get("hidden_profile"):
        raise PermissionError("This account's profile is hidden; stats aren't available")
    rows = (client.get("ships/stats", account_id=account_id) or {}).get(str(account_id)) or []
    df = pd.DataFrame([flatten_ship_stats(r, snapshot_at) for r in rows])
    upsert(con, "wg_account_ship_stats_snapshots", df)
    upsert(con, "wg_snapshots", pd.DataFrame([{
        "snapshot_at": snapshot_at, "account_id": account_id, "kind": kind,
        "stats_updated_at": _ts(info.get("stats_updated_at")),
        "total_battles": int(df["battles"].sum()) if not df.empty else 0,
    }]))
    log.info("Snapshot %s: %d ships", snapshot_at.isoformat(timespec="seconds"), len(df))
    return snapshot_at


# --- Stream sessions ----------------------------------------------------------------------------

def session_start(con, client, account_id: int, label: str | None = None) -> int:
    open_ = con.execute("SELECT session_id FROM wg_sessions WHERE end_snapshot_at IS NULL "
                        "AND account_id = ?", [account_id]).fetchall()
    if open_:
        log.warning("Session(s) %s were never ended; starting a new one anyway",
                    ", ".join(str(r[0]) for r in open_))
    snap = snapshot_account(con, client, account_id, kind="session-start")
    return con.execute("INSERT INTO wg_sessions (label, account_id, start_snapshot_at) VALUES (?, ?, ?) "
                       "RETURNING session_id", [label, account_id, snap]).fetchall()[0][0]


def latest_session_id(con, account_id: int) -> int | None:
    return con.execute("SELECT max(session_id) FROM wg_sessions WHERE account_id = ?",
                       [account_id]).fetchall()[0][0]


def session_end(con, client, account_id: int, session_id: int | None = None) -> int:
    """Snapshot again and attach it to the session. Re-running replaces the end snapshot,
    which helps when Wargaming hadn't caught up with the last battle yet."""
    session_id = session_id or latest_session_id(con, account_id)
    if session_id is None:
        raise LookupError("No session to end: run `session-start` first")
    snap = snapshot_account(con, client, account_id, kind="session-end")
    con.execute("UPDATE wg_sessions SET end_snapshot_at = ? WHERE session_id = ?", [snap, session_id])
    return session_id


STAT_COLS = ["battles", "wins", "damage_dealt", "frags", "xp", "survived_battles"]


def _rates(df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    b = df["battles"].where(df["battles"] > 0)
    return pd.DataFrame({
        f"{prefix}_wr": 100 * df["wins"] / b, f"{prefix}_dmg": df["damage_dealt"] / b,
        f"{prefix}_kills": df["frags"] / b, f"{prefix}_xp": df["xp"] / b,
        f"{prefix}_surv": 100 * df["survived_battles"] / b,
    })


def diff_snapshots(start: pd.DataFrame, end: pd.DataFrame, names: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per-ship session stats (end minus start) next to the lifetime averages before the session.

    start/end: rows of wg_account_ship_stats_snapshots. names: ship_id, name, tier (optional).
    Returns only ships with new battles, most played first.
    """
    s = start.set_index("ship_id")[STAT_COLS]
    e = end.set_index("ship_id")[STAT_COLS]
    before = s.reindex(e.index).fillna(0)
    delta = (e - before)
    played = delta["battles"] > 0
    delta, before = delta[played], before[played]
    out = pd.concat([delta.add_prefix("s_").rename(columns={"s_battles": "battles", "s_wins": "wins"}),
                     _rates(delta, "sess"), _rates(before, "life"),
                     before["battles"].rename("life_battles")], axis=1).reset_index()
    if names is not None and not out.empty:
        out = out.merge(names[["ship_id", "name", "tier"]], on="ship_id", how="left")
    else:
        out["name"], out["tier"] = out["ship_id"].astype(str), None
    return out.sort_values(["battles", "s_damage_dealt"], ascending=False).reset_index(drop=True)


def diff_totals(diff: pd.DataFrame) -> dict:
    """Session totals, and what Jack's lifetime averages *on those ships* would predict
    (each ship weighted by how many battles it got this session)."""
    if diff.empty:
        return {"battles": 0}
    b = diff["battles"].sum()
    tot = {"battles": int(b), "wins": int(diff["wins"].sum()),
           "sess_wr": 100 * diff["wins"].sum() / b, "sess_dmg": diff["s_damage_dealt"].sum() / b,
           "sess_kills": diff["s_frags"].sum() / b, "sess_xp": diff["s_xp"].sum() / b,
           "sess_surv": 100 * diff["s_survived_battles"].sum() / b}
    known = diff[diff["life_battles"] > 0]
    kb = known["battles"].sum()
    for m in ["wr", "dmg", "kills", "xp", "surv"]:
        tot[f"life_{m}"] = (known["battles"] * known[f"life_{m}"]).sum() / kb if kb else None
    return tot


def load_session_diff(con, session_id: int) -> tuple[pd.DataFrame, dict, dict]:
    sess = con.execute("SELECT * FROM wg_sessions WHERE session_id = ?", [session_id]).df()
    if sess.empty:
        raise LookupError(f"No session {session_id}")
    row = sess.iloc[0]
    account_id = int(row["account_id"])
    if pd.isna(row["end_snapshot_at"]):
        raise LookupError(f"Session {session_id} hasn't ended: run `session-end`")
    q = "SELECT * FROM wg_account_ship_stats_snapshots WHERE snapshot_at = ? AND account_id = ?"
    start = con.execute(q, [row["start_snapshot_at"].to_pydatetime(), account_id]).df()
    end = con.execute(q, [row["end_snapshot_at"].to_pydatetime(), account_id]).df()
    names = con.execute("SELECT ship_id, name, tier FROM wg_ships").df()
    diff = diff_snapshots(start, end, names)
    meta = con.execute("SELECT kind, stats_updated_at FROM wg_snapshots WHERE snapshot_at = ?",
                       [row["end_snapshot_at"].to_pydatetime()]).df()
    info = dict(row) | {"stats_updated_at": meta["stats_updated_at"].iloc[0] if not meta.empty else None}
    return diff, diff_totals(diff), info
