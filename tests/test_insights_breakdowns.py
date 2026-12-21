import pandas as pd
import pytest

from analytics.db import connect
from dashboard.insights import common
from dashboard.insights.formats import LAUNCH_DAYS, grouping, launch_curves, length_band
from dashboard.insights.playback import label, mix, totals
from dashboard.insights.search import query_trend, top_queries


def test_published_copy_never_falls_back_to_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RW_STUDIO_USE_COPY", "1")
    monkeypatch.setattr(common, "settings", common.get_settings())
    common.db_path.clear()
    try:
        assert common.db_path() == (tmp_path / "copy" / "razorwave.duckdb", False)
    finally:
        common.db_path.clear()


def test_launch_reports_exclude_gaps_and_partial_measures(monkeypatch):
    with connect(":memory:") as con:
        con.execute("""INSERT INTO videos(video_id, published_at)
            SELECT id, '2026-01-02 01:00:00' FROM (VALUES ('full'), ('gap')) t(id)""")
        con.execute("""INSERT INTO video_daily(video_id, day, views, minutes_watched, likes)
            SELECT video_id, DATE '2026-01-02' + i::INT, 10, 60, if(i=3,NULL,1)
            FROM videos CROSS JOIN range(-1,29) t(i) WHERE video_id='full' OR i<>7""")
        monkeypatch.setattr(common, "q", lambda sql, params: con.execute(sql, params).df())
        daily = common.launch_days(["full", "gap"])
        assert (daily.age.min(), daily.age.max()) == (0, 27)
        totals = common.launch_totals(daily).set_index("video_id")
        assert totals.loc["full", "views"] == 280
        assert totals.loc["full", "hours"] == 28
        assert pd.isna(totals.loc["full", "likes"])
        assert totals.loc["gap"].isna().all()


def test_length_bands():
    assert length_band(9 * 60) == "Under 10 min"
    assert length_band(10 * 60) == "10–20 min"
    assert length_band(45 * 60) == "30–60 min"
    assert length_band(90 * 60) == "Over an hour"
    assert length_band(float("nan")) is None


def test_grouping_keeps_display_order_and_drops_absent_groups():
    videos = pd.DataFrame(
        {
            "format_label": ["Crate opening", "Idiot's Guide"],
            "game": ["wows", "war_thunder"],
            "content_type": ["long", "live"],
            "duration_s": [300, 4000],
            "published_at": pd.to_datetime(["2025-01-01", "2026-01-01"]),
        }
    )
    labels, order = grouping(videos, "Format")
    assert order == ["Idiot's Guide", "Crate opening"]
    labels, order = grouping(videos, "Game and format")
    assert labels.tolist() == ["World of Warships · Crate opening", "War Thunder · Idiot's Guide"]
    assert grouping(videos, "Video type")[1] == ["Long video", "Stream"]
    assert grouping(videos, "Year published")[1] == ["2025", "2026"]
    with pytest.raises(ValueError):
        grouping(videos, "Colour")


def test_launch_curves_need_every_launch_day():
    full = pd.DataFrame({"video_id": "a", "age": range(LAUNCH_DAYS), "views": 10})
    gappy = pd.DataFrame({"video_id": "b", "age": range(0, LAUNCH_DAYS, 2), "views": 100})
    curves = launch_curves(pd.concat([full, gappy]), pd.Series({"a": "G", "b": "G"}), "views")
    assert curves["videos"].max() == 1
    assert curves.loc[curves["day"] == LAUNCH_DAYS, "total"].item() == 10 * LAUNCH_DAYS


def test_playback_mix_and_totals():
    daily = pd.DataFrame(
        {
            "day": pd.to_datetime(["2026-01-05", "2026-01-06", "2026-02-02"]),
            "location": ["Watch page", "Browse features", "Watch page"],
            "views": [10, 0, 5],
            "engaged_views": [8, 0, 5],
            "minutes_watched": [30.0, 10.0, 20.0],
        }
    )
    m = mix(daily, "M")
    january = m[m["period"] == pd.Timestamp("2026-01-01")].set_index("location")["share"]
    assert january.to_dict() == {"Browse features": 0.25, "Watch page": 0.75}
    t = totals(daily).set_index("location")
    assert t.loc["Watch page", "engaged_pct"] == pytest.approx(13 / 15 * 100)
    assert pd.isna(t.loc["Browse features", "minutes_per_view"])
    assert label("SHORTS_FEED") == "Shorts feed"
    assert label("NEW_PLACE") == "New place"


def test_top_queries_and_trend():
    terms = pd.DataFrame(
        {
            "normalised": ["a", "b", "a", "c"],
            "first_day": pd.to_datetime(["2026-01-01", "2026-01-01", "2026-01-08", "2026-01-08"]),
            "views": [5, 9, 7, 1],
            "minutes": [10.0, 9.0, 14.0, 1.0],
        }
    )
    top = top_queries(terms, n=2)
    assert top["normalised"].tolist() == ["b", "a"]  # reversed so the largest sits on top
    trend = query_trend(terms, ["a"])
    assert trend["views"].tolist() == [5, 7]
