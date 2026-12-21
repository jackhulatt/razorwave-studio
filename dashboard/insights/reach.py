"""How viewers find each video: click-through against retention, impressions, sources, long tail."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from dashboard.insights.common import (
    FORMAT_COLOURS,
    LAUNCH_COLUMNS,
    NEUTRAL,
    SERIES,
    View,
    mark_releases,
    q,
    style,
    tables,
)
from dashboard.studio.health import REACH_DAYS

REACH = "channel_reach_combined_a1"
MIN_IMPRESSIONS = 1000
LAUNCH_DAYS = 28
TAIL_MIN_AGE = 56
FORMAT_ORDER = [FORMAT_LABELS[f] for f in FORMATS]
# YouTube's traffic source types, in plain words. SUBSCRIBER is what Studio calls Browse features.
SOURCES = {
    "YT_SEARCH": "YouTube search",
    "SUBSCRIBER": "Browse (Home and subscriptions)",
    "RELATED_VIDEO": "Suggested videos",
    "SHORTS": "Shorts feed",
    "EXT_URL": "External sites",
    "YT_CHANNEL": "Channel pages",
    "NO_LINK_OTHER": "Direct or unknown",
    "YT_OTHER_PAGE": "Other YouTube pages",
    "PLAYLIST": "Playlists",
    "NOTIFICATION": "Notifications",
    "END_SCREEN": "End screens",
}
QUADRANTS = {
    (True, True): "Clicks and keeps viewers",
    (True, False): "Clicks, then viewers leave",
    (False, True): "Keeps viewers, few clicks",
    (False, False): "Few clicks, viewers leave",
}
QUADRANT_NOTES = {
    "Clicks and keeps viewers": "Working: worth a follow-up.",
    "Clicks, then viewers leave": "The title or thumbnail may promise more than the opening delivers.",
    "Keeps viewers, few clicks": "The video holds up; the title or thumbnail may undersell it.",
    "Few clicks, viewers leave": "Check both the packaging and the opening.",
}


def source_label(code: str) -> str:
    return SOURCES.get(code, code.replace("_", " ").capitalize())


def quadrant(ctr: float, hook: float, ctr_mid: float, hook_mid: float) -> str:
    return QUADRANTS[ctr >= ctr_mid, hook >= hook_mid]


def hooks() -> pd.Series:
    """Share still watching at a measured point within five seconds of 0:30, as Studio uses."""
    rows = q("""
        SELECT video_id, arg_min(audience_watch_ratio, abs(elapsed_ratio * duration_s - 30)) AS hook
        FROM video_retention JOIN videos USING (video_id)
        WHERE duration_s >= 60 AND abs(elapsed_ratio * duration_s - 30) <= 5
          AND audience_watch_ratio IS NOT NULL
        GROUP BY video_id""")
    return rows.set_index("video_id")["hook"]


def daily_reach() -> pd.DataFrame:
    if "bulk_rows" not in tables():
        return pd.DataFrame(columns=["video_id", "day", "impressions", "clicks"])
    return q(
        """SELECT video_id, day, sum(impressions) AS impressions,
                  sum(impressions * ctr_raw) AS clicks
           FROM bulk_rows WHERE kind = ? AND impressions IS NOT NULL
           GROUP BY video_id, day""",
        (REACH,),
    ).assign(day=lambda d: pd.to_datetime(d["day"]))


def render(view: View) -> None:
    v = view.compare
    if v.empty:
        st.info("No videos match the filters.")
        return
    reach = daily_reach()
    click_through(view, reach)
    st.divider()
    first_weeks(view, reach)
    st.divider()
    sources(v)
    st.divider()
    long_tail(view)


def click_through(view: View, reach: pd.DataFrame) -> None:
    st.markdown("#### Click-through against retention")
    long = view.compare[(view.compare["content_type"] == "long") & (view.compare["format"] != "short")]
    options = ["Studio export (lifetime)"]
    if not reach.empty:
        options.append(f"Daily reports (since {reach['day'].min():%d %b %Y})")
    source = st.segmented_control("Click-through from", options, default=options[0], key="reach_ctr")
    if source and source.startswith("Daily"):
        per = reach.groupby("video_id")[["impressions", "clicks"]].sum()
        per["ctr"] = 100 * per["clicks"] / per["impressions"].where(per["impressions"] > 0)
        rows = long.drop(columns=["impressions", "ctr"]).merge(per, left_on="video_id", right_index=True)
    else:
        rows = long.dropna(subset=["ctr"])
        dates = pd.to_datetime(rows["reach_imported_at"], utc=True)
        old = dates.isna() | (dates < pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=REACH_DAYS))
        if old.any() or len(rows) < len(long):
            st.warning(
                f"Lifetime CTR covers {len(rows)} of {len(long)} long uploads. "
                f"{old.sum()} import dates are unknown or older than {REACH_DAYS} days. "
                "Check daily reports before changing a thumbnail."
            )
    rows = rows.assign(hook=rows["video_id"].map(hooks()))
    rows = rows.dropna(subset=["ctr", "hook"])
    rows = rows[rows["impressions"] >= MIN_IMPRESSIONS]
    if len(rows) < 4:
        st.info(
            "Too few long videos have both click-through and retention at 0:30 yet. Load a Studio "
            "export with `python -m analytics import-reach FILE` (see docs/CTR-REFRESH.md)."
        )
        return
    ctr_mid, hook_mid = rows["ctr"].median(), rows["hook"].median()
    rows["group"] = [
        quadrant(c, h, ctr_mid, hook_mid) for c, h in zip(rows["ctr"], rows["hook"], strict=True)
    ]
    fig = px.scatter(
        rows,
        x="ctr",
        y="hook",
        color="format_label",
        color_discrete_map=FORMAT_COLOURS,
        category_orders={"format_label": FORMAT_ORDER},
        hover_name="title",
        custom_data=["impressions", "group"],
        labels={"ctr": "Click-through rate (%)", "hook": "Still watching at 0:30", "format_label": ""},
        title="Do viewers click, and do they stay?",
    )
    fig.update_traces(
        marker=dict(size=10, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>%{x:.1f}% CTR · %{y:.0%} at 0:30 · %{customdata[0]:,.0f} "
        "impressions<br>%{customdata[1]}<extra></extra>",
    )
    fig.add_vline(x=ctr_mid, line_dash="dot", line_color=NEUTRAL)
    fig.add_hline(y=hook_mid, line_dash="dot", line_color=NEUTRAL)
    for (high_ctr, high_hook), text in QUADRANTS.items():
        fig.add_annotation(
            x=1 if high_ctr else 0,
            y=1 if high_hook else 0,
            xref="x domain",
            yref="y domain",
            text=text,
            showarrow=False,
            xanchor="right" if high_ctr else "left",
            yanchor="top" if high_hook else "bottom",
            font=dict(size=11, color=NEUTRAL),
        )
    fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(style(fig, 460), width="stretch")
    st.caption(
        f"Long videos with at least {MIN_IMPRESSIONS:,} impressions. The dotted lines are the medians "
        f"of the videos shown ({ctr_mid:.1f}% and {hook_mid:.0%}), so every video is judged against "
        "the channel, not an outside target."
    )
    counts = rows["group"].value_counts()
    cols = st.columns(4)
    for col, name in zip(cols, QUADRANTS.values(), strict=True):
        with col.container(border=True):
            st.metric(name, int(counts.get(name, 0)))
            st.caption(QUADRANT_NOTES[name])
    with st.expander("Every video in this chart"):
        st.dataframe(
            rows.sort_values(["group", "impressions"], ascending=[True, False])[
                ["title", "format_label", "group", "ctr", "hook", "impressions"]
            ],
            hide_index=True,
            width="stretch",
            column_config={
                "title": "Video",
                "format_label": "Format",
                "group": "Group",
                "ctr": st.column_config.NumberColumn("CTR", format="%.1f%%"),
                "hook": st.column_config.NumberColumn("At 0:30", format="percent"),
                "impressions": st.column_config.NumberColumn("Impressions", format="%,d"),
            },
        )


def launch_impressions(reach: pd.DataFrame, videos: pd.DataFrame) -> pd.DataFrame:
    """Running impressions from day one while the daily Reporting series is continuous."""
    if reach.empty or videos.empty:
        return pd.DataFrame(columns=["video_id", "age", "impressions", "total"])
    first = reach["day"].min()
    pub = pd.to_datetime(videos["published_at"])
    pub = pub.dt.tz_localize("UTC") if pub.dt.tz is None else pub
    launch = pub.dt.tz_convert("America/Los_Angeles").dt.tz_localize(None).dt.normalize()
    starts = pd.Series(launch.values, index=videos["video_id"])
    starts = starts[starts >= first]
    d = reach[reach["video_id"].isin(starts.index)].copy()
    d["age"] = (d["day"] - d["video_id"].map(starts)).dt.days
    d = d[(d["age"] >= 0) & (d["age"] < LAUNCH_DAYS)].sort_values(["video_id", "age"])
    d = d.dropna(subset=["impressions"])
    d = d[d.groupby("video_id").cumcount() == d["age"]].copy()
    d["total"] = d.groupby("video_id")["impressions"].cumsum()
    return d[["video_id", "age", "impressions", "total"]]


def first_weeks(view: View, reach: pd.DataFrame) -> None:
    st.markdown("#### Impressions over time")
    if reach.empty:
        st.info("Impressions by day need the YouTube reach reports. Turn on bulk reports in the pipeline.")
        return
    ids = set(view.compare["video_id"])
    channel = (
        reach[reach["video_id"].isin(ids)].groupby("day", as_index=False)[["impressions", "clicks"]].sum()
    )
    if channel.empty:
        st.info("No daily reach reports match the current filters.")
        return
    channel["ctr"] = channel["clicks"] / channel["impressions"].where(channel["impressions"] > 0)
    fig = go.Figure()
    fig.add_bar(
        x=channel["day"],
        y=channel["impressions"],
        name="Impressions",
        marker_color=SERIES[0],
        hovertemplate="%{x|%d %b}: %{y:,.0f} impressions<extra></extra>",
    )
    fig.add_scatter(
        x=channel["day"],
        y=channel["ctr"],
        name="Click-through rate",
        yaxis="y2",
        line=dict(color=SERIES[1], width=2),
        hovertemplate="%{x|%d %b}: %{y:.1%} CTR<extra></extra>",
    )
    fig.update_layout(
        title="Impressions and click-through by day",
        yaxis=dict(title="Impressions"),
        yaxis2=dict(
            title="CTR", overlaying="y", side="right", tickformat=".0%", showgrid=False, rangemode="tozero"
        ),
        hovermode="x unified",
    )
    mark_releases(fig, view.videos, channel["day"].min(), channel["day"].max())
    st.plotly_chart(style(fig, 380), width="stretch")
    st.caption(
        "All videos in the filters. Markers along the bottom are uploads and streams; hover for the title."
    )

    launches = launch_impressions(reach, view.compare)
    if launches.empty:
        st.caption("No matching uploads have impressions reported on publication day.")
        return
    named = launches.merge(view.compare[["video_id", "title", "format_label"]], on="video_id")
    st.caption("Daily Reporting uses Pacific dates. Each curve stops at the first missing day.")
    named["day"] = named["age"] + 1
    fig = px.line(
        named,
        x="day",
        y="total",
        color="title",
        color_discrete_sequence=SERIES,
        custom_data=["format_label"],
        labels={"day": "Days since publication", "total": "Impressions so far", "title": ""},
        title="How impressions build up after an upload",
    )
    fig.update_traces(hovertemplate="Day %{x}: %{y:,.0f} impressions<extra>%{fullData.name}</extra>")
    fig.update_layout(legend=dict(y=-0.3))
    st.plotly_chart(style(fig, 400), width="stretch")
    st.caption(
        "A flat line means no additional reported impressions. Compare with click-through above."
    )


def source_mix(traffic: pd.DataFrame, by: str = "format_label", top: int = 7) -> pd.DataFrame:
    """Share of views from each source per group; small sources fold into Other."""
    keep = traffic.groupby("source")["views"].sum().nlargest(top).index
    t = traffic.assign(source=traffic["source"].where(traffic["source"].isin(keep), "Other"))
    mix = t.groupby([by, "source"], as_index=False)["views"].sum()
    mix["share"] = mix["views"] / mix.groupby(by)["views"].transform("sum")
    return mix


def sources(v: pd.DataFrame) -> None:
    st.markdown("#### Where viewers find each video")
    traffic = q(
        "SELECT * FROM video_traffic WHERE video_id IN (SELECT unnest(?))",
        (list(v["video_id"]),),
    )
    if traffic.empty:
        st.info("No traffic sources stored for these videos yet.")
        return
    traffic["source"] = traffic["source"].map(source_label)
    traffic = traffic.merge(v[["video_id", "title", "format_label"]], on="video_id")
    mix = source_mix(traffic)
    order = list(traffic.groupby("source")["views"].sum().sort_values(ascending=False).index)
    names = [s for s in order if s in set(mix["source"])] + (
        ["Other"] if "Other" in set(mix["source"]) else []
    )
    fig = px.bar(
        mix,
        y="format_label",
        x="share",
        color="source",
        orientation="h",
        category_orders={"format_label": FORMAT_ORDER, "source": names},
        color_discrete_sequence=SERIES,
        title="Where views come from, by format (lifetime)",
        labels={"format_label": "", "share": "Share of views", "source": "Source"},
    )
    fig.update_traces(
        marker_line_width=2,
        marker_line_color="white",
        hovertemplate="%{fullData.name}: %{x:.0%}<extra></extra>",
    )
    fig.update_xaxes(tickformat=".0%")
    st.plotly_chart(style(fig, 380), width="stretch")

    per = traffic.pivot_table(
        index=["video_id", "title", "format_label"], columns="source", values="views", aggfunc="sum"
    )
    per = per.fillna(0)
    total = per.sum(axis=1)
    table = pd.DataFrame(
        {
            "Views": total,
            "Top source": per.idxmax(axis=1),
            **{name: per.get(name, 0) / total for name in names[:5] if name != "Other"},
        }
    ).reset_index()
    table = table[table["Views"] > 0].sort_values("Views", ascending=False)
    st.dataframe(
        table.drop(columns="video_id").rename(columns={"title": "Video", "format_label": "Format"}),
        hide_index=True,
        width="stretch",
        column_config={
            "Views": st.column_config.NumberColumn(format="%,d"),
            **{name: st.column_config.NumberColumn(name, format="percent") for name in names[:5]},
        },
    )
    st.caption("Lifetime views by source for each video. Search-led videos tend to keep finding viewers.")


def tail_scores(daily: pd.DataFrame, column: str, end) -> pd.DataFrame:
    """Per video: the first 28 days, the most recent 28 days and everything after day 28. Recent
    as a share of launch says how much of its opening pull a video still has."""
    d = daily[daily["age"] >= 0]
    recent = d["day"] > pd.Timestamp(end) - pd.Timedelta(days=28)
    out = pd.DataFrame(
        {
            "launch": d[d["age"] < LAUNCH_DAYS].groupby("video_id")[column].sum(min_count=28),
            "after": d[d["age"] >= LAUNCH_DAYS].groupby("video_id")[column].sum(),
            "recent": d[recent].groupby("video_id")[column].sum(min_count=28),
        }
    )
    out["recent_share"] = out["recent"] / out["launch"].where(out["launch"] > 0)
    return out.reset_index(names="video_id")


def long_tail(view: View) -> None:
    st.markdown("#### Long tail")
    old = view.compare[view.compare["age_days"] >= TAIL_MIN_AGE]
    if old.empty:
        st.info(f"No videos over {TAIL_MIN_AGE} days old match the filters.")
        return
    column = LAUNCH_COLUMNS[view.m28]
    source = "d.minutes_watched / 60" if column == "hours" else f"d.{column}"
    daily = q(
        f"""SELECT d.video_id, d.day, d.day - CAST(v.published_at AS DATE) AS age, {source} AS {column}
            FROM video_daily d JOIN videos v USING (video_id)
            WHERE d.video_id IN (SELECT unnest(?)) AND d.day < current_date""",
        (list(old["video_id"]),),
    )
    if daily.empty:
        return
    daily["day"] = pd.to_datetime(daily["day"])
    end = daily["day"].max()
    daily = daily[daily["day"] - pd.to_timedelta(daily["age"], unit="D") <= end - pd.Timedelta(days=55)]
    scores = tail_scores(daily, column, end).merge(
        old[["video_id", "title", "format_label", "published_at"]], on="video_id"
    )
    scores = scores.dropna(subset=["recent_share"])
    if scores.empty:
        st.info("No videos have two complete, non-overlapping 28-day windows for this measure.")
        return
    fig = px.strip(
        scores,
        x="format_label",
        y="recent_share",
        color="format_label",
        color_discrete_map=FORMAT_COLOURS,
        category_orders={"format_label": FORMAT_ORDER},
        hover_name="title",
        labels={"format_label": "", "recent_share": "Last 28 days as a share of the first 28"},
        title="How much pull each video still has",
    )
    fig.update_traces(
        marker=dict(size=9, line=dict(width=1, color="white")),
        hovertemplate="%{hovertext}<br>Last 28 days: %{y:.0%} of its first 28<extra></extra>",
    )
    fig.update_yaxes(tickformat=".0%")
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 380), width="stretch")
    d3 = "%,.1f" if column == "hours" else "%,d"
    st.dataframe(
        scores.sort_values("recent_share", ascending=False)[
            ["title", "format_label", "launch", "recent", "after", "recent_share"]
        ].head(15),
        hide_index=True,
        width="stretch",
        column_config={
            "title": "Video",
            "format_label": "Format",
            "launch": st.column_config.NumberColumn("First 28 days", format=d3),
            "recent": st.column_config.NumberColumn("Last 28 days", format=d3),
            "after": st.column_config.NumberColumn("Since day 28", format=d3),
            "recent_share": st.column_config.NumberColumn("Recent vs launch", format="percent"),
        },
    )
    note = (
        " Views changed counting on 27 Aug 2026, which flatters recent views of older videos: "
        "engaged views or watch hours compare fairly."
        if view.m28 == "views_28d"
        else ""
    )
    st.caption(
        f"The 15 videos with the most pull left, measured in {view.m_label}. Videos at least "
        f"{TAIL_MIN_AGE} days old with two complete, non-overlapping windows. "
        f"Since day 28 sums available days.{note}"
    )
