"""Razorwave channel analytics.

Run:  streamlit run dashboard/app.py
Studio shows it inside its Analytics page. On the VPS it runs at /analytics behind the same login.
Reads data/razorwave.duckdb (or the published copy when RW_STUDIO_USE_COPY=1), or
data/demo.duckdb (synthetic) if the real one doesn't exist.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard.insights import (  # noqa: E402
    common,
    engagement,
    formats,
    money,
    peers,
    playback,
    reach,
    retention,
    search,
    ships,
    timing,
    videos,
)

st.set_page_config(page_title="Analytics · Razorwave Studio", layout="wide")

path, is_demo = common.db_path()
if not path.exists():
    st.error(
        "No database found. Run `python -m analytics backfill` "
        "(or `python -m analytics demo` for synthetic data)."
    )
    st.stop()

# Each page has its own address, so Studio can link straight to it (/analytics/retention).
PAGES = [
    (formats, "Formats", "formats", ":material/category:"),
    (peers, "Peers", "peers", ":material/compare_arrows:"),
    (retention, "Retention", "retention", ":material/show_chart:"),
    (reach, "Reach", "reach", ":material/travel_explore:"),
    (engagement, "Engagement", "engagement", ":material/thumb_up:"),
    (timing, "Upload timing", "timing", ":material/schedule:"),
    (playback, "Playback", "playback", ":material/smart_display:"),
    (search, "Search", "search", ":material/search:"),
    (ships, "Ships", "ships", ":material/sailing:"),
    (money, "Monetisation", "monetisation", ":material/payments:"),
    (videos, "All videos", "videos", ":material/table_rows:"),
]

catalogue = common.load_videos()
if is_demo:
    st.warning(
        "Showing **demo data**: every number is randomly generated. Run "
        "`python -m analytics backfill` to load the real channel."
    )
view = common.filters(catalogue, is_demo)


def page(module, title):
    def run():
        st.subheader(title)
        module.render(view)

    run.__name__ = f"page_{module.__name__.rsplit('.', 1)[-1]}"
    return run


current = st.navigation(
    [
        st.Page(page(module, title), title=title, url_path=url, icon=icon, default=i == 0)
        for i, (module, title, url, icon) in enumerate(PAGES)
    ],
    position="top",
)
current.run()

runs = common.q("SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 1")
if not runs.empty:
    r = runs.iloc[0]
    st.caption(f"Last pipeline run: {r.run_at:%d %b %Y %H:%M} UTC ({r['mode']}, {r.status})")
