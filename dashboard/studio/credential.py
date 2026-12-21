"""Store a private Notion connection token outside the checkout."""

import getpass
import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from analytics.config import get_settings

TOKEN = Path.home() / ".config" / "razorwave" / "studio-notion.token"


def token():
    if os.getenv("RW_NOTION_TOKEN"):
        return os.environ["RW_NOTION_TOKEN"].strip()
    return TOKEN.read_text(encoding="utf8").strip() if TOKEN.is_file() else ""


def api(path, body=None, method=None, secret=None):
    req = Request(
        "https://api.notion.com/v1/" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Authorization": "Bearer " + (secret or token()),
            "Content-Type": "application/json",
            "Notion-Version": "2026-03-11",
        },
    )
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def save(secret, path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        tmp.write(secret)
    Path(tmp.name).replace(path)


def main():
    config = get_settings().data_dir / "studio-sources.json"
    if not config.exists():
        raise SystemExit("Missing studio-sources.json. See docs/STUDIO.md.")
    if os.getenv("RW_NOTION_TOKEN"):
        raise SystemExit("RW_NOTION_TOKEN already overrides local credentials. Unset it first.")
    if not sys.stdin.isatty():
        raise SystemExit("Run this command in an interactive terminal.")
    source = UUID(json.loads(config.read_text(encoding="utf8"))["source"])
    secret = getpass.getpass("Paste the Razorwave Notion API token (hidden), then press Return: ").strip()
    if not secret or not secret.isascii() or any(c.isspace() for c in secret):
        raise SystemExit("Invalid token format. Nothing saved.")
    try:
        api(f"data_sources/{source}/query", {"page_size": 1}, secret=secret)
    except HTTPError as exc:
        raise SystemExit(
            f"Notion returned {exc.code}. Check the token and Content database access. Nothing saved."
        ) from None
    except (URLError, TimeoutError):
        raise SystemExit("Could not reach Notion. Nothing saved.") from None
    save(secret, TOKEN)
    print("Planner read access confirmed. Token saved privately. Studio checks for it within 15 seconds.")


if __name__ == "__main__":
    main()
