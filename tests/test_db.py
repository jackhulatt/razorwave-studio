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


def test_ypp_view_excludes_shorts():
    con = connect(":memory:")
    upsert(con, "channel_daily_by_type", pd.DataFrame([
        dict(day=date(2026, 1, 1), yt_content_type="VIDEO_ON_DEMAND", views=1, minutes_watched=120.0),
        dict(day=date(2026, 1, 1), yt_content_type="SHORTS", views=1, minutes_watched=600.0),
        dict(day=date(2026, 1, 2), yt_content_type="LIVE_STREAM", views=1, minutes_watched=60.0),
    ]))
    rows = con.execute("SELECT day, hours_365d FROM v_ypp_watch_hours ORDER BY day").fetchall()
    assert [r[1] for r in rows] == [2.0, 3.0]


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
