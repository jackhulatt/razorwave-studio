"""A single origin, scope level and non-overlapping period per comparison."""

import re

import pandas as pd
import plotly.express as px
import streamlit as st

from analytics import bulk
from analytics.search import INTENTS, PACKAGING, ship_matcher
from dashboard.insights.common import SERIES, View, q, style


def summarise(rows, group):
    result = rows.groupby(group, dropna=False)[["views", "minutes"]].sum(min_count=1)
    result["seconds per view"] = 60 * result.minutes / result.views.replace(0, float("nan"))
    return result.sort_values("views", ascending=False).round(2).reset_index()


def top_queries(terms: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    """The most-viewed normalised queries, with watch time per view."""
    top = summarise(terms, "normalised").head(n)
    return top.iloc[::-1].reset_index(drop=True)  # largest at the top of a horizontal bar chart


def query_trend(terms: pd.DataFrame, names) -> pd.DataFrame:
    """Views per reporting period for the given queries. Periods with no row stay missing:
    YouTube hides small counts, so a gap is unknown rather than zero."""
    rows = terms[terms.normalised.isin(names)]
    return rows.groupby(["first_day", "normalised"], as_index=False)[["views", "minutes"]].sum()


def charts(terms: pd.DataFrame) -> None:
    top = top_queries(terms)
    if top.empty:
        return
    fig = px.bar(
        top,
        x="views",
        y="normalised",
        orientation="h",
        custom_data=["seconds per view"],
        color_discrete_sequence=[SERIES[0]],
        labels={"views": "Views from search", "normalised": ""},
        title="Top queries",
    )
    fig.update_traces(hovertemplate="%{y}: %{x:,.0f} views, %{customdata[0]:.0f}s per view<extra></extra>")
    st.plotly_chart(style(fig, 120 + 24 * len(top)), width="stretch")
    if terms.first_day.nunique() < 3:
        return
    names = list(top.normalised[::-1][:6])
    trend = query_trend(terms, names)
    fig = px.line(
        trend,
        x="first_day",
        y="views",
        color="normalised",
        markers=True,
        category_orders={"normalised": names},
        color_discrete_sequence=SERIES,
        labels={"first_day": "Period starting", "views": "Views from search", "normalised": "Query"},
        title="Top six queries by period",
    )
    fig.update_traces(hovertemplate="%{x|%d %b %Y}: %{y:,.0f}<extra>%{fullData.name}</extra>")
    st.plotly_chart(style(fig, 340), width="stretch")
    st.caption("A missing point means the query wasn't disclosed that period, not zero.")


def render(view: View) -> None:
    videos = view.videos
    tables = set(q("SHOW TABLES").iloc[:, 0])
    if "search_windows" not in tables:
        st.info("Run analytics.strategy collect on an updated catalogue to begin.")
        return
    st.caption(
        "Captured traffic only. Hidden terms and reporting delays limit coverage. "
        "Seconds per view uses watch minutes and views. Treat small samples as exploratory."
    )
    with st.expander("Experiment history"):
        st.dataframe(q("SELECT * FROM experiments ORDER BY recorded DESC"), hide_index=True)
        st.caption(
            "Record native outcomes in the experiment log. Traffic changes alone cannot identify a winner."
        )
    windows = q("SELECT * FROM search_windows")
    with st.expander("Reporting coverage by channel week"):
        st.caption(
            "Compare original terms over the same seven days. Bulk figures stay blank until all "
            "seven traffic files arrive. These sources overlap. Never add their totals."
        )
        st.dataframe(q(bulk.COMPARISON + " ORDER BY 1 DESC"), hide_index=True)
    origins = sorted(windows.origin.unique())
    if q("SELECT count(*) AS n FROM bulk_files WHERE kind='channel_traffic_source_a3'").iloc[0, 0]:
        origins.append("bulk")
    if not origins:
        st.info("No search windows collected yet.")
        return
    origin = st.selectbox("Source", origins)
    if origin == "bulk":
        rows = q("""
            WITH traffic AS (SELECT video_id AS scope,day AS first_day,day AS last_day,source,
                detail AS term,normalised,sum(views) AS views,sum(minutes) AS minutes
                FROM bulk_rows WHERE kind='channel_traffic_source_a3' GROUP BY ALL)
            SELECT * FROM traffic WHERE term IS NOT NULL AND source='YT_SEARCH'
            UNION ALL SELECT scope,first_day,last_day,source,NULL,NULL,sum(views),sum(minutes)
            FROM traffic GROUP BY ALL""")
        st.caption("Bulk totals sum delivered rows. Missing detail can still hide traffic.")
        with st.expander("Bulk referrals and reach · unfiltered daily records"):
            st.dataframe(
                q("""SELECT day,video_id,source,detail,views,minutes,duration_s,
                viewed_pct,engaged,impressions,ctr_raw FROM bulk_rows
                ORDER BY day DESC LIMIT 2000"""),
                hide_index=True,
            )
            st.caption("Latest 2,000 records. Raw CTR units require verification against Studio.")
        channel = False
    else:
        windows = windows[windows.origin == origin]
        channel = (
            st.radio(
                "Scope",
                list(dict.fromkeys("Channel" if not s else "Videos" for s in sorted(windows.scope))),
                horizontal=True,
            )
            == "Channel"
        )
        windows = windows[(windows.scope == "") == channel]
        rows = q("SELECT * FROM search_rows")
        rows = rows[(rows.origin == origin) & ((rows.scope == "") == channel)]
        if origin == "studio":
            key = st.selectbox(
                "Snapshot",
                windows.index,
                format_func=lambda i: (
                    f"{windows.loc[i, 'reference']} · {windows.loc[i, 'first_day'].date()} "
                    f"to {windows.loc[i, 'last_day'].date()}"
                ),
            )
            w = windows.loc[key]
            rows = rows[
                (rows.scope == w.scope) & (rows.first_day == w.first_day) & (rows.last_day == w.last_day)
            ]
        else:
            st.caption(
                f"{len(windows)} requested weeks across {windows.scope.nunique()} scopes, "
                f"including empty responses. Last collection {windows.collected.max()}."
            )
    if rows.empty:
        st.info("No rows returned for this scope. Missing values are unknown.")
        return
    if origin != "studio":
        dates = st.date_input(
            "Full periods within", value=(rows.first_day.min().date(), rows.last_day.max().date())
        )
        if len(dates) != 2:
            return
        rows = rows[(rows.first_day.dt.date >= dates[0]) & (rows.last_day.dt.date <= dates[1])]
    if not channel:
        rows = rows.merge(
            videos[["video_id", "title", "published_at", "game", "format", "content_type"]],
            left_on="scope",
            right_on="video_id",
            how="left",
        )
        rows["year"] = rows.published_at.dt.year
        for field, label in [
            ("game", "Game"),
            ("format", "Series"),
            ("content_type", "Format"),
            ("title", "Video"),
        ]:
            chosen = st.multiselect(label, sorted(rows[field].dropna().unique()))
            if chosen:
                rows = rows[rows[field].isin(chosen)]
    source = rows[rows.term.isna()]
    totals = source[source.source == "YT_SEARCH"]
    terms = rows[rows.term.notna() & (rows.source == "YT_SEARCH")].copy()
    total = totals.views.sum(min_count=1)
    shown = terms.views.sum(min_count=1)
    keys = ["scope", "first_day", "last_day"]
    matched = terms[keys].drop_duplicates().merge(totals[keys], how="left", indicator=True)
    complete = matched["_merge"].eq("both").all()
    ratio = (
        f"{shown / total:.1%}" if complete and pd.notna(total) and total and pd.notna(shown) else "unknown"
    )
    st.info(
        f"Disclosed views {shown if pd.notna(shown) else 'unknown'} / "
        f"{total if pd.notna(total) else 'unknown'} reported search views ({ratio}). "
        f"{terms.normalised.nunique()} normalised queries · {len(totals)} source totals. Before ship filter."
    )
    st.caption("SUBSCRIBER covers home and subscription feeds. RELATED_VIDEO means suggested videos.")
    if not complete or (pd.notna(total) and pd.notna(shown) and shown > total):
        st.warning(
            "Some terms lack matching totals or exceed reported views. Check dates and reporting delays."
        )
    if origin == "studio":
        st.dataframe(
            totals[["first_day", "last_day", "duration_s", "viewed_pct", "impressions", "ctr_pct"]],
            hide_index=True,
        )
    st.dataframe(summarise(source, "source"), hide_index=True)
    with st.expander("Packaging and limited exposure · latest Studio reach and lifetime engagement"):
        st.caption(
            "Medians within game, series and format. At least five videos with 1,000 impressions each. "
            "Check snapshot dates before drawing conclusions."
        )
        opportunities = q(PACKAGING)
        if not channel:
            opportunities = opportunities[opportunities.video_id.isin(rows.scope)]
        st.dataframe(opportunities, hide_index=True)
    if not channel:
        st.write("Search totals by publication year, series and format")
        st.dataframe(summarise(totals, ["year", "format", "content_type"]), hide_index=True)
        st.write("Search traffic by video and period")
        st.dataframe(
            totals[["title", "published_at", "first_day", "last_day", "views", "minutes"]], hide_index=True
        )
        age = st.selectbox("First days after publication · all traffic", [7, 28, 90, 365])
        cohort = q(f"""SELECT video_id,count(distinct day) AS days,sum(views) AS views,
            sum(minutes_watched) AS minutes FROM video_daily JOIN videos USING(video_id)
            WHERE day - CAST(published_at AS DATE) BETWEEN 0 AND {age - 1} AND day < current_date
            GROUP BY 1 HAVING count(views)={age} AND count(minutes_watched)={age}""")
        st.caption(
            "Only videos with every day reported. Reach and percentage viewed below are lifetime context."
        )
        sample = videos[videos.video_id.isin(rows.scope)]
        st.dataframe(
            sample[
                ["video_id", "title", "format", "impressions", "ctr", "reach_imported_at", "avg_view_pct"]
            ].merge(cohort, on="video_id"),
            hide_index=True,
        )
    if terms.empty:
        st.warning("No disclosed terms for these filters.")
        return
    names = (
        q("SELECT DISTINCT name FROM wg_ships WHERE name IS NOT NULL ORDER BY name").name
        if ("wg_ships" in tables)
        else []
    )
    match = ship_matcher(names)
    terms["ship"] = terms.term.map(match)
    dedicated = {match(t) for t in videos[videos.format.isin(["idiots_guide", "buyers_guide"])].title}
    terms["guide found"] = terms.ship.isin(dedicated - {None})
    ships = st.multiselect("Ship mentioned in query", sorted(terms.ship.dropna().unique()))
    if ships:
        terms = terms[terms.ship.isin(ships)]
    terms["intent"] = terms.normalised.map(
        lambda t: next((i for i in INTENTS if re.search(rf"\b{i}s?\b", t)), "other")
    )
    terms["wording"] = terms.normalised.map(
        lambda t: " + ".join(re.findall(r"\b(?:wows|world of warships)\b", t)) or "other"
    )
    st.caption(
        "First ship and first matching intent only. Guide matches use catalogue titles and may miss aliases."
    )
    charts(terms)
    for group in ["normalised", ["ship", "guide found"], "wording", "intent"]:
        st.dataframe(summarise(terms, group), hide_index=True)
    with st.expander("Original terms and video attribution"):
        st.dataframe(terms, hide_index=True)
