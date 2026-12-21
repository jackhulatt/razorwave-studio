"""Shared data access, filters and chart styling for the analytics pages."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from analytics.config import get_settings
from analytics.db import busy, connect
from analytics.periods import VIEW_COUNT_CHANGE, comeback_date

# Categorical slots in fixed order (validated palette). A format keeps its colour everywhere.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FORMAT_COLOURS = {FORMAT_LABELS[f]: SERIES[i] for i, f in enumerate(FORMATS)}
NEUTRAL = "#9c9c9c"
INK = "#222145"
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
# What "how well did it do" means on every page: the first 28 days of one of these.
METRICS = {"Engaged views": "engaged_views_28d", "Views": "views_28d", "Watch hours": "watch_hours_28d"}
LAUNCH_COLUMNS = {
    "engaged_views_28d": "engaged_views",
    "views_28d": "views",
    "watch_hours_28d": "hours",
}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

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


def database() -> Path:
    """The VPS reads the scheduler's published copy, like Studio."""
    if os.getenv("RW_STUDIO_USE_COPY") == "1":
        return settings.copy_db_path
    return settings.db_path


@st.cache_data(ttl=600)
def db_path() -> tuple[Path, bool]:
    real = database()
    if os.getenv("RW_STUDIO_USE_COPY") == "1":
        return real, False
    if real.exists() and read(real, "SELECT COUNT(*) AS n FROM videos")["n"][0]:
        return real, False
    return settings.demo_db_path, True


@st.cache_data(ttl=600)
def _q(path: Path, sql: str, params=()) -> pd.DataFrame:
    return read(path, sql, params)


def q(sql: str, params=()) -> pd.DataFrame:
    return _q(db_path()[0], sql, tuple(params))


def launch_days(ids) -> pd.DataFrame:
    """Use the same publication date as Studio's catalogue. One row per video and day."""
    return q(
        """SELECT d.video_id, d.day - CAST(v.published_at AS DATE) AS age,
                  d.views, d.engaged_views, d.minutes_watched / 60 AS hours,
                  d.subs_gained, d.subs_lost, d.likes, d.comments, d.shares
           FROM video_daily d JOIN videos v USING (video_id)
           WHERE d.video_id IN (SELECT unnest(?))
             AND d.day BETWEEN CAST(v.published_at AS DATE) AND CAST(v.published_at AS DATE) + 27
             AND d.day < current_date""",
        (list(ids),),
    )


def launch_totals(daily: pd.DataFrame) -> pd.DataFrame:
    """A missing row or null measure leaves that measure unknown, never a partial sum."""
    return daily.drop(columns="age").groupby("video_id", as_index=False).sum(min_count=28)


def tables() -> set[str]:
    return set(q("SHOW TABLES").iloc[:, 0])


def style(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=40, b=10),
        legend=dict(orientation="h", y=-0.2),
        hoverlabel=dict(namelength=-1),
        font=dict(family="Inter, Arial, sans-serif", color=INK),
        title_font=dict(family="Montserrat, Arial, sans-serif", size=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zeroline=False)
    return fig


def fmt_time(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


@dataclass
class View:
    """The catalogue and the filters chosen at the top of every page."""

    videos: pd.DataFrame  # every video
    in_period: pd.DataFrame  # published in the chosen period, any privacy
    compare: pd.DataFrame  # in period, public unless hidden videos are included
    period: str
    include_hidden: bool
    metric: str  # "Engaged views" or "Views"
    m28: str  # 28-day column for the metric
    is_demo: bool

    @property
    def m_label(self) -> str:
        return self.metric.lower()

    @property
    def d3(self) -> str:
        """Plotly number format for the metric: hours keep a decimal."""
        return ",.1f" if self.m28 == "watch_hours_28d" else ",.0f"


def corrections_path(is_demo: bool) -> Path:
    """Studio saves format corrections and production hours here. On the VPS the dashboard
    mounts Studio's state volume read-only and names the file with RW_STUDIO_FORMATS."""
    if not is_demo and (path := os.getenv("RW_STUDIO_FORMATS")):
        return Path(path)
    return settings.data_dir / ("formats-demo.json" if is_demo else "formats.json")


def read_corrections(path: Path) -> dict:
    """Unreadable or malformed corrections are ignored: the catalogue's own formats still work."""
    try:
        data = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for vid, entry in data.items():
        if not isinstance(entry, dict):
            continue
        code, hours = entry.get("format"), entry.get("effort")
        out[vid] = dict(
            format=code if code in FORMAT_LABELS else None,
            effort=hours if isinstance(hours, int | float) and hours > 0 else None,
        )
    return out


@st.cache_data(ttl=60)
def _corrections(path: Path, mtime: float) -> dict:
    return read_corrections(path)


def corrections(is_demo: bool) -> dict:
    path = corrections_path(is_demo)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    return _corrections(path, mtime)


def apply_corrections(videos: pd.DataFrame, fixes: dict) -> pd.DataFrame:
    videos = videos.copy()
    manual = videos["video_id"].map(lambda v: (fixes.get(v) or {}).get("format"))
    videos["auto_format"] = videos["format"]
    videos["manual_format"] = manual.notna()
    videos["format"] = manual.fillna(videos["format"])
    videos["effort_hours"] = videos["video_id"].map(lambda v: (fixes.get(v) or {}).get("effort"))
    videos["effort_hours"] = pd.to_numeric(videos["effort_hours"], errors="coerce")
    videos["format_label"] = videos["format"].map(FORMAT_LABELS).fillna("Other")
    return videos


def load_videos() -> pd.DataFrame:
    videos = apply_corrections(q("SELECT * FROM v_video_summary"), corrections(db_path()[1]))
    videos["published_at"] = pd.to_datetime(videos["published_at"])
    # Existing databases can have a view that sums partial launches. Use the same
    # complete measures for All videos, Upload timing and Formats without migrating it.
    if not videos.empty:
        totals = launch_totals(launch_days(videos["video_id"])).set_index("video_id")
        for metric, column in LAUNCH_COLUMNS.items():
            videos[metric] = videos["video_id"].map(totals[column])
    return videos


def filters(videos: pd.DataFrame, is_demo: bool) -> View:
    """Draw the shared filter row. Widgets live in the entry script, so choices persist
    while moving between pages."""
    has_engaged = videos["engaged_views_lifetime"].notna().any()
    comeback = comeback_date(videos, settings.comeback_date)
    periods: dict[str, object] = {"All time": None}
    if comeback:
        periods[f"Since the comeback ({comeback:%d %b %Y})"] = comeback
    periods[f"Since the view-count change ({VIEW_COUNT_CHANGE:%d %b %Y})"] = VIEW_COUNT_CHANGE
    periods["Custom date"] = "custom"

    with st.expander("Filters", expanded=False, icon=":material/tune:"):
        c1, c2, c3 = st.columns([2, 3, 2])
        metric = c1.radio(
            "Compare videos on",
            list(METRICS),
            index=0 if has_engaged else 1,
            horizontal=True,
            key="metric",
            help="Since 27 Aug 2026 YouTube counts long-form views from the first frame (about "
            "1.7–1.9× more than before). Engaged views (past the first few seconds) aren't "
            "affected, so they compare old and new videos fairly.",
        )
        period = c2.selectbox("Published", list(periods), key="period")
        since = periods[period]
        if since == "custom":
            since = c2.date_input("Published since", value=videos["published_at"].min().date(), key="since")
        include_hidden = c3.toggle(
            "Include unlisted and private videos",
            value=False,
            key="hidden",
            help="Off by default: unlisted and private videos get little or no traffic, so they "
            "drag format and timing comparisons down.",
        )
        if comeback and not settings.comeback_date:
            st.caption(
                "Comeback = first WoWS upload after the longest break. Set RW_COMEBACK_DATE in "
                ".env to change it."
            )
    if metric == "Engaged views" and not has_engaged:
        st.caption("No engaged views stored yet: showing views. The next daily run backfills them.")
        metric = "Views"

    in_period = videos if since is None else videos[videos["published_at"].dt.date >= since]
    public = in_period["privacy"].fillna("public") == "public"
    compare = in_period if include_hidden else in_period[public]
    return View(
        videos=videos,
        in_period=in_period,
        compare=compare,
        period=period,
        include_hidden=include_hidden,
        metric=metric,
        m28=METRICS[metric],
        is_demo=is_demo,
    )


def describe(view: View, n: int) -> str:
    hidden = "" if view.include_hidden else ", public only"
    return f"{n} videos ({view.period}{hidden}). Change this under Filters."


MARK_KINDS = {
    "long": ("Upload", "#5644c8", "triangle-up"),
    "short": ("Short", "#5644c8", "triangle-up"),
    "live": ("Stream", "#f47230", "diamond"),
}


def releases(videos: pd.DataFrame, start, end) -> pd.DataFrame:
    """Public uploads and streams published between two dates, for marking on channel charts."""
    v = videos[(videos["privacy"].fillna("public") == "public") & videos["content_type"].isin(MARK_KINDS)]
    day = v["published_at"].dt.tz_localize(None) if v["published_at"].dt.tz else v["published_at"]
    keep = (day >= pd.Timestamp(start)) & (day <= pd.Timestamp(end) + pd.Timedelta(days=1))
    out = v[keep].assign(day=day[keep].dt.normalize())
    out["kind"] = out["content_type"].map(lambda k: MARK_KINDS[k][0])
    return out.sort_values("day")


def mark_releases(fig: go.Figure, videos: pd.DataFrame, start, end) -> go.Figure:
    """Small markers along the bottom of a dated chart, one per upload or stream, with the title
    on hover. They sit on their own hidden axis so they never change the chart's scale."""
    marks = releases(videos, start, end)
    for kind, colour, symbol in dict.fromkeys(MARK_KINDS.values()):
        rows = marks[marks["kind"] == kind]
        if rows.empty:
            continue
        fig.add_scatter(
            x=rows["day"],
            y=[0.03] * len(rows),
            yaxis="y9",
            mode="markers",
            name=kind + "s",
            marker=dict(symbol=symbol, size=10, color=colour, line=dict(width=1, color="white")),
            customdata=rows[["title"]],
            hovertemplate="%{x|%d %b %Y}: %{customdata[0]}<extra>" + kind + "</extra>",
        )
    fig.update_layout(yaxis9=dict(overlaying="y", range=[0, 1], visible=False, fixedrange=True))
    return fig
