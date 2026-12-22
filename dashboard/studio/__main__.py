"""Run the channel hub on loopback. Keep private snapshots out of static assets."""

import argparse
import html
import json
import logging
import os
import re
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from analytics import refresh_request
from analytics.brief import briefing
from analytics.classify import FORMAT_LABELS
from analytics.config import get_settings
from analytics.db import connect
from analytics.opportunities import analyse
from analytics.research import save_creators
from dashboard.studio.feedback import decide, inbox
from dashboard.studio.formats import StaleSuggestion, read_formats, save_format, studio_database, suggest
from dashboard.studio.health import health
from dashboard.studio.home import overview
from dashboard.studio.import_notion import load_snapshot
from dashboard.studio.journal import markers, read_entries, save_entry
from dashboard.studio.reports import reports
from dashboard.studio.research import research
from dashboard.studio.streams import recent
from dashboard.studio.sync import Conflict, DuplicateIdea, Sync, create_idea, update

HERE = Path(__file__).parent
BRIEF = HERE.parent / "brief"
FONTS = HERE.parents[1] / "streamui/web/fonts"
ASSETS = {
    "/": (HERE / "index.html", "text/html; charset=utf-8"),
    "/base.css": (BRIEF / "style.css", "text/css"),
    "/studio.css": (HERE / "studio.css", "text/css"),
    "/common.js": (BRIEF / "common.js", "text/javascript"),
    "/strategy.js": (HERE / "strategy.js", "text/javascript"),
    "/studio.js": (HERE / "studio.js", "text/javascript"),
    "/home.js": (HERE / "home.js", "text/javascript"),
    "/insights.js": (HERE / "insights.js", "text/javascript"),
    "/insights.css": (HERE / "insights.css", "text/css"),
    "/home.css": (HERE / "home.css", "text/css"),
    "/journal.js": (HERE / "journal.js", "text/javascript"),
    "/research.js": (HERE / "research.js", "text/javascript"),
    **{f"/{f}.ttf": (FONTS / f"{f}Variable.ttf", "font/ttf") for f in ("Inter", "Montserrat")},
}


def snapshot(settings, demo):
    db = studio_database(settings, demo)
    if not db.is_file():
        raise FileNotFoundError(db)
    with connect(db, read_only=True, lock_timeout_s=4) as con:
        data = briefing(con, demo, read_formats(settings, demo))
        data["reports"] = reports(con, data["end"], settings.display_tz)
    data["formats"] = FORMAT_LABELS
    data["suggestions"] = suggest(data["videos"])
    try:
        planner = load_snapshot(settings.data_dir) or {}
    except (OSError, ValueError):
        planner = {}
    data["strategy"] = analyse(data, planner.get("items", []))
    data["strategy"]["synced"] = planner.get("synced")
    return data


def analytics_url():
    """Where the Streamlit analytics pages live. On the VPS Caddy serves them at /analytics/ on the
    same site; locally they run on their own port, e.g. RW_ANALYTICS_URL=http://127.0.0.1:8501/analytics/."""
    url = os.getenv("RW_ANALYTICS_URL", "").strip() or "/analytics/"
    parts = urlsplit(url)
    local = not parts.scheme and not parts.netloc and url.startswith("/") and not url.startswith("//")
    remote = parts.scheme in ("http", "https") and bool(parts.netloc)
    if not (local or remote) or any(c in url for c in "\"'<> "):
        logging.warning("Ignoring RW_ANALYTICS_URL %r; using /analytics/", url)
        return "/analytics/"
    return url if url.endswith("/") else url + "/"


def content_policy(url):
    parts = urlsplit(url)
    frames = "'self'" + (f" {parts.scheme}://{parts.netloc}" if parts.netloc else "")
    return (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        f"frame-src {frames}; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )


def refresh_enabled(demo):
    """Studio may ask for early refreshes only when the server opts in and never in demo mode."""
    return not demo and os.getenv("RW_REFRESH_REQUESTS") == "1"


def refresh_state(settings, demo):
    if not refresh_enabled(demo) or not refresh_request.folder(settings.data_dir).is_dir():
        return {"phase": "off", "available": False}
    return refresh_request.state(settings.data_dir, datetime.now(UTC))


def status(settings, demo, sync):
    db = studio_database(settings, demo)
    try:
        planner = load_snapshot(settings.data_dir)
    except (OSError, ValueError):
        planner = None
    # Without the file, check an empty schema so every source reads as missing.
    source = db if db.is_file() else ":memory:"
    with connect(source, read_only=source != ":memory:", lock_timeout_s=4) as con:
        short_ids = [
            vid for vid, edit in read_formats(settings, demo).items() if edit.get("format") == "short"
        ]
        result = health(con, datetime.now(UTC), db, planner, sync.status(), short_ids)
    result["refresh"] = refresh_state(settings, demo)
    revision = os.getenv("RW_STUDIO_REVISION", "")
    result["revision"] = revision if re.fullmatch("[0-9a-f]{7,40}", revision) else None
    result["notion"] = sync.status()["configured"]
    return result


def handler(settings, demo, sync=None):
    sync = sync or Sync(settings.data_dir)
    analytics = analytics_url()
    policy = content_policy(analytics)

    def get_json(route):
        if route == "/api/insights":
            return inbox(settings, demo)
        if route == "/api/home":
            return overview(settings, demo)
        if route == "/api/research":
            return research(settings, demo)
        if route == "/api/journal":
            return read_entries(settings, demo)
        if route.startswith("/api/markers/"):
            return markers(settings, demo, route.split("/")[-1])
        if route == "/api/streams":
            return recent(settings, demo)
        if route == "/api/sync":
            return sync.status()
        if route == "/api/channel":
            return snapshot(settings, demo)
        if route == "/api/health":
            return status(settings, demo, sync)
        path = settings.data_dir / "studio-notion.json"
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else None

    class Handler(BaseHTTPRequestHandler):
        def valid_host(self):
            port = self.server.server_port
            return self.headers.get("Host") in (f"localhost:{port}", f"127.0.0.1:{port}")

        def idea_result(self, status, url):
            body = json.dumps({"url": url}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def request_refresh(self):
            before = refresh_state(settings, demo)
            if before["phase"] == "off":
                return self.send_error(503)
            try:
                state = refresh_request.ask(settings.data_dir, datetime.now(UTC))
            except (LookupError, OSError):
                logging.exception("Could not queue a refresh")
                return self.send_error(503)
            body = json.dumps(state).encode()
            self.send_response(202 if before["available"] and state["phase"] == "requested" else 409)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if (
                not self.valid_host()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("Content-Type") != "application/json"
                or self.headers.get("X-Studio") != "planner"
            ):
                return self.send_error(403)
            if self.path not in ("/api/project", "/api/sync", "/api/format", "/api/idea",
                                 "/api/refresh", "/api/journal", "/api/creators", "/api/insights"):
                return self.send_error(404)
            if self.path == "/api/refresh":
                return self.request_refresh()
            local = {"/api/format": save_format, "/api/journal": save_entry, "/api/creators": save_creators}
            local["/api/insights"] = decide
            if self.path not in local and not sync.status()["configured"]:
                return self.send_error(503)
            if self.path == "/api/sync":
                sync.wake.set()
                self.send_response(202)
                self.end_headers()
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= (65536 if self.path == "/api/journal" else 16384):
                    return self.send_error(400)
                edit = json.loads(self.rfile.read(length))
                if self.path in local:
                    local[self.path](settings, demo, edit)
                    self.send_response(204)
                    self.end_headers()
                    return
                with sync.lock:
                    if not sync.ready:
                        return self.send_error(503)
                    if self.path == "/api/idea":
                        url = create_idea(settings.data_dir, edit)
                    else:
                        update(settings.data_dir, edit)
                if self.path == "/api/idea":
                    return self.idea_result(201, url)
                self.send_response(204)
                self.end_headers()
            except StaleSuggestion:
                self.send_error(409)
            except DuplicateIdea as exc:
                return self.idea_result(409, str(exc))
            except Conflict:
                sync.wake.set()
                self.send_error(409)
            except HTTPError as exc:
                self.send_error(403 if exc.code == 403 else 502)
            except ValueError:
                self.send_error(400)
            except Exception:
                self.send_error(502)

        def do_GET(self):
            if not self.valid_host():
                return self.send_error(403)
            route = self.path.split("?")[0]
            try:
                if route in ASSETS:
                    asset, mime = ASSETS[route]
                    body = asset.read_bytes()
                    if route == "/":
                        body = body.replace(
                            b'data-analytics="/analytics/"',
                            f'data-analytics="{html.escape(analytics)}"'.encode(),
                        )
                elif route in ("/api/channel", "/api/health", "/api/notion", "/api/sync", "/api/home",
                               "/api/streams", "/api/journal", "/api/research", "/api/insights") or (
                                   re.fullmatch("/api/markers/[a-f0-9]{32}", route)):
                    mime = "application/json"
                    body = json.dumps(get_json(route), default=str, allow_nan=False).encode()
                else:
                    return self.send_error(404)
            except Exception:
                logging.exception("Could not load %s", route)
                return self.send_error(503)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", policy)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The browser can cancel a background GET when navigating or reloading.
                self.close_connection = True

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use synthetic analytics, keep Notion separate")
    parser.add_argument("--port", type=int, default=8510)
    args = parser.parse_args()
    settings = get_settings()
    sync = Sync(settings.data_dir)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(settings, args.demo, sync)) as server:
        threading.Thread(target=sync.run, daemon=True).start()
        print(f"Razorwave Studio at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
