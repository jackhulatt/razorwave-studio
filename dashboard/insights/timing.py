"""When uploads were published, against how they did in their first 28 days."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.insights.common import SEQ_BLUE, SERIES, WEEKDAYS, View, settings, style

ZONES = ["Europe/London", "Asia/Taipei", "America/New_York", "UTC"]


def render(view: View) -> None:
    c1, c2 = st.columns(2)
    tz = c1.selectbox(
        "Timezone", ZONES, index=ZONES.index(settings.display_tz) if settings.display_tz in ZONES else 0
    )
    kinds = c2.multiselect("Content", ["long", "short", "live"], default=["long"])
    tv = view.compare[(view.compare["age_days"] >= 28) & view.compare["content_type"].isin(kinds)].copy()
    tv = tv.dropna(subset=[view.m28])
    local = tv["published_at"].dt.tz_localize("UTC").dt.tz_convert(tz)
    tv["weekday"] = pd.Categorical(local.dt.day_name().str[:3], WEEKDAYS, ordered=True)
    tv["slot"] = (local.dt.hour // 4 * 4).map(lambda h: f"{h:02d}:00–{h + 4:02d}:00")

    if tv.empty:
        st.info("No complete 28-day launches match these filters and measure.")
        return
    m28, label = view.m28, view.m_label
    st.caption(
        f"{len(tv)} videos. With this few uploads, treat differences as hints, not proof: check "
        "the video count behind each cell."
    )
    grid = (
        tv.groupby(["slot", "weekday"], observed=False)
        .agg(median=(m28, "median"), n=("video_id", "count"))
        .reset_index()
    )
    pivot = grid.pivot(index="slot", columns="weekday", values="median")
    counts = grid.pivot(index="slot", columns="weekday", values="n")
    fig = go.Figure(
        go.Heatmap(
            z=pivot.values,
            x=pivot.columns.astype(str),
            y=pivot.index,
            colorscale=SEQ_BLUE,
            customdata=counts.values,
            xgap=2,
            ygap=2,
            colorbar=dict(title=f"Median {label}"),
            hovertemplate="%{x} %{y}<br>Median %{z:" + view.d3 + "} " + label + " in 28 days"
            "<br>%{customdata} videos<extra></extra>",
        )
    )
    fig.update_layout(title=f"Median 28-day {label} by upload slot ({tz})")
    st.plotly_chart(style(fig, 360), width="stretch")

    by_day = tv.groupby("weekday", observed=False).agg(median=(m28, "median"), n=("video_id", "count"))
    fig = px.bar(
        by_day.reset_index(),
        x="weekday",
        y="median",
        text="n",
        labels={"weekday": "", "median": f"Median {label} (28d)"},
        title="By weekday (label = number of videos)",
    )
    fig.update_traces(
        marker_color=SERIES[0],
        texttemplate="n=%{text}",
        textposition="outside",
        hovertemplate="%{x}: median %{y:" + view.d3 + "} " + label + ", %{text} videos<extra></extra>",
    )
    st.plotly_chart(style(fig, 320), width="stretch")
