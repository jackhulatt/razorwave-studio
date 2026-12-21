import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest

from analytics.config import get_settings
from dashboard.studio.__main__ import analytics_url, content_policy, handler


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "/analytics/"),
        ("", "/analytics/"),
        ("/analytics", "/analytics/"),
        ("http://127.0.0.1:8501/analytics/", "http://127.0.0.1:8501/analytics/"),
        ("javascript:alert(1)", "/analytics/"),
        ("//evil.example/x", "/analytics/"),
        ('/a" onload="x', "/analytics/"),
    ],
)
def test_analytics_url_accepts_only_paths_and_http(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("RW_ANALYTICS_URL", raising=False)
    else:
        monkeypatch.setenv("RW_ANALYTICS_URL", value)
    assert analytics_url() == expected


def test_frame_policy_allows_only_the_analytics_origin():
    assert "frame-src 'self';" in content_policy("/analytics/")
    remote = content_policy("http://127.0.0.1:8501/analytics/")
    assert "frame-src 'self' http://127.0.0.1:8501;" in remote
    assert "frame-ancestors 'none'" in remote


def test_studio_page_carries_the_analytics_address(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RW_ANALYTICS_URL", "http://127.0.0.1:8501/analytics/")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(get_settings(), True)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = HTTPConnection(*server.server_address)
            client.request("GET", "/")
            response = client.getresponse()
            body = response.read().decode()
            assert 'data-analytics="http://127.0.0.1:8501/analytics/"' in body
            assert "frame-src 'self' http://127.0.0.1:8501" in response.getheader("Content-Security-Policy")
            client.close()
        finally:
            server.shutdown()
            thread.join()
