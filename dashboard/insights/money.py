"""Progress towards the YouTube Partner Programme thresholds."""

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics.config import YPP_SHORTS_VIEWS_90D, YPP_SUBSCRIBERS, YPP_WATCH_HOURS_365D
from dashboard.insights.common import NEUTRAL, SERIES, View, mark_releases, q, style


def render(view: View) -> None:
    subs = q("SELECT subscriber_count FROM channel_snapshots ORDER BY snapshot_date DESC LIMIT 1")
    hours = q("SELECT * FROM v_ypp_watch_hours ORDER BY day")
    shorts = q("SELECT * FROM v_ypp_shorts_views ORDER BY day")

    sub_now = int(subs.iloc[0, 0]) if not subs.empty else 0
    hours_now = float(hours["hours_365d"].iloc[-1]) if not hours.empty else 0.0
    shorts_now = int(shorts["views_90d"].iloc[-1]) if not shorts.empty else 0

    c1, c2, c3 = st.columns(3)
    for col, label, now, target, fmt in [
        (c1, "Subscribers", sub_now, YPP_SUBSCRIBERS, "{:,}"),
        (c2, "Long-form watch hours, last 365 days (est.)", hours_now, YPP_WATCH_HOURS_365D, "{:,.0f}"),
        (c3, "Shorts views, last 90 days", shorts_now, YPP_SHORTS_VIEWS_90D, "{:,}"),
    ]:
        with col.container(border=True):
            st.metric(label, fmt.format(now))
            st.caption(f"Target {target:,}")
            st.progress(min(now / target, 1.0))
    st.caption(
        "You need the subscriber target plus **either** watch-hour target. Estimates exclude Shorts "
        "but can't exclude private or deleted videos: YouTube Studio's Earn tab has the official "
        "numbers."
    )

    if not hours.empty:
        recent = hours.tail(28)["hours"].mean()
        gap = max(YPP_WATCH_HOURS_365D - hours_now, 0)
        st.markdown(
            f"**Pace:** {recent:,.1f} long-form watch hours a day over the last 28 days (about "
            f"{recent * 365:,.0f} a year). Gap to target: {gap:,.0f} hours."
        )
        h = hours[hours["day"] >= hours["day"].max() - pd.Timedelta(days=730)]
        fig = px.line(
            h,
            x="day",
            y="hours_365d",
            labels={"day": "", "hours_365d": "Hours"},
            title="Rolling 365-day long-form watch hours",
        )
        fig.update_traces(
            line=dict(color=SERIES[0], width=2),
            hovertemplate="%{x|%d %b %Y}<br>%{y:,.0f} hours<extra></extra>",
        )
        fig.add_hline(
            y=YPP_WATCH_HOURS_365D,
            line_dash="dot",
            line_color=NEUTRAL,
            annotation_text=f"{YPP_WATCH_HOURS_365D:,} hours",
            annotation_position="top left",
        )
        mark_releases(fig, view.videos, h["day"].min(), h["day"].max())
        st.plotly_chart(style(fig), width="stretch")
        st.caption("Markers along the bottom are uploads and streams; hover for the title.")
