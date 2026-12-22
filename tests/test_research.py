import json
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import duckdb
import pandas as pd
import pytest

from analytics import db, guide_ranking, research
from analytics.config import get_settings
from dashboard.studio.research import compare
from dashboard.studio.research import research as report


def test_full_age_only_and_aliases(tmp_path):
    with db.connect(tmp_path / "test.duckdb") as con:
        con.execute("""
        INSERT INTO videos(video_id,title,duration_s,format,game,privacy,content_type,published_at)
        VALUES ('id','ST VINCENT – An Idiot''s Guide',400,'idiots_guide','wows','public','long',
        '2025-01-02 01:00:00')""")
        con.execute("""INSERT INTO video_daily(video_id,day,views,minutes_watched)
            SELECT 'id', date '2025-01-01'+i::int,10,60 FROM range(90) t(i) WHERE i<>42""")
        past = con.execute(guide_ranking.HISTORY).df()
        assert past.hours_30.iloc[0] == 30 and past.views_30.iloc[0] == 300
        assert pd.isna(past.hours_90.iloc[0])
    (tmp_path / "owned_cache.json").write_text('{"ids":[1]}')
    (tmp_path / "owned.toml").write_text('remove=["St Vincent"]\nadd=["Ohio"]')
    ships = guide_ranking.fleet(
        pd.DataFrame(
            dict(
                ship=["St. Vincent", "Ohio"],
                ship_id=[1, 2],
                tier=[10, 10],
                route=["Tech tree", "Unknown"],
                **{"class": ["Battleship"] * 2},
            )
        ),
        tmp_path,
    )
    terms = pd.DataFrame({"term": ["wows saint vincent"], "views": [11]})
    ships, _, _ = guide_ranking.annotate(ships, past, terms)
    ships = ships.set_index("ship")
    assert ships.owned.to_dict() == {"St. Vincent": False, "Ohio": True}
    assert ships.covered.to_dict() == {"St. Vincent": True, "Ohio": False}
    assert ships.loc["Ohio", "route"] == "Research Bureau"
    assert ships.loc["St. Vincent", "search_views"] == 11 and pd.isna(ships.loc["Ohio", "search_views"])


def test_extra_guides_no_double_count_and_stale():
    now = pd.Timestamp("2026-01-01")
    ships = pd.DataFrame({"ship": ["Ohio", "Unseen"], "search_views": [None, 12]})
    checks = pd.DataFrame({"ship": ["Ohio"], "checked": [now], "guide_checked": [now]})
    videos = pd.DataFrame(
        dict(
            ship=["Ohio"] * 7,
            creator=list("abcabcd"),
            views=[100] * 3 + [200] * 3 + [9999],
            published=[now - pd.Timedelta(days=40)] * 3 + [now] * 4,
            guide=[False] * 6 + [True],
            extra=[False] * 6 + [True],
        )
    )

    def rank(days=90, age=0):
        return guide_ranking.rank(ships, checks, videos, days, now + pd.Timedelta(days=age)).set_index("ship")

    ranked = rank()
    assert ranked.loc["Ohio", "priority"] == 75 and ranked.loc["Ohio", "rising"]
    assert ranked.loc["Unseen", "status"] == "Unchecked"
    assert rank(30).priority.isna().all() and rank(age=8).priority.isna().all()
    checks["guide_checked"] = pd.NaT
    assert rank().priority.isna().all()


def test_weekly_atomic_quota_and_filtering():
    con = duckdb.connect()
    con.execute(db.SCHEMA)
    con.execute("INSERT INTO channel_snapshots(snapshot_date,channel_id) VALUES (today(),'me')")
    con.execute("CREATE TABLE wg_ships AS SELECT 'Ohio' AS name")
    client = MagicMock()
    client.search().list().execute.return_value = {"items": [{"id": {"videoId": str(i)}} for i in range(5)]}

    def video(i, title, channel="other"):
        return dict(
            id=str(i),
            snippet=dict(
                title=title,
                description="WoWS",
                channelTitle="Creator",
                channelId=channel,
                publishedAt="2026-01-01",
            ),
            contentDetails={"duration": "PT8M"},
        )

    client.videos().list().execute.return_value = {
        "items": [
            video(0, "Ohio Guide"),
            video(1, "Ohio", "me"),
            video(2, "Ohio Legends"),
            video(3, "Ohioan"),
            dict(video(4, "Ohio"), liveStreamingDetails={}),
        ]
    }
    now = date(2026, 1, 3)
    assert research.refresh(con, client, now, ["Ohio"]) == "1 ships refreshed"
    assert con.execute("SELECT title,guide,extra FROM research_videos").fetchall() == [
        ("Ohio Guide", True, False)
    ]
    assert research.refresh(con, client, now + timedelta(days=6), ["Ohio"]) == "0 ships refreshed"
    client.search().list().execute.side_effect = [{"items": []}, RuntimeError("quota")]
    with pytest.raises(RuntimeError, match="quota"):
        research.refresh(con, client, now + timedelta(days=7), ["Ohio"])
    assert con.execute("SELECT checked FROM research_checks").fetchone() == (now,)
    assert con.execute("SELECT count(*) FROM research_videos").fetchone() == (1,)
    con.close()


def test_daily_budget_counts_failed_calls_and_survives_reopen(tmp_path):
    path = tmp_path / "test.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute(research.SCHEMA)
        budget = research.Budget(con)
        call = MagicMock()
        call.execute.side_effect = RuntimeError("API")
        for _ in range(20):
            with pytest.raises(RuntimeError, match="API"):
                budget.fetch(call, "search")
    with duckdb.connect(str(path)) as con:
        with pytest.raises(RuntimeError, match="budget"):
            research.Budget(con).fetch(call, "search")
        assert call.execute.call_count == 20
        assert research.Budget(con).remaining("other") == 60


def test_aged_baseline_excludes_self_and_repeat_observations():
    today = date(2026, 12, 22)

    def point(vid, age, views, ago=0):
        return dict(
            video_id=vid,
            published=today - timedelta(days=age + ago),
            checked=today - timedelta(days=ago),
            views=views,
        )

    items = [
        point("focus", 10, 300),
        point("focus", 9, 290, 1),
        point("a", 10, 100, 1),
        point("a", 9, 30000, 2),
        point("b", 11, 200, 1),
        point("c", 8, 150, 1),
        point("old", 47, 5000, 1),
    ]
    (row,) = compare(items)
    assert (row["ratio"], row["peers"], row["baseline"], row["delta"]) == (2, 3, 150, 10)
    assert compare(items[:5])[0]["ratio"] is None


def test_tracked_creator_and_private_filter(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    defaults = research.tracked(settings)
    assert research.validate_refs(defaults) and len(defaults) == 5
    edit = dict(previous=defaults, refs=["@creator"], demo=False)
    research.save_creators(settings, False, edit)
    with pytest.raises(ValueError):
        research.save_creators(settings, False, edit)
    for bad in (["invalid"], ["@Name", "@name"], ["../bad"], ["@abc"] * 14):
        with pytest.raises(ValueError):
            research.validate_refs(bad)
    assert research.tracked(settings, True) == []
    today = datetime.now(UTC).date()
    with db.connect(settings.db_path) as con:
        con.execute(research.SCHEMA)
        client = MagicMock()
        client.channels().list().execute.return_value = {
            "items": [
                dict(
                    id="test",
                    snippet={"title": "Example"},
                    contentDetails={"relatedPlaylists": {"uploads": "list"}},
                )
            ]
        }
        client.playlistItems().list().execute.return_value = {
            "items": [{"contentDetails": {"videoId": v}} for v in ("vid", "hidden", "stream")]
        }
        item = dict(
            id="vid",
            snippet=dict(channelId="test", title="Ohio", publishedAt=today.isoformat()),
            status=dict(privacyStatus="public"),
            contentDetails=dict(duration="PT6M"),
            statistics=dict(viewCount="15"),
        )
        client.videos().list().execute.return_value = {
            "items": [
                item,
                dict(item, id="hidden", status=dict(privacyStatus="private")),
                dict(item, id="stream", liveStreamingDetails={}),
            ]
        }
        research.collect_creator(con, client, today, "@creator", "own", lambda x: x)
        assert con.execute("SELECT video_id FROM creator_uploads").fetchall() == [("vid",)]
        assert research.Budget(con).remaining("other") == 57
    out = report(settings, False)
    assert out["creators"][0]["uploads"][0]["duration_s"] == 360
    json.dumps(out, default=str, allow_nan=False)


def test_ranked_evidence_and_prior_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    today = datetime.now(UTC).date()
    with db.connect(settings.db_path) as con:
        con.execute(research.SCHEMA)
        con.execute("INSERT INTO research_checks VALUES ('Ohio',?,5,?)", [today, today])
        for i in range(5):
            con.execute(
                "INSERT INTO research_videos VALUES ('Ohio',?,?,?, ?,?,false,false)",
                [str(i), "Ohio", f"Creator {i}", today - timedelta(days=30), i + 100],
            )
        con.execute(
            "INSERT INTO research_history SELECT ship,video_id,title,creator,published,"
            "views-20,guide,extra,? FROM research_videos",
            [today - timedelta(days=8)],
        )
        for days in (30, 90):
            con.execute(
                "INSERT INTO search_windows VALUES ('research','',?,?,'fixture',now())",
                [today - timedelta(days=days - 1), today],
            )
            con.execute(
                "INSERT INTO search_rows(origin,scope,first_day,last_day,source,term,views) "
                "VALUES ('research','',?,?,'YT_SEARCH','Ohio tips',?)",
                [today - timedelta(days=days - 1), today, days],
            )
    result = report(settings, False)
    (row,) = result["ships"]
    assert row["priority"] == 102 and row["movement"]["growth"] == 20
    assert row["search_views"] == 90 and row["examples"][0]["video_id"] == "4"
    json.dumps(result, default=str, allow_nan=False)


def test_research_schedule_and_history_migration(tmp_path, monkeypatch):
    from analytics import strategy

    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RW_RESEARCH", "1")
    monkeypatch.delenv("RW_BULK", raising=False)
    settings = get_settings()
    api = MagicMock()
    api.search().list().execute.return_value = {"items": []}
    api.channels().list().execute.return_value = {"items": []}
    monkeypatch.setattr(strategy, "build_clients", lambda s: (api, None))
    monkeypatch.setattr(research, "build_clients", lambda s: (api, None))
    monkeypatch.setattr(strategy.search, "refresh", lambda *args: None)
    monkeypatch.setattr(strategy, "weekly", lambda *args: None)
    lookups = MagicMock()
    monkeypatch.setattr(research, "collect", lookups)
    with db.connect(settings.db_path) as con:
        con.execute("INSERT INTO channel_snapshots(snapshot_date,channel_id) VALUES (current_date,'own')")
        con.execute("CREATE TABLE wg_ships AS SELECT 'Ohio' AS name")
        con.execute(research.SCHEMA)
        con.execute("INSERT INTO research_checks VALUES ('Ohio',current_date-10,1,current_date-10)")
        con.execute(
            "INSERT INTO research_videos VALUES ('Ohio','abc','title','Creator',current_date-12,"
            "100,false,false)"
        )
    api.reset_mock()
    strategy.scheduled(settings, daily=False)
    assert not api.channels.called
    strategy.scheduled(settings)
    assert lookups.call_count == 3
    with db.connect(settings.db_path) as con:
        assert con.execute("SELECT views FROM research_history").fetchone() == (100,)
        assert con.execute("SELECT count(*) FROM research_videos").fetchone() == (0,)
        assert con.execute("SELECT count(*) FROM creator_checks WHERE status='ValueError'").fetchone() == (5,)
        assert con.execute("SELECT status FROM pipeline_runs WHERE mode='research'").fetchone() == ("error",)
        assert dict(con.execute("SELECT bucket,calls FROM research_calls").fetchall()) == {
            "search": 2,
            "other": 5,
        }
