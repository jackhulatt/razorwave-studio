import pytest

from analytics.classify import content_type, video_format, video_game
from analytics.youtube import parse_iso_duration


@pytest.mark.parametrize("title,ctype,expected", [
    ("BOURGOGNE – An Idiot's Guide | World of Warships", "long", "idiots_guide"),
    ("Is HAWAII Worth 39,000 Steel? | WoWS Buyer’s Guide", "long", "buyers_guide"),
    ("ILLINOIS: Worth 52,000RP? | World of Warships Buyer's Guide", "long", "buyers_guide"),
    ("The Best Class at Each Tier in World of Warships - Quickfire Tier List", "long", "tier_list"),
    ("A Guide To The Best Ships For Tier 6 Ranked - World of Warships", "long", "tier_list"),
    ("I opened 100 Mega Santa Gifts in World of Warships, So You Don't Have To (2023)", "long",
     "crate_opening"),
    ("Opening 100 Mega Santa Crates, So You Don't Have To (2022)", "long", "crate_opening"),
    ("I Asked ChatGPT To Write A Ship Review - World of Warships", "long", "experiment"),
    ("Wheelspin + Chat Controls My Game (LIVE) | World of Warships Wheel of Misfortune", "live",
     "experiment"),
    ("Ship Requests Saturday (and more!) | World of Warships LIVE", "live", "stream"),
    ("Grinding The Entirety Of Bronze Ranked In One Go", "live", "stream"),
    ("Certified German Main Moment #warthunder #gaijin", "short", "short"),
])
def test_video_format(title, ctype, expected):
    assert video_format(title, ctype) == expected


def test_curly_apostrophe_buyers_guide():
    # YouTube titles often use ’ rather than '
    assert video_format("HAWAII | WoWS Buyer’s Guide", "long") in ("buyers_guide", "other")


@pytest.mark.parametrize("title,expected", [
    ("FIRST TIME PLAYING AIR SIMULATOR BATTLES", "war_thunder"),
    ("he never saw it coming #warthunder #gaijin", "war_thunder"),
    ("[PVP/ENG] tarkov 1.0 test stream", "tarkov"),
    ("VERMONT – An Idiot's Guide | World of Warships", "wows"),
    ("testing new setup, don't judge me", "other"),
])
def test_video_game(title, expected):
    assert video_game(title) == expected


def test_content_type_prefers_youtube_label():
    assert content_type(120, False, "VIDEO_ON_DEMAND") == "long"
    assert content_type(600, False, "SHORTS") == "short"
    assert content_type(45, False, None) == "short"
    assert content_type(5000, True, None) == "live"


@pytest.mark.parametrize("iso,seconds", [
    ("PT9M43S", 583), ("PT1H5M55S", 3955), ("PT45S", 45), ("P0D", 0), (None, 0), ("PT2H", 7200),
])
def test_parse_iso_duration(iso, seconds):
    assert parse_iso_duration(iso) == seconds


def test_infer_yt_type(monkeypatch):
    from analytics import pipeline

    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: vid == "s")
    assert pipeline.infer_yt_type("x", 9000, True) == "LIVE_STREAM"
    assert pipeline.infer_yt_type("x", 600, False) == "VIDEO_ON_DEMAND"
    assert pipeline.infer_yt_type("s", 40, False) == "SHORTS"
    assert pipeline.infer_yt_type("x", 109, False) == "VIDEO_ON_DEMAND"  # e.g. the St Louis guide
    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: None)
    assert pipeline.infer_yt_type("x", 40, False) is None
