"""Shared static files for every stream tool's local server: theme, font, sounds, stage helper.

    from streamui.static import shared_file
    hit = shared_file(path)          # None if `path` isn't a shared asset
    if hit: body, content_type, cacheable = hit
"""

from __future__ import annotations

from pathlib import Path

WEB_DIR = Path(__file__).parent / "web"
FONT_DIR = WEB_DIR / "fonts"
FONT_PATH = FONT_DIR / "Anton-Regular.ttf"
FONT_TYPES = {".ttf": "font/ttf", ".woff2": "font/woff2"}
FILES = {
    "/theme.css": ("theme.css", "text/css; charset=utf-8"),
    "/flat.css": ("flat.css", "text/css; charset=utf-8"),
    "/sounds.js": ("sounds.js", "text/javascript; charset=utf-8"),
    "/stage.js": ("stage.js", "text/javascript; charset=utf-8"),
}


def shared_file(path: str) -> tuple[bytes, str, bool] | None:
    """Return (body, content type, cacheable) for a shared asset path, else None.

    Fonts are looked up by file name only, so `/fonts/../x` can't escape the font folder."""
    if path in FILES:
        name, ctype = FILES[path]
        return (WEB_DIR / name).read_bytes(), ctype, False
    if path.startswith("/fonts/"):
        font = FONT_DIR / Path(path).name
        if font.suffix in FONT_TYPES and font.is_file():
            return font.read_bytes(), FONT_TYPES[font.suffix], True
    return None
