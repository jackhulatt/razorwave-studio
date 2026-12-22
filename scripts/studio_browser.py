"""Run with uv run --with playwright python -m scripts.studio_browser (installed Chrome)."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from analytics.config import get_settings
from analytics.db import connect
from analytics.demo import build_demo
from analytics.research import SCHEMA
from dashboard.studio.__main__ import handler


def seed_marker(settings):
    battle = dict(game="example", mode="freeplay", n=1, ship="Fixture ship")
    with connect(settings.demo_db_path) as db:
        db.execute(SCHEMA)
        db.execute("INSERT INTO research_checks VALUES ('Ohio',current_date,5,current_date)")
        db.execute("""INSERT INTO research_videos
            SELECT 'Ohio', i::VARCHAR, 'Ohio fixture '||i, 'Creator '||i, current_date-10, 400+i,
                   false,false FROM range(5) t(i)""")
        db.execute("""CREATE TABLE live_events_v1 (
            session_id VARCHAR, seq INTEGER, at_utc TIMESTAMPTZ, kind VARCHAR, payload VARCHAR)""")
        for i, (kind, data) in enumerate([
            ("start", dict(title="Fixture stream", source="live")),
            ("battle_start", battle),
            ("marker", dict(**battle, category="Great battle", stream_ms=60000, back=30, record_ms=12500)),
            ("battle_result", dict(**battle, outcome="win")),
            ("end", {}),
        ], 1):
            db.execute("INSERT INTO live_events_v1 VALUES (?,?,now(),?,?)",
                       ["a"*32, i, kind, json.dumps(data)])


def check(url, reports):
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(20000)
        page.goto(url)
        expect(page.locator("#home-streams")).to_contain_text("Fixture stream")
        expect(page.locator(".homeTotals strong")).to_have_count(3)
        for n in (7, 90, 28):
            page.get_by_role("button", name=f"{n} days", exact=True).click()
            expect(page.locator(".chart")).to_contain_text(f"previous {n} days")
        expect(page.locator("#home-ideas")).to_contain_text("Choose creators")
        page.locator(".priority button").first.click()
        page.get_by_text("Customise", exact=True).click()
        page.locator('#homeSettings [name="streams"]').uncheck()
        page.get_by_text("Save layout").click()
        page.reload()
        expect(page.locator("#home-questions")).to_contain_text("No experiments logged")
        expect(page.locator("#home-streams")).to_have_count(0)
        page.get_by_text("Customise", exact=True).click()
        page.locator('#homeSettings [name="streams"]').check()
        page.locator('#homeSettings [name="restore"]').check()
        page.get_by_text("Save layout").click()
        expect(page.locator("#home-streams")).to_contain_text("Fixture stream")
        page.set_viewport_size(dict(width=390, height=844))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size(dict(width=1280, height=800))
        page.locator('nav a[href="#insights"]').click()
        first = page.locator(".finding").first
        first.locator("summary").click()
        expect(first.locator("li").first).to_be_visible()
        key = first.get_attribute("data-key")
        saved = page.locator(f'.finding[data-key="{key}"]')
        first.get_by_text("Experiment", exact=True).click()
        expect(page.locator("#insights")).to_contain_text("Saved · Experiment")
        expect(saved).to_have_count(0)
        page.locator('a[href="#insights/review"]').click()
        expect(saved).to_contain_text("Experiment")
        saved.get_by_text("Planner draft", exact=True).click()
        expect(saved.locator("[data-draft]")).to_be_visible()
        page.reload()
        saved.get_by_text("Dismiss", exact=True).click()
        expect(page.locator("#insights")).to_contain_text("Saved · Dismiss")
        page.locator('a[href="#insights/history"]').click()
        saved.get_by_text("Restore", exact=True).click()
        expect(page.locator("#insights")).to_contain_text("Decision cleared")
        page.locator('a[href="#insights/inbox"]').click()
        expect(saved).to_be_visible()
        page.route("**/api/streams", lambda route: route.fulfill(json=[]), times=1)
        page.locator('nav a[href="#streams"]').click()
        expect(page.locator("#streamResults")).to_contain_text("No broadcasts published yet")
        page.locator('nav a[href="#journal"]').click()
        page.locator("#entry [name=target]").select_option("Ship")
        page.locator("#entry [name=ref]").fill("Example")
        page.locator("#entry textarea[name=Text]").fill("A private <test> observation")
        page.locator("#entry button").click()
        expect(page.locator("#entries")).to_contain_text("A private <test> observation")
        page.reload()
        expect(page.locator("#entries")).to_contain_text("A private <test> observation")
        page.locator('nav a[href="#research"]').click()
        page.locator("#research textarea").fill("@fixture")
        page.get_by_text("Save creators", exact=True).click()
        expect(page.locator("#researchPanel")).to_contain_text("Saved for the next scheduled run")
        page.locator('a[href="#research/ships"]').click()
        page.get_by_text("Ohio · Few guides", exact=False).click()
        page.locator('#shipCards input[name="Footage"]').fill("Example replay")
        page.get_by_text("Save lead", exact=True).click()
        expect(page.locator("#shipCards")).to_contain_text("Saved in Research")
        page.locator('a[href="#research/saved-leads"]').click()
        expect(page.locator("#researchPanel")).to_contain_text("Example replay")
        expect(page.locator("#researchPanel")).to_contain_text("402 median views")
        page.locator('nav a[href="#streams"]').click()
        page.get_by_text("Fixture stream", exact=True).click()
        expect(page.locator(".journalMarks")).to_contain_text("Recording 00:00:12")
        expect(page.locator(".journalMarks")).to_contain_text("Saved win")
        page.get_by_text("Note on marker", exact=True).click()
        page.locator("#entry textarea[name=Text]").fill("Clip the opening")
        page.locator("#entry button").click()
        expect(page.locator("#entries")).to_contain_text("Clip the opening")
        page.locator("#debrief").click()
        page.locator("#entry [name=Enjoyment]").select_option("4")
        page.locator("#entry button").click()
        expect(page.locator("#entries")).to_contain_text("Enjoyment")
        page.reload()
        expect(page.locator("#entries article")).to_have_count(2)
        page.locator('nav a[href="#analytics"]').click()
        frame = page.locator("iframe.analytics")
        expect(frame).to_have_attribute("src", reports + "?embed=true")
        report = page.frame_locator("iframe.analytics")
        expect(report.get_by_role("heading", name="Formats", exact=True)).to_be_visible(timeout=30000)
        page.goto(url + "#analytics/reach")
        expect(frame).to_have_attribute("src", reports + "reach?embed=true")
        expect(report.get_by_role("heading", name="Long tail")).to_be_visible(timeout=30000)
        page.locator('nav a[href="#catalogue"]').click()
        page.get_by_role("button", name="All", exact=True).click()
        row = page.locator(".catalogue tbody tr").first
        hours = row.locator("input")
        status = row.get_by_role("status")
        page.route("**/api/format", lambda route: route.fulfill(status=503), times=1)
        hours.fill("1")
        hours.press("Tab")
        expect(status).to_contain_text("Save unconfirmed")
        with page.expect_response("**/api/channel") as refresh:
            hours.fill("2")
            hours.press("Tab")
            expect(status).to_have_text("Saved")
        assert refresh.value.json()["demo"] is True
        page.reload()
        expect(hours).to_have_value("2")
        with page.expect_response("**/api/channel") as refresh:
            hours.fill("")
            hours.press("Tab")
            expect(status).to_have_text("Saved")
        assert refresh.value.json()["demo"] is True
        page.reload()
        expect(hours).to_have_value("")
        page.locator('nav a[href="#opportunities"]').click()
        expect(page.locator("#evidenceHealth")).to_be_attached()
        page.locator('nav a[href="#status"]').click()
        expect(page.get_by_text("Studio build abc1234", exact=False)).to_be_visible()
        browser.close()


def main():
    # No existing browser profile, Studio sync worker or configured production URL.
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(RW_DATA_DIR=folder, RW_STUDIO_REVISION="abc1234")
        os.environ.pop("RW_STUDIO_USE_COPY", None)
        settings = get_settings()
        build_demo(settings)
        seed_marker(settings)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        reports = f"http://127.0.0.1:{port}/analytics/"
        os.environ["RW_ANALYTICS_URL"] = reports
        process = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run", "dashboard/app.py",
            "--server.address=127.0.0.1", f"--server.port={port}", "--server.baseUrlPath=analytics",
            "--server.headless=true", "--browser.gatherUsageStats=false",
        ])
        try:
            for _ in range(80):
                if process.poll() is not None:
                    raise RuntimeError("Streamlit exited")
                try:
                    with urlopen(reports + "_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except URLError:
                    time.sleep(0.25)
            else:
                raise TimeoutError("Streamlit did not start")
            with ThreadingHTTPServer(("127.0.0.1", 0), handler(settings, True)) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    check(f"http://127.0.0.1:{server.server_port}/", reports)
                finally:
                    server.shutdown()
                    worker.join()
        finally:
            process.terminate()
            process.wait(timeout=10)
    print("Chrome passed Home, Insights, Streams, Journal, Research, Formats, Reach, Catalogue and Status")


if __name__ == "__main__":
    main()
