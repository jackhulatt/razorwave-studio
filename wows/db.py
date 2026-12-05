"""wg_ tables, added to the same DuckDB file the analytics pipeline uses."""

from __future__ import annotations

from pathlib import Path

import duckdb

from analytics.db import connect as _connect_analytics

WG_SCHEMA = """
CREATE TABLE IF NOT EXISTS wg_ships (
    ship_id BIGINT PRIMARY KEY,
    name VARCHAR, tier INTEGER, nation VARCHAR, type VARCHAR,
    is_premium BOOLEAN, is_special BOOLEAN,
    price_credit BIGINT, price_gold BIGINT,
    description VARCHAR,
    game_version VARCHAR, fetched_at TIMESTAMP
);

-- Default (stock) profile. Flattened columns for the common stats; raw_json keeps everything,
-- because fields vary by class (planes for carriers, sonar/battery for submarines...).
CREATE TABLE IF NOT EXISTS wg_ship_profiles (
    ship_id BIGINT PRIMARY KEY,
    health INTEGER, max_speed_kn DOUBLE, rudder_time_s DOUBLE, turning_radius_m INTEGER,
    detect_ship_km DOUBLE, detect_plane_km DOUBLE,
    main_battery VARCHAR, main_reload_s DOUBLE, main_range_km DOUBLE, main_traverse_s DOUBLE,
    he_damage INTEGER, he_fire_pct DOUBLE, ap_damage INTEGER, shell_velocity INTEGER,
    torp_launchers VARCHAR, torp_reload_s DOUBLE, torp_range_km DOUBLE, torp_damage INTEGER,
    torp_speed_kn DOUBLE, torp_detect_km DOUBLE,
    secondary_range_km DOUBLE, aa_defense INTEGER,
    battle_tier_min INTEGER, battle_tier_max INTEGER,
    raw_json JSON, fetched_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS wg_account (
    account_id BIGINT PRIMARY KEY,
    nickname VARCHAR, region VARCHAR,
    created_at TIMESTAMP, hidden_profile BOOLEAN,
    fetched_at TIMESTAMP
);

-- One row per snapshot run (daily, session-start, session-end, manual).
CREATE TABLE IF NOT EXISTS wg_snapshots (
    snapshot_at TIMESTAMP PRIMARY KEY,   -- UTC
    account_id BIGINT, kind VARCHAR,
    stats_updated_at TIMESTAMP,          -- when Wargaming last refreshed the account's stats
    total_battles BIGINT
);

-- Running totals per ship (random battles, `pvp`), as of snapshot_at.
CREATE TABLE IF NOT EXISTS wg_account_ship_stats_snapshots (
    snapshot_at TIMESTAMP, account_id BIGINT, ship_id BIGINT,
    battles BIGINT, wins BIGINT, losses BIGINT, draws BIGINT,
    survived_battles BIGINT, survived_wins BIGINT,
    damage_dealt BIGINT, frags BIGINT, xp BIGINT, planes_killed BIGINT,
    spotting_damage BIGINT, potential_damage BIGINT, ships_spotted BIGINT,
    main_shots BIGINT, main_hits BIGINT, torp_shots BIGINT, torp_hits BIGINT,
    max_damage BIGINT, max_frags INTEGER, max_xp BIGINT,
    last_battle_time TIMESTAMP,
    PRIMARY KEY (snapshot_at, account_id, ship_id)
);

CREATE SEQUENCE IF NOT EXISTS wg_session_seq START 1;
CREATE TABLE IF NOT EXISTS wg_sessions (
    session_id INTEGER PRIMARY KEY DEFAULT nextval('wg_session_seq'),
    label VARCHAR, account_id BIGINT,
    start_snapshot_at TIMESTAMP, end_snapshot_at TIMESTAMP
);
"""


def connect(path: Path | str, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    con = _connect_analytics(path, read_only=read_only)
    if not read_only:
        con.execute(WG_SCHEMA)
    return con
