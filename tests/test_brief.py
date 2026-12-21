from datetime import date, timedelta

import pytest

from analytics.brief import briefing
from analytics.db import connect
from dashboard.brief.__main__ import render


@pytest.fixture
def channel():
    with connect(":memory:") as con:
        con.execute("""
            INSERT INTO channel_daily(day, minutes_watched)
            SELECT current_date - i::INT, 60 FROM range(1,181) t(i)
        """)
        yield con


def upload(con, name, hours, *, privacy="public", game="wows", days=28, hook=.7):
    con.execute("""
        INSERT INTO videos(video_id,title,published_at,format,content_type,privacy,game,duration_s)
        VALUES (?, ?,current_date - 40,'idiots_guide','long',?,?,300)
    """, [name, name, privacy, game])
    con.execute("""
        INSERT INTO video_daily(video_id,day,minutes_watched)
        SELECT ?,current_date - 40 + i::INT, ? * 60 / 28 FROM range(?) t(i)
    """, [name, hours, days])
    con.execute("INSERT INTO video_retention VALUES (?,.1,?,NULL)", [name, hook])


def test_median_and_retention_exclude_self_and_unmatched_uploads(channel):
    for hours in (7, 10, 14):
        upload(channel, str(hours), hours)
    upload(channel, "private", 200, privacy="private")
    upload(channel, "different", 200, game="other")
    upload(channel, "missing", 200, days=27)
    upload(channel, "feature", 20, hook=.4)
    result = briefing(channel)
    feature = next(v for v in result["ideas"] if v["id"] == "feature")
    assert feature["action"] == "Follow-up"
    assert feature["peers"] == feature["hookCount"] == 3
    assert feature["ratio"] == pytest.approx(2)
    assert feature["hookMedian"] == pytest.approx(.7)
    assert "private" not in [v["id"] for v in result["videos"]]
    assert [v["id"] for v in result["ideas"] if v["action"] == "Review"] == ["7"]


def test_missing_day_suppresses_only_affected_periods(channel):
    assert set(briefing(channel)["periods"]) == {7, 28, 90}
    channel.execute("DELETE FROM channel_daily WHERE day = current_date - 30")
    assert set(briefing(channel)["periods"]) == {7}
    channel.execute("DELETE FROM channel_daily")
    with pytest.raises(ValueError, match="No completed"):
        briefing(channel)


def test_small_sample_and_escaped_titles(channel):
    upload(channel, "</script><script>alert(1)</script>", 500)
    upload(channel, "second", 1)
    upload(channel, "third", 2)
    result = briefing(channel, demo=True)
    assert not result["ideas"]
    assert result["end"] == (date.today() - timedelta(days=1)).isoformat()
    assert "<script>alert(1)" not in render(result)
