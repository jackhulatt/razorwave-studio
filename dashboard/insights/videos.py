"""Every video in the chosen period, as a sortable table."""

import streamlit as st

from dashboard.insights.common import View

COLUMNS = {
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
}


def render(view: View) -> None:
    st.caption(f"{len(view.in_period)} videos ({view.period}), including unlisted and private.")
    table = view.in_period[list(COLUMNS)].sort_values("published_at", ascending=False)
    st.dataframe(table, hide_index=True, width="stretch", column_config=COLUMNS)
    st.download_button("Download CSV", table.to_csv(index=False), "razorwave_videos.csv")
