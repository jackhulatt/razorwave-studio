"""How fresh each Studio data source is. Read-only, and safe when tables are absent."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# Worst first. The page and the sidebar summary use the worst state present.
STATES = ("failed", "missing", "late", "unknown", "ok", "off")

# YouTube Analytics usually reports a day within two to three days.
ANALYTICS_LAG_DAYS = 4
# The scheduler runs once a day. Allow for a slow run before calling it late.
DAILY_HOURS = 27
# Ranked search windows end on the latest Sunday at least three days ago.
SEARCH_DAYS = 13
# A video younger than this can still be waiting for retention or reach data.
SETTLE_DAYS = 7
REACH_DAYS = 35
NOTION_MINUTES = 20


def _utc(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _check(group, name, state, latest=None, detail=""):
    latest = _utc(latest)
    return dict(
        group=group,
        name=name,
        state=state,
        latest=latest.isoformat() if latest else None,
        detail=detail,
    )


def _tables(con):
    return {row[0] for row in con.execute("SHOW TABLES").fetchall()}


def _has(con, table, column):
    """Read-only connections skip migrations, so an older file can lack newer columns."""
    return bool(
        _one(
            con,
            "SELECT count(*) FROM information_schema.columns WHERE table_name=? AND column_name=?",
            [table, column],
        )[0]
    )


def _used(con, tables, table, mode):
    """Optional collectors count once they have stored a row or logged a run."""
    if table not in tables:
        return False
    if _one(con, f"SELECT count(*) FROM {table}")[0]:
        return True
    return "pipeline_runs" in tables and bool(
        _one(con, "SELECT count(*) FROM pipeline_runs WHERE mode=?", [mode])[0]
    )


def _one(con, sql, params=()):
    return con.execute(sql, params).fetchone()


def _run(con, mode, label, now, expect_hours=None):
    row = _one(
        con,
        "SELECT run_at, status, detail FROM pipeline_runs WHERE mode=? ORDER BY run_at DESC LIMIT 1",
        [mode],
    )
    if not row:
        return _check("Collection", label, "missing", detail="No run recorded.")
    run_at, status, detail = row
    if status != "ok":
        return _check("Collection", label, "failed", run_at, detail or status)
    late = expect_hours and now - _utc(run_at) > timedelta(hours=expect_hours)
    return _check("Collection", label, "late" if late else "ok", run_at, detail or "")


def _day(group, name, latest, today, limit, what):
    if latest is None:
        return _check(group, name, "missing", detail=f"No {what} stored.")
    behind = (today - latest).days
    note = f"Latest reported day is {behind} day{'s' if behind != 1 else ''} old."
    return _check(group, name, "late" if behind > limit else "ok", latest, note)


def _coverage(con, today, short_ids):
    """The lifetime import targets long uploads. Retention also covers streams."""
    cutoff = today - timedelta(days=SETTLE_DAYS)
    counts = con.execute("""
        SELECT content_type, count(*), count(*) FILTER (WHERE video_id IN
          (SELECT video_id FROM video_retention WHERE audience_watch_ratio IS NOT NULL))
        FROM videos WHERE privacy='public' AND content_type IN ('long','live')
          AND CAST(published_at AS DATE) <= ? GROUP BY content_type ORDER BY content_type DESC
    """, [cutoff]).fetchall()
    detail = ", ".join(
        f"{covered}/{total} {'streams' if kind == 'live' else 'uploads'}"
        for kind, total, covered in counts
    )
    retention = _check(
        "YouTube", "Retention curves", "late" if any(n > c for _, n, c in counts) else "ok",
        detail=f"Public videos aged 7+ days · {detail or 'none eligible'}.",
    )
    stamp = "r.imported_at" if _has(con, "video_reach", "imported_at") else "NULL::TIMESTAMP"
    total, covered, unknown, oldest = _one(con, f"""
        SELECT count(*), count(r.video_id), count(r.video_id) - count({stamp}), min({stamp})
        FROM videos v LEFT JOIN video_reach r ON r.video_id=v.video_id
          AND r.ctr IS NOT NULL AND r.impressions IS NOT NULL
        WHERE v.privacy='public' AND v.content_type='long' AND CAST(v.published_at AS DATE) <= ?
          AND v.video_id NOT IN (SELECT unnest(?::VARCHAR[]))
    """, [cutoff, list(short_ids)])
    detail = f"{covered}/{total} public long uploads aged 7+ days. Streams and manual Shorts excluded."
    if unknown:
        detail += f" {unknown} import dates unknown."
    if oldest:
        detail += " Date shown is the oldest known import."
    if covered < total or (oldest and today - _utc(oldest).date() > timedelta(days=REACH_DAYS)):
        state = "late"
    else:
        state = "unknown" if unknown or not total else "ok"
    return retention, _check("YouTube", "Reach (CTR)", state, oldest, detail)


def health(con, now, db_path: Path, planner=None, sync=None, short_ids=()):
    """Return one row per source with a state from STATES and an explanation."""
    now = _utc(now)
    today = now.date()
    tables = _tables(con)
    bulk = _used(con, tables, "bulk_files", "bulk")
    research = _used(con, tables, "research_checks", "research")
    checks = []

    try:
        written = datetime.fromtimestamp(db_path.stat().st_mtime, UTC)
        age = now - written
        checks.append(
            _check(
                "Collection",
                "Database Studio reads",
                "late" if age > timedelta(hours=DAILY_HOURS) else "ok",
                written,
                "Published after collection or Live imports." if "copy" in db_path.parts else db_path.name,
            )
        )
    except OSError:
        checks.append(_check("Collection", "Database Studio reads", "missing", detail="File not found."))

    if "pipeline_runs" in tables:
        checks.append(_run(con, "daily", "Daily YouTube refresh", now, DAILY_HOURS))
        checks.append(_run(con, "search", "Ranked search collection", now, DAILY_HOURS))
        if bulk:
            checks.append(_run(con, "bulk", "Reporting download", now, DAILY_HOURS))
        # Research data can be imported without the collector, so show runs only once logged.
        if research and _one(con, "SELECT count(*) FROM pipeline_runs WHERE mode='research'")[0]:
            checks.append(_run(con, "research", "Ship research", now, DAILY_HOURS))
    else:
        checks.append(_check("Collection", "Daily YouTube refresh", "missing", detail="No runs table."))

    checks.append(
        _day("YouTube", "Channel totals", _one(con, "SELECT max(day) FROM channel_daily")[0],
             today, ANALYTICS_LAG_DAYS, "channel days")
    )
    latest, count = _one(con, "SELECT max(day), count(DISTINCT video_id) FROM video_daily")
    row = _day("YouTube", "Video statistics", latest, today, ANALYTICS_LAG_DAYS, "video days")
    row["detail"] += f" {count} videos reported."
    checks.append(row)
    if "video_playback_daily" in tables:
        checks.append(
            _day("YouTube", "Playback locations",
                 _one(con, "SELECT max(day) FROM video_playback_daily")[0],
                 today, ANALYTICS_LAG_DAYS, "playback days")
        )

    retention, reach = _coverage(con, today, short_ids)
    checks.append(retention)

    engaged = (
        _one(
            con,
            "SELECT count(DISTINCT video_id) FILTER (WHERE engaged_views IS NOT NULL), "
            "count(DISTINCT video_id) FROM video_daily",
        )
        if _has(con, "video_daily", "engaged_views")
        else (0, count)
    )
    checks.append(
        _check(
            "YouTube",
            "Engaged views",
            "ok" if engaged[1] and engaged[0] == engaged[1] else "late" if engaged[0] else "missing",
            detail=f"Stored for {engaged[0]} of {engaged[1]} videos.",
        )
    )

    checks.append(reach)

    if "search_windows" in tables:
        last = _one(
            con,
            "SELECT max(last_day) FROM search_windows WHERE origin='analytics' AND scope=''",
        )[0]
        checks.append(_day("YouTube", "Ranked channel searches", last, today, SEARCH_DAYS, "search windows"))
    if bulk:
        for kind, label in (
            ("channel_traffic_source_a3", "Reporting traffic files"),
            ("channel_reach_combined_a1", "Reporting reach files"),
        ):
            last = _one(con, "SELECT max(day) FROM bulk_files WHERE kind=?", [kind])[0]
            checks.append(_day("YouTube", label, last, today, ANALYTICS_LAG_DAYS, "files"))
    if research:
        last, ships = _one(con, "SELECT max(checked), count(*) FROM research_checks")
        row = _day("YouTube", "Ship research samples", last, today, 8, "research checks")
        row["detail"] += f" {ships} ships checked."
        checks.append(row)

    if "wg_snapshots" in tables:
        last, sessions = _one(
            con,
            "SELECT (SELECT max(snapshot_at) FROM wg_snapshots), "
            "(SELECT count(*) FROM wg_sessions WHERE end_snapshot_at IS NOT NULL)"
            if "wg_sessions" in tables
            else "SELECT max(snapshot_at), 0 FROM wg_snapshots",
        )
        if last is None:
            checks.append(_check("Wargaming", "Account snapshot", "missing", detail="No snapshot stored."))
        else:
            late = now - _utc(last) > timedelta(hours=DAILY_HOURS)
            checks.append(
                _check("Wargaming", "Account snapshot", "late" if late else "ok", last,
                       f"{sessions} completed stream session{'s' if sessions != 1 else ''}.")
            )
    else:
        checks.append(_check("Wargaming", "Account snapshot", "off", detail="Not collected here."))

    sync = sync or {}
    synced = (planner or {}).get("synced")
    if not sync.get("configured"):
        state = "off" if not synced else "unknown"
        checks.append(_check("Notion", "Planner sync", state, synced, "No Notion connection configured."))
    elif sync.get("error"):
        checks.append(_check("Notion", "Planner sync", "failed", synced, sync["error"]))
    elif not synced:
        checks.append(_check("Notion", "Planner sync", "missing", detail="Waiting for the first pull."))
    else:
        late = now - _utc(synced) > timedelta(minutes=NOTION_MINUTES)
        checks.append(
            _check("Notion", "Planner sync", "late" if late else "ok", synced,
                   "Refreshes every five minutes.")
        )

    present = {c["state"] for c in checks}
    overall = next((s for s in STATES if s in present), "ok")
    return dict(checked=now.isoformat(), overall=overall, checks=checks)
