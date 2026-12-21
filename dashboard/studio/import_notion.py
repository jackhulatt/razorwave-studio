"""Refresh a private, read-only snapshot of selected Notion pages and planner records."""

import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from uuid import UUID

from analytics.config import get_settings
from dashboard.studio.credential import api, token


def request(path, body=None, method=None):
    time.sleep(0.4)
    return api(path, body, method)


def collect(config, fetch=request, previous=None):
    incomplete = []
    old = {v["url"]: v for key in ("docs", "items") for v in (previous or {}).get(key, [])}

    def markdown(page_id, url):
        try:
            result = fetch(f"pages/{UUID(page_id)}/markdown")
            if not result.get("truncated") and not result.get("unknown_block_ids"):
                return result["markdown"]
        except HTTPError as exc:
            if exc.code not in (403, 404):
                raise
        incomplete.append(url)
        return old.get(url, {}).get("body", "")

    docs = [
        dict(
            title=doc["title"],
            url=doc["url"],
            body=markdown(doc["url"].split("?")[0].rstrip("/")[-32:], doc["url"]),
        )
        for doc in config["docs"]
    ]
    items = []
    query = {"sorts": [{"timestamp": "created_time", "direction": "descending"}]}
    while True:
        chunk = fetch(f"data_sources/{UUID(config['source'])}/query", query.copy())
        for row in chunk["results"]:
            p = row["properties"]
            archive = p["Archive"]["checkbox"]
            published = p["Published"]["checkbox"]
            if archive and not published:
                continue
            items.append(
                dict(
                    id=str(UUID(row["id"])),
                    edited=row.get("last_edited_time"),
                    title="".join(t["plain_text"] for t in p["Name"]["title"]) or "Untitled",
                    status=(p["Status"]["status"] or {}).get("name", "Idea"),
                    tags=[v["name"] for k in ("Topic", "Type") for v in p[k]["multi_select"]],
                    date=(p["Publication Date"]["date"] or {}).get("start", "")[:10] or None,
                    published=published,
                    archive=archive,
                    link=p["Link"].get("url"),
                    url=row["url"],
                    body="" if published else markdown(row["id"], row["url"]),
                )
            )
        if not chunk["has_more"]:
            break
        query["start_cursor"] = chunk["next_cursor"]
    now = datetime.now(UTC)
    return dict(
        asOf=now.date().isoformat(),
        synced=now.isoformat(),
        partial=len(incomplete),
        planner=config["planner"],
        docs=docs,
        items=items,
    )


def write_snapshot(folder, snapshot):
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as tmp:
        json.dump(snapshot, tmp)
    Path(tmp.name).replace(folder / "studio-notion.json")


def load_snapshot(folder):
    path = folder / "studio-notion.json"
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else None


def refresh(folder):
    config = json.loads((folder / "studio-sources.json").read_text(encoding="utf8"))
    snapshot = collect(config, previous=load_snapshot(folder))
    write_snapshot(folder, snapshot)
    return snapshot


def main():
    if not token():
        raise SystemExit("Run python -m dashboard.studio.credential first.")
    snapshot = refresh(get_settings().data_dir)
    print(
        f"Imported {len(snapshot['items'])} records and {len(snapshot['docs'])} documents. "
        f"Unavailable or incomplete pages: {snapshot['partial']}."
    )


if __name__ == "__main__":
    main()
