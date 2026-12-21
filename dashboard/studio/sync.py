"""Serialise pulls and explicit planner edits. Never accept a Notion endpoint from the browser."""

import json
import threading
import time
from urllib.error import HTTPError
from uuid import UUID

from dashboard.studio.credential import token
from dashboard.studio.import_notion import load_snapshot, refresh, request, write_snapshot

STAGES = ("Idea", "Planning", "Writing", "Recording", "Editing", "Scheduled", "Cancelled")


class Conflict(Exception):
    pass


def update(folder, edit, fetch=request):
    if not isinstance(edit, dict) or set(edit) != {"id", "edited", "status", "title"}:
        raise ValueError
    if not all(isinstance(v, str) for v in edit.values()):
        raise ValueError
    title = edit["title"].strip()
    if not title or len(title) > 2000 or edit["status"] not in STAGES:
        raise ValueError
    config = json.loads((folder / "studio-sources.json").read_text(encoding="utf8"))
    snapshot = load_snapshot(folder)
    row = next((r for r in snapshot["items"] if r.get("id") == edit["id"]), None)
    if not row or row["archive"] or row["published"] or row["edited"] != edit["edited"]:
        raise Conflict
    path = f"pages/{UUID(row['id'])}"
    current = fetch(path)
    if (
        current["parent"].get("data_source_id") != str(UUID(config["source"]))
        or current["last_edited_time"] != edit["edited"]
        or current.get("in_trash")
        or current["properties"]["Published"]["checkbox"]
        or current["properties"]["Archive"]["checkbox"]
    ):
        raise Conflict
    props = {}
    if edit["status"] != row["status"]:
        props["Status"] = {"status": {"name": edit["status"]}}
    if title != row["title"]:
        props["Name"] = {"title": [{"type": "text", "text": {"content": title}}]}
    if props:
        result = fetch(path, {"properties": props}, "PATCH")
        row.update(title=title, status=edit["status"], edited=result["last_edited_time"])
        write_snapshot(folder, snapshot)
    return snapshot


class Sync:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        self.error = ""
        self.ready = False
        self.wake = threading.Event()

    def status(self):
        return dict(
            configured=bool(token()),
            ready=self.ready,
            error=self.error,
            busy=self.lock.locked(),
            stages=STAGES,
            topics=TOPICS,
        )

    def run(self):
        last = None
        deadline = 0
        while True:
            try:
                secret = token()
                if secret != last:
                    last = secret
                    self.ready = False
                    deadline = 0
                    self.error = ""
                if secret and (time.monotonic() >= deadline or self.wake.is_set()):
                    self.wake.clear()
                    deadline = time.monotonic() + 300
                    with self.lock:
                        refresh(self.folder)
                        self.ready = True
                        self.error = ""
            except HTTPError as exc:
                self.error = f"Notion returned {exc.code}. Check access or retry later."
                self.ready = False
            except Exception:
                self.error = "Sync failed. Check the network, source configuration and planner fields."
                self.ready = False
            self.wake.wait(15)
            if not last:
                self.wake.clear()


TOPICS = ("Ship Guide", "Tier List", "Funny Idea", "Highlights", "Challenge", "Stream")


class DuplicateIdea(Exception):
    pass


def create_idea(folder, payload, fetch=request):
    """Called under the sync lock. Only create unpublished video ideas in the configured planner."""
    if not isinstance(payload, dict) or set(payload) != {"title", "notes", "topic"}:
        raise ValueError
    if not all(isinstance(value, str) for value in payload.values()):
        raise ValueError
    title = payload["title"].strip()
    notes = payload["notes"].strip()
    topic = payload["topic"]
    if not title or len(title) > 2000 or len(notes) > 2000 or (topic and topic not in TOPICS):
        raise ValueError
    config = json.loads((folder / "studio-sources.json").read_text(encoding="utf8"))
    source = str(UUID(config["source"]))
    snapshot = load_snapshot(folder)
    if not snapshot:
        raise Conflict
    key = " ".join(title.casefold().split())
    for item in snapshot["items"]:
        if " ".join(item["title"].casefold().split()) == key:
            raise DuplicateIdea(item["url"])
    # Catch exact matches created in Notion since the last pull, including archived projects.
    matches = fetch(
        f"data_sources/{source}/query",
        {"filter": {"property": "Name", "title": {"equals": title}}, "page_size": 1},
    )["results"]
    if matches:
        raise DuplicateIdea(matches[0]["url"])

    def text(value):
        return [{"type": "text", "text": {"content": value}}]

    properties = {
        "Name": {"title": text(title)},
        "Status": {"status": {"name": "Idea"}},
        "Type": {"multi_select": [{"name": "Video"}]},
        "Archive": {"checkbox": False},
        "Published": {"checkbox": False},
    }
    if topic:
        properties["Topic"] = {"multi_select": [{"name": topic}]}
    page = {"parent": {"type": "data_source_id", "data_source_id": source}, "properties": properties}
    if notes:
        page["children"] = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": text(notes)}}]
    result = fetch("pages", page, "POST")
    snapshot["items"].insert(
        0,
        dict(
            id=str(UUID(result["id"])),
            url=result["url"],
            title=title,
            status="Idea",
            tags=[topic, "Video"] if topic else ["Video"],
            date=None,
            body=notes,
            published=False,
            archive=False,
            link=None,
            edited=result["last_edited_time"],
        ),
    )
    write_snapshot(folder, snapshot)
    return result["url"]
