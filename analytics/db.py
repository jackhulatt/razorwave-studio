"""DuckDB storage: schema, upserts and analysis views."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import duckdb
import pandas as pd

from . import bulk, search

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_snapshots (
    snapshot_date DATE PRIMARY KEY,
    channel_id VARCHAR, title VARCHAR,
    subscriber_count BIGINT, view_count BIGINT, video_count BIGINT
);

CREATE TABLE IF NOT EXISTS videos (
    video_id VARCHAR PRIMARY KEY,
    title VARCHAR, description VARCHAR,
    published_at TIMESTAMP,              -- UTC
    duration_s INTEGER, was_live BOOLEAN, privacy VARCHAR, tags VARCHAR,
    view_count BIGINT, like_count BIGINT, comment_count BIGINT,
    yt_content_type VARCHAR,             -- YouTube's label, when available
    content_type VARCHAR,                -- short / long / live
    format VARCHAR, game VARCHAR,
    fetched_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS channel_daily (
    day DATE PRIMARY KEY,
    views BIGINT, minutes_watched DOUBLE, avg_view_duration_s DOUBLE,
    subs_gained BIGINT, subs_lost BIGINT
);

CREATE TABLE IF NOT EXISTS channel_daily_by_type (
    day DATE, yt_content_type VARCHAR,
    views BIGINT, minutes_watched DOUBLE,
    PRIMARY KEY (day, yt_content_type)
);

CREATE TABLE IF NOT EXISTS video_daily (
    video_id VARCHAR, day DATE,
    views BIGINT, minutes_watched DOUBLE, avg_view_duration_s DOUBLE, avg_view_pct DOUBLE,
    subs_gained BIGINT, subs_lost BIGINT, likes BIGINT, comments BIGINT, shares BIGINT,
    engaged_views BIGINT,                -- views past the first few seconds (comparable across 2026)
    PRIMARY KEY (video_id, day)
);

CREATE TABLE IF NOT EXISTS video_retention (
    video_id VARCHAR, elapsed_ratio DOUBLE,
    audience_watch_ratio DOUBLE, relative_retention DOUBLE,
    PRIMARY KEY (video_id, elapsed_ratio)
);

CREATE TABLE IF NOT EXISTS video_traffic (
    video_id VARCHAR, source VARCHAR,
    views BIGINT, minutes_watched DOUBLE,
    PRIMARY KEY (video_id, source)
);

CREATE TABLE IF NOT EXISTS video_playback_daily (
    video_id VARCHAR, day DATE, location VARCHAR,
    views BIGINT, engaged_views BIGINT, minutes_watched DOUBLE,
    PRIMARY KEY (video_id, day, location)
);

CREATE TABLE IF NOT EXISTS video_reach (
    video_id VARCHAR PRIMARY KEY,
    impressions BIGINT, ctr DOUBLE,     -- ctr as a percentage, e.g. 4.2
    imported_at TIMESTAMP               -- when the Studio/vidIQ export was loaded
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_at TIMESTAMP, mode VARCHAR, status VARCHAR, detail VARCHAR
);
"""

# Columns added after the first release. Existing databases get them on the next connect.
MIGRATIONS = """
ALTER TABLE video_daily ADD COLUMN IF NOT EXISTS engaged_views BIGINT;
ALTER TABLE video_reach ADD COLUMN IF NOT EXISTS imported_at TIMESTAMP;
"""

VIEWS = """
-- One row per video: catalogue fields + first-28-day and lifetime performance.
-- First-28-day numbers make old and new videos comparable.
CREATE OR REPLACE VIEW v_video_summary AS
WITH daily AS (
    SELECT d.video_id,
           SUM(d.views) AS views_lifetime,
           SUM(d.minutes_watched) / 60 AS watch_hours_lifetime,
           SUM(d.views) FILTER (WHERE d.day < CAST(v.published_at AS DATE) + 28) AS views_28d,
           SUM(d.engaged_views) AS engaged_views_lifetime,
           SUM(d.engaged_views) FILTER (WHERE d.day < CAST(v.published_at AS DATE) + 28)
               AS engaged_views_28d,
           SUM(d.minutes_watched) FILTER (WHERE d.day < CAST(v.published_at AS DATE) + 28) / 60
               AS watch_hours_28d,
           SUM(d.subs_gained) - SUM(d.subs_lost) AS net_subs,
           SUM(d.avg_view_pct * d.views) / NULLIF(SUM(d.views), 0) AS avg_view_pct,
           SUM(d.avg_view_duration_s * d.views) / NULLIF(SUM(d.views), 0) AS avg_view_duration_s,
           SUM(d.likes) AS likes, SUM(d.comments) AS comments, SUM(d.shares) AS shares
    FROM video_daily d JOIN videos v USING (video_id)
    GROUP BY d.video_id
)
SELECT v.video_id, v.title, v.published_at, v.duration_s, v.content_type, v.format, v.game,
       v.privacy, v.view_count AS public_view_count,
       daily.* EXCLUDE (video_id),
       r.impressions, r.ctr, r.imported_at AS reach_imported_at,
       1000.0 * daily.net_subs / NULLIF(daily.views_lifetime, 0) AS subs_per_1k_views,
       date_diff('day', CAST(v.published_at AS DATE), current_date) AS age_days
FROM videos v
LEFT JOIN daily USING (video_id)
LEFT JOIN video_reach r USING (video_id);

-- Rolling 365-day watch hours excluding Shorts (the YPP long-form path, estimated).
-- Built from per-video data, so videos that have been deleted drop out, as they do for YPP.
CREATE OR REPLACE VIEW v_ypp_watch_hours AS
WITH per_day AS (
    SELECT d.day, SUM(d.minutes_watched) / 60 AS hours
    FROM video_daily d JOIN videos v USING (video_id)
    WHERE v.content_type IS DISTINCT FROM 'short'
    GROUP BY d.day
)
SELECT day, hours,
       SUM(hours) OVER (ORDER BY day RANGE BETWEEN INTERVAL 364 DAY PRECEDING AND CURRENT ROW)
           AS hours_365d
FROM per_day;

-- Rolling 90-day Shorts views (the YPP Shorts path).
CREATE OR REPLACE VIEW v_ypp_shorts_views AS
WITH per_day AS (
    SELECT d.day, SUM(d.views) AS views
    FROM video_daily d JOIN videos v USING (video_id)
    WHERE v.content_type = 'short'
    GROUP BY d.day
)
SELECT day, views,
       SUM(views) OVER (ORDER BY day RANGE BETWEEN INTERVAL 89 DAY PRECEDING AND CURRENT ROW)
           AS views_90d
FROM per_day;
"""


def busy(error: Exception) -> bool:
    message = str(error).lower()
    return any(s in message for s in ("lock", "being used by another process", "file is already open"))


def connect(path: Path | str, read_only: bool = False,
            lock_timeout_s: float = 300) -> duckdb.DuckDBPyConnection:
    """Open the database, waiting (up to lock_timeout_s) while another process holds the lock.

    DuckDB lets one process write at a time. On the VPS the scheduler, the dashboard and
    one-off commands (session-start...) share the file, so each opens it briefly and waits
    its turn instead of failing.
    """
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + lock_timeout_s
    while True:
        try:
            con = duckdb.connect(str(path), read_only=read_only)
            break
        except duckdb.IOException as e:
            if not busy(e) or time.monotonic() >= deadline:
                raise
            log.info("Database is busy (another process is writing); waiting...")
            time.sleep(2)
    if not read_only:
        con.execute(SCHEMA)
        con.execute(search.SCHEMA + bulk.SCHEMA)
        con.execute(MIGRATIONS)
        con.execute(VIEWS)
    return con


def upsert(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame | None) -> int:
    """Insert rows, replacing any with the same primary key. Columns are matched by name."""
    if df is None or df.empty:
        return 0
    con.register("_incoming", df)
    try:
        con.execute(f"INSERT OR REPLACE INTO {table} BY NAME SELECT * FROM _incoming")
    finally:
        con.unregister("_incoming")
    return len(df)


def log_run(con, mode: str, status: str, detail: str = "") -> None:
    con.execute("INSERT INTO pipeline_runs VALUES (now(), ?, ?, ?)", [mode, status, detail])
