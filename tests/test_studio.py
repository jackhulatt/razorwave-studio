import json
import os
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from uuid import uuid4

from analytics.config import get_settings
from analytics.db import connect
from dashboard.studio.__main__ import handler
from dashboard.studio.import_notion import collect
from dashboard.studio.reports import reports


def test_channel_search_keeps_scope_and_dates_separate():
    with connect(":memory:") as con:
        for scope, term, day in [
            ("", "Thor", "2026-12-13"),
            ("clip", "Other", "2026-12-13"),
            ("", "Old", "2026-12-06"),
        ]:
            con.execute(
                "INSERT INTO search_windows VALUES ('analytics', ?, ?, ?, '', now())", [scope, day, day]
            )
            con.execute(
                """INSERT INTO search_rows(origin, scope, first_day, last_day, source, term)
                        VALUES ('analytics', ?, ?, ?, 'YT_SEARCH', ?)""",
                [scope, day, day, term],
            )
        result = reports(con, "2026-12-14", "Europe/London")
        assert [t["term"] for t in result["terms"]] == ["Thor"]
        assert set(result) == {"timing", "zone", "curves", "terms"}


def test_notion_snapshot_paginates_and_keeps_published_items():
    config = {"docs": [], "source": str(uuid4()), "planner": "https://example.com"}
    calls = []

    def fetch(path, body=None):
        calls.append(path)
        if path.endswith("/markdown"):
            return {"markdown": "notes"}
        second = bool(body.get("start_cursor"))
        props = {
            "Name": {"title": [{"plain_text": "Example"}]},
            "Topic": {"multi_select": []},
            "Type": {"multi_select": []},
            "Status": {"status": {"name": "Scheduled" if second else "Idea"}},
            "Published": {"checkbox": second},
            "Archive": {"checkbox": second},
            "Publication Date": {"date": None},
            "Link": {"url": None},
        }
        return {
            "results": [{"id": str(uuid4()), "url": "", "properties": props}],
            "has_more": not second,
            "next_cursor": "more",
        }

    result = collect(config, fetch)
    assert len(calls) == 3
    assert [v["body"] for v in result["items"]] == ["notes", ""]
    assert result["items"][1]["published"]


def test_server_serves_only_approved_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    (tmp_path / "studio-notion.json").write_text('{"items":[]}')
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(get_settings(), True)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with_client = HTTPConnection(*server.server_address)
            for path in ("/", "/api/notion", "/api/health", "/studio.js"):
                with_client.request("GET", path)
                response = with_client.getresponse()
                assert response.status == 200
                assert response.getheader("Cache-Control") == "no-store"
                content = response.read()
                if path == "/api/notion":
                    assert json.loads(content) == {"items": []}
            with_client.request("GET", "/data/studio-notion.json")
            assert with_client.getresponse().status == 404
            with_client.request("GET", "/api/notion", headers={"Host": "example.com"})
            assert with_client.getresponse().status == 403
            with_client.request(
                "POST",
                "/api/project",
                body="{}",
                headers={
                    "Content-Type": "application/json",
                    "X-Studio": "planner",
                    "Origin": "https://example.com",
                },
            )
            assert with_client.getresponse().status == 403
            with_client.close()
        finally:
            server.shutdown()
            thread.join()


def test_local_credential_permissions(tmp_path):
    from dashboard.studio.credential import save

    dest = tmp_path / "private" / "credential"
    save("placeholder", dest)
    assert dest.read_text() == "placeholder"
    if os.name == "posix":
        assert dest.stat().st_mode & 0o077 == 0


def test_update_rechecks_original_record(tmp_path):
    import pytest

    from dashboard.studio.import_notion import load_snapshot, write_snapshot
    from dashboard.studio.sync import Conflict, update

    source = str(uuid4())
    (tmp_path / "studio-sources.json").write_text(json.dumps({"source": source}))
    edit = dict(id=str(uuid4()), edited="before", title="Example", status="Writing")
    write_snapshot(tmp_path, {"items": [dict(edit, status="Idea", published=False, archive=False)]})
    calls = []
    page = {
        "last_edited_time": "before",
        "parent": {"data_source_id": str(uuid4())},
        "properties": {"Published": {"checkbox": False}, "Archive": {"checkbox": False}},
    }

    def fake(path, body=None, method=None):
        assert path == "pages/" + edit["id"]
        if method is None:
            return page
        calls.append((method, body))
        return {"last_edited_time": "after"}

    with pytest.raises(Conflict):
        update(tmp_path, edit, fake)
    page["parent"]["data_source_id"] = source
    page["last_edited_time"] = "elsewhere"
    with pytest.raises(Conflict):
        update(tmp_path, edit, fake)
    with pytest.raises(ValueError):
        update(tmp_path, dict(edit, body="arbitrary"), fake)
    assert not calls
    page["last_edited_time"] = "before"
    update(tmp_path, edit, fake)
    assert calls == [("PATCH", {"properties": {"Status": {"status": {"name": "Writing"}}}})]
    assert load_snapshot(tmp_path)["items"][0]["edited"] == "after"
    with pytest.raises(Conflict):
        update(tmp_path, edit, fake)


def test_missing_doc_permission_keeps_cache():
    from urllib.error import HTTPError

    url = "https://app.notion.com/p/" + uuid4().hex
    config = {"source": str(uuid4()), "docs": [{"url": url, "title": "Guide"}], "planner": "example"}

    def fake(path, body=None):
        if path.endswith("/markdown"):
            raise HTTPError("", 404, "forbidden", {}, None)
        return {"results": [], "has_more": False}

    result = collect(config, fake, previous={"docs": [{"url": url, "body": "old"}]})
    assert result["partial"] == 1
    assert result["docs"][0]["body"] == "old"


def test_pitch_creates_one_unpublished_planner_video(tmp_path):
    import pytest

    from dashboard.studio.import_notion import load_snapshot, write_snapshot
    from dashboard.studio.sync import DuplicateIdea, create_idea

    source = str(uuid4())
    (tmp_path / "studio-sources.json").write_text(json.dumps({"source": source}))
    write_snapshot(tmp_path, {"items": []})
    payload = dict(title="A new comparison", topic="Ship Guide", notes="Use the same map")
    created = {"id": str(uuid4()), "url": "https://example.org/new", "last_edited_time": "today"}
    calls = []

    def fake(path, body, method=None):
        if path == f"data_sources/{source}/query":
            assert body["filter"]["title"]["equals"] == payload["title"]
            return {"results": []}
        assert (path, method) == ("pages", "POST")
        calls.append(body)
        return created

    assert create_idea(tmp_path, payload, fake) == created["url"]
    page = calls[0]
    assert page["parent"] == {"type": "data_source_id", "data_source_id": source}
    assert page["properties"]["Status"]["status"]["name"] == "Idea"
    assert page["properties"]["Type"]["multi_select"] == [{"name": "Video"}]
    assert not page["properties"]["Published"]["checkbox"]
    assert page["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == payload["notes"]
    assert load_snapshot(tmp_path)["items"][0]["tags"] == ["Ship Guide", "Video"]
    with pytest.raises(DuplicateIdea):
        create_idea(tmp_path, dict(payload, title="  A NEW  comparison "), fake)
    assert len(calls) == 1
    write_snapshot(tmp_path, {"items": []})
    with pytest.raises(DuplicateIdea):
        create_idea(tmp_path, payload, lambda path, body: {"results": [created]})
    for bad in ({"topic": "Unexpected"}, {"title": " "}, {"parent": "other"}, {"notes": "x" * 2001}):
        with pytest.raises(ValueError):
            create_idea(tmp_path, payload | bad, fake)


def test_studio_copy_is_opt_in_and_never_replaces_demo(monkeypatch, tmp_path):
    from dashboard.studio.formats import studio_database

    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    monkeypatch.delenv("RW_STUDIO_USE_COPY", raising=False)
    assert studio_database(settings, False) == settings.db_path
    monkeypatch.setenv("RW_STUDIO_USE_COPY", "1")
    assert studio_database(settings, False) == settings.copy_db_path
    assert studio_database(settings, True) == settings.demo_db_path
