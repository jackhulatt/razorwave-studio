"""Read-only channel lookups. Never pass credentials or HTTP responses to the feed."""

import os
import time

import requests


def sample(stream_id, title, viewers, description=""):
    def clean(text):
        return "".join(c if c.isprintable() else " " for c in text).strip()[:160]

    return dict(
        stream_id=stream_id,
        title=clean(title),
        viewers=int(viewers) if viewers is not None else None,
        description=clean(description),
    )


class YouTube:
    def __init__(self):
        self.session = None

    def get(self, resource, **params):
        if self.session is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2.credentials import Credentials

            from analytics.config import SCOPES, get_settings

            token = get_settings().token_path
            if not token.is_file():
                raise FileNotFoundError
            # Refresh in memory, leaving the pipeline's token file alone.
            self.session = AuthorizedSession(
                Credentials.from_authorized_user_file(str(token), SCOPES), refresh_timeout=8
            )
        response = self.session.get(
            "https://youtube.googleapis.com/youtube/v3/" + resource, params=params, timeout=8
        )
        response.raise_for_status()
        return response.json()

    def __call__(self, pinned):
        if not pinned:
            active = self.get(
                "liveBroadcasts",
                part="id",
                broadcastStatus="active",
                broadcastType="all",
                fields="items(id),nextPageToken",
            )
            rows = active.get("items", [])
            if not rows:
                return None
            if len(rows) != 1 or active.get("nextPageToken"):
                raise LookupError("Multiple broadcasts")
            pinned = rows[0]["id"]
        # liveBroadcasts.statistics can return a misleading zero for a hidden count.
        videos = self.get(
            "videos",
            part="snippet,liveStreamingDetails",
            id=pinned,
            fields="items(id,snippet(title,description,liveBroadcastContent),"
            "liveStreamingDetails(concurrentViewers))",
        )
        for video in videos.get("items", []):
            info = video["snippet"]
            if video["id"] == pinned and info["liveBroadcastContent"] == "live":
                return sample(
                    pinned,
                    info["title"],
                    video.get("liveStreamingDetails", {}).get("concurrentViewers"),
                    info.get("description", ""),
                )
        return None


class Twitch:
    def __init__(self):
        self.expires = 0
        self.token = None

    def __call__(self, pinned):
        client, secret, login = (os.getenv("TWITCH_" + k) for k in ("CLIENT_ID", "CLIENT_SECRET", "LOGIN"))
        if not all((client, secret, login)):
            raise FileNotFoundError
        if time.monotonic() >= self.expires:
            auth = requests.post(
                "https://id.twitch.tv/oauth2/token",
                timeout=8,
                data=dict(client_id=client, client_secret=secret, grant_type="client_credentials"),
            )
            auth.raise_for_status()
            body = auth.json()
            self.token = body["access_token"]
            self.expires = time.monotonic() + body["expires_in"] - 60
        response = requests.get(
            "https://api.twitch.tv/helix/streams",
            params={"user_login": login},
            headers={"Client-Id": client, "Authorization": "Bearer " + self.token},
            timeout=8,
        )
        if response.status_code == 401:
            self.expires = 0
        response.raise_for_status()
        for stream in response.json()["data"]:
            if stream["user_login"].casefold() == login.casefold() and (not pinned or pinned == stream["id"]):
                return sample(stream["id"], stream["title"], stream.get("viewer_count"))
        return None
