"""Audience retention: compare several videos, then look closely at one."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics.classify import FORMAT_LABELS, FORMATS
from dashboard.insights.common import FORMAT_COLOURS, NEUTRAL, SERIES, View, fmt_time, q, style

MAX_VIDEOS = len(SERIES)
PERCENT, TIME = "% of the video", "Time into video"
CHECKPOINTS = [
    ("At 0:30", None, 30),
    ("At 25%", 0.25, None),
    ("At 50%", 0.5, None),
    ("At 75%", 0.75, None),
    ("At the end", 1.0, None),
]


def at(curve: pd.DataFrame, ratio: float) -> float | None:
    """Share still watching at a point of the video, interpolated between reported points.
    Before the first reported point there is no measurement."""
    if curve.empty or ratio < curve["elapsed_ratio"].iloc[0] or ratio > 1:
        return None
    return float(np.interp(ratio, curve["elapsed_ratio"], curve["audience_watch_ratio"]))


def checkpoints(curve: pd.DataFrame, duration_s: float) -> dict[str, float | None]:
    out = {}
    for label, ratio, seconds in CHECKPOINTS:
        if seconds is not None:
            ratio = seconds / duration_s if duration_s else 2.0
        out[label] = at(curve, ratio)
    return out


def median_curve(ret: pd.DataFrame, fmt: str, exclude=()) -> pd.DataFrame:
    """Median share still watching at each reported point, across one format's videos."""
    peers = ret[(ret["format"] == fmt) & ~ret["video_id"].isin(exclude)]
    out = peers.groupby("elapsed_ratio", as_index=False).agg(
        audience_watch_ratio=("audience_watch_ratio", "median"), videos=("video_id", "nunique")
    )
    return out.sort_values("elapsed_ratio")


def label_for(row) -> str:
    title = row["title"] if len(row["title"]) <= 42 else row["title"][:40].rstrip() + "…"
    return f"{title} ({row['published_at']:%d %b %y})"


def comparison(ret: pd.DataFrame, picks: list[str], mode: str, median_of: str | None) -> go.Figure:
    fig = go.Figure()
    if median_of and mode == PERCENT:
        med = median_curve(ret, median_of)
        n = int(med["videos"].max()) if not med.empty else 0
        fig.add_scatter(
            x=med["elapsed_ratio"],
            y=med["audience_watch_ratio"],
            name=f"Median {FORMAT_LABELS.get(median_of, median_of)} ({n} videos)",
            line=dict(color=NEUTRAL, width=2, dash="dot"),
            hovertemplate="Format median: %{y:.0%}<extra></extra>",
        )
    for colour, vid in zip(SERIES, picks, strict=False):
        one = ret[ret["video_id"] == vid].sort_values("elapsed_ratio")
        dur = float(one["duration_s"].iloc[0])
        t = one["elapsed_ratio"] * dur
        x = one["elapsed_ratio"] if mode == PERCENT else t / 60
        fig.add_scatter(
            x=x,
            y=one["audience_watch_ratio"],
            name=one["label"].iloc[0],
            line=dict(color=colour, width=2),
            customdata=np.stack([[fmt_time(s) for s in t], one["elapsed_ratio"]], axis=-1),
            hovertemplate="%{customdata[0]} (%{customdata[1]:.0%}): %{y:.0%} still watching"
            "<extra>%{fullData.name}</extra>",
        )
    fig.update_yaxes(tickformat=".0%", title="Audience still watching", rangemode="tozero")
    if mode == PERCENT:
        fig.update_xaxes(tickformat=".0%", title="Share of the video", range=[0, 1])
    else:
        fig.update_xaxes(title="Minutes into the video", rangemode="tozero")
    fig.update_layout(title="Audience retention", hovermode="closest", legend=dict(y=-0.25))
    return fig


def render(view: View) -> None:
    ret = q("""SELECT r.video_id, r.elapsed_ratio, r.audience_watch_ratio, r.relative_retention,
                      v.title, v.duration_s,
                      v.format, v.published_at, v.privacy
               FROM video_retention r JOIN videos v USING (video_id)
               WHERE v.content_type = 'long' AND r.audience_watch_ratio IS NOT NULL
                 AND v.duration_s > 0""")
    if ret.empty:
        st.info("No retention data yet.")
        return
    ret["published_at"] = pd.to_datetime(ret["published_at"])
    # Use Studio's format corrections, like every other page.
    ret["format"] = ret["video_id"].map(view.videos.set_index("video_id")["format"]).fillna(ret["format"])
    ret["format_label"] = ret["format"].map(FORMAT_LABELS).fillna("Other")
    options = ret.drop_duplicates("video_id")
    options = options[options["video_id"].isin(view.compare["video_id"])]
    if options.empty:
        st.info("No long videos with a retention curve match the filters.")
        return
    options = options.sort_values("published_at", ascending=False).set_index("video_id")
    options["label"] = options.apply(label_for, axis=1)
    ret = ret.merge(options[["label"]], left_on="video_id", right_index=True, how="left")
    ret["label"] = ret["label"].fillna(ret["title"])

    st.caption(
        "Lifetime retention curves for long videos. A value above 100% means viewers rewatched "
        "that part. " + f"{len(options)} videos have a curve in this selection."
    )
    picks = st.multiselect(
        "Videos to compare",
        list(options.index),
        default=list(options.index[: min(3, len(options))]),
        format_func=lambda i: options.loc[i, "label"],
        max_selections=MAX_VIDEOS,
        key="retention_picks",
    )
    c1, c2 = st.columns([1, 1])
    mode = c1.segmented_control("Line up by", [PERCENT, TIME], default=PERCENT, key="retention_mode")
    mode = mode or PERCENT
    formats = [f for f in FORMATS if f in set(options["format"])]
    median_of = None
    if mode == PERCENT:
        median_of = c2.selectbox(
            "Add a format median",
            [None, *formats],
            format_func=lambda f: "None" if f is None else FORMAT_LABELS.get(f, f),
            key="retention_median",
        )
    else:
        c2.caption("Format medians line up by share of the video, so they show in % mode only.")
    if not picks and not median_of:
        st.info("Choose up to eight videos to compare.")
    else:
        st.plotly_chart(style(comparison(ret, picks, mode, median_of), 460), width="stretch")

    if picks:
        rows = []
        for vid in picks:
            one = ret[ret["video_id"] == vid].sort_values("elapsed_ratio")
            dur = float(options.loc[vid, "duration_s"])
            rows.append(
                {
                    "Video": options.loc[vid, "label"],
                    "Length": fmt_time(dur),
                    "Format": options.loc[vid, "format_label"],
                    **checkpoints(one, dur),
                    "YouTube benchmark": benchmark(one),
                }
            )
        points = pd.DataFrame(rows)
        st.dataframe(
            points,
            hide_index=True,
            width="stretch",
            column_config={
                **{
                    label: st.column_config.NumberColumn(label, format="percent") for label, *_ in CHECKPOINTS
                },
                "YouTube benchmark": st.column_config.NumberColumn(
                    "YouTube benchmark",
                    format="%.2f",
                    help="YouTube's comparison with videos of a similar length across YouTube, averaged "
                    "over the video: 0.5 is typical, higher keeps viewers better.",
                ),
            },
        )
        st.caption(
            "Share of the starting audience still watching, read from each curve. The YouTube "
            "benchmark compares each video with similar-length videos across YouTube (0.5 is typical)."
        )

    st.divider()
    detail(ret, options, picks)
    hooks(ret)


def detail(ret: pd.DataFrame, options: pd.DataFrame, picks: list[str]) -> None:
    st.subheader("One video in detail")
    pick = st.selectbox(
        "Video",
        picks or list(options.index),
        format_func=lambda i: options.loc[i, "label"],
        key="retention_detail",
    )
    one = ret[ret["video_id"] == pick].sort_values("elapsed_ratio").copy()
    dur = float(options.loc[pick, "duration_s"])
    fmt = options.loc[pick, "format"]
    one["t"] = one["elapsed_ratio"] * dur
    peers = median_curve(ret, fmt, exclude=[pick])

    fig = go.Figure()
    if not peers.empty:
        fig.add_scatter(
            x=peers["elapsed_ratio"] * dur,
            y=peers["audience_watch_ratio"],
            name=f"Median {FORMAT_LABELS.get(fmt, 'Other')}",
            line=dict(color=NEUTRAL, width=2, dash="dot"),
            hovertemplate="Format median: %{y:.0%}<extra></extra>",
        )
    fig.add_scatter(
        x=one["t"],
        y=one["audience_watch_ratio"],
        name="This video",
        line=dict(color=SERIES[0], width=2),
        customdata=[fmt_time(s) for s in one["t"]],
        hovertemplate="%{customdata}: %{y:.0%} still watching<extra></extra>",
    )
    fig.update_yaxes(tickformat=".0%", title="Audience still watching")
    fig.update_xaxes(title="Time into video (seconds)")
    fig.update_layout(title="Audience retention against the format median", hovermode="x unified")
    st.plotly_chart(style(fig, 400), width="stretch")

    youtube_benchmark(one, dur)

    marks = checkpoints(one, dur)
    k1, k2, k3 = st.columns(3)
    for col, key, label in [
        (k1, "At 0:30", "Still watching at 0:30"),
        (k2, "At 50%", "At halfway"),
        (k3, "At the end", "At the end"),
    ]:
        col.metric(label, "–" if marks[key] is None else f"{marks[key]:.0%}")

    # Biggest drops after the first 5% (the intro drop is expected and shown in the 0:30 metric)
    one["drop"] = one["audience_watch_ratio"].diff(-1)
    drops = one[one["elapsed_ratio"] > 0.05].nlargest(3, "drop")
    if not drops.empty:
        st.markdown("**Biggest drop-offs** (scrub to these points in Resolve):")
        st.dataframe(
            pd.DataFrame(
                {
                    "At": [fmt_time(t) for t in drops["t"]],
                    "Viewers lost": [f"{d:.1%} of starting audience" for d in drops["drop"]],
                }
            ),
            hide_index=True,
        )


def benchmark(curve: pd.DataFrame) -> float | None:
    """YouTube's relative retention averaged over the reported points (0.5 = typical)."""
    values = curve["relative_retention"].dropna()
    return float(values.mean()) if not values.empty else None


def youtube_benchmark(one: pd.DataFrame, dur: float) -> None:
    rel = one.dropna(subset=["relative_retention"])
    if rel.empty:
        return
    fig = go.Figure()
    fig.add_scatter(
        x=rel["t"],
        y=rel["relative_retention"],
        name="This video",
        line=dict(color=SERIES[0], width=2),
        fill="tozeroy",
        fillcolor="rgba(37,125,224,0.08)",
        customdata=[fmt_time(s) for s in rel["t"]],
        hovertemplate="%{customdata}: %{y:.2f}<extra></extra>",
    )
    fig.add_hline(
        y=0.5,
        line_dash="dot",
        line_color=NEUTRAL,
        annotation_text="Typical for its length",
        annotation_position="top left",
    )
    fig.update_yaxes(range=[0, 1], title="Against similar videos", tickvals=[0, 0.25, 0.5, 0.75, 1])
    fig.update_xaxes(title="Time into video (seconds)", range=[0, dur])
    fig.update_layout(title="Against videos of a similar length across YouTube", hovermode="x unified")
    st.plotly_chart(style(fig, 300), width="stretch")
    st.caption(
        "YouTube's own benchmark at each point: above 0.5 the video keeps viewers better than most "
        "videos of a similar length, below 0.5 worse. It covers all of YouTube, not just this channel."
    )


def hooks(ret: pd.DataFrame) -> None:
    hook = (
        ret.assign(t=ret["elapsed_ratio"] * ret["duration_s"])
        .query("t >= 30")
        .sort_values("t")
        .groupby("video_id")
        .first()
        .groupby("format_label")["audience_watch_ratio"]
        .median()
        .reindex([FORMAT_LABELS[f] for f in FORMATS])
        .dropna()
        .reset_index()
    )
    if hook.empty:
        return
    fig = px.bar(
        hook,
        x="format_label",
        y="audience_watch_ratio",
        color="format_label",
        color_discrete_map=FORMAT_COLOURS,
        labels={"format_label": "", "audience_watch_ratio": "Still watching at 0:30"},
        title="Hook strength by format (median share still watching at 0:30)",
    )
    fig.update_traces(hovertemplate="%{x}: %{y:.0%}<extra></extra>")
    fig.update_yaxes(tickformat=".0%")
    fig.update_layout(showlegend=False)
    st.plotly_chart(style(fig, 320), width="stretch")
