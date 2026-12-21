"""Small, read-only aggregates for the channel workspace."""

from analytics.config import YPP_SHORTS_VIEWS_90D, YPP_SUBSCRIBERS, YPP_WATCH_HOURS_365D


def rows(con, query, params=()):
    result = con.execute(query, params)
    keys = [column[0] for column in result.description]
    return [dict(zip(keys, row, strict=True)) for row in result.fetchall()]


def reports(con, end, timezone):
    progress = []
    for label, sql, goal in [
        (
            "Subscribers",
            "SELECT subscriber_count FROM channel_snapshots ORDER BY snapshot_date DESC",
            YPP_SUBSCRIBERS,
        ),
        (
            "Watch hours · 365 days",
            "SELECT hours_365d FROM v_ypp_watch_hours WHERE day <= ? ORDER BY day DESC",
            YPP_WATCH_HOURS_365D,
        ),
        (
            "Shorts views · 90 days",
            "SELECT views_90d FROM v_ypp_shorts_views WHERE day <= ? ORDER BY day DESC",
            YPP_SHORTS_VIEWS_90D,
        ),
    ]:
        entry = con.execute(sql + " LIMIT 1", [end] if "?" in sql else []).fetchone()
        progress.append(dict(label=label, value=entry[0] if entry else None, target=goal))
    timing = rows(
        con,
        """
        SELECT video_id, strftime(timezone(?, timezone('UTC', published_at)), '%a') AS weekday,
               views_lifetime AS views, watch_hours_lifetime AS lifetime, impressions, ctr, duration_s
        FROM v_video_summary WHERE privacy='public' AND published_at::DATE <= ?
    """,
        [timezone, end],
    )
    playback = rows(
        con,
        """
        SELECT location, sum(views) AS views, sum(minutes_watched)/60 AS hours
        FROM video_playback_daily JOIN videos USING(video_id)
        WHERE privacy='public' AND day BETWEEN CAST(? AS DATE)-27 AND CAST(? AS DATE)
        GROUP BY location ORDER BY hours DESC
    """,
        [end, end],
    )
    retention = rows(
        con,
        """
        SELECT video_id, list([elapsed_ratio, audience_watch_ratio] ORDER BY elapsed_ratio) AS curve
        FROM video_retention JOIN videos USING(video_id)
        WHERE privacy='public' AND audience_watch_ratio IS NOT NULL GROUP BY video_id
    """,
    )
    terms = rows(
        con,
        """
        WITH latest AS (
            SELECT origin, first_day, last_day FROM search_windows
            WHERE scope='' AND origin='analytics' AND last_day <= ?
            ORDER BY last_day DESC, first_day DESC LIMIT 1
        )
        SELECT first_day, last_day, term, views, minutes FROM search_rows
        JOIN latest USING (origin, first_day, last_day)
        WHERE scope='' AND source='YT_SEARCH' AND term IS NOT NULL
        ORDER BY views DESC LIMIT 25
    """,
        [end],
    )
    return dict(
        goals=progress,
        timing=timing,
        zone=timezone,
        playback=playback,
        curves={r["video_id"]: r["curve"] for r in retention},
        terms=terms,
    )
