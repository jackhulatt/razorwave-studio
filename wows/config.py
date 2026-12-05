"""Wargaming settings, read from environment variables (or a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

API_BASES = {
    "eu": "https://api.worldofwarships.eu/wows/",
    "na": "https://api.worldofwarships.com/wows/",
    "asia": "https://api.worldofwarships.asia/wows/",
}


@dataclass(frozen=True)
class WGSettings:
    application_id: str
    region: str
    nickname: str

    @property
    def base_url(self) -> str:
        return API_BASES[self.region]


def get_wg_settings() -> WGSettings:
    # WG_APPLICATION_ID is the documented name; WG_API_KEY is accepted because that's what .env uses.
    app_id = os.getenv("WG_APPLICATION_ID") or os.getenv("WG_API_KEY") or ""
    region = os.getenv("WG_REGION", "eu").lower()
    if region not in API_BASES:
        raise ValueError(f"WG_REGION must be one of {sorted(API_BASES)}, not {region!r}")
    return WGSettings(application_id=app_id.strip(), region=region,
                      nickname=os.getenv("WG_NICKNAME", "Razorwave"))
