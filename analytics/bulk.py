"""Opt-in download of existing Reporting jobs. Never provision jobs during refresh."""

import csv
import io
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pandas as pd
from googleapiclient.discovery import build

from .auth import load_credentials
from .search import normalise

TRAFFIC = "channel_traffic_source_a3"
REACH = "channel_reach_combined_a1"
TYPES = {"3": "BROWSE", "5": "YT_SEARCH", "7": "YT_RELATED", "9": "EXT_URL"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS bulk_files(
 kind VARCHAR, day DATE, report_id VARCHAR, created TIMESTAMPTZ,
 PRIMARY KEY(kind,day)
);
CREATE TABLE IF NOT EXISTS bulk_rows(
 kind VARCHAR, day DATE, video_id VARCHAR, source VARCHAR, detail VARCHAR, normalised VARCHAR,
 views BIGINT, minutes DOUBLE, duration_s DOUBLE, viewed_pct DOUBLE, engaged BIGINT,
 impressions BIGINT, ctr_raw DOUBLE
);
"""

# Count original labels, not normalised ones, when measuring disclosure.
# A delivered header-only file covers a day but supplies no metric values.
COMPARISON = """
WITH weeks AS (
    SELECT first_day,last_day FROM search_windows
    WHERE origin='analytics' AND scope='' AND last_day=first_day+6
), files AS (
    SELECT last_day,count(*) FILTER(kind='channel_traffic_source_a3') AS traffic_days,
           count(*) FILTER(kind='channel_reach_combined_a1') AS reach_days
    FROM weeks LEFT JOIN bulk_files ON day BETWEEN first_day AND last_day GROUP BY last_day
), ranked AS (
    SELECT last_day,count(DISTINCT term) AS ranked_terms,
           sum(views) FILTER(term IS NOT NULL) AS ranked_disclosed,
           sum(views) FILTER(term IS NULL) AS ranked_total
    FROM search_rows WHERE origin='analytics' AND scope='' AND source='YT_SEARCH'
    GROUP BY last_day
), daily AS (
    SELECT last_day,count(DISTINCT detail) AS bulk_terms,
           sum(views) FILTER(detail IS NOT NULL) AS bulk_disclosed,sum(views) AS bulk_total
    FROM weeks JOIN bulk_rows ON day BETWEEN first_day AND last_day
    WHERE kind='channel_traffic_source_a3' AND source='YT_SEARCH' GROUP BY last_day
)
SELECT files.last_day,traffic_days,reach_days,ranked_terms,ranked_disclosed,ranked_total,
       bulk_terms,bulk_disclosed,bulk_total
FROM files LEFT JOIN ranked USING(last_day)
LEFT JOIN daily ON daily.last_day=files.last_day AND traffic_days=7
"""


def pages(method, field, **params):
    while True:
        response = method(**params).execute(num_retries=4)
        yield from response.get(field, [])
        if not response.get("nextPageToken"):
            break
        params["pageToken"] = response["nextPageToken"]


def report_day(report):
    return datetime.fromisoformat(report["startTime"]).astimezone(ZoneInfo("America/Los_Angeles")).date()


def ingest(con, kind, report, payload):
    day = report_day(report)
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
    fields = ["date", "video_id", "traffic_source_type", "traffic_source_detail"]
    metrics = [
        "views",
        "watch_time_minutes",
        "average_view_duration_seconds",
        "average_view_duration_percentage",
        "engaged_views",
    ]
    reach = ["video_thumbnail_impressions", "video_thumbnail_impressions_ctr"]
    if not set(fields + (metrics if kind == TRAFFIC else reach)) <= set(reader.fieldnames or []):
        raise ValueError("Unexpected bulk headers")
    records = []
    for row in reader:
        if datetime.strptime(row["date"].replace("-", ""), "%Y%m%d").date() != day:
            raise ValueError("Wrong bulk period")
        code = row["traffic_source_type"]
        detail = row["traffic_source_detail"]
        if not detail or not detail.strip():
            detail = None
        records.append(
            [
                kind,
                day,
                row["video_id"],
                TYPES.get(code, code),
                detail,
                normalise(detail) if detail and code == "5" else None,
                *(row.get(m) or None for m in metrics + reach),
            ]
        )
    con.begin()
    try:
        con.execute("DELETE FROM bulk_rows WHERE kind=? AND day=?", [kind, day])
        if records:
            con.register("_bulk", pd.DataFrame(records))
            try:
                con.execute("INSERT INTO bulk_rows SELECT * FROM _bulk")
            finally:
                con.unregister("_bulk")
        con.execute(
            "INSERT OR REPLACE INTO bulk_files VALUES (?,?,?,?)",
            [kind, day, report["id"], report["createTime"]],
        )
        con.commit()
    except Exception:
        con.rollback()
        raise


def sync(con, settings):
    api = build("youtubereporting", "v1", credentials=load_credentials(settings))
    latest = {}
    found = set()
    for job in pages(api.jobs().list, "jobs"):
        kind = job["reportTypeId"]
        if kind not in (TRAFFIC, REACH):
            continue
        found.add(kind)
        for report in pages(api.jobs().reports().list, "reports", jobId=job["id"]):
            key = kind, report_day(report)
            if key not in latest or datetime.fromisoformat(report["createTime"]) > datetime.fromisoformat(
                latest[key]["createTime"]
            ):
                latest[key] = report
    if not found:
        raise RuntimeError("No supported Reporting jobs found")
    imported = dict.fromkeys(found, 0)
    for (kind, day), report in sorted(latest.items()):
        old = con.execute("SELECT created FROM bulk_files WHERE kind=? AND day=?", [kind, day]).fetchone()
        if old and old[0] >= datetime.fromisoformat(report["createTime"]):
            continue
        url = urlsplit(report["downloadUrl"])
        prefix = "/v1/media/"
        if not url.path.startswith(prefix):
            raise ValueError("Unexpected Reporting media path")
        payload = api.media().download_media(resourceName=url.path[len(prefix) :]).execute(num_retries=4)
        ingest(con, kind, report, payload)
        imported[kind] += 1
    messages = []
    for kind in (TRAFFIC, REACH):
        days = [day for report_type, day in latest if report_type == kind]
        if kind not in found:
            status = "no job"
        elif not days:
            status = "awaiting files"
        else:
            status = f"{len(days)} available days through {max(days)}, {imported[kind]} imported"
        messages.append(f"{kind} {status}")
    return " | ".join(messages)
