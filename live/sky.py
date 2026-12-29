"""Which sky is behind the ship and tank cards in Nightfall (docs/build/16-overlay-look.md): it goes from just
after sunset, through the night and the next day, back to sunset. The first lasts longer, for the intro and
setting up. live/web/look.css has their colours, in this order, and look.js their names."""

from __future__ import annotations

SKIES = 8
DUSK = 1                             # not streaming, or OBS can't say for how long
FIRST, EACH = 30, 15                 # minutes
CLEAR = 3.0                          # seconds the port must have been off screen: OBS may still be fading


def sky_at(streamed_ms: int | None) -> int:
    if streamed_ms is None:
        return DUSK
    minutes = streamed_ms / 60000
    return 0 if minutes < FIRST else (1 + int((minutes - FIRST) // EACH)) % SKIES
