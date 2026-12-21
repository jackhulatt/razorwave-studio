import os
from datetime import date, timedelta

import pytest

from analytics.brief import catalogue
from analytics.classify import video_format
from analytics.config import get_settings
from analytics.db import connect
from analytics.opportunities import pitches, rank_ideas
from dashboard.studio.formats import StaleSuggestion, path_for, read_formats, save_format


def idea(title, **changes):
    return dict(
        dict(title=title, tags=["Video"], url="project", status="Idea", archive=False, published=False),
        **changes,
    )


def peers():
    return [
        dict(title=f"Ship {i}", id=str(i), hours=hours, kind="long", game="wows", code="idiots_guide")
        for i, hours in enumerate((10, 20, 300))
    ]


def test_match_topics_without_inventing_search_demand():
    assert video_format("Thor Idiot’s Guide", "long") == "idiots_guide"
    board = [
        idea("Vampire II Idiot’s Guide"),
        idea("Thor Idiot’s Guide"),
        idea("WoWS Bingo", tags=["Challenge"]),
        idea("Other", status="Writing"),
        idea("Published", published=True),
        idea("Archived", archive=True),
    ]
    rows, experiments = rank_ideas(board, peers(), [])
    assert [r["score"] for r in rows] == [40, 40]
    assert rows[0]["possible"] == 65
    assert [v["title"] for v in experiments] == ["WoWS Bingo"]
    terms = [dict(term="WoWS Thor build", views=50), dict(term="author", views=20)]
    rows, _ = rank_ideas(board, peers(), terms)
    assert rows[0]["title"] == "Thor Idiot’s Guide"
    assert rows[0]["signals"]["Search"] == 25
    assert rows[0]["possible"] == 100
    assert rows[1]["signals"]["Search"] == 0
    assert not rank_ideas(board, peers()[:2], terms)[0]


def test_covered_topics_and_existing_plans():
    uploads = peers()
    uploads[0]["title"] = "How to play Thor"
    board = [idea("Thor Idiot's Guide"), idea("Vampire II Idiot's Guide", status="Writing")]
    rows, _ = rank_ideas(board, uploads, [])
    assert rows[0]["signals"]["Coverage"] == 0
    terms = [
        dict(term=s, views=5) for s in ("thor tips", "Vampire II build", "Marseille guide", "WoWS Marseille")
    ]
    result = pitches(board, uploads, terms, [])
    assert len(result) == 1 and "Marseille" in result[0]["title"]


def test_generated_comparisons_require_distinct_successful_guides():
    guides = [
        dict(v, action="Follow-up", ratio=2, title=f"{name} – An Idiot's Guide")
        for v, name in zip(peers(), ["Thor", "Svea", "Svea"], strict=True)
    ]
    assert len(pitches([], guides, [], guides)) == 1
    assert not pitches([idea("Thor vs Svea")], guides, [], guides)


def test_corrections_and_complete_metrics(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    with connect(settings.demo_db_path) as con:
        con.execute("""INSERT INTO videos(video_id,title,privacy,published_at,format,game,content_type)
            VALUES ('abc','Quick guide','public',current_date-40,'other','wows','long')""")
        con.execute("""INSERT INTO video_daily(video_id,day,minutes_watched,views,engaged_views,
                   subs_gained,avg_view_pct) SELECT 'abc',current_date-40+i::INT,60,100,
                   if(i=1,NULL,70),1,40 FROM range(28) t(i)""")
    edit = dict(id="abc", format="idiots_guide", effort=4, demo=True)
    save_format(settings, True, edit)
    if os.name == "posix":
        # The analytics dashboard reads the corrections through Studio's group.
        assert path_for(settings, True).stat().st_mode & 0o777 == 0o640
    assert not read_formats(settings, False)
    with connect(settings.demo_db_path, read_only=True) as con:
        v = catalogue(con, date.today() - timedelta(days=1), read_formats(settings, True))[0]
        assert v["auto"] == "other" and v["code"] == "idiots_guide"
        assert v["hours"] == 28 and v["efficiency"] == 7
        assert v["engaged28"] is None
        assert (v["views28"], v["gained28"], v["perK"], v["viewed28"]) == (2800, 28, 10, 40)
    for bad in (dict(effort=-1), dict(format="bad"), dict(demo=False), dict(id="absent")):
        with pytest.raises(ValueError):
            save_format(settings, True, edit | bad)
    save_format(settings, True, dict(edit, format=None, effort=None))
    assert not read_formats(settings, True)
    suggested = dict(edit, suggestion=True)
    save_format(settings, True, dict(edit, format=None, effort=6))
    with pytest.raises(StaleSuggestion):
        save_format(settings, True, suggested)
    save_format(settings, True, dict(suggested, effort=6))
    with pytest.raises(StaleSuggestion):
        save_format(settings, True, dict(suggested, effort=6, format="other"))
    assert read_formats(settings, True)["abc"] == {"format": "idiots_guide", "effort": 6}


def test_suggest_learns_from_manual_formats():
    from dashboard.studio.formats import suggest

    def row(vid, title, kind="long", auto="other", override=None):
        return dict(id=vid, title=title, kind=kind, auto=auto, override=override)

    rows = [
        row("a", "Every Santa Crate Ship Ranked | World of Warships", override="tier_list"),
        row("b", "Every Halloween Crate Ship Ranked", auto="crate_opening"),
        row("c", "Every Santa Crate Ship Ranked", kind="live"),
        row("d", "Every Premium Ship Ranked", auto="tier_list"),
        row("e", "Bismarck replay"),
        row("f", "Every Santa Crate Ship Ranked", kind="short"),
    ]
    out = suggest(rows)
    assert out["b"]["format"] == "tier_list" and out["b"]["like"].startswith("Every Santa")
    assert 0.34 <= out["b"]["score"] < 1
    # Streams never learn from uploads, matching automatic formats and Shorts are left alone.
    assert set(out) == {"b"}
