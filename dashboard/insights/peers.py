"""Each upload against its peers: other uploads of the same game, format and type."""

from __future__ import annotations

import json

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.brief import catalogue
from analytics.db import connect
from dashboard.insights.common import FORMAT_COLOURS, View, corrections, db_path, style

# The same thresholds Studio's opportunities use.
FOLLOW_UP, REVIEW = 1.5, 0.6


def signal(ratio) -> str | None:
    if ratio is None or pd.isna(ratio):
        return None
    if ratio >= FOLLOW_UP:
        return "Ahead of peers"
    if ratio <= REVIEW:
        return "Behind peers"
    return "In line"


@st.cache_data(ttl=600)
def peer_rows(path, fixes: str) -> pd.DataFrame:
    con = connect(path, read_only=True, lock_timeout_s=30)
    try:
        end = con.execute("SELECT max(day) FROM channel_daily WHERE day < current_date").fetchone()[0]
        if end is None:
            return pd.DataFrame()
        rows = catalogue(con, end, json.loads(fixes))
    finally:
        con.close()
    return pd.DataFrame(rows)


def efficiency(rows: pd.DataFrame) -> pd.DataFrame:
    """Median 28-day watch hours per production hour, by format."""
    known = rows.dropna(subset=["efficiency"])
    if known.empty:
        return pd.DataFrame(columns=["format", "videos", "median", "effort"])
    return (
        known.groupby("format")
        .agg(videos=("id", "count"), median=("efficiency", "median"), effort=("effort", "median"))
        .reset_index()
        .sort_values("median", ascending=False)
    )


def render(view: View) -> None:
    path, is_demo = db_path()
    rows = peer_rows(path, json.dumps(corrections(is_demo), sort_keys=True))
    st.caption(
        "Each upload's watch hours in its first 28 days, against the median of other uploads with "
        "the same game, format and type. It needs at least three peers with a complete first 28 "
        f"days. {FOLLOW_UP:g}× or more counts as ahead, {REVIEW:g}× or less as behind. Format "
        "corrections and production hours come from Studio's video details."
    )
    if rows.empty:
        st.info("No completed channel days yet.")
        return
    rows = rows[rows["id"].isin(view.compare["video_id"])].copy()
    rows["date"] = pd.to_datetime(rows["date"])
    rows["signal"] = rows["ratio"].map(signal)
    rows["manual"] = rows["override"].notna()
    rated = rows.dropna(subset=["ratio"])
    if rated.empty:
        st.info("No uploads in the filters have three peers with complete launch data yet.")
    else:
        chart(rated)
        table(rated)
    st.divider()
    production(rows)
    st.divider()
    hooks(rows)


def chart(rated: pd.DataFrame) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Ahead of peers", int((rated["signal"] == "Ahead of peers").sum()))
    c2.metric("In line", int((rated["signal"] == "In line").sum()))
    c3.metric("Behind peers", int((rated["signal"] == "Behind peers").sum()))
    fig = px.scatter(
        rated,
        x="date",
        y="ratio",
        color="format",
        color_discrete_map=FORMAT_COLOURS,
        hover_name="title",
        custom_data=["hours", "baseline", "peers"],
        log_y=True,
        labels={"date": "", "ratio": "28-day watch hours ÷ peer median (log)", "format": "Format"},
        title="Uploads against their peers",
    )
    fig.update_traces(
        marker=dict(size=10, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{y:.2f}× peers: %{customdata[0]:,.1f} h vs "
        "%{customdata[1]:,.1f} h (%{customdata[2]} peers)<extra></extra>",
    )
    fig.add_hline(y=1, line=dict(color="#191919", width=1))
    for y in (FOLLOW_UP, REVIEW):
        fig.add_hline(y=y, line=dict(color="#9c9c9c", width=1, dash="dot"))
    st.plotly_chart(style(fig, 400), width="stretch")


def table(rated: pd.DataFrame) -> None:
    order = st.segmented_control(
        "Sort by", ["Newest", "Furthest ahead", "Furthest behind"], default="Newest", key="peers_sort"
    )
    if order == "Furthest ahead":
        shown = rated.sort_values("ratio", ascending=False)
    elif order == "Furthest behind":
        shown = rated.sort_values("ratio")
    else:
        shown = rated.sort_values("date", ascending=False)
    st.dataframe(
        shown[["title", "date", "format", "manual", "hours", "baseline", "peers", "ratio", "signal"]],
        hide_index=True,
        width="stretch",
        column_config={
            "title": "Video",
            "date": st.column_config.DateColumn("Published", format="D MMM YYYY"),
            "format": "Format",
            "manual": st.column_config.CheckboxColumn("Corrected", help="Format set in Studio"),
            "hours": st.column_config.NumberColumn("Watch hours (28d)", format="%,.1f"),
            "baseline": st.column_config.NumberColumn("Peer median", format="%,.1f"),
            "peers": "Peers",
            "ratio": st.column_config.NumberColumn("× peers", format="%.2f×"),
            "signal": "Compared with peers",
        },
    )


def production(rows: pd.DataFrame) -> None:
    st.markdown("**Production return**")
    eff = efficiency(rows)
    if eff.empty:
        st.caption(
            "Add production hours to a video in Studio (Library → the video → Format and "
            "production time) to see 28-day watch hours per hour of work."
        )
        return
    st.caption(
        "28-day watch hours per hour of production, for uploads with hours entered in Studio. "
        "Check small samples before drawing conclusions."
    )
    st.dataframe(
        eff,
        hide_index=True,
        width="stretch",
        column_config={
            "format": "Format",
            "videos": "Videos with hours",
            "median": st.column_config.NumberColumn("Median watch hours per hour", format="%.2f"),
            "effort": st.column_config.NumberColumn("Median production hours", format="%.1f"),
        },
    )
    known = rows.dropna(subset=["efficiency"]).sort_values("efficiency", ascending=False)
    with st.expander(f"Every upload with production hours ({len(known)})"):
        st.dataframe(
            known[["title", "date", "format", "effort", "hours", "efficiency"]],
            hide_index=True,
            width="stretch",
            column_config={
                "title": "Video",
                "date": st.column_config.DateColumn("Published", format="D MMM YYYY"),
                "format": "Format",
                "effort": st.column_config.NumberColumn("Production hours", format="%.1f"),
                "hours": st.column_config.NumberColumn("Watch hours (28d)", format="%,.1f"),
                "efficiency": st.column_config.NumberColumn("Per production hour", format="%.2f"),
            },
        )


def hooks(rows: pd.DataFrame) -> None:
    st.markdown("**Opening hold against peers**")
    have = rows.dropna(subset=["hookMedian"]).copy()
    if have.empty:
        st.caption("No uploads with a 30-second retention point and three peers that have one.")
        return
    have["difference"] = 100 * (have["hook"] - have["hookMedian"])
    st.caption(
        "Share of the audience still watching at 30 seconds, against the median of the same peers. "
        "Retention is a lifetime curve, so recent uploads can still move."
    )
    shown = have.sort_values("date", ascending=False)
    st.dataframe(
        shown[["title", "date", "format", "hook", "hookMedian", "hookCount", "difference"]],
        hide_index=True,
        width="stretch",
        column_config={
            "title": "Video",
            "date": st.column_config.DateColumn("Published", format="D MMM YYYY"),
            "format": "Format",
            "hook": st.column_config.NumberColumn("At 0:30", format="percent"),
            "hookMedian": st.column_config.NumberColumn("Peer median", format="percent"),
            "hookCount": "Peers",
            "difference": st.column_config.NumberColumn(
                "Difference", format="%+.0f pts", help="Percentage points"
            ),
        },
    )
