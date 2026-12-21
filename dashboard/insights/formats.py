"""How each kind of video performs in its first 28 days, broken down several ways."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from dashboard.insights.common import FORMAT_COLOURS, SERIES, View, describe, q, style

GAMES = {"wows": "World of Warships", "war_thunder": "War Thunder", "tarkov": "Tarkov", "other": "Other"}
KINDS = {"long": "Long video", "live": "Stream", "short": "Short"}
LENGTHS = ["Under 10 min", "10–20 min", "20–30 min", "30–60 min", "Over an hour"]
BREAKDOWNS = ["Format", "Game", "Video type", "Length", "Year published", "Game and format"]
LAUNCH_DAYS = 28
# The daily column behind each 28-day measure.
LAUNCH_COLUMNS = {
    "engaged_views_28d": ("engaged_views", "d.engaged_views"),
    "views_28d": ("views", "d.views"),
    "watch_hours_28d": ("hours", "d.minutes_watched / 60"),
}

SUMMARY_COLUMNS = {
    "group": "Group",
    "videos": st.column_config.NumberColumn("Videos"),
    "median_engaged_28d": st.column_config.NumberColumn("Median engaged views (28d)", format="%,d"),
    "median_views_28d": st.column_config.NumberColumn("Median views (28d)", format="%,d"),
    "median_hours_28d": st.column_config.NumberColumn("Median watch hours (28d)", format="%,.1f"),
    "median_view_pct": st.column_config.NumberColumn("Median avg % viewed", format="%.0f%%"),
    "median_ctr": st.column_config.NumberColumn("Median CTR", format="%.1f%%"),
    "median_impressions": st.column_config.NumberColumn("Median impressions", format="%,d"),
    "subs_per_1k": st.column_config.NumberColumn("Net subs per 1k views", format="%.1f"),
    "watch_hours": st.column_config.NumberColumn("Total watch hours", format="%,d"),
}


def length_band(seconds) -> str | None:
    if pd.isna(seconds):
        return None
    minutes = seconds / 60
    for limit, label in zip([10, 20, 30, 60], LENGTHS, strict=False):
        if minutes < limit:
            return label
    return LENGTHS[-1]


def grouping(videos: pd.DataFrame, by: str) -> tuple[pd.Series, list[str]]:
    """The group label for each video, and the order the groups are shown in."""
    if by == "Format":
        labels = videos["format_label"]
        order = [FORMAT_LABELS[f] for f in FORMATS]
    elif by == "Game":
        labels = videos["game"].map(GAMES).fillna("Other")
        order = list(dict.fromkeys(GAMES.values()))
    elif by == "Video type":
        labels = videos["content_type"].map(KINDS).fillna("Other")
        order = [*KINDS.values(), "Other"]
    elif by == "Length":
        labels = videos["duration_s"].map(length_band)
        order = LENGTHS
    elif by == "Year published":
        labels = videos["published_at"].dt.year.astype("Int64").astype(str)
        order = sorted(labels.dropna().unique())
    elif by == "Game and format":
        labels = videos["game"].map(GAMES).fillna("Other") + " · " + videos["format_label"]
        order = [f"{g} · {FORMAT_LABELS[f]}" for g in dict.fromkeys(GAMES.values()) for f in FORMATS]
    else:
        raise ValueError(by)
    present = set(labels.dropna())
    return labels, [g for g in order if g in present]


def summarise(mature: pd.DataFrame, order: list[str]) -> pd.DataFrame:
    return (
        mature.groupby("group")
        .agg(
            videos=("video_id", "count"),
            median_engaged_28d=("engaged_views_28d", "median"),
            median_views_28d=("views_28d", "median"),
            median_hours_28d=("watch_hours_28d", "median"),
            median_view_pct=("avg_view_pct", "median"),
            median_ctr=("ctr", "median"),
            median_impressions=("impressions", "median"),
            subs_per_1k=("subs_per_1k_views", "median"),
            watch_hours=("watch_hours_lifetime", "sum"),
        )
        .reindex(order)
        .dropna(how="all", subset=["videos"])
        .reset_index()
    )


def launch_curves(daily: pd.DataFrame, groups: pd.Series, column: str) -> pd.DataFrame:
    """Median running total by day since publication, per group. Only videos with every
    launch day reported count, so a gap never reads as a slow start."""
    full = daily.groupby("video_id")["age"].transform("nunique") == LAUNCH_DAYS
    d = daily[full].sort_values(["video_id", "age"]).copy()
    d["total"] = d.groupby("video_id")[column].cumsum()
    d["group"] = d["video_id"].map(groups)
    d = d.dropna(subset=["group"])
    out = d.groupby(["group", "age"], as_index=False).agg(
        total=("total", "median"), videos=("video_id", "nunique")
    )
    out["day"] = out["age"] + 1
    return out


def colours(by: str, order: list[str]) -> dict[str, str]:
    if by == "Format":
        return FORMAT_COLOURS
    return {g: SERIES[i % len(SERIES)] for i, g in enumerate(order)}


def render(view: View) -> None:
    c1, c2 = st.columns([1, 2])
    by = c1.selectbox("Break down by", BREAKDOWNS, key="formats_by")
    all_games = sorted(view.videos["game"].dropna().unique())
    games = c2.multiselect(
        "Game", all_games, default=all_games, format_func=lambda g: GAMES.get(g, g), key="formats_games"
    )
    v = view.compare[view.compare["game"].isin(games)].copy()
    v["group"], order = grouping(v, by)
    mature = v[v["age_days"] >= 28]
    summary = summarise(mature, order)
    m28, label = view.m28, view.m_label
    palette = colours(by, order)

    st.markdown(
        f"Compared on **{label} in the first 28 days**, so old and new videos are on equal terms. "
        "Videos under 28 days old are left out of this page."
    )
    st.caption(describe(view, len(mature)))
    if mature.empty:
        st.info("No videos over 28 days old match the filters.")
        return
    med_col = {
        "engaged_views_28d": "median_engaged_28d",
        "views_28d": "median_views_28d",
        "watch_hours_28d": "median_hours_28d",
    }[m28]
    fig = px.strip(
        mature,
        x="group",
        y=m28,
        color="group",
        color_discrete_map=palette,
        category_orders={"group": order},
        hover_name="title",
        log_y=True,
        labels={"group": "", m28: f"{view.metric} in first 28 days (log)"},
        title=f"Every video, by {by.lower()}",
    )
    fig.update_traces(
        marker=dict(size=9, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{y:" + view.d3 + "} " + label + " in 28 days<extra></extra>",
    )
    medians = summary.dropna(subset=[med_col])
    fig.add_scatter(
        x=medians["group"],
        y=medians[med_col],
        mode="markers",
        marker=dict(symbol="line-ew", size=36, line=dict(width=3, color="#191919")),
        name="Median",
        hovertemplate="Median %{y:" + view.d3 + "}<extra></extra>",
    )
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 420), width="stretch")
    st.dataframe(summary, hide_index=True, width="stretch", column_config=SUMMARY_COLUMNS)

    launch(view, mature, order, palette, by)
    trend(mature, order, palette, m28, label, by, view.d3)
    reach(v, order, palette)
    sources(v, order)


def launch(view: View, mature: pd.DataFrame, order, palette, by) -> None:
    column, source = LAUNCH_COLUMNS[view.m28]
    ids = tuple(mature["video_id"])
    if not ids:
        return
    daily = q(
        f"""SELECT d.video_id, d.day - timezone('America/Los_Angeles', v.published_at
                   AT TIME ZONE 'UTC')::DATE AS age, {source} AS {column}
            FROM video_daily d JOIN videos v USING (video_id)
            WHERE d.video_id IN (SELECT unnest(?)) AND {source} IS NOT NULL""",
        (list(ids),),
    )
    daily = daily[(daily["age"] >= 0) & (daily["age"] < LAUNCH_DAYS)]
    curves = launch_curves(daily, mature.set_index("video_id")["group"], column)
    if curves.empty:
        return
    fig = px.line(
        curves,
        x="day",
        y="total",
        color="group",
        color_discrete_map=palette,
        category_orders={"group": order},
        custom_data=["videos"],
        labels={"day": "Days since publication", "total": f"Median {view.m_label} so far", "group": by},
        title="How the first four weeks build up (median running total)",
    )
    fig.update_traces(
        hovertemplate="Day %{x}: %{y:"
        + view.d3
        + "} (%{customdata[0]} videos)<extra>%{fullData.name}</extra>"
    )
    st.plotly_chart(style(fig, 380), width="stretch")
    st.caption("Only videos with all 28 launch days reported. Days follow YouTube's Pacific time.")


def trend(mature: pd.DataFrame, order, palette, m28, label, by, d3: str) -> None:
    if by == "Year published":
        return
    yearly = (
        mature.assign(year=mature["published_at"].dt.year)
        .groupby(["year", "group"], as_index=False)
        .agg(median=(m28, "median"), videos=("video_id", "count"))
    )
    if yearly["year"].nunique() < 2:
        return
    fig = px.bar(
        yearly,
        x="year",
        y="median",
        color="group",
        barmode="group",
        color_discrete_map=palette,
        category_orders={"group": order},
        custom_data=["videos"],
        labels={"year": "", "median": f"Median {label} in 28 days", "group": by},
        title="Year by year",
    )
    fig.update_traces(
        marker_line_width=1,
        marker_line_color="white",
        hovertemplate="%{x}: %{y:" + d3 + "} (%{customdata[0]} videos)<extra>%{fullData.name}</extra>",
    )
    fig.update_xaxes(type="category")
    st.plotly_chart(style(fig, 360), width="stretch")
    st.caption("Medians from a handful of videos move a lot. Hover for the count.")


def reach(v: pd.DataFrame, order, palette) -> None:
    rows = v.dropna(subset=["ctr"])
    if rows.empty:
        st.info(
            "No CTR data yet. Load a Studio export with `python -m analytics import-reach FILE` "
            "(see docs/CTR-REFRESH.md)."
        )
        return
    imported = pd.to_datetime(rows["reach_imported_at"]).max()
    st.caption(
        f"CTR and impressions are lifetime figures from the export loaded {imported:%d %b %Y}"
        if pd.notna(imported)
        else "CTR and impressions are lifetime figures from the last Studio export"
    )
    fig = px.scatter(
        rows,
        x="impressions",
        y="ctr",
        color="group",
        hover_name="title",
        color_discrete_map=palette,
        log_x=True,
        category_orders={"group": order},
        labels={"impressions": "Thumbnail impressions (log)", "ctr": "CTR (%)", "group": ""},
        title="Click-through rate vs impressions",
    )
    fig.update_traces(
        marker=dict(size=9, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{x:,.0f} impressions, %{y:.1f}% CTR<extra></extra>",
    )
    st.plotly_chart(style(fig, 380), width="stretch")


def sources(v: pd.DataFrame, order) -> None:
    traffic = q("SELECT * FROM video_traffic")
    if traffic.empty or v.empty:
        return
    t = traffic.merge(v[["video_id", "group"]], on="video_id")
    if t.empty:
        return
    top = t.groupby("source")["views"].sum().nlargest(7).index
    t["source"] = t["source"].where(t["source"].isin(top), "Other")
    mix = t.groupby(["group", "source"], as_index=False)["views"].sum()
    mix["share"] = mix["views"] / mix.groupby("group")["views"].transform("sum")
    names = list(top) + (["Other"] if "Other" in set(mix["source"]) else [])
    fig = px.bar(
        mix,
        y="group",
        x="share",
        color="source",
        orientation="h",
        category_orders={"group": order, "source": names},
        color_discrete_sequence=SERIES,
        title="Where views come from (lifetime)",
        labels={"group": "", "share": "Share of views", "source": "Source"},
    )
    fig.update_traces(
        marker_line_width=2,
        marker_line_color="white",
        hovertemplate="%{fullData.name}: %{x:.0%}<extra></extra>",
    )
    fig.update_xaxes(tickformat=".0%")
    st.plotly_chart(style(fig, 360), width="stretch")
