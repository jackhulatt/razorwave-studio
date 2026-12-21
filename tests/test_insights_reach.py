from datetime import date, timedelta

import pandas as pd
import pytest

from analytics.brief import briefing
from analytics.db import connect
from dashboard.insights.common import mark_releases, releases
from dashboard.insights.engagement import per_thousand
from dashboard.insights.reach import launch_impressions, quadrant, source_label, source_mix, tail_scores
from dashboard.insights.retention import benchmark
from dashboard.insights.ships import compare, gaps, own_ship_videos


def test_quadrant_splits_on_both_medians():
    assert quadrant(6, 0.7, 5, 0.6) == "Clicks and keeps viewers"
    assert quadrant(6, 0.5, 5, 0.6) == "Clicks, then viewers leave"
    assert quadrant(4, 0.7, 5, 0.6) == "Keeps viewers, few clicks"
    assert quadrant(4, 0.5, 5, 0.6) == "Few clicks, viewers leave"


def test_source_labels_and_mix_fold_small_sources():
    assert source_label("YT_SEARCH") == "YouTube search"
    assert source_label("SOME_NEW") == "Some new"
    traffic = pd.DataFrame(
        {
            "format_label": ["A", "A", "A", "B"],
            "source": ["x", "y", "z", "x"],
            "views": [60, 30, 10, 50],
        }
    )
    mix = source_mix(traffic, top=2).set_index(["format_label", "source"])["share"]
    assert mix["A", "x"] == pytest.approx(0.6)
    assert mix["A", "Other"] == pytest.approx(0.1)
    assert mix["B", "x"] == 1


def test_tail_scores_compare_recent_with_launch():
    end = pd.Timestamp("2026-12-01")
    days = pd.date_range(end - pd.Timedelta(days=99), end)
    daily = pd.DataFrame({"video_id": "a", "day": days, "age": range(100), "views": 10})
    daily.loc[daily["age"] < 28, "views"] = 20
    s = tail_scores(daily, "views", end).iloc[0]
    assert s["launch"] == 560
    assert s["recent"] == 280
    assert s["after"] == 720
    assert s["recent_share"] == pytest.approx(0.5)
    for gap in (0, 99):
        missing = tail_scores(daily.drop(index=gap), "views", end).iloc[0]
        assert pd.isna(missing["recent_share"])
    daily.loc[daily["age"] >= 72, "views"] = 0
    assert tail_scores(daily, "views", end).iloc[0]["recent_share"] == 0


def test_launch_impressions_only_counts_launches_inside_the_reports():
    reach = pd.DataFrame(
        {
            "video_id": ["new", "new", "new", "old"],
            "day": pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-01"]),
            "impressions": [100, 50, 25, 999],
            "clicks": [5, 2, 1, 50],
        }
    )
    videos = pd.DataFrame(
        {
            "video_id": ["new", "old"],
            # 18:00 UTC is 10:00 in Los Angeles, so the launch day is 1 Dec.
            "published_at": pd.to_datetime(["2026-12-01 18:00", "2026-11-01 18:00"]),
        }
    )
    out = launch_impressions(reach, videos)
    assert out["video_id"].unique().tolist() == ["new"]
    assert out["age"].tolist() == [0, 1, 2]
    assert out["total"].tolist() == [100, 150, 175]
    assert launch_impressions(reach.drop(index=1), videos)["total"].tolist() == [100]


def test_per_thousand_rates_skip_videos_without_views():
    counts = pd.DataFrame(
        {
            "video_id": ["a", "b"],
            "views": [2000, 0],
            "engaged_views": [1000, 0],
            "subs_gained": [12, 1],
            "subs_lost": [2, 0],
            "likes": [40, 1],
            "comments": [4, 0],
            "shares": [2, 0],
        }
    )
    out = per_thousand(counts, "engaged_views").set_index("video_id")
    assert out.loc["a", "net_subs_per_1k"] == 10
    assert out.loc["a", "likes_per_1k"] == 40
    assert pd.isna(out.loc["b", "likes_per_1k"])


def test_benchmark_averages_reported_points():
    assert benchmark(pd.DataFrame({"relative_retention": [0.4, 0.6, None]})) == pytest.approx(0.5)
    assert benchmark(pd.DataFrame({"relative_retention": [None]})) is None


def mine(title, views, published="2026-10-01"):
    return dict(
        video_id=title,
        title=title,
        content_type="long",
        privacy="public",
        public_view_count=views,
        published_at=pd.Timestamp(published, tz="UTC"),
    )


def test_ship_comparison_ranks_your_best_video_against_the_field():
    videos = pd.DataFrame(
        [
            mine("Yamato guide", 500),
            mine("Yamato again", 100),
            mine("Montana – how to play", 50),
            mine("Crate opening", 9000),
        ]
    )
    own = own_ship_videos(videos, ["Yamato", "Montana", "Smolensk"])
    assert sorted(own["ship"]) == ["Montana", "Yamato", "Yamato"]
    field = pd.DataFrame(
        {
            "ship": ["Yamato"] * 3 + ["Montana"] * 3 + ["Smolensk"] * 2,
            "views": [1000, 300, 200, 10, 20, 30, 400, 800],
            "guide": [True, False, False, True, True, True, True, False],
            "published": pd.to_datetime(["2026-01-01"] * 6 + ["2026-06-01", "2024-01-01"]),
        }
    )
    field["per_day"] = field["views"]
    table = compare(field, own, "views").set_index("ship")
    assert table.loc["Yamato", "title"] == "Yamato guide"
    assert table.loc["Yamato", "rank"] == 2
    assert table.loc["Yamato", "of"] == 4
    assert table.loc["Yamato", "median"] == 300
    assert table.loc["Montana", "rank"] == 1
    open_ships = gaps(field, set(own["ship"]), pd.Series({"Smolensk": pd.Timestamp("2026-12-01")}))
    row = open_ships.set_index("ship").loc["Smolensk"]
    assert row["guides"] == 1
    assert row["recent_guides"] == 1
    assert row["median"] == 600


def test_releases_mark_public_uploads_and_streams_only():
    videos = pd.DataFrame(
        {
            "title": ["up", "live", "private", "old"],
            "content_type": ["long", "live", "long", "long"],
            "privacy": ["public", "public", "private", "public"],
            "published_at": pd.to_datetime(
                ["2026-12-02 19:00", "2026-12-03 20:00", "2026-12-02 10:00", "2026-01-01 10:00"]
            ),
        }
    )
    marks = releases(videos, "2026-12-01", "2026-12-05")
    assert marks["kind"].tolist() == ["Upload", "Stream"]
    import plotly.graph_objects as go

    fig = mark_releases(go.Figure(), videos, "2026-12-01", "2026-12-05")
    assert [t.name for t in fig.data] == ["Uploads", "Streams"]


@pytest.fixture
def channel():
    with connect(":memory:") as con:
        con.execute("""
            INSERT INTO channel_daily(day, minutes_watched)
            SELECT current_date - i::INT, 60 FROM range(1,181) t(i)
        """)
        yield con


def add(con, name, age, per_day, days=None):
    con.execute(
        """INSERT INTO videos(video_id,title,published_at,format,content_type,privacy,game,duration_s)
           VALUES (?, ?, current_date - ?, 'idiots_guide', 'long', 'public', 'wows', 300)""",
        [name, name, age],
    )
    con.execute(
        "INSERT INTO video_daily(video_id,day,minutes_watched) "
        "SELECT ?, current_date - ? + i::INT, ? * 60 FROM range(?) t(i)",
        [name, age, per_day, days if days is not None else min(age, 40)],
    )


def test_pace_compares_new_uploads_with_peers_at_the_same_age(channel):
    for i, rate in enumerate((1, 2, 3)):
        add(channel, f"peer{i}", 60, rate)
    add(channel, "fast", 6, 5)
    add(channel, "slow", 6, 0.5)
    add(channel, "steady", 6, 2)
    add(channel, "gap", 6, 2, days=4)
    rows = {r["id"]: r for r in briefing(channel)["pace"]}
    # Yesterday is the last reported day: publication day plus five more.
    assert rows["fast"]["days"] == 6
    assert rows["fast"]["status"] == "Ahead"
    assert rows["fast"]["baseline"] == pytest.approx(12)
    assert rows["slow"]["status"] == "Behind"
    assert rows["steady"]["status"] == "On pace"
    assert "gap" not in rows
    assert not any(r.startswith("peer") for r in rows)


def test_pace_needs_three_peers(channel):
    add(channel, "peer", 60, 1)
    add(channel, "new", 6, 1)
    assert briefing(channel)["pace"][0]["status"] == "Too few peers"
    assert (date.today() - timedelta(days=1)).isoformat() == briefing(channel)["end"]
