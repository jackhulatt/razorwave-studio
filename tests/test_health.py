from datetime import UTC, datetime, timedelta

from analytics.db import connect
from dashboard.studio.health import health
from wows.db import WG_SCHEMA

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def rows(result):
    return {c["name"]: c for c in result["checks"]}


def seed(con, *, run_age_h=9, last_day="2026-12-18", reach_imported=True):
    con.execute(WG_SCHEMA)
    run_at = (NOW - timedelta(hours=run_age_h)).replace(tzinfo=None)
    con.execute("INSERT INTO pipeline_runs VALUES (?, 'daily', 'ok', '2 videos')", [run_at])
    con.execute("INSERT INTO pipeline_runs VALUES (?, 'search', 'ok', '')", [run_at])
    for vid, published in (("old", "2026-11-01"), ("new", "2026-12-19")):
        con.execute(
            "INSERT INTO videos(video_id, title, published_at, privacy, content_type) "
            "VALUES (?, ?, ?, 'public', 'long')",
            [vid, vid, published],
        )
        con.execute(
            "INSERT INTO video_daily(video_id, day, views, engaged_views) VALUES (?, ?, 10, 5)",
            [vid, last_day],
        )
    con.execute("INSERT INTO channel_daily(day, views) VALUES (?, 20)", [last_day])
    con.execute("INSERT INTO video_retention VALUES ('old', 0.5, 0.4, 0.5)")
    con.execute(
        "INSERT INTO video_reach VALUES ('old', 100, 4.2, ?)",
        [NOW.replace(tzinfo=None) - timedelta(days=3) if reach_imported else None],
    )
    con.execute(
        "INSERT INTO search_windows VALUES ('analytics', '', '2026-12-07', '2026-12-13', '', now())"
    )
    con.execute(
        "INSERT INTO wg_snapshots VALUES (?, 1, 'daily', NULL, 10)",
        [run_at],
    )


def test_current_sources_are_ok(tmp_path):
    db = tmp_path / "copy" / "razorwave.duckdb"
    db.parent.mkdir()
    db.touch()
    with connect(":memory:") as con:
        seed(con)
        result = health(con, NOW, db, {"synced": NOW.isoformat()}, {"configured": True, "error": ""})
    checks = rows(result)
    # The database file was just written, so it is current relative to the real clock only.
    assert checks["Daily YouTube refresh"]["state"] == "ok"
    assert checks["Video statistics"]["state"] == "ok"
    # Only the video older than a week counts towards retention and reach coverage.
    assert checks["Retention curves"]["state"] == "ok"
    assert checks["Reach (CTR)"]["state"] == "ok"
    assert checks["Ranked channel searches"]["state"] == "ok"
    assert checks["Account snapshot"]["state"] == "ok"
    assert checks["Planner sync"]["state"] == "ok"


def test_stale_failed_and_unknown_sources_are_flagged(tmp_path):
    with connect(":memory:") as con:
        seed(con, run_age_h=50, last_day="2026-12-10", reach_imported=False)
        con.execute("INSERT INTO pipeline_runs VALUES (now(), 'search', 'error', 'HttpError')")
        result = health(con, NOW, tmp_path / "absent.duckdb", None, {"configured": True, "error": "401"})
    checks = rows(result)
    assert checks["Database Studio reads"]["state"] == "missing"
    assert checks["Daily YouTube refresh"]["state"] == "late"
    assert checks["Ranked search collection"]["state"] == "failed"
    assert checks["Video statistics"]["state"] == "late"
    assert checks["Reach (CTR)"]["state"] == "unknown"
    assert checks["Planner sync"]["state"] == "failed"
    assert result["overall"] == "failed"


def test_reach_checks_each_eligible_upload_and_retention_includes_streams(tmp_path):
    with connect(":memory:") as con:
        seed(con)
        con.execute("""INSERT INTO videos(video_id, published_at, privacy, content_type)
            VALUES ('vod','2026-09-01','public','live'), ('prior','2026-09-01','public','long')""")
        con.execute("INSERT INTO video_reach VALUES ('prior', 500, 3.0, '2026-10-01')")
        checks = rows(health(con, NOW, tmp_path / "db", None, {}))
        assert checks["Reach (CTR)"]["state"] == "late"
        assert "2/2" in checks["Reach (CTR)"]["detail"]
        assert "0/1 streams" in checks["Retention curves"]["detail"]
        corrected = rows(health(con, NOW, tmp_path / "db", short_ids=["prior"]))
        assert corrected["Reach (CTR)"]["state"] == "ok"
        assert "1/1" in corrected["Reach (CTR)"]["detail"]
        con.execute("UPDATE video_reach SET imported_at = NULL WHERE video_id='prior'")
        assert rows(health(con, NOW, tmp_path / "db"))["Reach (CTR)"]["state"] == "unknown"
        con.execute("UPDATE video_reach SET ctr = NULL WHERE video_id='prior'")
        assert rows(health(con, NOW, tmp_path / "db"))["Reach (CTR)"]["state"] == "late"


def test_absent_optional_tables_are_not_errors(tmp_path):
    with connect(":memory:") as con:
        result = health(con, NOW, tmp_path / "x.duckdb", None, {})
    checks = rows(result)
    assert checks["Account snapshot"]["state"] == "off"
    assert checks["Planner sync"]["state"] == "off"
    assert "Reporting traffic files" not in checks


def test_imported_research_without_runs_is_not_missing(tmp_path):
    with connect(":memory:") as con:
        seed(con)
        con.execute("CREATE TABLE research_checks(ship VARCHAR, checked DATE, results INT, g DATE)")
        con.execute("INSERT INTO research_checks VALUES ('Thor', '2026-12-16', 5, NULL)")
        checks = rows(health(con, NOW, tmp_path / "x.duckdb", None, {}))
    assert "Ship research" not in checks
    assert checks["Ship research samples"]["state"] == "ok"
