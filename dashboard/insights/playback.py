"""Where viewers watched: the watch page, browse features, embeds and so on."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.playback import SUMMARY
from dashboard.insights.common import SERIES, View, mark_releases, q, style, tables

LOCATIONS = {
    "WATCH": "Watch page",
    "BROWSE": "Browse features",
    "SHORTS_FEED": "Shorts feed",
    "EMBEDDED": "Embedded elsewhere",
    "CHANNEL": "Channel page",
    "IMMERSIVE_LIVE_FEED": "Live feed",
}
ORDER = list(LOCATIONS.values())
GRAINS = {"Week": "W", "Month": "M", "Quarter": "Q"}


def label(location: str) -> str:
    return LOCATIONS.get(location, location.replace("_", " ").capitalize())


def mix(daily: pd.DataFrame, grain: str) -> pd.DataFrame:
    """Views and watch time per location per period, with each location's share of the period."""
    d = daily.copy()
    d["period"] = pd.to_datetime(d["day"]).dt.to_period(grain).dt.start_time
    out = d.groupby(["period", "location"], as_index=False)[["views", "minutes_watched"]].sum()
    out["share"] = out["minutes_watched"] / out.groupby("period")["minutes_watched"].transform("sum")
    return out


def totals(daily: pd.DataFrame) -> pd.DataFrame:
    t = daily.groupby("location", as_index=False)[["views", "engaged_views", "minutes_watched"]].sum()
    views = t["views"].where(t["views"] > 0)
    t["engaged_pct"] = 100 * t["engaged_views"] / views
    t["minutes_per_view"] = t["minutes_watched"] / views
    t["watch_share"] = 100 * t["minutes_watched"] / t["minutes_watched"].sum()
    t["hours"] = t["minutes_watched"] / 60
    return t.sort_values("minutes_watched", ascending=False).reset_index(drop=True)


def render(view: View) -> None:
    st.caption(
        "Browse includes Home and subscription feeds. A watch-page view can come from a Home "
        "recommendation. Neither location proves a click or autoplay. Days follow YouTube's "
        "Pacific time, and recent days can arrive late."
    )
    if "video_playback_daily" not in tables():
        st.info("Run the updated daily pipeline to collect playback locations.")
        return
    if view.compare.empty:
        st.info("No videos match the filters.")
        return
    daily = q(
        """SELECT video_id, day, location, views, engaged_views, minutes_watched
           FROM video_playback_daily WHERE video_id IN (SELECT unnest(?))""",
        (list(view.compare["video_id"]),),
    )
    if daily.empty:
        st.info("No playback rows reported yet for these videos.")
        return
    daily["day"] = pd.to_datetime(daily["day"])
    channel(daily, view)
    st.divider()
    one_video(view)


def channel(daily: pd.DataFrame, view: View) -> None:
    st.markdown(f"**All {view.compare['video_id'].nunique()} videos in the filters**")
    lo, hi = daily["day"].min().date(), daily["day"].max().date()
    c1, c2 = st.columns([2, 1])
    dates = c1.date_input("Dates", (lo, hi), min_value=lo, max_value=hi, key=f"playback-all-{hi}")
    grain = c2.segmented_control("Group by", list(GRAINS), default="Month", key="playback_grain")
    if len(dates) != 2:
        return
    d = daily[(daily["day"].dt.date >= dates[0]) & (daily["day"].dt.date <= dates[1])]
    if d.empty:
        st.info("No reported playback in this period.")
        return
    d = d.assign(location=d["location"].map(label))
    t = totals(d)
    st.dataframe(
        t[["location", "views", "engaged_pct", "hours", "minutes_per_view", "watch_share"]],
        hide_index=True,
        width="stretch",
        column_config={
            "location": "Location",
            "views": st.column_config.NumberColumn("Views", format="%,d"),
            "engaged_pct": st.column_config.NumberColumn("Engaged %", format="%.0f%%"),
            "hours": st.column_config.NumberColumn("Watch hours", format="%,.0f"),
            "minutes_per_view": st.column_config.NumberColumn("Minutes per view", format="%.1f"),
            "watch_share": st.column_config.NumberColumn("Share of watch time", format="%.0f%%"),
        },
    )
    m = mix(d, GRAINS[grain or "Month"])
    present = set(m["location"])
    order = [loc for loc in ORDER if loc in present] + sorted(present - set(ORDER))
    fig = px.area(
        m,
        x="period",
        y="share",
        color="location",
        category_orders={"location": order},
        color_discrete_sequence=SERIES,
        labels={"period": "", "share": "Share of watch time", "location": "Location"},
        title="Where watch time happens, over time",
    )
    fig.update_traces(hovertemplate="%{fullData.name}: %{y:.0%}<extra></extra>")
    fig.update_yaxes(tickformat=".0%", range=[0, 1])
    fig.update_layout(hovermode="x unified")
    mark_releases(fig, view.videos, dates[0], dates[1])
    st.plotly_chart(style(fig, 360), width="stretch")
    fig = px.bar(
        m,
        x="period",
        y="views",
        color="location",
        category_orders={"location": order},
        color_discrete_sequence=SERIES,
        labels={"period": "", "views": "Views", "location": "Location"},
        title="Views by location",
    )
    fig.update_traces(hovertemplate="%{fullData.name}: %{y:,.0f}<extra></extra>")
    fig.update_layout(hovermode="x unified")
    mark_releases(fig, view.videos, dates[0], dates[1])
    st.plotly_chart(style(fig, 320), width="stretch")
    st.caption(
        "The first and last periods can be partial. Markers along the bottom are uploads and streams, "
        "on the day they went out."
    )


def one_video(view: View) -> None:
    st.markdown("**One video**")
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
    split["location"] = split["location"].map(label)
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
