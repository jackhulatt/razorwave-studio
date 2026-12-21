import json
import threading
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest

from analytics import refresh_request as rr
from analytics.__main__ import _wait
from analytics.config import get_settings
from dashboard.studio.__main__ import handler

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def test_request_runs_once_then_cools_down(tmp_path):
    with pytest.raises(LookupError):
        rr.ask(tmp_path, NOW)
    rr.folder(tmp_path).mkdir()
    assert rr.state(tmp_path, NOW)["phase"] == "idle"
    assert rr.ask(tmp_path, NOW)["phase"] == "requested"
    assert rr.ask(tmp_path, NOW)["available"] is False

    assert rr.take(tmp_path, NOW, None)
    assert not rr.take(tmp_path, NOW, None)  # consumed
    assert rr.state(tmp_path, NOW)["phase"] == "running"

    rr.finish(tmp_path, NOW + timedelta(minutes=5))
    cooling = rr.state(tmp_path, NOW + timedelta(minutes=10))
    assert cooling["phase"] == "cooling" and not cooling["available"]
    assert rr.state(tmp_path, NOW + timedelta(hours=2))["available"]


def test_scheduler_enforces_its_own_cooldown(tmp_path):
    rr.folder(tmp_path).mkdir()
    (rr.folder(tmp_path) / rr.PENDING).touch()
    # A recent run in the scheduler's memory wins over whatever the folder says.
    assert not rr.take(tmp_path, NOW, NOW - timedelta(minutes=30))
    assert not (rr.folder(tmp_path) / rr.PENDING).exists()
    (rr.folder(tmp_path) / rr.PENDING).touch()
    assert rr.take(tmp_path, NOW, NOW - timedelta(hours=2))


def test_finish_without_folder_is_harmless(tmp_path):
    rr.finish(tmp_path, NOW)
    rr.clear_stale(tmp_path)


def test_scheduler_wakes_early_for_a_request(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    rr.folder(tmp_path).mkdir()
    (rr.folder(tmp_path) / rr.PENDING).touch()
    later = datetime.now(UTC) + timedelta(hours=5)
    assert _wait(settings, later, None, poll=0.01)
    assert not _wait(settings, datetime.now(UTC) + timedelta(milliseconds=30), None, poll=0.01)


def post_refresh(server):
    client = HTTPConnection(*server.server_address)
    host = "{}:{}".format(*server.server_address)
    client.request(
        "POST",
        "/api/refresh",
        body="{}",
        headers={
            "Content-Type": "application/json",
            "X-Studio": "planner",
            "Origin": "http://" + host,
        },
    )
    response = client.getresponse()
    response.read()
    client.close()
    return response.status


def serve(settings, demo):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(settings, demo))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_refresh_route_is_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    rr.folder(tmp_path).mkdir()
    monkeypatch.delenv("RW_REFRESH_REQUESTS", raising=False)
    server = serve(get_settings(), False)
    try:
        assert post_refresh(server) == 503
        monkeypatch.setenv("RW_REFRESH_REQUESTS", "1")
        assert post_refresh(server) == 202
        assert post_refresh(server) == 409
        client = HTTPConnection(*server.server_address)
        client.request("GET", "/api/health")
        assert json.loads(client.getresponse().read())["refresh"]["phase"] == "requested"
        client.close()
    finally:
        server.shutdown()
    demo = serve(get_settings(), True)
    try:
        assert post_refresh(demo) == 503
    finally:
        demo.shutdown()


def test_unreadable_folder_never_stops_the_schedule(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))

    def refuse(*args):
        raise PermissionError("requests")

    monkeypatch.setattr(rr, "take", refuse)
    until = datetime.now(UTC) + timedelta(milliseconds=30)
    monkeypatch.setattr("analytics.__main__.time.sleep", lambda s: None)
    assert not _wait(get_settings(), until, None, poll=0.01)
