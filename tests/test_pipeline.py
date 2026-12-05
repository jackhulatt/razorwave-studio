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
                                     "publishedAt": "2026-11-20T14:00:00Z"},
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
        elif dims == ["video", "creatorContentType"]:
            rows = [["v1", "VIDEO_ON_DEMAND", 100], ["v2", "LIVE_STREAM", 50]]
        elif dims == ["elapsedVideoTimeRatio"]:
            rows = [[i / 100, 1 - i / 100, 0.5] for i in range(1, 101)]
        elif dims == ["insightTrafficSourceType"]:
            rows = [["YT_SEARCH", 5, 10.0], ["BROWSE", 3, 6.0]]
        elif dims == ["video"]:
            rows = [["v1", 2000, 4.5], ["v2", 900, 3.1]]
        else:
            rows = []
        return _Call({"columnHeaders": headers, "rows": rows})


def test_backfill_then_daily(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path, secrets_dir=tmp_path, schedule_utc_hour=3,
                        refresh_days=7, display_tz="UTC")
    fake = FakeAnalytics()
    monkeypatch.setattr(pipeline, "build_clients", lambda s: (FakeData(), fake))

    pipeline.run(settings, "backfill")
    pipeline.run(settings, "daily")

    con = connect(settings.db_path)
    fmts = dict(con.execute("SELECT video_id, format FROM videos").fetchall())
    assert fmts == {"v1": "idiots_guide", "v2": "stream"}
    assert con.execute("SELECT COUNT(*) FROM video_retention").fetchone()[0] == 200
    assert con.execute("SELECT ctr FROM video_reach WHERE video_id='v1'").fetchone()[0] == 4.5
    assert con.execute("SELECT subscriber_count FROM channel_snapshots").fetchone()[0] == 1860
    runs = con.execute("SELECT mode, status FROM pipeline_runs ORDER BY run_at").fetchall()
    assert runs == [("backfill", "ok"), ("daily", "ok")]
    # The daily run only asks for the recent window for videos it already has.
    daily_video_calls = [c for c in fake.calls[len(fake.calls) // 2:]
                         if c.get("filters") == "video==v1" and c.get("dimensions") == "day"]
    assert daily_video_calls
    assert date.fromisoformat(daily_video_calls[-1]["startDate"]) >= (
        date.fromisoformat(daily_video_calls[-1]["endDate"]) - timedelta(days=6))
