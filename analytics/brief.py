"""Evidence for a creator's review. All reads share a single database snapshot."""

from collections import defaultdict
from datetime import timedelta
from statistics import median

from analytics.classify import FORMAT_LABELS

# Require observed data on every launch day. A gap may mean missing reports.
CATALOGUE = """
WITH launches AS (
    SELECT v.video_id, count(d.minutes_watched) AS days,
           sum(d.minutes_watched) / 60 AS hours,
           CASE WHEN count(d.views)=28 THEN sum(d.views) END AS views28,
           CASE WHEN count(d.engaged_views)=28 THEN sum(d.engaged_views) END AS engaged28,
           CASE WHEN count(d.subs_gained)=28 THEN sum(d.subs_gained) END AS gained28,
           CASE WHEN count(d.views)=28 AND count(d.avg_view_pct) FILTER (WHERE d.views>0)
                     = count(*) FILTER (WHERE d.views>0)
                THEN sum(d.views*d.avg_view_pct) / nullif(sum(d.views),0) END AS viewed28
    FROM videos v JOIN video_daily d USING (video_id)
    WHERE d.day BETWEEN CAST(v.published_at AS DATE) AND CAST(v.published_at AS DATE) + 27
      AND d.day <= ?
    GROUP BY v.video_id
)
SELECT v.video_id, v.title, CAST(v.published_at AS DATE), v.format, v.content_type,
       v.game, CASE WHEN l.days = 28 THEN l.hours END,
       l.views28, l.engaged28, l.gained28, l.viewed28
FROM videos v LEFT JOIN launches l USING (video_id)
WHERE v.privacy = 'public' AND CAST(v.published_at AS DATE) <= ?
ORDER BY v.published_at DESC, v.video_id
"""


def catalogue(con, end, overrides=None):
    # Retention is a lifetime curve. Only use a measured point near 30 seconds.
    hooks = dict(
        con.execute("""
        SELECT video_id, arg_min(audience_watch_ratio, abs(elapsed_ratio * duration_s - 30))
        FROM video_retention JOIN videos USING (video_id)
        WHERE duration_s >= 60 AND abs(elapsed_ratio * duration_s - 30) <= 5
          AND audience_watch_ratio IS NOT NULL AND privacy = 'public'
        GROUP BY video_id
    """).fetchall()
    )
    videos = []
    groups = defaultdict(list)
    for vid, title, day, auto, kind, game, hours, views, engaged, gained, viewed in con.execute(
        CATALOGUE, [end, end]
    ).fetchall():
        choice = (overrides or {}).get(vid, {})
        fmt = choice.get("format") or auto
        effort = choice.get("effort")
        row = dict(
            id=vid,
            auto=auto,
            kind=kind,
            game=game,
            code=fmt,
            override=choice.get("format"),
            effort=effort,
            efficiency=hours / effort if effort and hours is not None else None,
            views28=views,
            engaged28=engaged,
            gained28=gained,
            viewed28=viewed,
            perK=1000 * gained / views if views and gained is not None else None,
            title=title or vid,
            date=day.isoformat(),
            format=FORMAT_LABELS.get(fmt, "Other"),
            hours=hours,
            baseline=None,
            peers=0,
            ratio=None,
            hook=hooks.get(vid),
            hookMedian=None,
            hookCount=0,
            group=None,
        )
        videos.append(row)
        if hours is not None and game and fmt and fmt != "other" and kind:
            groups[game, fmt, kind].append(row)

    for index, group in enumerate(groups.values()):
        for row in group:
            row["group"] = index
            peer_hooks = [v["hook"] for v in group if v is not row and v["hook"] is not None]
            if row["hook"] is not None and len(peer_hooks) >= 3:
                row.update(hookMedian=median(peer_hooks), hookCount=len(peer_hooks))
            others = [r["hours"] for r in group if r is not row]
            row["peers"] = len(others)
            if len(others) >= 3 and (base := median(others)) > 0:
                row.update(baseline=base, ratio=row["hours"] / base)
    return videos


def briefing(con, demo=False, overrides=None):
    # Anchor at the last reported channel day, even if the pipeline is behind.
    daily = con.execute("""
        SELECT day, minutes_watched / 60, views, subs_gained - subs_lost
        FROM channel_daily WHERE day < current_date
        ORDER BY day DESC LIMIT 180
    """).fetchall()
    if not daily:
        raise ValueError("No completed channel days yet. Refresh analytics and try again.")
    end = daily[0][0]
    videos = catalogue(con, end, overrides)
    periods = {}
    for n in (7, 28, 90):
        rows = daily[: 2 * n][::-1]
        if len(rows) < 2 * n or rows[0][0] != end - timedelta(days=2 * n - 1):
            continue
        periods[n] = [dict(day=d.isoformat(), hours=h, views=v, subs=s) for d, h, v, s in rows]

    ideas = []
    for v in videos:
        ratio = v["ratio"]
        if ratio is None or v["date"] <= (end - timedelta(days=365)).isoformat():
            continue
        if ratio >= 1.5:
            action = "Follow-up"
        elif ratio <= 0.6:
            action = "Review"
        else:
            continue
        ideas.append(dict(**v, action=action))

    # Surface recent decisions first, without assigning fake confidence scores.
    return dict(demo=demo, end=end.isoformat(), periods=periods, videos=videos, ideas=ideas)
