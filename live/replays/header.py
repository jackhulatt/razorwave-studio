"""The header of a battle: `tempArenaInfo.json` while it runs, the first block of a finished
`.wowsreplay` afterwards (the two are the same JSON).

Only the fields the app uses come out of here. Other players' names and Jack's account id stay in
the file: they never reach the app, the log or the overlays.
"""

from __future__ import annotations

import json
import re
import struct
from functools import lru_cache
from pathlib import Path

REPLAY_MAGIC = 0x11343212
MAX_HEADER = 4 * 1024 * 1024          # a header is a few KB; anything bigger is not a header

# matchGroup in the header → the battle type Jack picks on the dashboard
BATTLE_TYPES = {
    "pvp": "Random", "ranked": "Ranked", "pve": "Co-op", "pve_premade": "Operations",
    "clan": "Clan", "event": "Event", "brawl": "Brawl", "training": "Training",
}
DEFAULT_TYPES = ("pvp", "ranked")


class HeaderError(ValueError):
    pass


def read_arena_info(path: Path) -> dict:
    """`tempArenaInfo.json` → the cleaned header. Raises HeaderError (also for a half-written file)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_HEADER + 1)
    except OSError as exc:
        raise HeaderError(f"couldn't read {path.name}: {exc.strerror or exc}") from None
    if len(raw) > MAX_HEADER:
        raise HeaderError(f"{path.name} is too big to be a battle header")
    return clean(_json(raw, path.name), path)


def read_replay_header(path: Path) -> dict:
    """A finished `.wowsreplay` → the cleaned header (the packets aren't read here)."""
    try:
        with open(path, "rb") as fh:
            start = fh.read(12)
            if len(start) < 12:
                raise HeaderError(f"{path.name} is too short to be a replay")
            magic, _blocks, size = struct.unpack("<III", start)
            if magic != REPLAY_MAGIC:
                raise HeaderError(f"{path.name} isn't a WoWS replay")
            if not 0 < size <= MAX_HEADER:
                raise HeaderError(f"{path.name} has a broken header")
            raw = fh.read(size)
    except OSError as exc:
        raise HeaderError(f"couldn't read {path.name}: {exc.strerror or exc}") from None
    if len(raw) < size:
        raise HeaderError(f"{path.name} is cut short")
    return clean(_json(raw, path.name), path)


def _json(raw: bytes, name: str) -> dict:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise HeaderError(f"{name} isn't readable JSON (still being written?)") from None
    if not isinstance(data, dict):
        raise HeaderError(f"{name} isn't a battle header")
    return data


def clean(h: dict, path: Path | None = None) -> dict:
    """The fields the app keeps. Never names or account ids."""
    vehicles = h.get("vehicles") or []
    me = next((v for v in vehicles if isinstance(v, dict) and v.get("relation") == 0), {})
    ship_id = me.get("shipId")
    vehicle = str(h.get("playerVehicle") or "")
    group = str(h.get("matchGroup") or "")
    out = {
        "ship_id": ship_id if isinstance(ship_id, int) else None,
        "ship_name": vehicle_name(vehicle),
        "vehicle": vehicle,
        "map": _battle_map(h, path),
        "match_group": group,
        "battle_type": BATTLE_TYPES.get(group, group.replace("_", " ").title() or "Unknown"),
        "game_type": str(h.get("gameType") or ""),
        "scenario": str(h.get("scenario") or ""),
        "started": str(h.get("dateTime") or ""),
        "version": str(h.get("clientVersionFromExe") or h.get("clientVersionFromXml") or "")
                   .replace(",", "."),
    }
    if not out["started"] or not (out["ship_id"] or vehicle):
        raise HeaderError("the header has no date or ship")
    return out


def key(header: dict) -> tuple:
    """One battle, whichever file it was read from."""
    return header["started"], header["ship_id"], header["vehicle"]


def vehicle_name(vehicle: str) -> str:
    """'PUSD510-Vampire-2' → 'Vampire 2'. A fallback: the selector's ship list has the real name."""
    _, _, rest = vehicle.partition("-")
    return rest.replace("-", " ").strip() or vehicle


SMALL_WORDS = {"to", "of", "the", "de", "and", "in", "on"}


def _battle_map(h: dict, path: Path | None) -> str:
    display = str(h.get("mapDisplayName") or "")
    internal = str(h.get("mapName") or "")
    if path:
        for folder in (path.parent, path.parent.parent):
            if folder.name.lower() == "replays":
                names = _english_maps(folder.parent / "bin")
                for value in (internal, display):
                    name = names.get(value.rsplit("/", 1)[-1].upper())
                    if name:
                        return name
                break
    return map_name(display or internal)


@lru_cache(maxsize=4)
def _english_maps(bin_dir: Path) -> dict[str, str]:
    """Load once per installation at startup or first replay. Patches require a restart."""
    try:
        builds = sorted((p for p in bin_dir.iterdir() if p.name.isdecimal()),
                        key=lambda p: int(p.name), reverse=True)
    except OSError:
        return {}
    for build in builds:
        try:
            names = _map_entries((build / "res/texts/en/LC_MESSAGES/global.mo").read_bytes())
        except (OSError, struct.error, UnicodeError, ValueError):
            continue
        if names:
            return names
    return {}


def _map_entries(data: bytes) -> dict[str, str]:
    # WoWS omits the charset metadata needed by gettext. Only decode UTF-8 map entries.
    magic, _, count, keys, values = struct.unpack_from("<5I", data)
    if magic != 0x950412DE or max(keys, values) + 8 * count > len(data):
        raise ValueError("Invalid MO tables")

    def entry(offset):
        length, start = struct.unpack_from("<II", data, offset)
        if start + length > len(data):
            raise ValueError("Invalid MO entry")
        return data[start:start + length]

    names = {}
    prefix = b"IDS_SPACES/"
    for i in range(0, count * 8, 8):
        key = entry(keys + i)
        if key.startswith(prefix) and not key.endswith(b"_DESCR"):
            names[key[len(prefix):].decode()] = entry(values + i).decode()
    return names


def map_name(raw: str) -> str:
    """'54_Faroe' → 'Faroe', '18_NE_ice_islands' → 'Ice Islands',
    'spaces/16_OC_bees_to_honey' → 'Bees to Honey', '57_RioDeJaneiro' → 'Rio de Janeiro'."""
    words = raw.rsplit("/", 1)[-1].split("_")
    while words and (words[0].isdigit() or re.fullmatch(r"[A-Z]{2}", words[0])):
        words = words[1:]
    words = [part for w in words for part in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", w) or [w]]
    out = [w.lower() if i and w.lower() in SMALL_WORDS else w.capitalize() for i, w in enumerate(words)]
    return " ".join(out) or raw
