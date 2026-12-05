"""Block-or-pass decisions for every key and mouse event. Pure Python, called from the hook thread.

Kept separate from the Win32 hook code so the rules can be unit-tested on any OS.

Safety rules baked in here:
- Hotkeys are detected before anything is blocked, and the kill switch clears blocking on the
  spot, in the hook thread, without waiting for the main loop.
- A watchdog: the main loop must refresh ``valid_until`` every tick. If it hangs or crashes,
  blocking lapses within about a second and your input goes back to normal.
- No stuck keys: a key-up is only swallowed if its key-down was swallowed. A key that was already
  held when an effect started is released normally.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from .keys import MODIFIER_OF, Hotkey

WATCHDOG_SECONDS = 1.0


@dataclass(frozen=True)
class BlockState:
    keys: frozenset[int] = frozenset()
    mouse: frozenset[str] = frozenset()
    enabled: bool = False          # game focused and not dry run
    valid_until: float = 0.0       # monotonic deadline; past it nothing is blocked


class InputFilter:
    def __init__(self, hotkeys: dict[str, Hotkey], on_hotkey: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic):
        self.hotkeys = hotkeys
        self.on_hotkey = on_hotkey
        self.clock = clock
        self.state = BlockState()          # replaced wholesale by the main thread (atomic)
        self._mods_down: set[int] = set()
        self._swallowed: set[int] = set()  # down was blocked → block its up too
        self._passed: set[int] = set()     # down reached the game → always let its up through

    # -- main-thread API -----------------------------------------------------------------------
    def publish(self, keys: frozenset[int], mouse: frozenset[str], enabled: bool) -> None:
        self.state = BlockState(keys, mouse, enabled, self.clock() + WATCHDOG_SECONDS)

    def clear(self) -> None:
        self.state = BlockState()

    # -- hook-thread API -----------------------------------------------------------------------
    def _active(self, s: BlockState) -> bool:
        return s.enabled and self.clock() <= s.valid_until

    def on_key(self, vk: int, down: bool, injected: bool = False) -> bool:
        """Return True to swallow the event."""
        if vk in MODIFIER_OF:
            (self._mods_down.add if down else self._mods_down.discard)(vk)

        if down and not injected and vk not in MODIFIER_OF:
            held = {MODIFIER_OF[v] for v in self._mods_down}
            for name, hk in self.hotkeys.items():
                if hk.matches(vk, held):
                    if name == "kill":
                        self.clear()                     # instant, before the main loop hears
                    self.on_hotkey(name)
                    self._swallowed.add(vk)              # keep our hotkeys away from the game
                    return True
        return self._decide(vk, down, self.state.keys)

    def on_mouse(self, button: str, down: bool | None) -> bool:
        """button: 'wheel' (down=None) or 'left' / 'right' / 'middle'. Return True to swallow."""
        s = self.state
        if button == "wheel":
            return "wheel" in s.mouse and self._active(s)
        token = {"left": -1, "right": -2, "middle": -3}[button]
        blocked = frozenset({token}) if button in s.mouse else frozenset()
        return self._decide(token, bool(down), blocked)

    def _decide(self, code: int, down: bool, blocked_codes: frozenset[int]) -> bool:
        s = self.state
        if not down:
            if code in self._swallowed:
                self._swallowed.discard(code)
                return True
            self._passed.discard(code)
            return False
        if code in blocked_codes and self._active(s):
            if code not in self._passed:     # repeats of a key held before the effect: block them,
                self._swallowed.add(code)    # but its eventual key-up still reaches the game
            return True
        self._swallowed.discard(code)
        self._passed.add(code)
        return False
