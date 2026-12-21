"""Tag each video with a content format and a game, using title rules.

Rules are checked top to bottom and the first match wins. Edit FORMAT_RULES
and GAME_RULES as new series start; then run `python -m analytics reclassify`.
"""

from __future__ import annotations

import re

# (format, regex on lower-cased title)
FORMAT_RULES: list[tuple[str, str]] = [
    ("idiots_guide", r"idiot'?s guide"),
    ("buyers_guide", r"buyer'?s guide|worth [\d,]+"),
    ("tier_list", r"tier list|best ships for|best .* in world of warships|best class"),
    ("crate_opening", r"crate|santa gift|container|opened \d+|opening \d+"),
    ("experiment", r"chatgpt|\bai\b|chat controls|wheel"),
]

GAME_RULES: list[tuple[str, str]] = [
    ("war_thunder", r"war ?thunder|gaijin|air simulator|\bcas\b"),
    ("tarkov", r"tarkov"),
    ("wows", r"world of warships|wows|warships|ranked|dockyard|ship"),
]

# Display order. Colours follow this order so a format keeps its colour everywhere.
FORMATS = [
    "idiots_guide", "tier_list", "crate_opening", "buyers_guide",
    "experiment", "stream", "short", "other",
]

FORMAT_LABELS = {
    "idiots_guide": "Idiot's Guide",
    "tier_list": "Tier list / ranked guide",
    "crate_opening": "Crate opening",
    "buyers_guide": "Buyer's guide",
    "experiment": "Experiment / gimmick",
    "stream": "Stream VOD",
    "short": "Short",
    "other": "Other",
}


def content_type(duration_s: int, was_live: bool, yt_type: str | None = None) -> str:
    """'short', 'live' or 'long'. Prefers YouTube's own label when we have it."""
    if yt_type:
        t = yt_type.upper()
        if t == "SHORTS":
            return "short"
        if t == "LIVE_STREAM":
            return "live"
        if t == "VIDEO_ON_DEMAND":
            return "long"
    if was_live:
        return "live"
    # Fallback heuristic: Shorts can be up to 3 minutes.
    return "short" if 0 < duration_s <= 180 else "long"


def video_format(title: str, ctype: str) -> str:
    if ctype == "short":
        return "short"
    t = title.lower().replace("’", "'")
    rules = FORMAT_RULES
    if ctype == "live":
        # Streams are "stream" unless they are an interactive gimmick worth comparing.
        rules = [r for r in FORMAT_RULES if r[0] == "experiment"]
    for fmt, pattern in rules:
        if re.search(pattern, t):
            return fmt
    return "stream" if ctype == "live" else "other"


def video_game(title: str, tags: str = "") -> str:
    t = f"{title} {tags}".lower()
    for game, pattern in GAME_RULES:
        if re.search(pattern, t):
            return game
    return "other"
