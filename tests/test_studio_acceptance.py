"""Studio M0 acceptance against an isolated synthetic channel, without Notion or API calls."""

import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from analytics.config import get_settings
from analytics.demo import build_demo
from dashboard.insights import common
from dashboard.studio.__main__ import handler


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("RW_DATA_DIR", str(tmp_path_factory.mktemp("studio")))
        patch.delenv("RW_STUDIO_USE_COPY", raising=False)
        patch.delenv("RW_COMEBACK_DATE", raising=False)
        settings = get_settings()
        build_demo(settings)
        patch.setattr(common, "settings", settings)
        common.db_path.clear()
        try:
            yield settings
        finally:
            common.db_path.clear()


def test_default_report(demo):
    assert common.db_path() == (demo.demo_db_path, True)
    path = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
    app = AppTest.from_file(str(path), default_timeout=30).run()
    assert not app.exception and not app.error
    assert app.subheader.values[0] == "Formats"
    assert app.get("plotly_chart")


@pytest.mark.parametrize(
    "report", "peers retention reach engagement timing playback search ships money videos".split()
)
def test_report_renderers(demo, report):
    # Streamlit's switch_page targets page files. Our other pages are Python callables.
    app = AppTest.from_string(
        f"from dashboard.insights import common, {report}\n"
        f"{report}.render(common.filters(common.load_videos(), True))",
        default_timeout=30,
    ).run()
    assert not app.exception and not app.error
    if report in {"ships", "search"}:
        assert app.info  # No research collector or ranked search terms in the demo.
    else:
        assert app.get("plotly_chart") or app.dataframe
    if report == "reach":
        for metric in common.METRICS:
            app.radio(key="metric").set_value(metric).run()
            assert not app.exception and not app.error
            assert any("recent_share" in table.value.columns for table in app.dataframe)


def test_catalogue_save_conflict_and_reset(demo):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(demo, True)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = HTTPConnection(*server.server_address, timeout=20)

        def channel():
            client.request("GET", "/api/channel")
            response = client.getresponse()
            assert response.status == 200
            return json.loads(response.read())["videos"]

        def save(edit):
            headers = {
                "Origin": f"http://127.0.0.1:{server.server_port}",
                "Content-Type": "application/json",
                "X-Studio": "planner",
            }
            client.request("POST", "/api/format", json.dumps(edit), headers)
            response = client.getresponse()
            response.read()
            return response.status

        try:
            video = next(v for v in channel() if v["kind"] == "long" and v["auto"] != "other")
            edit = dict(id=video["id"], demo=True, format="other", effort=4)
            assert save(edit) == 204
            assert save(dict(edit, suggestion=True, format=video["auto"])) == 409
            saved = next(v for v in channel() if v["id"] == video["id"])
            assert (saved["override"], saved["effort"]) == ("other", 4)
            assert save(dict(edit, format=None, effort=None)) == 204
            reset = next(v for v in channel() if v["id"] == video["id"])
            assert reset["code"] == video["auto"] and reset["effort"] is None
            assert not (demo.data_dir / "formats.json").exists()
        finally:
            client.close()
            server.shutdown()
            thread.join()
