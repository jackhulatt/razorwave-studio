"""Named periods of the channel's history, used as dashboard filters."""

from __future__ import annotations

from datetime import date

import pandas as pd

# YouTube started counting long-form views from the first frame on this date (~1.7-1.9x more
# views than before). Compare across it on engaged views or watch hours, not views.
VIEW_COUNT_CHANGE = date(2026, 8, 27)


def detect_comeback(videos: pd.DataFrame, game: str = "wows", min_gap_days: int = 180) -> date | None:
    """First upload of `game` after the longest break (at least min_gap_days) between its uploads.

    For Razorwave that is the WoWS return after the two-year break. Override it with
    RW_COMEBACK_DATE if the detected date is not the one you mean.
    """
    pub = pd.to_datetime(videos.loc[videos["game"] == game, "published_at"]).sort_values()
    if len(pub) < 2:
        return None
    gaps = pub.diff()
    i = gaps.idxmax()
    if gaps[i] < pd.Timedelta(days=min_gap_days):
        return None
    return pub[i].date()


def comeback_date(videos: pd.DataFrame, override: str | None = None) -> date | None:
    if override:
        return date.fromisoformat(override)
    return detect_comeback(videos)
