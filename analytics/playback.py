"""Summarise reported Pacific days without mixing playback with discovery."""

SUMMARY = """
WITH totals AS (
    SELECT video_id, location, count(*) AS days, min(day) AS first_day, max(day) AS last_day,
           sum(views)::BIGINT AS views, sum(engaged_views)::BIGINT AS engaged,
           sum(minutes_watched) AS minutes
    FROM video_playback_daily
    WHERE day BETWEEN ? AND ?
    GROUP BY video_id, location
)
SELECT video_id, location, days, first_day, last_day, views, engaged,
       round(100.0 * engaged / nullif(views, 0), 1) AS engaged_pct,
       round(minutes / 60, 2) AS hours,
       round(100.0 * minutes / nullif(sum(minutes) OVER (PARTITION BY video_id), 0), 1)
           AS watch_share_pct
FROM totals
"""
