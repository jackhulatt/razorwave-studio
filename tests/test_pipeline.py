"""End-to-end run against fake Google clients (no network)."""

from datetime import date, timedelta

from analytics import pipeline
from analytics.config import Settings
from analytics.db import connect


class _Call:
    def __init__(self, result):
        self._result = result

    def execute(self):
        return self._result


class FakeData:
    def channels(self):
        return self

    def playlistItems(self):  # noqa: N802 - mirrors Google client
        return self

    def videos(self):
        return self

    def list(self, **kw):
        part = kw.get("part")
        if "mine" in kw:
            return _Call({"items": [{
                "id": "UC1", "snippet": {"title": "Razorwave", "publishedAt": "2022-01-01T00:00:00Z"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
                "statistics": {"subscriberCount": "1860", "viewCount": "1", "videoCount": "2"}}]})
        if "playlistId" in kw:
            return _Call({"items": [{"contentDetails": {"videoId": "v1"}},
                                    {"contentDetails": {"videoId": "v2"}}]})
        assert "snippet" in part
        return _Call({"items": [
            {"id": "v1", "snippet": {"title": "VERMONT – An Idiot's Guide | World of Warships",
                                     "publishedAt": "2026-11-20T01:00:00Z"},
             "contentDetails": {"duration": "PT10M15S"}, "statistics": {"viewCount": "100"},
             "status": {"privacyStatus": "public"}},
            {"id": "v2", "snippet": {"title": "Ship Requests Saturday | World of Warships LIVE",
                                     "publishedAt": "2026-11-25T10:00:00Z"},
             "contentDetails": {"duration": "PT3H"}, "statistics": {"viewCount": "50"},
             "liveStreamingDetails": {}, "status": {"privacyStatus": "public"}},
        ]})


class FakeAnalytics:
    def __init__(self):
        self.calls = []

    def reports(self):
        return self

    def query(self, **p):
        self.calls.append(p)
        dims = p.get("dimensions", "").split(",") if p.get("dimensions") else []
        metrics = p["metrics"].split(",")
        start, end = date.fromisoformat(p["startDate"]), date.fromisoformat(p["endDate"])
        headers = [{"name": n} for n in dims + metrics]
        if dims == ["day"]:
            days = [start + timedelta(days=i) for i in range((end - start).days + 1)][-30:]
            rows = [[d.isoformat()] + [1] * len(metrics) for d in days]
        elif dims == ["day", "creatorContentType"]:
            rows = [[end.isoformat(), "VIDEO_ON_DEMAND", 10, 120.0]]
        elif dims == ["elapsedVideoTimeRatio"]:
            rows = [[i / 100, 1 - i / 100, 0.5] for i in range(1, 101)]
        elif dims == ["day", "insightPlaybackLocationType"]:
            assert metrics == ["views", "engagedViews", "estimatedMinutesWatched"]
            rows = [[end.isoformat(), "WATCH", 8, 5, 20], [end.isoformat(), "BROWSE", 7, 2, 3]]
        elif dims == ["insightTrafficSourceType"]:
            rows = [["YT_SEARCH", 5, 10.0], ["BROWSE", 3, 6.0]]
        else:
            rows = []
        return _Call({"columnHeaders": headers, "rows": rows})


def test_backfill_then_daily(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path, secrets_dir=tmp_path, schedule_utc_hour=3,
                        refresh_days=7, display_tz="UTC")
    fake = FakeAnalytics()
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), fake))
    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: False)

    pipeline.run(settings, "backfill")
    pipeline.run(settings, "daily")

    con = connect(settings.db_path)
    fmts = dict(con.execute("SELECT video_id, format FROM videos").fetchall())
    assert fmts == {"v1": "idiots_guide", "v2": "stream"}
    assert con.execute("SELECT COUNT(*) FROM video_retention").fetchone()[0] == 200
    assert con.execute("SELECT COUNT(*) FROM video_playback_daily").fetchone()[0] == 4
    first, recent = [c for c in fake.calls if c.get("filters") == "video==v1"
                     and c.get("dimensions") == "day,insightPlaybackLocationType"]
    assert first["startDate"] == "2026-11-19"  # UTC upload falls on previous Pacific day
    assert date.fromisoformat(recent["endDate"]) - date.fromisoformat(
        recent["startDate"]) == timedelta(days=6)
    assert con.execute("SELECT subscriber_count FROM channel_snapshots").fetchone()[0] == 1860
    runs = con.execute("SELECT mode, status FROM pipeline_runs ORDER BY run_at").fetchall()
    assert runs == [("backfill", "ok"), ("daily", "ok")]
    # The daily run only asks for the recent window for videos it already has.
    daily_video_calls = [c for c in fake.calls[len(fake.calls) // 2:]
                         if c.get("filters") == "video==v1" and c.get("dimensions") == "day"]
    assert daily_video_calls
    assert date.fromisoformat(daily_video_calls[-1]["startDate"]) >= (
        date.fromisoformat(daily_video_calls[-1]["endDate"]) - timedelta(days=6))


def test_import_reach_accepts_vidiq_shape(tmp_path):
    import json

    settings = Settings(data_dir=tmp_path, secrets_dir=tmp_path, schedule_utc_hour=3,
                        refresh_days=7, display_tz="UTC")
    f = tmp_path / "reach.json"
    f.write_text(json.dumps({"videos": [
        {"videoId": "v1", "thumbnailImpressions": 2000, "thumbnailCtrPercentage": 4.5},
        {"videoId": "v2", "thumbnailImpressions": 900, "thumbnailCtrPercentage": 3.1},
    ]}))
    assert pipeline.import_reach(settings, str(f)) == 2
    con = connect(settings.db_path)
    rows = con.execute("SELECT impressions, ctr FROM video_reach WHERE video_id='v1'").fetchall()
    assert rows == [(2000, 4.5)]


def _settings(tmp_path):
    return Settings(data_dir=tmp_path, secrets_dir=tmp_path, schedule_utc_hour=3,
                    refresh_days=7, display_tz="UTC")


class RejectsEngaged(FakeAnalytics):
    def query(self, **p):
        if "engagedViews" in p["metrics"]:
            self.calls.append(p)
            from googleapiclient.errors import HttpError

            class _Resp(dict):
                status = 400
                reason = "Bad Request"
            raise HttpError(_Resp(), b"engagedViews not supported")
        return super().query(**p)


def test_engaged_views_stored_and_in_summary(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), FakeAnalytics()))
    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: False)
    pipeline.run(settings, "backfill")
    con = connect(settings.db_path)
    missing = con.execute("SELECT COUNT(*) FROM video_daily WHERE engaged_views IS NULL").fetchone()[0]
    assert missing == 0
    eng28, views28 = con.execute(
        "SELECT engaged_views_28d, views_28d FROM v_video_summary WHERE video_id='v1'").fetchone()
    assert eng28 == views28 > 0


def test_rejected_engaged_views_leave_daily_data_intact(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = RejectsEngaged()
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), fake))
    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: False)
    pipeline.run(settings, "backfill")
    con = connect(settings.db_path)
    assert con.execute("SELECT COUNT(*) FROM video_daily WHERE views IS NOT NULL").fetchone()[0] > 0
    assert con.execute("SELECT COUNT(engaged_views) FROM video_daily").fetchone()[0] == 0
    # Daily and playback reports can be rejected independently. Try each only once.
    assert sorted(c["dimensions"] for c in fake.calls if "engagedViews" in c["metrics"]) == [
        "day", "day,insightPlaybackLocationType"]
    assert con.execute("SELECT count(*) FROM video_playback_daily").fetchone()[0] == 0
    assert con.execute("SELECT status FROM pipeline_runs").fetchone()[0] == "ok"


def test_daily_backfills_engaged_views_for_old_databases(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), RejectsEngaged()))
    monkeypatch.setattr(pipeline.youtube, "is_short", lambda vid: False)
    pipeline.run(settings, "backfill")  # a database with no engaged views yet

    fake = FakeAnalytics()
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), fake))
    pipeline.run(settings, "daily")
    engaged_calls = [c for c in fake.calls if c["metrics"] == "engagedViews"]
    starts = {c["filters"]: c["startDate"] for c in engaged_calls}
    assert starts == {"video==v1": "2026-11-20", "video==v2": "2026-11-25"}  # full history

    fake2 = FakeAnalytics()
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), fake2))
    pipeline.run(settings, "daily")  # now only the recent window
    for c in (c for c in fake2.calls if c["metrics"] == "engagedViews"):
        span = date.fromisoformat(c["endDate"]) - date.fromisoformat(c["startDate"])
        assert span <= timedelta(days=6)


def test_copy_db_is_a_working_copy(tmp_path):
    from wows.db import connect as wg_connect

    settings = _settings(tmp_path)
    con = wg_connect(settings.db_path)
    con.execute("INSERT INTO wg_sessions (label) VALUES ('stream 1')")
    con.close()
    out = pipeline.copy_db(settings)
    copy = wg_connect(out)
    assert copy.execute("SELECT label FROM wg_sessions").fetchall() == [("stream 1",)]
    # The session sequence carries over, so new sessions in the copy don't collide.
    assert copy.execute("INSERT INTO wg_sessions (label) VALUES ('x') RETURNING session_id"
                        ).fetchone()[0] == 2


def test_import_reach_records_when(tmp_path):
    import json

    settings = _settings(tmp_path)
    f = tmp_path / "reach.json"
    f.write_text(json.dumps([{"video_id": "v1", "impressions": 10, "ctr": 2.0}]))
    pipeline.import_reach(settings, str(f))
    con = connect(settings.db_path)
    assert con.execute("SELECT imported_at IS NOT NULL FROM video_reach").fetchone()[0]
