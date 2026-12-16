"""Synthetic channel data for trying the dashboard without API access.

Every number here is randomly generated. Titles are invented in the channel's
format styles. The dashboard shows a "demo data" banner whenever it reads this file.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

import pandas as pd

from .classify import content_type, video_format, video_game
from .config import Settings
from .db import connect, upsert

SHIPS = ["Hood", "Bismarck", "Atlanta", "Belfast", "Shimakaze", "Montana", "Smolensk",
         "Kleber", "Marceau", "Ohio", "Halland", "Musashi", "Stalingrad", "Somers", "Jean Bart",
         "Puerto Rico", "Thunderer", "Colombo", "Napoli", "Yoshino"]

TEMPLATES = [
    ("{ship} – An Idiot's Guide | World of Warships", 360, 0.45),
    ("{ship}: Worth 52,000 Steel? | WoWS Buyer's Guide", 660, 0.10),
    ("The Best Tier {n} Ships - Quickfire Tier List | World of Warships", 900, 0.10),
    ("I Opened 100 Crates So You Don't Have To | World of Warships", 840, 0.08),
    ("I Asked ChatGPT To Play {ship} - World of Warships", 420, 0.05),
    ("Saturday Ship Requests | World of Warships LIVE", 10800, 0.10),
    ("{ship} did WHAT? #wows", 40, 0.07),
    ("He never saw it coming #warthunder", 30, 0.05),
]

FORMAT_BASE_VIEWS = {"idiots_guide": 1200, "buyers_guide": 400, "tier_list": 5000,
                     "crate_opening": 6000, "experiment": 1000, "stream": 60, "short": 2500,
                     "other": 500}
VIEW_CHANGE = date(2026, 8, 27)
TRAFFIC = ["YT_SEARCH", "SUBSCRIBER", "RELATED_VIDEO", "BROWSE", "SHORTS", "EXT_URL", "NOTIFICATION"]


def _retention_curve(fmt: str, rng: random.Random) -> list[tuple[float, float, float]]:
    """Plausible shape: an early drop, a slow decline, occasional bumps."""
    hook = {"idiots_guide": 0.72, "tier_list": 0.62, "stream": 0.35}.get(fmt, 0.6)
    pts = []
    for i in range(1, 101):
        x = i / 100
        y = hook * math.exp(-1.1 * x) + (1 - hook) * math.exp(-25 * x)
        if 0.45 < x < 0.5 and rng.random() < 0.5:
            y *= 0.9  # a mid-video sag
        y = max(0.02, y + rng.uniform(-0.01, 0.01))
        pts.append((x, y, min(1.0, max(0.0, 0.5 + rng.uniform(-0.25, 0.25)))))
    return pts


def build_demo(settings: Settings, seed: int = 7) -> str:
    rng = random.Random(seed)
    path = settings.demo_db_path
    if path.exists():
        path.unlink()
    con = connect(path)

    today = date.today()
    start = today - timedelta(days=4 * 365)
    videos, daily, retention, traffic, reach = [], [], [], [], []
    weights = [t[2] for t in TEMPLATES]

    for i in range(60):
        tpl, dur, _ = rng.choices(TEMPLATES, weights)[0]
        title = tpl.format(ship=rng.choice(SHIPS), n=rng.choice([6, 8, 10]))
        published = datetime.combine(start + timedelta(days=rng.randint(0, 4 * 365 - 30)),
                                     datetime.min.time()) + timedelta(hours=rng.choice(
                                         [13, 14, 14, 18, 20, 2]))
        was_live = "LIVE" in title
        duration = int(dur * rng.uniform(0.7, 1.4))
        ctype = content_type(duration, was_live, None)
        fmt = video_format(title, ctype)
        vid = f"demo{i:03d}"
        privacy = rng.choices(["public", "unlisted", "private"], [0.9, 0.06, 0.04])[0]
        videos.append(dict(video_id=vid, title=title, description="", published_at=published,
                           duration_s=duration, was_live=was_live, privacy=privacy, tags="",
                           view_count=0, like_count=0, comment_count=0,
                           yt_content_type={"short": "SHORTS", "live": "LIVE_STREAM"}.get(
                               ctype, "VIDEO_ON_DEMAND"),
                           content_type=ctype, format=fmt, game=video_game(title),
                           fetched_at=datetime.now()))

        base = FORMAT_BASE_VIEWS[fmt] * rng.lognormvariate(0, 0.6)
        if published.weekday() == 4:
            base *= 1.2  # Friday uploads do a little better in the demo
        avg_pct = {"short": 85, "stream": 8}.get(fmt, 45) * rng.uniform(0.8, 1.2)
        total = 0
        d = published.date()
        while d <= today - timedelta(days=1):
            age = (d - published.date()).days
            v = int(base * (0.25 * math.exp(-age / 4) + 0.0015) * rng.uniform(0.6, 1.4))
            total += v
            mins = v * duration * avg_pct / 100 / 60
            # Long-form views count from the first frame since 27 Aug 2026; engaged views don't.
            engaged_share = 0.55 if (ctype != "short" and d >= VIEW_CHANGE) else 0.92
            if ctype == "short":
                engaged_share = 0.6
            daily.append(dict(video_id=vid, day=d, views=v, minutes_watched=mins,
                              avg_view_duration_s=duration * avg_pct / 100, avg_view_pct=avg_pct,
                              subs_gained=int(v * 0.004), subs_lost=int(v * 0.001),
                              likes=int(v * 0.03), comments=int(v * 0.004), shares=int(v * 0.002),
                              engaged_views=int(v * engaged_share)))
            d += timedelta(days=1)
        videos[-1]["view_count"] = total

        for x, y, rel in _retention_curve(fmt, rng):
            retention.append(dict(video_id=vid, elapsed_ratio=x, audience_watch_ratio=y,
                                  relative_retention=rel))
        shares = [rng.random() for _ in TRAFFIC]
        if fmt == "short":
            shares[TRAFFIC.index("SHORTS")] *= 8
        if fmt in ("tier_list", "buyers_guide", "idiots_guide"):
            shares[TRAFFIC.index("YT_SEARCH")] *= 3
        for src, s in zip(TRAFFIC, shares, strict=True):
            traffic.append(dict(video_id=vid, source=src, views=int(total * s / sum(shares)),
                                minutes_watched=0.0))
        impressions = int(total * rng.uniform(12, 25))
        reach.append(dict(video_id=vid, impressions=impressions,
                          ctr=round(100 * total / max(impressions, 1) * rng.uniform(0.5, 0.8), 2),
                          imported_at=datetime.now()))

    vdf, ddf = pd.DataFrame(videos), pd.DataFrame(daily)
    upsert(con, "videos", vdf)
    upsert(con, "video_daily", ddf)
    # Split each synthetic day without changing the totals.
    con.execute("""
        INSERT INTO video_playback_daily
        SELECT video_id, day, 'BROWSE', views // 3, engaged_views // 3, minutes_watched / 4
        FROM video_daily WHERE views >= 3
        UNION ALL
        SELECT video_id, day, 'WATCH', views - views // 3, engaged_views - engaged_views // 3,
               IF(views >= 3, minutes_watched * 0.75, minutes_watched)
        FROM video_daily WHERE views > 0
    """)
    upsert(con, "video_retention", pd.DataFrame(retention))
    upsert(con, "video_traffic", pd.DataFrame(traffic))
    upsert(con, "video_reach", pd.DataFrame(reach))

    ddf = ddf.merge(vdf[["video_id", "yt_content_type"]], on="video_id")
    by_type = ddf.groupby(["day", "yt_content_type"], as_index=False)[
        ["views", "minutes_watched"]].sum()
    upsert(con, "channel_daily_by_type", by_type)
    ch = ddf.groupby("day", as_index=False).agg(
        views=("views", "sum"), minutes_watched=("minutes_watched", "sum"),
        subs_gained=("subs_gained", "sum"), subs_lost=("subs_lost", "sum"))
    ch["avg_view_duration_s"] = ch["minutes_watched"] * 60 / ch["views"].clip(lower=1)
    upsert(con, "channel_daily", ch)

    subs = 400
    snaps = []
    for row in ch.itertuples():
        subs += row.subs_gained - row.subs_lost
        snaps.append(dict(snapshot_date=row.day, channel_id="demo", title="Demo channel",
                          subscriber_count=subs, view_count=0, video_count=len(vdf)))
    upsert(con, "channel_snapshots", pd.DataFrame(snaps))
    con.close()
    return str(path)
