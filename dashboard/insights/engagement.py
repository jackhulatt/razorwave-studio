"""What viewers do after watching: subscribers, likes, comments and shares per 1,000 views."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from dashboard.insights.common import FORMAT_COLOURS, View, describe, q, style

MIN_BASE = 200  # fewer views than this and a single subscriber swings the rate wildly
FORMAT_ORDER = [FORMAT_LABELS[f] for f in FORMATS]
MEASURES = {
    "Net subscribers": "net_subs",
    "Subscribers gained": "subs_gained",
    "Likes": "likes",
    "Comments": "comments",
    "Shares": "shares",
}


def per_thousand(counts: pd.DataFrame, base: str) -> pd.DataFrame:
    """Each measure per 1,000 of the base (views or engaged views). No base, no rate."""
    out = counts.copy()
    out["net_subs"] = out["subs_gained"] - out["subs_lost"]
    denom = out[base].where(out[base] > 0)
    for column in MEASURES.values():
        out[f"{column}_per_1k"] = 1000 * out[column] / denom
    return out


def render(view: View) -> None:
    mature = view.compare[view.compare["age_days"] >= 28]
    if mature.empty:
        st.info("No videos over 28 days old match the filters.")
        return
    counts = q(
        """SELECT d.video_id, sum(d.views) AS views, sum(d.engaged_views) AS engaged_views,
                  sum(d.subs_gained) AS subs_gained, sum(d.subs_lost) AS subs_lost,
                  sum(d.likes) AS likes, sum(d.comments) AS comments, sum(d.shares) AS shares
           FROM video_daily d JOIN videos v USING (video_id)
           WHERE d.video_id IN (SELECT unnest(?))
             AND d.day BETWEEN CAST(v.published_at AS DATE) AND CAST(v.published_at AS DATE) + 27
           GROUP BY d.video_id""",
        (list(mature["video_id"]),),
    )
    engaged = view.metric == "Engaged views" and counts["engaged_views"].fillna(0).gt(0).any()
    base, base_label = ("engaged_views", "engaged views") if engaged else ("views", "views")
    rates = per_thousand(counts[counts[base] >= MIN_BASE], base).merge(
        mature[["video_id", "title", "format_label", "published_at"]], on="video_id"
    )
    st.markdown(
        f"Per **1,000 {base_label} in the first 28 days**, so big and small videos compare on equal "
        "terms. A format with modest views can still be the one that grows the channel."
    )
    st.caption(describe(view, len(rates)))

    label = st.segmented_control(
        "Measure", list(MEASURES), default="Net subscribers", key="engagement_measure"
    )
    column = f"{MEASURES[label or 'Net subscribers']}_per_1k"
    shown = rates.dropna(subset=[column])
    fig = px.strip(
        shown,
        x="format_label",
        y=column,
        color="format_label",
        color_discrete_map=FORMAT_COLOURS,
        category_orders={"format_label": FORMAT_ORDER},
        hover_name="title",
        labels={"format_label": "", column: f"{label} per 1,000 {base_label}"},
        title=f"{label} per 1,000 {base_label}, every video",
    )
    fig.update_traces(
        marker=dict(size=9, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{y:.1f} per 1,000<extra></extra>",
    )
    medians = shown.groupby("format_label", as_index=False)[column].median()
    fig.add_scatter(
        x=medians["format_label"],
        y=medians[column],
        mode="markers",
        marker=dict(symbol="line-ew", size=36, line=dict(width=3, color="#191919")),
        name="Median",
        hovertemplate="Median %{y:.1f}<extra></extra>",
    )
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 400), width="stretch")

    summary = (
        rates.groupby("format_label")
        .agg(
            videos=("video_id", "count"),
            **{name: (f"{col}_per_1k", "median") for name, col in MEASURES.items()},
        )
        .reindex(FORMAT_ORDER)
        .dropna(subset=["videos"])
        .reset_index()
    )
    st.dataframe(
        summary.rename(columns={"format_label": "Format", "videos": "Videos"}),
        hide_index=True,
        width="stretch",
        column_config={
            "Videos": st.column_config.NumberColumn(format="%d"),
            **{name: st.column_config.NumberColumn(f"{name} (median)", format="%.1f") for name in MEASURES},
        },
    )
    st.markdown(f"**Most {label.lower() if label else 'net subscribers'} per 1,000 {base_label}**")
    st.dataframe(
        shown.sort_values(column, ascending=False)[["title", "format_label", base, column]].head(10),
        hide_index=True,
        width="stretch",
        column_config={
            "title": "Video",
            "format_label": "Format",
            base: st.column_config.NumberColumn(base_label.capitalize() + " (28d)", format="%,d"),
            column: st.column_config.NumberColumn("Per 1,000", format="%.1f"),
        },
    )
    st.caption(
        f"Videos with at least {MIN_BASE} {base_label} in their first 28 days. "
        "Subscriber figures count subscriptions started or ended on the video's page in its first 28 days."
    )
