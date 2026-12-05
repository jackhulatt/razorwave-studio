"""YouTube Data API v3: channel details and the full video catalogue."""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from datetime import UTC, datetime

import pandas as pd

_DURATION_RE = re.compile(
    r"P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?"
)


def parse_iso_duration(value: str | None) -> int:
    """'PT1H2M3S' -> 3723 seconds. Returns 0 for missing or live placeholders."""
    if not value:
        return 0
    m = _DURATION_RE.fullmatch(value)
    if not m:
        return 0
    parts = {k: int(v) if v else 0 for k, v in m.groupdict().items()}
    return parts["days"] * 86400 + parts["hours"] * 3600 + parts["minutes"] * 60 + parts["seconds"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def is_short(video_id: str, timeout: float = 10.0) -> bool | None:
    """True if youtube.com/shorts/<id> serves a Short, False if it redirects to /watch.

    The APIs have no Shorts flag for a single video, but YouTube redirects the /shorts/
    URL of a normal video to /watch. Returns None when the check can't be made.
    """
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(f"https://www.youtube.com/shorts/{video_id}", method="HEAD",
                                 headers={"User-Agent": "Mozilla/5.0"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return False
        return None
    except (urllib.error.URLError, TimeoutError):
        return None


def fetch_channel(data_client) -> dict:
    resp = data_client.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        raise SystemExit("No channel found for this Google account.")
    ch = items[0]
    stats = ch.get("statistics", {})
    return {
        "channel_id": ch["id"],
        "title": ch["snippet"]["title"],
        "published_at": ch["snippet"]["publishedAt"],
        "uploads_playlist": ch["contentDetails"]["relatedPlaylists"]["uploads"],
        "subscriber_count": int(stats.get("subscriberCount", 0)),
        "view_count": int(stats.get("viewCount", 0)),
        "video_count": int(stats.get("videoCount", 0)),
    }


def fetch_video_ids(data_client, uploads_playlist: str) -> list[str]:
    ids: list[str] = []
    page_token = None
    while True:
        resp = (
            data_client.playlistItems()
            .list(part="contentDetails", playlistId=uploads_playlist, maxResults=50,
                  pageToken=page_token)
            .execute()
        )
        ids += [it["contentDetails"]["videoId"] for it in resp.get("items", [])]
        page_token = resp.get("nextPageToken")
        if not page_token:
            return ids


def fetch_videos(data_client, video_ids: list[str]) -> pd.DataFrame:
    rows = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = (
            data_client.videos()
            .list(part="snippet,contentDetails,statistics,liveStreamingDetails,status",
                  id=",".join(batch))
            .execute()
        )
        for v in resp.get("items", []):
            sn, st = v["snippet"], v.get("statistics", {})
            live = v.get("liveStreamingDetails")
            rows.append(
                {
                    "video_id": v["id"],
                    "title": sn["title"],
                    "description": sn.get("description", ""),
                    "published_at": pd.Timestamp(sn["publishedAt"]).tz_convert(None),
                    "duration_s": parse_iso_duration(v["contentDetails"].get("duration")),
                    "was_live": live is not None,
                    "privacy": v.get("status", {}).get("privacyStatus"),
                    "tags": "|".join(sn.get("tags", [])),
                    "view_count": int(st.get("viewCount", 0)),
                    "like_count": int(st.get("likeCount", 0)),
                    "comment_count": int(st.get("commentCount", 0)),
                    "fetched_at": datetime.now(UTC).replace(tzinfo=None),
                }
            )
    return pd.DataFrame(rows)
