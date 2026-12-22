"""Separate immutable scopes for ranked weeks, Studio snapshots and daily bulk files."""

import csv
import io
import re
import unicodedata
import zipfile
from datetime import timedelta
from pathlib import Path

from googleapiclient.errors import HttpError

from .reports import query

SCHEMA = """
CREATE TABLE IF NOT EXISTS search_windows (
 origin VARCHAR, scope VARCHAR, first_day DATE, last_day DATE, reference VARCHAR,
 collected TIMESTAMP DEFAULT now(), PRIMARY KEY(origin,scope,first_day,last_day)
);
CREATE TABLE IF NOT EXISTS search_rows (
 origin VARCHAR, scope VARCHAR, first_day DATE, last_day DATE,
 source VARCHAR, term VARCHAR, normalised VARCHAR, views BIGINT, minutes DOUBLE,
 duration_s DOUBLE, viewed_pct DOUBLE, impressions BIGINT, ctr_pct DOUBLE, engaged BIGINT
);
CREATE TABLE IF NOT EXISTS experiments (
 name VARCHAR, recorded DATE, status VARCHAR, variants VARCHAR, result VARCHAR,
 PRIMARY KEY(name, recorded)
);
"""

ALIASES = {
    "St Vincent": r"(?:saint|st) *vincent",
    "Latouche-Tréville": r"la *touche *trevi(?:ll|l)e",
    "Z-42": r"z *42",
    "Bourgogne": r"bourgogne|burgundy|bourgone",
    "Vermont": "vermont",
}
INTENTS = ("how to play", "worth it", "guide", "review", "build", "gameplay", "tips", "best")

PACKAGING = """
WITH peers AS (
 SELECT *, median(ctr) OVER cohort AS typical_ctr,
 median(impressions) OVER cohort AS typical_impressions,
 median(avg_view_pct) OVER cohort AS typical_viewed,
 count(*) OVER cohort AS samples
 FROM v_video_summary WHERE impressions>=1000 AND ctr IS NOT NULL AND avg_view_pct IS NOT NULL
 WINDOW cohort AS (PARTITION BY format,game,content_type)
)
SELECT video_id,title,format,samples,impressions,typical_impressions,ctr,typical_ctr,
 round(avg_view_pct,1) AS viewed_pct,round(typical_viewed,1) AS typical_viewed_pct,reach_imported_at,
 CASE WHEN age_days>=90 AND ctr<typical_ctr THEN 'Review packaging'
 WHEN ctr>typical_ctr AND avg_view_pct>typical_viewed AND impressions<typical_impressions
 THEN 'Limited exposure' END AS observation
FROM peers WHERE samples>=5 AND observation IS NOT NULL ORDER BY impressions DESC
"""


def normalise(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    clean = "".join(c for c in folded if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", clean).strip()


def ship_matcher(names=()):
    patterns = dict(ALIASES)
    for name in names:
        key = normalise(name)
        if len(key) >= 4 and not any(re.fullmatch(p, key) for p in ALIASES.values()):
            patterns.setdefault(name, re.escape(key))
    keys = sorted(patterns, key=len, reverse=True)
    regex = re.compile(r"\b(?:" + "|".join(f"(?P<s{i}>{patterns[k]})" for i, k in enumerate(keys)) + r")\b")

    def match(text):
        hit = regex.search(normalise(text))
        return keys[int(hit.lastgroup[1:])] if hit else None

    return match


def save(con, key, reference, rows):
    """Replace the entire response, including terms that fell out of the ranking."""
    con.begin()
    try:
        con.execute("DELETE FROM search_rows WHERE origin=? AND scope=? AND first_day=? AND last_day=?", key)
        con.execute("INSERT OR REPLACE INTO search_windows VALUES (?,?,?,?,?,now())", [*key, reference])
        if rows:
            con.executemany(
                "INSERT INTO search_rows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    [*key, source, term, normalise(term) if term else None, *metrics]
                    for source, term, *metrics in rows
                ],
            )
        con.commit()
    except Exception:
        con.rollback()
        raise


def collect(con, client, scope, first, last, *, origin="analytics"):
    args = dict(start=first, end=last, metrics=["views", "estimatedMinutesWatched"], sort="-views")
    video = f"video=={scope}" if scope else ""
    totals = query(client, **args, dimensions=["insightTrafficSourceType"], filters=video or None)
    detail = query(
        client,
        **args,
        dimensions=["insightTrafficSourceDetail"],
        filters=";".join(filter(None, ["insightTrafficSourceType==YT_SEARCH", video])),
        max_results=25,
    )
    rows = [
        (source, None, v, m, None, None, None, None, None)
        for source, v, m in totals.itertuples(index=False, name=None)
    ]
    rows += [
        ("YT_SEARCH", term, v, m, None, None, None, None, None)
        for term, v, m in detail.itertuples(index=False, name=None)
        if term and term.strip()
    ]
    save(con, (origin, scope, first, last), "reports.query", rows)


def sunday(day):
    return day - timedelta(days=(day.weekday() + 1) % 7)


def refresh(con, client, today, budget=48):
    """Spend half of the budget on catch-up. Revisit recent weeks for late data."""
    end = sunday(today - timedelta(days=3))
    published = con.execute("""
        SELECT video_id, cast(timezone('America/Los_Angeles', published_at AT TIME ZONE 'UTC') as date)
        FROM videos WHERE published_at IS NOT NULL
        ORDER BY format='idiots_guide' DESC, published_at DESC, video_id""").fetchall()
    if not published:
        return
    scopes = [("", min(d for _, d in published)), *published]
    seen = {
        (s, d): stamp
        for s, d, stamp in con.execute(
            "SELECT scope,last_day,cast(collected as date) FROM search_windows WHERE origin='analytics'"
        ).fetchall()
    }
    week = timedelta(days=7)
    recent, history = [], []
    while end >= scopes[0][1]:
        for scope, start in scopes:
            if end < start:
                continue
            done = seen.get((scope, end))
            if (today - end).days < 17:
                if not done or (today - done).days >= 5:
                    recent.append((done is not None, scope, end))
            elif not done:
                history.append((False, scope, end))
        if len(history) >= budget:
            break
        end -= week
    recent.sort(key=lambda r: r[0])
    n = max(budget // 2, budget - len(history))
    failures = 0
    for _, scope, last in (recent[:n] + history + recent[n:])[:budget]:
        try:
            collect(con, client, scope, last - timedelta(days=6), last)
        except HttpError as exc:
            if exc.status_code not in (400, 404):
                raise
            failures += 1
            if failures >= 3:
                break
    if failures:
        raise RuntimeError(f"{failures} rejected search windows left for retry")


def studio(con, path, scope, first, last):
    """Read a search-filtered English Studio ZIP or extracted Table data.csv."""
    path = Path(path)
    if first > last:
        raise ValueError("Reversed dates")
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            raw = archive.read("Table data.csv")
    else:
        raw = path.read_bytes()
    rows = []
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        source = r["Traffic source"]
        if source.startswith("Showing top "):
            continue
        if source != "Total" and not source.startswith("YT_SEARCH."):
            raise ValueError("Expected a YouTube search export")
        term = None if source == "Total" else r["Source title"] or source[10:]

        def number(field, row=r):
            value = row.get(field)
            return None if value in ("", None, "—", "-") else float(value)

        duration = r.get("Average view duration", "")
        seconds = None
        if ":" in duration:
            h, m, s = map(int, duration.split(":"))
            seconds = h * 3600 + m * 60 + s
        hours = number("Watch time (hours)")
        rows.append(
            (
                "YT_SEARCH",
                term,
                number("Views"),
                hours * 60 if hours is not None else None,
                seconds,
                number("Average percentage viewed (%)"),
                number("Thumbnail impressions"),
                number("Thumbnail click-through rate (%)"),
                None,
            )
        )
    if sum(r[1] is None for r in rows) != 1 or len(rows) < 2:
        raise ValueError("Missing total or search terms")
    save(con, ("studio", scope, first, last), path.name, rows)
