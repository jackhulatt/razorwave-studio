"""Game modes. Each is a small class implementing modes.base.Mode; the session runs them per battle."""

from __future__ import annotations

from .base import Mode
from .freeplay import FreePlay

MODE_CLASSES: dict[str, type[Mode]] = {FreePlay.id: FreePlay}

__all__ = ["MODE_CLASSES", "FreePlay", "Mode"]
