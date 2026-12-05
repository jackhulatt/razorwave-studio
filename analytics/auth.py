"""OAuth for the YouTube Data and Analytics APIs.

Run `python -m analytics auth` once on a machine with a browser. It writes
secrets/token.json, which holds a refresh token. Copy that file to the VPS;
the pipeline refreshes access tokens from it without a browser.
"""

from __future__ import annotations

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .config import SCOPES, Settings


def run_auth_flow(settings: Settings) -> Credentials:
    if not settings.client_secret_path.exists():
        raise SystemExit(
            f"Missing {settings.client_secret_path}. Download the OAuth client JSON "
            "(Desktop app) from Google Cloud Console and save it there. See README."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(settings.client_secret_path), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    settings.token_path.write_text(creds.to_json())
    return creds


def load_credentials(settings: Settings) -> Credentials:
    if not settings.token_path.exists():
        raise SystemExit(
            f"Missing {settings.token_path}. Run `python -m analytics auth` first."
        )
    creds = Credentials.from_authorized_user_file(str(settings.token_path), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            settings.token_path.write_text(creds.to_json())
        else:
            raise SystemExit("Token is invalid and cannot be refreshed. Re-run `auth`.")
    return creds


def build_clients(settings: Settings):
    """Return (youtube_data_client, youtube_analytics_client)."""
    creds = load_credentials(settings)
    data = build("youtube", "v3", credentials=creds, cache_discovery=False)
    analytics = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    return data, analytics
