import json
from datetime import timedelta
from unittest.mock import Mock

import pytest

from analytics.config import get_settings
from analytics.db import connect
from analytics.live_events import drain, receive
from dashboard.studio.streams import recent
from live.app import DEFAULT_SETTINGS
from live.broadcast import Broadcast
from live.monitor import Monitor
from live.platforms import Twitch, YouTube, sample

CFG = {**DEFAULT_SETTINGS["obs"], "break_scene": "Away", "battle_scene": "Battle", "stream_preset": "Solo"}
LIVE = dict(
    outputActive=True,
    outputDuration=200000,
    outputSkippedFrames=2,
    outputTotalFrames=1234,
    outputCongestion=0.12,
)
IDLE = dict(outputActive=False)


def monitor(b, clock):
    return Monitor(
        b, lambda meta, at: b.command("start", meta, automatic=True, started=at), "", lambda: clock[0]
    )


def test_observer_only_reads_stream_and_scene(tmp_path, monkeypatch):
    b = Broadcast(tmp_path, enabled=False)
    m = monitor(b, [0])
    m.address = ("localhost", 4455)
    connection = Mock()
    monkeypatch.setattr("live.monitor.ObsConnection", Mock(return_value=connection))

    def request(kind):
        if kind == "GetStreamStatus":
            return dict(LIVE)
        if kind == "GetRecordStatus":
            return {"outputActive": True, "outputPaused": False, "outputDuration": 13000}
        m.stop.set()
        return {"currentProgramSceneName": "Battle"}

    connection.request.side_effect = request
    m._watch()
    assert [call.args[0] for call in connection.request.call_args_list] == [
        "GetStreamStatus",
        "GetRecordStatus",
        "GetCurrentProgramScene",
    ]
    _, _, output, scene = m.inbox.get_nowait()
    assert scene == "Battle" and output["record_ms"] == 13000
    connection.close.assert_called_once()
    b.close()


def test_obs_restart_and_publish(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path / "server"))
    monkeypatch.setenv("RW_STUDIO_USE_COPY", "1")
    settings = get_settings()
    connect(settings.db_path).close()
    clock = [0]
    b = Broadcast(tmp_path, enabled=False)
    m = monitor(b, clock)
    m.observe({**IDLE, "recording": True}, None, CFG)
    assert not b.active
    m.observe(LIVE, "Battle", CFG)
    sid = b.active["session"]
    m.observe(LIVE, "Away", CFG)
    m.observe(LIVE, "Away", CFG)
    m.accept("twitch", sample("22", "Second", 0), "Live")
    m.accept("youtube", sample("yt", "Title", None, "private-description"), "Live")
    assert b.state()["title"] == "Title" and b.paused
    b.capture("battle_result", game="one", mode="freeplay", n=1, outcome="loss")
    b.capture("result_edited", game="one", mode="freeplay", n=1, outcome="win")
    b.close()
    b = Broadcast(tmp_path, enabled=False, sender=lambda raw: receive(settings.data_dir, raw))
    m = monitor(b, clock)
    assert b.paused and b.automatic and b.state()["totals"]["wins"] == 1
    m.observe(LIVE, "Battle", CFG)
    assert not b.paused
    b.command("break", {})
    m.observe(LIVE, "New private scene", CFG)
    assert b.paused
    m.observe(IDLE, None, CFG)
    clock[0] += 25
    m.observe(None, None, CFG)
    clock[0] += 60
    m.observe(IDLE, None, CFG)
    assert b.active
    m.observe({**IDLE, "outputReconnecting": True}, None, CFG)
    clock[0] += 61
    m.observe(LIVE, "Battle", CFG)
    assert b.active["session"] == sid
    m.observe(IDLE, None, CFG)
    b.capture("replay_results", game="one", mode="freeplay", n=1, damage=333)
    clock[0] += 31
    m.observe(IDLE, None, CFG)
    assert not b.active and b.state()["previous"] == "Title"
    journal = " ".join(r[0] for r in b.db.execute("SELECT event FROM journal"))
    assert "private" not in journal and "333" in journal
    assert journal.count('"scene_break"') == 1
    b.enabled = True
    assert b.deliver()
    b.close()
    drain(settings)
    (row,) = recent(settings, False)
    assert row["ended"] and row["session_id"] == sid and not row["gaps"]
    assert row["metadata"]["title"] == "Title" and row["metadata"]["preset"] == "Solo"
    assert row["metadata"]["youtube"] == "yt" and row["metadata"]["twitch"] == "22"
    assert row["youtube_peak"] is None and row["twitch_peak"] == 0
    assert row["stream_health"]["congestion_pct"] == 12


def test_missed_stop_before_a_different_longer_stream(tmp_path):
    b = Broadcast(tmp_path, enabled=False)
    monitor(b, [0]).observe(LIVE, "Battle", CFG)
    first = b.active["session"]
    b.summary.last_output -= timedelta(days=1)
    monitor(b, [0]).observe({**LIVE, "outputDuration": 500000}, "Battle", CFG)
    assert first != b.active["session"]
    assert b.db.execute(
        "SELECT json_extract(event, '$.kind') FROM journal WHERE sid=? ORDER BY seq DESC LIMIT 1", [first]
    ).fetchone() == ("end",)
    b.close()


def test_manual_preview_and_delayed_responses(tmp_path):
    preview = Broadcast(tmp_path, preview=True)
    m = monitor(preview, [0])
    m.tick({**CFG, "follow": True, "sample": True})
    assert not hasattr(m, "watcher") and not m.busy
    preview.close()
    b = Broadcast(tmp_path, enabled=False)
    clock = [0]
    m = monitor(b, clock)
    b.command("start", {"title": "Manual"})
    m.observe(IDLE, None, CFG)
    clock[0] = 100
    m.observe(IDLE, None, CFG)
    assert b.active and not b.automatic
    old = b.active["session"]
    b.command("end", {})
    b.command("start", {"title": "New"})
    m.platforms = {}
    m.inbox.put(("youtube", old, sample("old", "Old", 8), "Live"))
    m.tick({**CFG, "sample": True})
    assert b.summary.channels == {}
    b.close()


def test_youtube_ambiguity_and_hidden_counts():
    yt = YouTube()
    yt.get = Mock(return_value={"items": [{"id": "one"}, {"id": "two"}]})
    with pytest.raises(LookupError):
        yt("")
    snippet = {"liveBroadcastContent": "live", "title": "Title"}
    video = {"id": "one", "snippet": snippet, "liveStreamingDetails": {}}
    yt.get = Mock(side_effect=[{"items": [{"id": "one"}]}, {"items": [video]}])
    assert yt("")["viewers"] is None
    video["liveStreamingDetails"]["concurrentViewers"] = "23"
    yt.get = Mock(return_value={"items": [video]})
    assert yt("one")["viewers"] == 23
    assert yt("two") is None
    snippet["liveBroadcastContent"] = "none"
    assert yt("one") is None


def test_twitch_credentials_and_channel_matching(monkeypatch):
    tw = Twitch()
    for name in ("LOGIN", "CLIENT_ID", "CLIENT_SECRET"):
        monkeypatch.delenv("TWITCH_" + name, raising=False)
    with pytest.raises(FileNotFoundError):
        tw("")
    for name in ("LOGIN", "CLIENT_ID", "CLIENT_SECRET"):
        monkeypatch.setenv("TWITCH_" + name, "fixture")
    token = Mock()
    token.json.return_value = {"access_token": "token", "expires_in": 3600}
    post = Mock(return_value=token)
    monkeypatch.setattr("live.platforms.requests.post", post)
    stream = Mock(status_code=200)
    stream.json.return_value = {"data": [dict(user_login="Fixture", id="123", title="Title", viewer_count=0)]}
    monkeypatch.setattr("live.platforms.requests.get", Mock(return_value=stream))
    assert tw("")["viewers"] == 0 and tw("other") is None
    assert "token" not in json.dumps(tw("123"))
    post.assert_called_once()
    stream.status_code = 401
    stream.raise_for_status.side_effect = ValueError
    with pytest.raises(ValueError):
        tw("")
    assert tw.expires == 0
