"""How each format performs in its first 28 days."""

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from dashboard.insights.common import FORMAT_COLOURS, SERIES, View, describe, q, style

SUMMARY_COLUMNS = {
    "format_label": "Format",
    "videos": st.column_config.NumberColumn("Videos"),
    "median_engaged_28d": st.column_config.NumberColumn("Median engaged views (28d)", format="%,d"),
    "median_views_28d": st.column_config.NumberColumn("Median views (28d)", format="%,d"),
    "median_view_pct": st.column_config.NumberColumn("Median avg % viewed", format="%.0f%%"),
    "median_ctr": st.column_config.NumberColumn("Median CTR", format="%.1f%%"),
    "median_impressions": st.column_config.NumberColumn("Median impressions", format="%,d"),
    "subs_per_1k": st.column_config.NumberColumn("Net subs per 1k views", format="%.1f"),
    "watch_hours": st.column_config.NumberColumn("Total watch hours", format="%,d"),
}


def order_of(labels) -> list[str]:
    present = set(labels)
    return [FORMAT_LABELS[f] for f in FORMATS if FORMAT_LABELS[f] in present]


def summarise(mature: pd.DataFrame, order: list[str]) -> pd.DataFrame:
    return (
        mature.groupby("format_label")
        .agg(
            videos=("video_id", "count"),
            median_engaged_28d=("engaged_views_28d", "median"),
            median_views_28d=("views_28d", "median"),
            median_view_pct=("avg_view_pct", "median"),
            median_ctr=("ctr", "median"),
            median_impressions=("impressions", "median"),
            subs_per_1k=("subs_per_1k_views", "median"),
            watch_hours=("watch_hours_lifetime", "sum"),
        )
        .reindex(order)
        .dropna(how="all")
        .reset_index()
    )


def render(view: View) -> None:
    all_games = sorted(view.videos["game"].dropna().unique())
    games = st.multiselect("Game", all_games, default=all_games)
    v = view.compare[view.compare["game"].isin(games)]
    mature = v[v["age_days"] >= 28]
    order = order_of(v["format_label"])
    summary = summarise(mature, order)
    m28, label = view.m28, view.m_label

    st.markdown(
        f"Compared on **{label} in the first 28 days**, so old and new videos are on equal terms. "
        "Videos under 28 days old are left out of this page."
    )
    st.caption(describe(view, len(mature)))
    med_col = "median_engaged_28d" if m28 == "engaged_views_28d" else "median_views_28d"
    fig = px.strip(
        mature,
        x="format_label",
        y=m28,
        color="format_label",
        color_discrete_map=FORMAT_COLOURS,
        category_orders={"format_label": order},
        hover_name="title",
        log_y=True,
        labels={"format_label": "", m28: f"{view.metric} in first 28 days (log)"},
        title="Every video, by format",
    )
    fig.update_traces(
        marker=dict(size=9, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{y:,.0f} " + label + " in 28 days<extra></extra>",
    )
    medians = summary.dropna(subset=[med_col])
    fig.add_scatter(
        x=medians["format_label"],
        y=medians[med_col],
        mode="markers",
        marker=dict(symbol="line-ew", size=36, line=dict(width=3, color="#191919")),
        name="Median",
        hovertemplate="Median %{y:,.0f}<extra></extra>",
    )
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 420), width="stretch")
    st.dataframe(summary, hide_index=True, width="stretch", column_config=SUMMARY_COLUMNS)

    reach = v.dropna(subset=["ctr"])
    if reach.empty:
        st.info(
            "No CTR data yet. Load a Studio export with `python -m analytics import-reach FILE` "
            "(see docs/CTR-REFRESH.md)."
        )
    else:
        imported = pd.to_datetime(reach["reach_imported_at"]).max()
        st.caption(
            f"CTR and impressions are lifetime figures from the export loaded {imported:%d %b %Y}"
            if pd.notna(imported)
            else "CTR and impressions are lifetime figures from the last Studio export"
        )
        fig = px.scatter(
            reach,
            x="impressions",
            y="ctr",
            color="format_label",
            hover_name="title",
            color_discrete_map=FORMAT_COLOURS,
            log_x=True,
            category_orders={"format_label": order},
            labels={"impressions": "Thumbnail impressions (log)", "ctr": "CTR (%)", "format_label": "Format"},
            title="Click-through rate vs impressions",
        )
        fig.update_traces(
            marker=dict(size=9, line=dict(width=1, color="white")),
            hovertemplate="%{hovertext}<br>%{x:,.0f} impressions, %{y:.1f}% CTR<extra></extra>",
        )
        st.plotly_chart(style(fig, 380), width="stretch")

    traffic = q("SELECT * FROM video_traffic")
    if not traffic.empty and not v.empty:
        t = traffic.merge(v[["video_id", "format_label"]], on="video_id")
        top = t.groupby("source")["views"].sum().nlargest(7).index
        t["source"] = t["source"].where(t["source"].isin(top), "Other")
        mix = t.groupby(["format_label", "source"], as_index=False)["views"].sum()
        mix["share"] = mix["views"] / mix.groupby("format_label")["views"].transform("sum")
        sources = list(top) + (["Other"] if "Other" in set(mix["source"]) else [])
        fig = px.bar(
            mix,
            y="format_label",
            x="share",
            color="source",
            orientation="h",
            category_orders={"format_label": order, "source": sources},
            color_discrete_sequence=SERIES,
            title="Where views come from",
            labels={"format_label": "", "share": "Share of views", "source": "Source"},
        )
        fig.update_traces(
            marker_line_width=2,
            marker_line_color="white",
            hovertemplate="%{fullData.name}: %{x:.0%}<extra></extra>",
        )
        fig.update_xaxes(tickformat=".0%")
        st.plotly_chart(style(fig, 360), width="stretch")
