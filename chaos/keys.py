"""Key names → Windows virtual-key codes, and hotkey combos. Pure Python."""

from __future__ import annotations

from dataclasses import dataclass

# Modifiers: low-level hooks report the left/right variants, so each name covers all three codes.
MODIFIERS: dict[str, frozenset[int]] = {
    "shift": frozenset({0x10, 0xA0, 0xA1}),
    "ctrl": frozenset({0x11, 0xA2, 0xA3}),
    "alt": frozenset({0x12, 0xA4, 0xA5}),
    "win": frozenset({0x5B, 0x5C}),
}
MODIFIER_OF: dict[int, str] = {vk: name for name, vks in MODIFIERS.items() for vk in vks}

NAMED: dict[str, int] = {
    "space": 0x20, "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08,
    "capslock": 0x14, "pause": 0x13, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "+": 0xBB, "numplus": 0x6B, "numminus": 0x6D,
    "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC,
    ".": 0xBE, "/": 0xBF, "\\": 0xDC,
}
NAMED.update({f"f{i}": 0x6F + i for i in range(1, 25)})            # F1 = 0x70
NAMED.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
NAMED.update({str(d): ord(str(d)) for d in range(10)})
NAMED.update({f"num{d}": 0x60 + d for d in range(10)})


def key_vks(name: str) -> frozenset[int]:
    n = name.strip().lower()
    if n in MODIFIERS:
        return MODIFIERS[n]
    if n in NAMED:
        return frozenset({NAMED[n]})
    raise ValueError(f"unknown key name: {name!r}")


def parse_keys(names: list[str]) -> frozenset[int]:
    out: set[int] = set()
    for n in names:
        out |= key_vks(n)
    return frozenset(out)


@dataclass(frozen=True)
class Hotkey:
    text: str
    modifiers: frozenset[str]     # e.g. {"ctrl", "alt"}
    key: int                      # the non-modifier trigger key

    def all_vks(self) -> frozenset[int]:
        vks = {self.key}
        for m in self.modifiers:
            vks |= MODIFIERS[m]
        return frozenset(vks)

    def matches(self, vk: int, held_modifiers: set[str]) -> bool:
        return vk == self.key and held_modifiers == set(self.modifiers)


def parse_hotkey(combo: str) -> Hotkey:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    *mods, key = parts
    if key in MODIFIERS:
        raise ValueError(f"hotkey {combo!r} must end with a non-modifier key")
    for m in mods:
        if m not in MODIFIERS:
            raise ValueError(f"{m!r} in {combo!r} is not a modifier (ctrl/alt/shift/win)")
    return Hotkey(text=combo, modifiers=frozenset(mods), key=NAMED[key] if key in NAMED else _bad(combo))


def _bad(combo: str) -> int:
    raise ValueError(f"unknown key in hotkey {combo!r}")
