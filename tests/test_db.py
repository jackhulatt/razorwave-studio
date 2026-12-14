from datetime import date, datetime

import pandas as pd

from analytics.db import connect, upsert


def test_upsert_replaces_on_primary_key():
    con = connect(":memory:")
    row = dict(video_id="a", day=date(2026, 1, 1), views=10, minutes_watched=5.0,
               avg_view_duration_s=30.0, avg_view_pct=50.0, subs_gained=1, subs_lost=0,
               likes=1, comments=0, shares=0)
    upsert(con, "video_daily", pd.DataFrame([row]))
    upsert(con, "video_daily", pd.DataFrame([{**row, "views": 12}]))
    assert con.execute("SELECT views FROM video_daily").fetchall() == [(12,)]


def _video(vid, content_type):
    return dict(video_id=vid, title="t", description="", published_at=datetime(2026, 1, 1),
                duration_s=600, was_live=False, privacy="public", tags="", view_count=0,
                like_count=0, comment_count=0, yt_content_type=None, content_type=content_type,
                format="other", game="wows", fetched_at=datetime(2026, 1, 3))


def _day(vid, day, views, minutes):
    return dict(video_id=vid, day=day, views=views, minutes_watched=minutes,
                avg_view_duration_s=0.0, avg_view_pct=0.0, subs_gained=0, subs_lost=0,
                likes=0, comments=0, shares=0)


def test_ypp_views_split_shorts_from_long_form():
    con = connect(":memory:")
    upsert(con, "videos", pd.DataFrame([_video("long", "long"), _video("short", "short"),
                                        _video("live", "live")]))
    upsert(con, "video_daily", pd.DataFrame([
        _day("long", date(2026, 1, 1), 1, 120.0),
        _day("short", date(2026, 1, 1), 50, 600.0),
        _day("live", date(2026, 1, 2), 1, 60.0),
    ]))
    hours = con.execute("SELECT hours_365d FROM v_ypp_watch_hours ORDER BY day").fetchall()
    assert [r[0] for r in hours] == [2.0, 3.0]
    shorts = con.execute("SELECT views_90d FROM v_ypp_shorts_views").fetchall()
    assert shorts == [(50,)]


def test_video_summary_28_day_window():
    con = connect(":memory:")
    upsert(con, "videos", pd.DataFrame([dict(
        video_id="a", title="t", description="", published_at=datetime(2026, 1, 1, 14),
        duration_s=600, was_live=False, privacy="public", tags="", view_count=0, like_count=0,
        comment_count=0, yt_content_type="VIDEO_ON_DEMAND", content_type="long",
        format="idiots_guide", game="wows", fetched_at=datetime(2026, 3, 1))]))
    days = pd.date_range("2026-01-01", periods=40).date
    upsert(con, "video_daily", pd.DataFrame([dict(
        video_id="a", day=d, views=1, minutes_watched=1.0, avg_view_duration_s=60.0,
        avg_view_pct=10.0, subs_gained=0, subs_lost=0, likes=0, comments=0, shares=0)
        for d in days]))
    views_28d, lifetime = con.execute(
        "SELECT views_28d, views_lifetime FROM v_video_summary").fetchone()
    assert (views_28d, lifetime) == (28, 40)


def test_old_databases_get_new_columns(tmp_path):
    import duckdb

    path = tmp_path / "old.duckdb"
    old = duckdb.connect(str(path))
    old.execute("""CREATE TABLE video_daily (video_id VARCHAR, day DATE, views BIGINT,
        minutes_watched DOUBLE, avg_view_duration_s DOUBLE, avg_view_pct DOUBLE,
        subs_gained BIGINT, subs_lost BIGINT, likes BIGINT, comments BIGINT, shares BIGINT,
        PRIMARY KEY (video_id, day))""")
    old.execute("CREATE TABLE video_reach (video_id VARCHAR PRIMARY KEY, impressions BIGINT, ctr DOUBLE)")
    old.execute("INSERT INTO video_daily VALUES ('a', DATE '2026-01-01', 5, 1, 1, 1, 0, 0, 0, 0, 0)")
    old.close()

    con = connect(path)
    cols = {r[0] for r in con.execute("DESCRIBE video_daily").fetchall()}
    assert "engaged_views" in cols
    assert con.execute("SELECT views, engaged_views FROM video_daily").fetchall() == [(5, None)]
    upsert(con, "video_daily", pd.DataFrame([{"video_id": "a", "day": date(2026, 1, 1),
                                              "engaged_views": 3}]))
    # Upserting only engaged views keeps the other columns.
    assert con.execute("SELECT views, engaged_views FROM video_daily").fetchall() == [(5, 3)]


def test_connect_waits_for_the_writer(tmp_path):
    import subprocess
    import sys
    import time

    path = tmp_path / "db.duckdb"
    connect(path).close()
    script = (f"import duckdb, time; c = duckdb.connect({str(path)!r}); "
              "print('ready', flush=True); time.sleep(3)")
    holder = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "ready"
    t0 = time.monotonic()
    con = connect(path, lock_timeout_s=30)
    assert time.monotonic() - t0 > 1  # it waited rather than failing
    con.close()
    holder.wait()
