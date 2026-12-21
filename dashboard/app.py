"""Razorwave channel dashboard.

Run:  streamlit run dashboard/app.py
Reads data/razorwave.duckdb, or data/demo.duckdb (synthetic) if the real one doesn't exist.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analytics.classify import FORMAT_LABELS, FORMATS  # noqa: E402
from analytics.config import (  # noqa: E402
    YPP_SHORTS_VIEWS_90D,
    YPP_SUBSCRIBERS,
    YPP_WATCH_HOURS_365D,
    get_settings,
)
from analytics.db import busy, connect  # noqa: E402
from analytics.periods import VIEW_COUNT_CHANGE, comeback_date  # noqa: E402
from analytics.playback import SUMMARY  # noqa: E402

# Categorical slots in fixed order (validated palette). A format keeps its colour everywhere.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FORMAT_COLOURS = {FORMAT_LABELS[f]: SERIES[i] for i, f in enumerate(FORMATS)}
NEUTRAL = "#9c9c9c"
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

st.set_page_config(page_title="Razorwave Studio", layout="wide")
settings = get_settings()


def read(path: Path, sql: str, params=()) -> pd.DataFrame:
    """Open, query, close. The pipeline needs the file to itself while it writes, so the
    dashboard never holds a connection open; during a daily run it waits briefly."""
    try:
        con = connect(path, read_only=True, lock_timeout_s=30)
    except Exception as e:
        if busy(e):
            st.warning("The pipeline is updating the database right now. Refresh in a minute.")
            st.stop()
        raise
    try:
        return con.execute(sql, params).df()
    finally:
        con.close()


@st.cache_data(ttl=600)
def db_path() -> tuple[Path, bool]:
    if settings.db_path.exists() and read(settings.db_path, "SELECT COUNT(*) AS n FROM videos")["n"][0]:
        return settings.db_path, False
    return settings.demo_db_path, True


path, is_demo = db_path()
if not path.exists():
    st.error("No database found. Run `python -m analytics backfill` "
             "(or `python -m analytics demo` for synthetic data).")
    st.stop()


@st.cache_data(ttl=600)
def q(sql: str, params=()) -> pd.DataFrame:
    return read(path, sql, params)


def style(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=-0.2), hoverlabel=dict(namelength=-1))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zeroline=False)
    return fig


def fmt_time(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


videos = q("SELECT * FROM v_video_summary")
videos["format_label"] = videos["format"].map(FORMAT_LABELS).fillna("Other")
videos["published_at"] = pd.to_datetime(videos["published_at"])
has_engaged = videos["engaged_views_lifetime"].notna().any()

# ---------------------------------------------------------------- sidebar filters
st.sidebar.header("Compare videos on")
metric_choice = st.sidebar.radio(
    "Metric", ["Engaged views", "Views"], index=0 if has_engaged else 1, label_visibility="collapsed",
    help="Since 27 Aug 2026 YouTube counts long-form views from the first frame (about 1.7-1.9x "
         "more than before). Engaged views (past the first few seconds) aren't affected, so they "
         "compare old and new videos fairly.")
if metric_choice == "Engaged views" and not has_engaged:
    st.sidebar.caption("No engaged views stored yet: showing views. The next daily run "
                       "backfills them.")
    metric_choice = "Views"
M28 = "engaged_views_28d" if metric_choice == "Engaged views" else "views_28d"
M_LABEL = metric_choice.lower()

st.sidebar.header("Videos")
comeback = comeback_date(videos, settings.comeback_date)
periods = {"All time": None}
if comeback:
    periods[f"Since the comeback ({comeback:%d %b %Y})"] = comeback
periods[f"Since the view-count change ({VIEW_COUNT_CHANGE:%d %b %Y})"] = VIEW_COUNT_CHANGE
periods["Custom date"] = "custom"
period = st.sidebar.selectbox("Published", list(periods))
since = periods[period]
if since == "custom":
    since = st.sidebar.date_input("Published since", value=videos["published_at"].min().date())
if comeback and not settings.comeback_date:
    st.sidebar.caption("Comeback = first WoWS upload after the longest break. Set "
                       "RW_COMEBACK_DATE in .env to change it.")
include_hidden = st.sidebar.checkbox(
    "Include unlisted and private videos", value=False,
    help="Off by default: unlisted and private videos get little or no traffic, so they drag "
         "format and timing comparisons down.")

in_period = videos if since is None else videos[videos["published_at"].dt.date >= since]
compare = in_period if include_hidden else in_period[in_period["privacy"].fillna("public") == "public"]

# ---------------------------------------------------------------- header
st.title("Razorwave Studio")
if is_demo:
    st.warning("Showing **demo data**: every number is randomly generated. "
               "Run `python -m analytics backfill` to load the real channel.")
runs = q("SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 1")
if not runs.empty:
    r = runs.iloc[0]
    st.caption(f"Last pipeline run: {r.run_at:%Y-%m-%d %H:%M} UTC ({r['mode']}, {r.status})")

tab_money, tab_formats, tab_timing, tab_retention, tab_playback, tab_table, tab_search = st.tabs(
    ["Monetisation", "Formats", "Upload timing", "Retention", "Playback", "All videos", "Search"])

with tab_playback:
    st.subheader("Where viewers watched")
    st.caption("Browse includes Home and subscription feeds. A watch-page view can come from "
               "a Home recommendation. Neither location proves a click or autoplay.")
    if q("SELECT 1 FROM information_schema.tables WHERE table_name='video_playback_daily'").empty:
        st.info("Run the updated daily pipeline to collect playback locations.")
    elif compare.empty:
        st.info("No videos match the sidebar filters.")
    else:
        titles = compare.sort_values("published_at", ascending=False).set_index("video_id")["title"]
        selected = st.selectbox("Playback video", titles.index, format_func=titles.get)
        bounds = q("SELECT min(day) AS lo, max(day) AS hi FROM video_playback_daily WHERE video_id=?",
                   (selected,)).iloc[0]
        if pd.isna(bounds.lo):
            st.info("No playback rows reported yet for this video. Recent dates can be delayed.")
        else:
            lo, hi = bounds.lo.date(), bounds.hi.date()
            dates = st.date_input("Playback dates (Pacific time)", (lo, hi), min_value=lo, max_value=hi,
                                  key=f"playback-{selected}-{hi}")
            if len(dates) == 2:
                split = q(f"SELECT * FROM ({SUMMARY}) WHERE video_id=? ORDER BY views DESC",
                          (*dates, selected))
                if split.empty:
                    st.info("No reported playback in this period.")
                else:
                    split["location"] = split["location"].replace(
                        {"WATCH": "Watch page", "BROWSE": "Browse features"})
                    st.dataframe(split.drop(columns="video_id").rename(columns={
                        "location": "Location", "days": "Days reported", "first_day": "First",
                        "last_day": "Latest", "views": "Views", "engaged": "Engaged views",
                        "engaged_pct": "Engaged %", "hours": "Watch hours",
                        "watch_share_pct": "Watch share %"}), hide_index=True)
                    st.caption("Engaged % = engaged views / views. Watch share uses reported minutes. "
                               "Missing days are unknown. The publication day can be a partial day.")

with tab_search:
    from dashboard.search_tab import render

    render(q, videos)

# ---------------------------------------------------------------- monetisation
with tab_money:
    subs = q("SELECT subscriber_count FROM channel_snapshots ORDER BY snapshot_date DESC LIMIT 1")
    hours = q("SELECT * FROM v_ypp_watch_hours ORDER BY day")
    shorts = q("SELECT * FROM v_ypp_shorts_views ORDER BY day")

    sub_now = int(subs.iloc[0, 0]) if not subs.empty else 0
    hours_now = float(hours["hours_365d"].iloc[-1]) if not hours.empty else 0.0
    shorts_now = int(shorts["views_90d"].iloc[-1]) if not shorts.empty else 0

    c1, c2, c3 = st.columns(3)
    c1.metric("Subscribers", f"{sub_now:,}")
    c1.caption(f"Target {YPP_SUBSCRIBERS:,}")
    c1.progress(min(sub_now / YPP_SUBSCRIBERS, 1.0))
    c2.metric("Long-form watch hours, last 365 days (est.)", f"{hours_now:,.0f}")
    c2.caption(f"Target {YPP_WATCH_HOURS_365D:,}")
    c2.progress(min(hours_now / YPP_WATCH_HOURS_365D, 1.0))
    c3.metric("Shorts views, last 90 days", f"{shorts_now:,}")
    c3.caption(f"Target {YPP_SHORTS_VIEWS_90D:,}")
    c3.progress(min(shorts_now / YPP_SHORTS_VIEWS_90D, 1.0))
    st.caption("You need the subscriber target plus **either** watch-hour target. Estimates "
               "exclude Shorts but can't exclude private or deleted videos: Studio's Earn tab "
               "has the official numbers.")

    if not hours.empty:
        recent = hours.tail(28)["hours"].mean()
        gap = max(YPP_WATCH_HOURS_365D - hours_now, 0)
        st.markdown(f"**Pace:** {recent:,.1f} long-form watch hours a day over the last 28 days "
                    f"(about {recent * 365:,.0f} a year). Gap to target: {gap:,.0f} hours.")
        h = hours[hours["day"] >= hours["day"].max() - pd.Timedelta(days=730)]
        fig = px.line(h, x="day", y="hours_365d", labels={"day": "", "hours_365d": "Hours"},
                      title="Rolling 365-day long-form watch hours")
        fig.update_traces(line=dict(color=SERIES[0], width=2),
                          hovertemplate="%{x|%d %b %Y}<br>%{y:,.0f} hours<extra></extra>")
        fig.add_hline(y=YPP_WATCH_HOURS_365D, line_dash="dot", line_color=NEUTRAL,
                      annotation_text="4,000 hours", annotation_position="top left")
        st.plotly_chart(style(fig), width="stretch")

# ---------------------------------------------------------------- formats
with tab_formats:
    all_games = sorted(videos["game"].dropna().unique())
    games = st.multiselect("Game", all_games, default=all_games)
    v = compare[compare["game"].isin(games)]
    mature = v[v["age_days"] >= 28]
    order = [FORMAT_LABELS[f] for f in FORMATS if FORMAT_LABELS[f] in set(v["format_label"])]

    summary = (mature.groupby("format_label")
               .agg(videos=("video_id", "count"),
                    median_engaged_28d=("engaged_views_28d", "median"),
                    median_views_28d=("views_28d", "median"),
                    median_view_pct=("avg_view_pct", "median"), median_ctr=("ctr", "median"),
                    median_impressions=("impressions", "median"),
                    subs_per_1k=("subs_per_1k_views", "median"),
                    watch_hours=("watch_hours_lifetime", "sum"))
               .reindex(order).dropna(how="all").reset_index())

    st.markdown(f"Compared on **{M_LABEL} in the first 28 days**, so old and new videos are on "
                "equal terms. Videos under 28 days old are left out of this tab.")
    st.caption(f"{len(mature)} videos ({period}"
               f"{', public only' if not include_hidden else ''}). Change the filters in the sidebar.")
    med_col = "median_engaged_28d" if M28 == "engaged_views_28d" else "median_views_28d"
    fig = px.strip(mature, x="format_label", y=M28, color="format_label",
                   color_discrete_map=FORMAT_COLOURS, category_orders={"format_label": order},
                   hover_name="title", log_y=True,
                   labels={"format_label": "", M28: f"{metric_choice} in first 28 days (log)"},
                   title="Every video, by format")
    fig.update_traces(marker=dict(size=9, line=dict(width=1, color="white")),
                      hovertemplate="%{hovertext}<br>%{y:,.0f} " + M_LABEL
                                    + " in 28 days<extra></extra>")
    medians = summary.dropna(subset=[med_col])
    fig.add_scatter(x=medians["format_label"], y=medians[med_col], mode="markers",
                    marker=dict(symbol="line-ew", size=36, line=dict(width=3, color="#191919")),
                    name="Median", hovertemplate="Median %{y:,.0f}<extra></extra>")
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 420), width="stretch")

    st.dataframe(summary, hide_index=True, width="stretch", column_config={
        "format_label": "Format",
        "videos": st.column_config.NumberColumn("Videos"),
        "median_engaged_28d": st.column_config.NumberColumn("Median engaged views (28d)",
                                                            format="%,d"),
        "median_views_28d": st.column_config.NumberColumn("Median views (28d)", format="%,d"),
        "median_view_pct": st.column_config.NumberColumn("Median avg % viewed", format="%.0f%%"),
        "median_ctr": st.column_config.NumberColumn("Median CTR", format="%.1f%%"),
        "median_impressions": st.column_config.NumberColumn("Median impressions", format="%,d"),
        "subs_per_1k": st.column_config.NumberColumn("Net subs per 1k views", format="%.1f"),
        "watch_hours": st.column_config.NumberColumn("Total watch hours", format="%,d"),
    })

    reach = v.dropna(subset=["ctr"])
    if reach.empty:
        st.info("No CTR data yet. Load a Studio/vidIQ export with `python -m analytics import-reach "
                "FILE` (see docs/CTR-REFRESH.md).")
    else:
        imported = pd.to_datetime(reach["reach_imported_at"]).max()
        st.caption(f"CTR and impressions are lifetime figures from the export loaded "
                   f"{imported:%d %b %Y}" if pd.notna(imported) else "CTR and impressions are "
                   "lifetime figures from the last Studio export")
        fig = px.scatter(reach, x="impressions", y="ctr", color="format_label", hover_name="title",
                         color_discrete_map=FORMAT_COLOURS, log_x=True,
                         category_orders={"format_label": order},
                         labels={"impressions": "Thumbnail impressions (log)", "ctr": "CTR (%)",
                                 "format_label": "Format"},
                         title="Click-through rate vs impressions")
        fig.update_traces(marker=dict(size=9, line=dict(width=1, color="white")),
                          hovertemplate="%{hovertext}<br>%{x:,.0f} impressions, "
                                        "%{y:.1f}% CTR<extra></extra>")
        st.plotly_chart(style(fig, 380), width="stretch")

    traffic = q("SELECT * FROM video_traffic")
    if not traffic.empty and not v.empty:
        t = traffic.merge(v[["video_id", "format_label"]], on="video_id")
        top = t.groupby("source")["views"].sum().nlargest(7).index
        t["source"] = t["source"].where(t["source"].isin(top), "Other")
        mix = t.groupby(["format_label", "source"], as_index=False)["views"].sum()
        mix["share"] = mix["views"] / mix.groupby("format_label")["views"].transform("sum")
        sources = list(top) + (["Other"] if "Other" in set(mix["source"]) else [])
        fig = px.bar(mix, y="format_label", x="share", color="source", orientation="h",
                     category_orders={"format_label": order, "source": sources},
                     color_discrete_sequence=SERIES, title="Where views come from",
                     labels={"format_label": "", "share": "Share of views", "source": "Source"})
        fig.update_traces(marker_line_width=2, marker_line_color="white",
                          hovertemplate="%{fullData.name}: %{x:.0%}<extra></extra>")
        fig.update_xaxes(tickformat=".0%")
        st.plotly_chart(style(fig, 360), width="stretch")

# ---------------------------------------------------------------- upload timing
with tab_timing:
    c1, c2 = st.columns(2)
    tz = c1.selectbox("Timezone", ["Europe/London", "Asia/Taipei", "America/New_York", "UTC"],
                      index=["Europe/London", "Asia/Taipei", "America/New_York", "UTC"].index(
                          settings.display_tz) if settings.display_tz in
                      ["Europe/London", "Asia/Taipei", "America/New_York", "UTC"] else 0)
    kinds = c2.multiselect("Content", ["long", "short", "live"], default=["long"])
    tv = compare[(compare["age_days"] >= 28) & compare["content_type"].isin(kinds)].copy()
    local = tv["published_at"].dt.tz_localize("UTC").dt.tz_convert(tz)
    tv["weekday"] = pd.Categorical(local.dt.day_name().str[:3], WEEKDAYS, ordered=True)
    tv["slot"] = (local.dt.hour // 4 * 4).map(lambda h: f"{h:02d}:00–{h + 4:02d}:00")

    if tv.empty:
        st.info("No videos older than 28 days match these filters.")
    else:
        st.caption(f"{len(tv)} videos. With this few uploads, treat differences as hints, "
                   "not proof: check the video count behind each cell.")
        grid = tv.groupby(["slot", "weekday"], observed=False).agg(
            median=(M28, "median"), n=("video_id", "count")).reset_index()
        pivot = grid.pivot(index="slot", columns="weekday", values="median")
        counts = grid.pivot(index="slot", columns="weekday", values="n")
        fig = go.Figure(go.Heatmap(
            z=pivot.values, x=pivot.columns.astype(str), y=pivot.index, colorscale=SEQ_BLUE,
            customdata=counts.values, xgap=2, ygap=2, colorbar=dict(title=f"Median {M_LABEL}"),
            hovertemplate="%{x} %{y}<br>Median %{z:,.0f} " + M_LABEL + " in 28 days"
                          "<br>%{customdata} videos<extra></extra>"))
        fig.update_layout(title=f"Median 28-day {M_LABEL} by upload slot ({tz})")
        st.plotly_chart(style(fig, 360), width="stretch")

        by_day = tv.groupby("weekday", observed=False).agg(
            median=(M28, "median"), n=("video_id", "count")).reset_index()
        fig = px.bar(by_day, x="weekday", y="median", text="n",
                     labels={"weekday": "", "median": f"Median {M_LABEL} (28d)"},
                     title="By weekday (label = number of videos)")
        fig.update_traces(marker_color=SERIES[0], texttemplate="n=%{text}", textposition="outside",
                          hovertemplate="%{x}: median %{y:,.0f} " + M_LABEL
                                        + ", %{text} videos<extra></extra>")
        st.plotly_chart(style(fig, 320), width="stretch")

# ---------------------------------------------------------------- retention
with tab_retention:
    ret = q("""SELECT r.*, v.title, v.duration_s, v.format, v.published_at
               FROM video_retention r JOIN videos v USING (video_id)
               WHERE v.content_type = 'long'""")
    if ret.empty:
        st.info("No retention data yet.")
    else:
        ret["format_label"] = ret["format"].map(FORMAT_LABELS)
        options = (ret.drop_duplicates("video_id").sort_values("published_at", ascending=False))
        pick = st.selectbox("Video", options["video_id"],
                            format_func=lambda i: options.set_index("video_id").loc[i, "title"])
        one = ret[ret["video_id"] == pick].sort_values("elapsed_ratio").copy()
        dur = int(one["duration_s"].iloc[0])
        fmt_label = one["format_label"].iloc[0]
        one["t"] = one["elapsed_ratio"] * dur
        peers = (ret[(ret["format"] == one["format"].iloc[0]) & (ret["video_id"] != pick)]
                 .groupby("elapsed_ratio", as_index=False)["audience_watch_ratio"].median())

        fig = go.Figure()
        if not peers.empty:
            fig.add_scatter(x=peers["elapsed_ratio"] * dur, y=peers["audience_watch_ratio"],
                            name=f"Median {fmt_label}", line=dict(color=NEUTRAL, width=2,
                                                                  dash="dot"),
                            hovertemplate="Format median: %{y:.0%}<extra></extra>")
        fig.add_scatter(x=one["t"], y=one["audience_watch_ratio"], name="This video",
                        line=dict(color=SERIES[0], width=2),
                        customdata=[fmt_time(s) for s in one["t"]],
                        hovertemplate="%{customdata}: %{y:.0%} still watching<extra></extra>")
        fig.update_yaxes(tickformat=".0%", title="Audience still watching")
        fig.update_xaxes(title="Time into video (seconds)")
        fig.update_layout(title="Audience retention", hovermode="x unified")
        st.plotly_chart(style(fig, 400), width="stretch")

        def at(seconds: float) -> float | None:
            hit = one[one["t"] >= seconds]
            return float(hit["audience_watch_ratio"].iloc[0]) if not hit.empty else None

        k1, k2, k3 = st.columns(3)
        k1.metric("Still watching at 0:30", f"{at(30):.0%}" if at(30) is not None else "–")
        k2.metric("At halfway", f"{at(dur / 2):.0%}" if at(dur / 2) is not None else "–")
        k3.metric("At the end", f"{one['audience_watch_ratio'].iloc[-1]:.0%}")

        # Biggest drops after the first 5% (the intro drop is expected and shown in the 0:30 metric)
        one["drop"] = one["audience_watch_ratio"].diff(-1)
        drops = one[one["elapsed_ratio"] > 0.05].nlargest(3, "drop")
        if not drops.empty:
            st.markdown("**Biggest drop-offs** (scrub to these points in Resolve):")
            st.table(pd.DataFrame({
                "At": [fmt_time(t) for t in drops["t"]],
                "Viewers lost": [f"{d:.1%} of starting audience" for d in drops["drop"]],
            }))

        hooks = (ret.assign(t=ret["elapsed_ratio"] * ret["duration_s"])
                 .query("t >= 30").sort_values("t").groupby("video_id").first()
                 .groupby("format_label")["audience_watch_ratio"].median()
                 .reindex([FORMAT_LABELS[f] for f in FORMATS]).dropna().reset_index())
        fig = px.bar(hooks, x="format_label", y="audience_watch_ratio", color="format_label",
                     color_discrete_map=FORMAT_COLOURS,
                     labels={"format_label": "", "audience_watch_ratio": "Still watching at 0:30"},
                     title="Hook strength by format (median share still watching at 0:30)")
        fig.update_traces(hovertemplate="%{x}: %{y:.0%}<extra></extra>")
        fig.update_yaxes(tickformat=".0%")
        fig.update_layout(showlegend=False)
        st.plotly_chart(style(fig, 320), width="stretch")

# ---------------------------------------------------------------- table
with tab_table:
    st.caption(f"{len(in_period)} videos ({period}), including unlisted and private.")
    cols = ["title", "published_at", "privacy", "format_label", "game", "content_type",
            "engaged_views_28d", "views_28d", "engaged_views_lifetime", "views_lifetime",
            "watch_hours_lifetime", "avg_view_pct", "impressions", "ctr", "net_subs",
            "subs_per_1k_views"]
    table = in_period[cols].sort_values("published_at", ascending=False)
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "title": "Title",
        "published_at": st.column_config.DatetimeColumn("Published", format="YYYY-MM-DD"),
        "privacy": "Privacy",
        "format_label": "Format",
        "game": "Game",
        "content_type": "Type",
        "engaged_views_28d": st.column_config.NumberColumn("Engaged views (28d)", format="%,d"),
        "views_28d": st.column_config.NumberColumn("Views (28d)", format="%,d"),
        "engaged_views_lifetime": st.column_config.NumberColumn("Engaged views", format="%,d"),
        "views_lifetime": st.column_config.NumberColumn("Views", format="%,d"),
        "watch_hours_lifetime": st.column_config.NumberColumn("Watch hours", format="%,d"),
        "avg_view_pct": st.column_config.NumberColumn("Avg % viewed", format="%.0f%%"),
        "impressions": st.column_config.NumberColumn("Impressions", format="%,d"),
        "ctr": st.column_config.NumberColumn("CTR", format="%.1f%%"),
        "net_subs": st.column_config.NumberColumn("Net subs", format="%,d"),
        "subs_per_1k_views": st.column_config.NumberColumn("Net subs per 1k views", format="%.1f"),
    })
    st.download_button("Download CSV", table.to_csv(index=False), "razorwave_videos.csv")
