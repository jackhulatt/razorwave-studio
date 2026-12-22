import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from analytics.config import get_settings
from analytics.db import connect
from analytics.live_events import drain, receive, validate
from dashboard.studio.journal import markers, read_entries, save_entry
from dashboard.studio.streams import recent
from live.broadcast import Broadcast


def test_retrieve_original_battle_after_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path / "server"))
    monkeypatch.setenv("RW_STUDIO_USE_COPY", "1")
    settings = get_settings()
    connect(settings.db_path).close()
    b = Broadcast(tmp_path, enabled=False, sender=lambda raw: receive(settings.data_dir, raw))
    end = datetime.now(UTC)
    t = end - timedelta(seconds=60)
    b.command("start", {"title": "Test"}, started=end - timedelta(seconds=160))
    sid = b.active["session"]
    game = dict(game="old", mode="freeplay", n=1)
    b._append(
        "battle_start",
        dict(**game, ship="Example", tier=8, class_short="DD", map="Ocean"),
        t - timedelta(seconds=10),
    )
    b._append("battle_end", game, t + timedelta(seconds=5))
    b._append("battle_result", dict(**game, outcome="win"), t + timedelta(seconds=10))
    b._append("battle_start", dict(game="new", mode="bingo", n=1, ship="Other"), end - timedelta(seconds=5))
    event = b.marker("Great battle", 60, [(t - timedelta(seconds=1), 99000, 8000)], now=end)
    assert event["data"]["stream_ms"] == 100000
    assert event["data"]["record_ms"] == 9000
    assert event["data"]["ship"] == "Example"
    with pytest.raises(ValueError):
        validate({**event, "data": {**event["data"], "note": "private"}})
    with pytest.raises(ValueError):
        b.marker("Unknown", 10)
    b.capture("replay_results", **game, damage=1234)
    b.capture("battle_result", game="new", mode="bingo", n=1, outcome="loss")
    b.command("end", {})
    b.enabled = True
    assert b.deliver()
    b.close()
    drain(settings)
    assert recent(settings, False)[0]["markers"] == 1
    (row,) = markers(settings, False, sid)
    assert row["results"]["saved"]["outcome"] == "win"
    assert row["results"]["replay"]["damage"] == 1234
    assert row["ship"] == "Example" and row["map"] == "Ocean"
    assert row["tier"] == 8 and row["class_short"] == "DD"


def test_private_journal_isolation_and_retries(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    entry = dict(
        id=str(uuid4()),
        demo=True,
        target="Stream",
        kind="Debrief",
        ref="example",
        fields={"Enjoyment": "4", "Successes": "Good"},
    )
    save_entry(settings, True, entry)
    save_entry(settings, True, entry)
    assert len(read_entries(settings, True)["entries"]) == 1
    assert read_entries(settings, False)["entries"] == []
    for edit in (
        dict(demo=False),
        dict(fields={}),
        dict(fields={"Enjoyment": "9"}),
        dict(target="Ship"),
        dict(fields={"private": "test"}),
        dict(fields={"Enjoyment": "5"}),
    ):
        with pytest.raises(ValueError):
            save_entry(settings, True, {**entry, **edit})
    for target in read_entries(settings, True)["targets"]:
        save_entry(
            settings,
            True,
            dict(entry, id=str(uuid4()), target=target, kind="Hypothesis", fields={"Text": "Try next time"}),
        )
    assert "Try next time" in json.dumps(read_entries(settings, True))


@pytest.mark.parametrize("back", [0, 30, 60, 120])
def test_marker_no_recording_and_bounds(tmp_path, back):
    b = Broadcast(tmp_path, preview=True)
    now = datetime.now(UTC)
    b.command("start", {"title": "Fixture"}, started=now - timedelta(seconds=90))
    mark = b.marker("Note", back, [(now - timedelta(seconds=140), 0, 9)], now=now)
    assert mark["data"]["stream_ms"] == max(90 - back, 0) * 1000
    assert "record_ms" not in mark["data"]
    assert "game" not in mark["data"]
    assert not b.deliver()
    b.close()
