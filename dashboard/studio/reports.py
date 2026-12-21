"""Small, read-only aggregates for Studio's Library, details and opportunities. The analytics
pages themselves are the Streamlit app (dashboard/app.py)."""


def rows(con, query, params=()):
    result = con.execute(query, params)
    keys = [column[0] for column in result.description]
    return [dict(zip(keys, row, strict=True)) for row in result.fetchall()]


def reports(con, end, timezone):
    timing = rows(
        con,
        """
        SELECT video_id, strftime(timezone(?, timezone('UTC', published_at)), '%a') AS weekday,
               views_lifetime AS views, watch_hours_lifetime AS lifetime, impressions, ctr, duration_s
        FROM v_video_summary WHERE privacy='public' AND published_at::DATE <= ?
    """,
        [timezone, end],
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
        timing=timing,
        zone=timezone,
        curves={r["video_id"]: r["curve"] for r in retention},
        terms=terms,
    )
