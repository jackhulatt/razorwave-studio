import json
import threading

import pytest

from analytics import pipeline
from analytics.config import get_settings
from analytics.db import connect
from analytics.live_events import drain, receive
from dashboard.studio.streams import recent
from live.archive import stage
from live.broadcast import Broadcast, record


def test_network_wait_does_not_lock_capture(tmp_path):
    started, release = threading.Event(), threading.Event()

    def send(raw):
        started.set()
        return release.wait(5)

    b = Broadcast(tmp_path, enabled=True, sender=send)
    try:
        b.command("start", {"title": "Test"})
        assert started.wait(3)
        b.capture("vote_end", voters=2, decided_by="chat", effect="test")
        b.command("end", {})
        assert b.pending == 3 and not b.sync_error
    finally:
        release.set()
        b.close()
        b.worker.join(3)
    assert not b.worker.is_alive()


def test_offline_restart_and_republish(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path / "server"))
    monkeypatch.setenv("RW_STUDIO_USE_COPY", "1")
    settings = get_settings()
    connect(settings.db_path).close()
    assert recent(settings, False) == []

    def lost_receipt(raw):
        receive(settings.data_dir, raw)
        return False

    b = Broadcast(tmp_path, sender=lost_receipt, enabled=False)
    b.command("start", {"title": "Sunday", "youtube": "video", "preset": "solo"})
    b.enabled = True  # Drive delivery synchronously
    with pytest.raises(OSError):
        b.deliver()
    b.command("break", {})
    b.message("youtube")
    b.db.close()  # abrupt exit, no final flush
    b = Broadcast(tmp_path, sender=lambda raw: receive(settings.data_dir, raw), enabled=False)
    assert b.state()["paused"] and b.state()["title"] == "Sunday"
    b.command("break", {})
    b.capture("game_start", game="1", mode="freeplay")
    b.capture("battle_result", game="1", mode="freeplay", n=1, outcome="win")
    b.command("audience", {"platform": "youtube", "viewers": 0})
    b.command("end", {})
    b.enabled = True
    assert b.deliver() and not b.pending
    b.close()
    with monkeypatch.context() as patch:
        def fail(settings):
            raise OSError("Publication failed")

        patch.setattr(pipeline, "copy_db", fail)
        with pytest.raises(OSError):
            drain(settings)
    assert recent(settings, False) == []
    drain(settings)
    row, = recent(settings, False)
    assert row["ended"] and not row["gaps"] and row["events"] == 9
    assert row["messages"] == row["battles"] == 1
    assert row["youtube_peak"] == 0 and row["twitch_peak"] is None
    assert row["metadata"]["preset"] == "solo" and row["modes"] == "freeplay"
    assert not list((settings.data_dir / "live-inbox").glob("*.json"))


def test_reject_whole_batch(tmp_path):
    e = record("a" * 32, 2, "chat", {"platform": "twitch", "messages": 2})
    for changes in ({"version": 2}, {"seq": 0}, {"data": {**e["data"], "text": "private"}},
                    {"kind": "audience", "data": {"platform": "youtube", "viewers": False}}):
        with pytest.raises(ValueError):
            receive(tmp_path, json.dumps([e, {**e, **changes}]).encode())
    assert not (tmp_path / "live-inbox").exists()


def test_archive_staging(tmp_path):
    path = tmp_path / "game.json"
    stamp = "2026-12-22T11:00:00+08:00"
    path.write_text(json.dumps(dict(id="game1", started=stamp, ended=stamp, mode="freeplay",
                                    battles=[dict(n=1, started=stamp, ended=stamp, replay={"damage": 50},
                                                  replay_file="private")],
                                    marks=[dict(at=stamp, note="private")], summary="private")))
    for _ in range(2):
        assert stage(path, tmp_path) == 9
    batch, = (tmp_path / "live-inbox").glob("*.json")
    assert "private" not in batch.read_text()
    first = json.loads(batch.read_text())[0]
    assert first["data"]["source"] == "archive" and first["utc"] == "2026-12-22T03:00:00+00:00"
