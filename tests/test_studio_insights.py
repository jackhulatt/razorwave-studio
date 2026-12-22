from datetime import date, timedelta
from statistics import median

import pytest

from analytics import search
from analytics.brief import briefing
from analytics.config import get_settings
from analytics.db import connect
from dashboard.studio import feedback, insights
from dashboard.studio.formats import StaleSuggestion

END = date(2026, 12, 19)


@pytest.mark.parametrize("rule", insights.RULES)
def test_thresholds_and_directional_suppression(rule):
    def make(value):
        return insights.finding(
            rule, "one", "title", [["test", value, None]], [["peer", 10, None]], "group", END, END
        )

    assert make(10.1) is None
    assert make(20)["key"] == make(25)["key"]
    assert make(20)["key"] != make(1)["key"]


def test_counting_change_and_small_denominators():
    video = dict(hours=30, effort=None, views28=1000, hook=None, viewed28=30, date="2026-08-15", gained28=20)
    assert "subs" not in insights.measurements(video, {}, END)
    video.update(date="2026-09-01")
    assert insights.measurements(video, {}, END)["subs"] == 20
    video.update(views28=499)
    assert insights.measurements(video, {}, END) == {"launch": 30}


def test_upload_rules(tmp_path):
    with connect(tmp_path / "rules.db") as con:
        con.execute("INSERT INTO channel_daily(day) VALUES (?)", [END])
        overrides = {}
        for i in range(10):
            vid = f"vid{i}"
            first = END - timedelta(days=5 if i == 9 else 45 + i)
            fmt = "idiots_guide" if i < 4 or i == 9 else "buyers_guide"
            factor = 2 if i in (0, 9) else 1 if i < 4 else 0.25
            con.execute(
                """INSERT INTO videos(video_id,title,published_at,game,format,content_type,privacy,duration_s)
                VALUES (?,?,?,'wows',?,'long','public',300)""",
                [vid, vid, first, fmt],
            )
            con.execute(
                """INSERT INTO video_daily(video_id,day,minutes_watched,views,avg_view_pct,
                subs_gained,likes,comments,shares)
                SELECT ?,?::DATE+j::INT,?,100,?,?,?,?,? FROM range(?) t(j)""",
                [vid, first, 60 * factor, 30 * factor, *([2 if i == 0 else 1] * 4), 6 if i == 9 else 28],
            )
            con.execute("INSERT INTO video_retention VALUES (?,0.1,?,NULL)", [vid, 0.4 * factor])
            con.execute("INSERT INTO video_reach VALUES (?,2000,?,?)", [vid, 4 * factor, END])
            overrides[vid] = {"effort": 2}

        def run():
            data = briefing(con, False, overrides)
            return [r for r in insights.upload_rules(con, data, END, END) if r]

        result = run()
        assert {r["rule"] for r in result} == insights.RULES.keys() - {"evergreen", "search"}
        for row in result:
            assert row["base"] == median(v[1] for v in row["peers"])
            assert row["current"] == median(v[1] for v in row["sample"])
            assert not {v[2] for v in row["peers"]}.intersection(v[2] for v in row["sample"])
        early = next(r for r in result if r["rule"] == "pace")
        assert (early["current"], early["base"]) == (12, 6)
        con.execute("UPDATE video_reach SET imported_at=imported_at-INTERVAL 36 DAY")
        con.execute("DELETE FROM video_daily WHERE video_id='vid9' AND day=?", [END])
        con.execute("UPDATE video_daily SET comments=NULL WHERE video_id='vid0'")
        del overrides["vid0"]
        assert not {"pace", "ctr", "comments", "return"}.intersection(r["rule"] for r in run())
        con.execute("UPDATE videos SET game='other_game' WHERE video_id='vid1'")
        assert not [r for r in run() if r["title"] == "vid0"]


def test_trends_require_both_observations(tmp_path):
    with connect(tmp_path / "trend.db") as con:
        data = {"videos": [dict(id="a", date="2025-12-01", title="Example")]}
        con.execute(
            """INSERT INTO video_daily(video_id,day,minutes_watched)
            SELECT 'a', ?::DATE-i::INT, if(i<28,30,60) FROM range(56) t(i)""",
            [END],
        )
        for days, views in [(7, 15), (0, 40)]:
            last = END - timedelta(days=days)
            search.save(
                con,
                ("analytics", "", last - timedelta(days=6), last),
                "fixture",
                [("YT_SEARCH", "Ohio", views, 20, None, None, None, None, None)],
            )

        def run():
            return {r["rule"]: r for r in insights.trend_rules(con, data, END, END) if r}

        assert run()["search"]["base"] == 15
        assert run()["evergreen"]["current"] == 14
        assert not run()["evergreen"]["higher"]
        con.execute("DELETE FROM video_daily WHERE day=?", [END])
        con.execute("DELETE FROM search_rows WHERE last_day=?", [END])
        assert run() == {}


def test_feedback_keeps_saved_evidence_and_rejects_races(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    records = [dict(key="fixture", version="v1", current=10)]
    monkeypatch.setattr(feedback, "generate", lambda *_: ("2026-12-19", records))
    edit = dict(demo=True, key="fixture", version="v1", stamp="", decision="Investigate")
    with pytest.raises(ValueError):
        feedback.decide(settings, False, edit)
    with pytest.raises(ValueError):
        feedback.decide(settings, True, dict(edit, decision="unknown"))
    with pytest.raises(StaleSuggestion):
        feedback.decide(settings, True, dict(edit, version="old"))
    feedback.decide(settings, True, edit)
    with pytest.raises(StaleSuggestion):
        feedback.decide(settings, True, edit)
    records[0].update(version="v2", current=25)
    book = feedback.inbox(settings, True)
    assert not book["items"] and book["history"][0]["current"] == 10
    assert feedback.inbox(settings, False)["items"] == records
    for decision in (*feedback.ACTIONS, "Restore"):
        stamp = feedback.inbox(settings, True)["history"][0]["stamp"]
        feedback.decide(settings, True, dict(edit, decision=decision, stamp=stamp))
    assert feedback.inbox(settings, True)["items"] == records
