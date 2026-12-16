"""YouTube Analytics API v2 report queries (ids=channel==MINE)."""

from __future__ import annotations

import logging
import time
from datetime import date

import pandas as pd
from googleapiclient.errors import HttpError

log = logging.getLogger(__name__)

VIDEO_DAILY_METRICS = [
    "views",
    "estimatedMinutesWatched",
    "averageViewDuration",
    "averageViewPercentage",
    "subscribersGained",
    "subscribersLost",
    "likes",
    "comments",
    "shares",
]


def query(client, *, start: date, end: date, metrics: list[str], dimensions: list[str] | None = None,
          filters: str | None = None, sort: str | None = None, max_results: int | None = None,
          retries: int = 4) -> pd.DataFrame:
    """Run one reports.query call and return a DataFrame with the API's column names."""
    params = {
        "ids": "channel==MINE",
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "metrics": ",".join(metrics),
    }
    if dimensions:
        params["dimensions"] = ",".join(dimensions)
    if filters:
        params["filters"] = filters
    if sort:
        params["sort"] = sort
    if max_results:
        params["maxResults"] = max_results

    for attempt in range(retries):
        try:
            resp = client.reports().query(**params).execute()
            break
        except HttpError as e:
            status = getattr(e.resp, "status", 0)
            if status in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise
        except (TimeoutError, ConnectionError):
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
    cols = [h["name"] for h in resp.get("columnHeaders", [])]
    return pd.DataFrame(resp.get("rows", []), columns=cols)


def try_query(client, **kwargs) -> pd.DataFrame | None:
    """Like query(), but log and return None when YouTube rejects the combination."""
    try:
        return query(client, **kwargs)
    except HttpError as e:
        log.warning("Report skipped (%s): %s", kwargs.get("metrics"), e)
        return None


def channel_daily(client, start: date, end: date) -> pd.DataFrame:
    return query(client, start=start, end=end, dimensions=["day"],
                 metrics=["views", "estimatedMinutesWatched", "averageViewDuration",
                          "subscribersGained", "subscribersLost"], sort="day")


def channel_daily_by_type(client, start: date, end: date) -> pd.DataFrame | None:
    """Daily views and watch time split by Shorts / long-form / live. Feeds the YPP estimate."""
    return try_query(client, start=start, end=end, dimensions=["day", "creatorContentType"],
                     metrics=["views", "estimatedMinutesWatched"], sort="day")


def video_daily(client, video_id: str, start: date, end: date) -> pd.DataFrame:
    return query(client, start=start, end=end, dimensions=["day"], metrics=VIDEO_DAILY_METRICS,
                 filters=f"video=={video_id}", sort="day")


def video_engaged_views(client, video_id: str, start: date, end: date) -> pd.DataFrame | None:
    """Daily engaged views (views past the first few seconds). None if YouTube rejects it.

    Kept apart from video_daily so a rejection can't break the main daily numbers. Engaged
    views were not affected by YouTube's 2025-26 view-counting changes, so they compare
    fairly across 27 Aug 2026 (when long-form views started counting from the first frame).
    """
    return try_query(client, start=start, end=end, dimensions=["day"], metrics=["engagedViews"],
                     filters=f"video=={video_id}", sort="day")


def video_playback(client, video_id: str, start: date, end: date) -> pd.DataFrame | None:
    """Where playback occurred, independently of how the viewer found the video."""
    return try_query(client, start=start, end=end, dimensions=["day", "insightPlaybackLocationType"],
                     metrics=["views", "engagedViews", "estimatedMinutesWatched"],
                     filters=f"video=={video_id}", sort="day")


def video_retention(client, video_id: str, start: date, end: date) -> pd.DataFrame | None:
    return try_query(client, start=start, end=end, dimensions=["elapsedVideoTimeRatio"],
                     metrics=["audienceWatchRatio", "relativeRetentionPerformance"],
                     filters=f"video=={video_id}", sort="elapsedVideoTimeRatio")


def video_traffic(client, video_id: str, start: date, end: date) -> pd.DataFrame | None:
    return try_query(client, start=start, end=end, dimensions=["insightTrafficSourceType"],
                     metrics=["views", "estimatedMinutesWatched"],
                     filters=f"video=={video_id}", sort="-views")
