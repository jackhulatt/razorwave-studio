"""Razorwave channel dashboard.

Run:  streamlit run dashboard/app.py
Reads data/razorwave.duckdb, or data/demo.duckdb (synthetic) if the real one doesn't exist.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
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

# Categorical slots in fixed order (validated palette). A format keeps its colour everywhere.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FORMAT_COLOURS = {FORMAT_LABELS[f]: SERIES[i] for i, f in enumerate(FORMATS)}
NEUTRAL = "#9c9c9c"
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

st.set_page_config(page_title="Razorwave Studio", layout="wide")
settings = get_settings()


@st.cache_resource
def get_con(path: str):
    return duckdb.connect(path, read_only=True)


def db_path() -> tuple[Path, bool]:
    if settings.db_path.exists():
        with duckdb.connect(str(settings.db_path), read_only=True) as c:
            has_videos = c.execute("SELECT COUNT(*) FROM videos").fetchall()[0][0] > 0
        if has_videos:
            return settings.db_path, False
    return settings.demo_db_path, True


path, is_demo = db_path()
if not path.exists():
    st.error("No database found. Run `python -m analytics backfill` "
             "(or `python -m analytics demo` for synthetic data).")
    st.stop()
con = get_con(str(path))


@st.cache_data(ttl=600)
def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).df()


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

# ---------------------------------------------------------------- header
st.title("Razorwave Studio")
if is_demo:
    st.warning("Showing **demo data**: every number is randomly generated. "
               "Run `python -m analytics backfill` to load the real channel.")
runs = q("SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 1")
if not runs.empty:
    r = runs.iloc[0]
    st.caption(f"Last pipeline run: {r.run_at:%Y-%m-%d %H:%M} UTC ({r.mode}, {r.status})")

tab_money, tab_formats, tab_timing, tab_retention, tab_table = st.tabs(
    ["Monetisation", "Formats", "Upload timing", "Retention", "All videos"])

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
    f1, f2 = st.columns([2, 1])
    games = f1.multiselect("Game", sorted(videos["game"].dropna().unique()),
                           default=sorted(videos["game"].dropna().unique()))
    since = f2.date_input("Published since", value=videos["published_at"].min().date())
    v = videos[videos["game"].isin(games) & (videos["published_at"].dt.date >= since)]
    mature = v[v["age_days"] >= 28]
    order = [FORMAT_LABELS[f] for f in FORMATS if FORMAT_LABELS[f] in set(v["format_label"])]

    summary = (mature.groupby("format_label")
               .agg(videos=("video_id", "count"), median_views_28d=("views_28d", "median"),
                    median_view_pct=("avg_view_pct", "median"), median_ctr=("ctr", "median"),
                    subs_per_1k=("subs_per_1k_views", "median"),
                    watch_hours=("watch_hours_lifetime", "sum"))
               .reindex(order).dropna(how="all").reset_index())

    st.markdown("Compared on **views in the first 28 days**, so old and new videos are on equal "
                "terms. Videos under 28 days old are left out of this tab.")
    fig = px.strip(mature, x="format_label", y="views_28d", color="format_label",
                   color_discrete_map=FORMAT_COLOURS, category_orders={"format_label": order},
                   hover_name="title", log_y=True,
                   labels={"format_label": "", "views_28d": "Views in first 28 days (log)"},
                   title="Every video, by format")
    fig.update_traces(marker=dict(size=9, line=dict(width=1, color="white")),
                      hovertemplate="%{hovertext}<br>%{y:,.0f} views in 28 days<extra></extra>")
    medians = summary.dropna(subset=["median_views_28d"])
    fig.add_scatter(x=medians["format_label"], y=medians["median_views_28d"], mode="markers",
                    marker=dict(symbol="line-ew", size=36, line=dict(width=3, color="#191919")),
                    name="Median", hovertemplate="Median %{y:,.0f}<extra></extra>")
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 420), width="stretch")

    st.dataframe(summary, hide_index=True, width="stretch", column_config={
        "format_label": "Format",
        "videos": st.column_config.NumberColumn("Videos"),
        "median_views_28d": st.column_config.NumberColumn("Median views (28d)", format="%,d"),
        "median_view_pct": st.column_config.NumberColumn("Median avg % viewed", format="%.0f%%"),
        "median_ctr": st.column_config.NumberColumn("Median CTR", format="%.1f%%"),
        "subs_per_1k": st.column_config.NumberColumn("Net subs per 1k views", format="%.1f"),
        "watch_hours": st.column_config.NumberColumn("Total watch hours", format="%,d"),
    })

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
    tv = videos[(videos["age_days"] >= 28) & videos["content_type"].isin(kinds)].copy()
    local = tv["published_at"].dt.tz_localize("UTC").dt.tz_convert(tz)
    tv["weekday"] = pd.Categorical(local.dt.day_name().str[:3], WEEKDAYS, ordered=True)
    tv["slot"] = (local.dt.hour // 4 * 4).map(lambda h: f"{h:02d}:00–{h + 4:02d}:00")

    if tv.empty:
        st.info("No videos older than 28 days match these filters.")
    else:
        st.caption(f"{len(tv)} videos. With this few uploads, treat differences as hints, "
                   "not proof: check the video count behind each cell.")
        grid = tv.groupby(["slot", "weekday"], observed=False).agg(
            median=("views_28d", "median"), n=("video_id", "count")).reset_index()
        pivot = grid.pivot(index="slot", columns="weekday", values="median")
        counts = grid.pivot(index="slot", columns="weekday", values="n")
        fig = go.Figure(go.Heatmap(
            z=pivot.values, x=pivot.columns.astype(str), y=pivot.index, colorscale=SEQ_BLUE,
            customdata=counts.values, xgap=2, ygap=2, colorbar=dict(title="Median views"),
            hovertemplate="%{x} %{y}<br>Median %{z:,.0f} views in 28 days"
                          "<br>%{customdata} videos<extra></extra>"))
        fig.update_layout(title=f"Median 28-day views by upload slot ({tz})")
        st.plotly_chart(style(fig, 360), width="stretch")

        by_day = tv.groupby("weekday", observed=False).agg(
            median=("views_28d", "median"), n=("video_id", "count")).reset_index()
        fig = px.bar(by_day, x="weekday", y="median", text="n",
                     labels={"weekday": "", "median": "Median views (28d)"},
                     title="By weekday (label = number of videos)")
        fig.update_traces(marker_color=SERIES[0], texttemplate="n=%{text}", textposition="outside",
                          hovertemplate="%{x}: median %{y:,.0f} views, %{text} videos<extra></extra>")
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
    cols = ["title", "published_at", "format_label", "game", "content_type", "views_28d",
            "views_lifetime", "watch_hours_lifetime", "avg_view_pct", "ctr", "impressions",
            "net_subs", "subs_per_1k_views"]
    table = videos[cols].sort_values("published_at", ascending=False)
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "published_at": st.column_config.DatetimeColumn("Published", format="YYYY-MM-DD"),
        "avg_view_pct": st.column_config.NumberColumn("Avg % viewed", format="%.0f%%"),
        "ctr": st.column_config.NumberColumn("CTR", format="%.1f%%"),
        "watch_hours_lifetime": st.column_config.NumberColumn("Watch hours", format="%,d"),
    })
    st.download_button("Download CSV", table.to_csv(index=False), "razorwave_videos.csv")
