"""Your ship videos against other creators' videos on the same ship."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics.search import ship_matcher
from dashboard.insights.common import NEUTRAL, View, q, style, tables

ACCENT = "#5644c8"
MIN_AGE = 7  # days: a day-old video's views per day would swamp everything else
MEASURES = {"Views per day": "per_day", "Lifetime views": "views"}


def per_day(views, published, on) -> pd.Series:
    age = (pd.to_datetime(on) - pd.to_datetime(published)).dt.days.clip(lower=MIN_AGE)
    return views / age


def own_ship_videos(videos: pd.DataFrame, ships: list[str]) -> pd.DataFrame:
    """Public long videos whose title names one of the researched ships."""
    match = ship_matcher(ships)
    wanted = set(ships)
    v = videos[(videos["content_type"] == "long") & (videos["privacy"].fillna("public") == "public")].copy()
    v["ship"] = v["title"].map(lambda t: match(t or ""))
    v = v[v["ship"].isin(wanted)]
    v["views"] = v["public_view_count"]
    v["per_day"] = per_day(v["views"], v["published_at"].dt.tz_localize(None), pd.Timestamp(date.today()))
    return v


def compare(field: pd.DataFrame, own: pd.DataFrame, measure: str) -> pd.DataFrame:
    """For each ship you've covered: your best video against everyone else's on that ship."""
    rows = []
    for ship, mine in own.groupby("ship"):
        others = field[field["ship"] == ship].dropna(subset=[measure])
        best = mine.sort_values(measure, ascending=False).iloc[0]
        rows.append(
            dict(
                ship=ship,
                title=best["title"],
                yours=best[measure],
                videos=len(others),
                median=others[measure].median() if len(others) else None,
                rank=int((others[measure] > best[measure]).sum()) + 1,
                of=len(others) + 1,
                top=others[measure].max() if len(others) else None,
            )
        )
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["vs_median"] = out["yours"] / out["median"].where(out["median"] > 0)
    return out.sort_values("vs_median", ascending=False)


def gaps(field: pd.DataFrame, covered: set[str], checked: pd.Series) -> pd.DataFrame:
    """Ships you haven't covered: how much other creators' guides get, and how fresh they are."""
    rows = []
    for ship, others in field[~field["ship"].isin(covered)].groupby("ship"):
        cutoff = pd.Timestamp(checked.get(ship, pd.Timestamp(date.today()))) - pd.Timedelta(days=365)
        guides = others[others["guide"].fillna(False)]
        recent = guides[pd.to_datetime(guides["published"]) >= cutoff]
        rows.append(
            dict(
                ship=ship,
                videos=len(others),
                guides=len(guides),
                recent_guides=len(recent),
                guide_median=recent["per_day"].median() if len(recent) else None,
                median=others["per_day"].median(),
                newest_guide=pd.to_datetime(guides["published"]).max() if len(guides) else None,
            )
        )
    out = pd.DataFrame(rows)
    return out.sort_values("median", ascending=False) if not out.empty else out


def render(view: View) -> None:
    if not {"research_videos", "research_checks"} <= tables():
        st.info(
            "No ship research stored yet. The content-research collector fills this page "
            "(`python -m analytics.research`)."
        )
        return
    field = q("SELECT v.*, c.checked FROM research_videos v JOIN research_checks c USING (ship)")
    checked = q("SELECT ship, checked FROM research_checks").set_index("ship")["checked"]
    if field.empty:
        st.info("The ship research has no videos yet.")
        return
    field["per_day"] = per_day(field["views"], field["published"], field["checked"])
    ships = sorted(field["ship"].unique())
    own = own_ship_videos(view.videos, ships)

    st.markdown(
        f"Your ship videos against other creators' videos on the same ship. {len(ships)} ships "
        f"researched, last checked {pd.to_datetime(checked).max():%d %b %Y}."
    )
    st.caption(
        "Other creators' videos come from the top 50 YouTube search results for each ship (long "
        "videos only, no streams), so the field leans towards videos that already do well. Views per "
        "day divides lifetime views by age, which favours newer videos a little. Your videos are "
        "public long videos whose title names the ship; the filters at the top don't apply here."
    )
    label = st.segmented_control("Compare on", list(MEASURES), default="Views per day", key="ships_measure")
    measure = MEASURES[label or "Views per day"]
    fmt = "%,.1f" if measure == "per_day" else "%,d"

    st.markdown("#### Ships you've covered")
    table = compare(field, own, measure)
    if table.empty:
        st.info("None of your public long videos names a researched ship yet.")
    else:
        fig = go.Figure()
        covered = field[field["ship"].isin(table["ship"])]
        fig.add_scatter(
            x=covered["ship"],
            y=covered[measure],
            mode="markers",
            name="Other creators",
            marker=dict(color=NEUTRAL, size=7, opacity=0.55),
            customdata=covered[["title", "creator"]],
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}: %{y:,.1f}<extra></extra>",
        )
        fig.add_scatter(
            x=table["ship"],
            y=table["yours"],
            mode="markers",
            name="Your video",
            marker=dict(color=ACCENT, size=13, symbol="diamond", line=dict(width=1, color="white")),
            customdata=table[["title", "rank", "of"]],
            hovertemplate="%{customdata[0]}<br>%{y:,.1f} · rank %{customdata[1]} of %{customdata[2]}"
            "<extra></extra>",
        )
        fig.update_yaxes(type="log", title=label)
        fig.update_xaxes(categoryorder="array", categoryarray=list(table["ship"]))
        fig.update_layout(title=f"{label}: you against the field", hovermode="closest")
        st.plotly_chart(style(fig, 420), width="stretch")
        st.dataframe(
            table[["ship", "title", "yours", "median", "vs_median", "rank", "of", "top"]],
            hide_index=True,
            width="stretch",
            column_config={
                "ship": "Ship",
                "title": "Your video",
                "yours": st.column_config.NumberColumn("Yours", format=fmt),
                "median": st.column_config.NumberColumn("Field median", format=fmt),
                "vs_median": st.column_config.NumberColumn("Against median", format="%.1f×"),
                "rank": st.column_config.NumberColumn("Rank", format="%d"),
                "of": st.column_config.NumberColumn("Of", format="%d"),
                "top": st.column_config.NumberColumn("Best other", format=fmt),
            },
        )
        st.caption("Where you have more than one video on a ship, your best one is shown.")

    st.markdown("#### Ships you haven't covered")
    open_ships = gaps(field, set(own["ship"]), checked)
    if open_ships.empty:
        st.caption("You've covered every researched ship.")
        return
    st.dataframe(
        open_ships,
        hide_index=True,
        width="stretch",
        column_config={
            "ship": "Ship",
            "videos": st.column_config.NumberColumn("Videos found", format="%d"),
            "guides": st.column_config.NumberColumn("Guides", format="%d"),
            "recent_guides": st.column_config.NumberColumn("Guides, last 12 months", format="%d"),
            "guide_median": st.column_config.NumberColumn("Recent guides: median views/day", format="%,.1f"),
            "median": st.column_config.NumberColumn("All videos: median views/day", format="%,.1f"),
            "newest_guide": st.column_config.DateColumn("Newest guide", format="D MMM YYYY"),
        },
    )
    st.caption(
        "Sorted by how much the typical video on each ship still gets. Steady views with few recent "
        "guides suggests an audience nobody is serving."
    )
