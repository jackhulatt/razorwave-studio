"""Settings, read from environment variables (or a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

# YouTube Partner Programme thresholds. Check Studio's Earn tab for the official figure:
# YouTube counts only public long-form watch hours, so our number is an estimate.
YPP_SUBSCRIBERS = 1_000
YPP_WATCH_HOURS_365D = 4_000
YPP_SHORTS_VIEWS_90D = 10_000_000


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    secrets_dir: Path
    schedule_utc_hour: int
    refresh_days: int
    display_tz: str
    comeback_date: str | None = None   # YYYY-MM-DD; None = detect from the upload history

    @property
    def db_path(self) -> Path:
        return self.data_dir / "razorwave.duckdb"

    @property
    def copy_db_path(self) -> Path:
        return self.data_dir / "copy" / "razorwave.duckdb"

    @property
    def demo_db_path(self) -> Path:
        return self.data_dir / "demo.duckdb"

    @property
    def client_secret_path(self) -> Path:
        return self.secrets_dir / "client_secret.json"

    @property
    def token_path(self) -> Path:
        return self.secrets_dir / "token.json"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"


def get_settings() -> Settings:
    return Settings(
        data_dir=Path(os.getenv("RW_DATA_DIR", "./data")),
        secrets_dir=Path(os.getenv("RW_SECRETS_DIR", "./secrets")),
        schedule_utc_hour=int(os.getenv("RW_SCHEDULE_UTC_HOUR", "3")),
        refresh_days=int(os.getenv("RW_REFRESH_DAYS", "7")),
        display_tz=os.getenv("RW_DISPLAY_TZ", "Europe/London"),
        comeback_date=os.getenv("RW_COMEBACK_DATE") or None,
    )
