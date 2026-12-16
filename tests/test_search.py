import json
import zipfile
from datetime import date

import duckdb
import pandas as pd
import pytest

from analytics import bulk, search, strategy
from analytics.db import connect

END = date(2026, 12, 6)
START = date(2026, 11, 30)


@pytest.fixture
def con():
    with connect(":memory:") as c:
        yield c


def test_aliases():
    match = search.ship_matcher(["Example Boat"])
    assert match("WOWS St. VINCENT how to play") == match("saint vincent") == "St Vincent"
    assert match("Latouche-Treville guide") == "Latouche-Tréville"
    assert match("z42") == match("Z-42") == "Z-42"
    assert match("z420") is None
    assert match("example boat") == "Example Boat"


def test_schedule_failure_still_reports(tmp_path, monkeypatch):
    from analytics.config import Settings

    settings = Settings(tmp_path, tmp_path, 3, 7, "UTC")

    def unavailable(settings):
        raise SystemExit("No credentials")

    monkeypatch.setattr(strategy, "build_clients", unavailable)
    monkeypatch.delenv("RW_BULK", raising=False)
    strategy.scheduled(settings)
    assert "error" in next((tmp_path / "reports").glob("weekly-*.md")).read_text(encoding="utf8")


def test_reporting_pages():
    from unittest.mock import Mock

    method = Mock()
    method.return_value.execute.side_effect = [{"reports": [1], "nextPageToken": "next"}, {"reports": [2]}]
    assert list(bulk.pages(method, "reports", jobId="a")) == [1, 2]
    method.assert_called_with(jobId="a", pageToken="next")


def test_waiting_for_first_delivery(con, monkeypatch):
    from unittest.mock import Mock

    api = Mock()
    monkeypatch.setattr(bulk, "build", lambda *a, **kw: api)
    monkeypatch.setattr(bulk, "load_credentials", lambda s: None)
    jobs = api.jobs()
    jobs.list().execute.return_value = {"jobs": [{"id": "one", "reportTypeId": bulk.TRAFFIC}]}
    jobs.reports().list().execute.return_value = {}
    result = bulk.sync(con, None)
    assert f"{bulk.TRAFFIC} awaiting files" in result
    assert f"{bulk.REACH} no job" in result
    jobs.create.assert_not_called()
    jobs.list().execute.return_value = {}
    with pytest.raises(RuntimeError, match="No supported"):
        bulk.sync(con, None)


def test_compare_only_matching_complete_weeks(con):
    for scope in ("", "video"):
        search.save(
            con,
            ("analytics", scope, START, END),
            "test",
            [
                ("YT_SEARCH", None, 20, 5, None, None, None, None, None),
                ("YT_SEARCH", "A", 4, 1, None, None, None, None, None),
            ],
        )
    con.execute(
        """INSERT INTO bulk_files SELECT ?,?::DATE+i::INT,'file',now()
        FROM range(6) t(i)""",
        [bulk.TRAFFIC, START],
    )
    con.execute(
        """INSERT INTO bulk_rows(kind,day,source,detail,views) VALUES
        (?,?,'YT_SEARCH','A',4),(?,?,'YT_SEARCH','A',2),(?,?,'YT_SEARCH',NULL,10),
        (?,?,'YT_RELATED','A',30)""",
        [bulk.TRAFFIC, START] * 4,
    )
    assert con.execute(bulk.COMPARISON).fetchone() == (END, 6, 0, 1, 4, 20, None, None, None)
    con.execute("INSERT INTO bulk_files VALUES (?,?,'last',now())", [bulk.TRAFFIC, END])
    assert con.execute(bulk.COMPARISON).fetchone() == (END, 7, 0, 1, 4, 20, 1, 6, 16)


def test_rank_replacement_scope_and_empty(con, monkeypatch):
    calls = []
    terms = [["Éxample!", 4, 1]]

    def fake(client, **kw):
        calls.append(kw)
        if "max_results" in kw:
            return pd.DataFrame(terms)
        return pd.DataFrame([["YT_SEARCH", 20, 3]])

    monkeypatch.setattr(search, "query", fake)
    search.collect(con, None, "", START, END)
    search.collect(con, None, "v", START, END)
    assert calls[-1]["filters"] == "insightTrafficSourceType==YT_SEARCH;video==v"
    assert calls[-1]["max_results"] == 25 and calls[-1]["sort"] == "-views"
    terms.clear()
    search.collect(con, None, "v", START, END)
    assert con.execute("select scope,term,normalised from search_rows where term is not null").fetchall() == [
        ("", "Éxample!", "example")
    ]
    assert con.execute("select count(*) from search_windows").fetchone() == (2,)
    with pytest.raises(duckdb.ConversionException):
        search.save(
            con,
            ("analytics", "", START, END),
            "bad",
            [("x", None, "invalid", 0, None, None, None, None, None)],
        )
    assert con.execute("select count(*) from search_rows").fetchone() == (3,)


def test_budget_and_pacific_publication(con, monkeypatch):
    con.execute("insert into videos(video_id,published_at) values ('v','2026-12-07 01:00:00')")
    calls = []
    monkeypatch.setattr(search, "collect", lambda *args: calls.append(args[2:]))
    search.refresh(con, None, date(2026, 12, 9), 2)
    assert calls == [("", START, END), ("v", START, END)]


def test_snapshot_and_experiments(con, tmp_path):
    path = tmp_path / "example.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "Table data.csv",
            "Traffic source,Source title,Views,Watch time (hours),Average view duration\n"
            "Total,,12,2,0:10:00\nYT_SEARCH.test,test,0,,\nShowing top 1,,,,\n",
        )
    for _ in range(2):
        search.studio(con, path, "", START, END)
    assert con.execute("select views,minutes,viewed_pct from search_rows where term='test'").fetchone() == (
        0,
        None,
        None,
    )
    assert con.execute("select minutes,duration_s from search_rows where term is null").fetchall() == [
        (120, 600)
    ]
    log = tmp_path / "log.json"
    log.write_text(json.dumps([dict(name="Trial", recorded=str(END), status="planned", variants=["A", "B"])]))
    strategy.record(con, log)
    report = strategy.weekly(con, tmp_path, END).read_text(encoding="utf8")
    assert "Trial" in report and "planned" in report and "Insufficient" in report


def test_bulk_replaces_period_including_empty(con):
    meta = dict(startTime="2026-12-06T08:00:00Z", id="1", createTime="2026-12-08T02:00:00Z")
    head = (
        b"date,video_id,traffic_source_type,traffic_source_detail,views,watch_time_minutes,"
        b"average_view_duration_seconds,average_view_duration_percentage,engaged_views\n"
    )
    bulk.ingest(con, bulk.TRAFFIC, meta, head + b"20261206,v,5,Example,5,10,120,40,5\n")
    assert con.execute("select source,normalised,viewed_pct from bulk_rows").fetchone() == (
        "YT_SEARCH",
        "example",
        40,
    )
    bulk.ingest(
        con,
        bulk.REACH,
        meta,
        b"date,video_id,traffic_source_type,traffic_source_detail,"
        b"video_thumbnail_impressions,video_thumbnail_impressions_ctr\n20261206,v,5,,10,0\n",
    )
    with pytest.raises(ValueError):
        bulk.ingest(con, bulk.TRAFFIC, meta, b"")
    bulk.ingest(con, bulk.TRAFFIC, dict(meta, id="2"), head)
    assert con.execute("select impressions,ctr_raw from bulk_rows").fetchall() == [(10, 0)]
    assert con.execute("select count(*) from bulk_files").fetchone() == (2,)
