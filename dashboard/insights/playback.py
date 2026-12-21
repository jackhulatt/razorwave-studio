"""Where viewers watched: the watch page, browse features, embeds and so on."""

import pandas as pd
import streamlit as st

from analytics.playback import SUMMARY
from dashboard.insights.common import View, q, tables

LOCATIONS = {"WATCH": "Watch page", "BROWSE": "Browse features"}


def render(view: View) -> None:
    st.caption(
        "Browse includes Home and subscription feeds. A watch-page view can come from a Home "
        "recommendation. Neither location proves a click or autoplay."
    )
    if "video_playback_daily" not in tables():
        st.info("Run the updated daily pipeline to collect playback locations.")
        return
    if view.compare.empty:
        st.info("No videos match the filters.")
        return
    titles = view.compare.sort_values("published_at", ascending=False).set_index("video_id")["title"]
    selected = st.selectbox("Video", titles.index, format_func=titles.get, key="playback_video")
    bounds = q(
        "SELECT min(day) AS lo, max(day) AS hi FROM video_playback_daily WHERE video_id=?", (selected,)
    ).iloc[0]
    if pd.isna(bounds.lo):
        st.info("No playback rows reported yet for this video. Recent dates can be delayed.")
        return
    lo, hi = bounds.lo.date(), bounds.hi.date()
    dates = st.date_input(
        "Playback dates (Pacific time)",
        (lo, hi),
        min_value=lo,
        max_value=hi,
        key=f"playback-{selected}-{hi}",
    )
    if len(dates) != 2:
        return
    split = q(f"SELECT * FROM ({SUMMARY}) WHERE video_id=? ORDER BY views DESC", (*dates, selected))
    if split.empty:
        st.info("No reported playback in this period.")
        return
    split["location"] = split["location"].replace(LOCATIONS)
    st.dataframe(
        split.drop(columns="video_id").rename(
            columns={
                "location": "Location",
                "days": "Days reported",
                "first_day": "First",
                "last_day": "Latest",
                "views": "Views",
                "engaged": "Engaged views",
                "engaged_pct": "Engaged %",
                "hours": "Watch hours",
                "watch_share_pct": "Watch share %",
            }
        ),
        hide_index=True,
    )
    st.caption(
        "Engaged % = engaged views / views. Watch share uses reported minutes. Missing days are "
        "unknown. The publication day can be a partial day."
    )
