"""The games Jack streams, and what the live app may do in each (docs/build/14-world-of-tanks.md).

"Title" is World of Warships or World of Tanks; "game" already means a play session (live/session.py).
Shared code asks the title instead of assuming Warships. Each title has its own session, OBS scenes and
words; the layout, look, chat and battle loop are the same.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Title:
    id: str
    name: str                    # on the dashboard's switch
    words: dict[str, str]        # what the dashboard and the overlay call things
    scene_prefix: str = ""       # its scenes in settings["obs"]: <prefix>battle_scene / <prefix>between_scene
    id_suffix: str = ""          # on its game ids: marks its sessions in History and in the analytics events
    programs: tuple[str, ...] = ()   # its game, as Windows lists it (lower case): open means Jack plays it
    # what works in this title so far
    auto_battles: bool = False   # battles start and end by themselves
    spin: bool = False           # the selector
    chaos: bool = False
    late_results: bool = False   # leave a battle early and its result comes when the battle is over

    def scene_key(self, role: str) -> str:
        return f"{self.scene_prefix}{role}_scene"


TITLES = {t.id: t for t in (
    Title("wows", "Warships",
          {"vehicle": "ship", "vehicles": "ships", "port": "port", "lost": "sunk"},
          programs=("worldofwarships64.exe", "worldofwarships32.exe", "worldofwarships.exe"),
          auto_battles=True, spin=True, chaos=True),
    Title("wot", "Tanks",
          {"vehicle": "tank", "vehicles": "tanks", "port": "garage", "lost": "destroyed"},
          scene_prefix="wot_", id_suffix="-wot", programs=("worldoftanks.exe",),
          auto_battles=True, spin=True, late_results=True),
)}
DEFAULT_TITLE = "wows"           # and what sessions saved before the switch belong to
ROLES = ("battle", "between")
SCENE_KEYS = tuple(t.scene_key(role) for t in TITLES.values() for role in ROLES)


def scene_roles(obs: dict) -> dict[str, tuple[str | None, str]]:
    """Scene name → (title id, role) for the scenes Jack picked. A scene used by both titles says
    nothing about which one he's playing, so its title is None."""
    out: dict[str, tuple[str | None, str]] = {}
    for title in TITLES.values():
        for role in ROLES:
            name = obs.get(title.scene_key(role))
            if not name:
                continue
            seen = out.get(name)
            out[name] = (title.id if seen is None or seen[0] == title.id else None,
                         role if seen is None else seen[1])
    return out


def scene_for(obs: dict, title: Title, role: str) -> str:
    """The title's scene, or the Warships one until Jack has picked it."""
    return obs.get(title.scene_key(role)) or obs.get(TITLES[DEFAULT_TITLE].scene_key(role)) or ""


def game_title(game: dict) -> str:
    """The title a saved game belongs to."""
    title = game.get("title")
    return title if title in TITLES else DEFAULT_TITLE
