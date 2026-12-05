"""Global hotkeys on Windows (RegisterHotKey: no admin needed, works while WoWS has focus).

    Ctrl+Alt+F5   spin (or reroll while a result is showing)
    Ctrl+Alt+F6   lock in the result

The chaos engine uses Ctrl+Alt+F7-F12, so these don't clash. Off Windows this does nothing.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
VK = {f"F{n}": 0x6F + n for n in range(1, 13)}
DEFAULT_HOTKEYS = {"spin": "F5", "lock": "F6"}


def describe(hotkeys: dict[str, str] = DEFAULT_HOTKEYS) -> str:
    return ", ".join(f"Ctrl+Alt+{key} {action}" for action, key in hotkeys.items())


class HotkeyThread(threading.Thread):
    def __init__(self, on_hotkey: Callable[[str], None], hotkeys: dict[str, str] = DEFAULT_HOTKEYS):
        super().__init__(name="selector-hotkeys", daemon=True)
        self.on_hotkey = on_hotkey
        self.hotkeys = hotkeys
        self.registered: list[str] = []
        self.failed: list[str] = []
        self._thread_id = None
        self._ready = threading.Event()

    def start_and_wait(self, timeout: float = 2.0) -> None:
        self.start()
        self._ready.wait(timeout)

    def run(self) -> None:
        if sys.platform != "win32":
            self._ready.set()
            return
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        actions = list(self.hotkeys.items())
        for i, (_action, key) in enumerate(actions, start=1):
            if user32.RegisterHotKey(None, i, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK[key]):
                self.registered.append(f"Ctrl+Alt+{key}")
            else:
                self.failed.append(f"Ctrl+Alt+{key}")      # another program already owns it
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and 1 <= msg.wParam <= len(actions):
                    try:
                        self.on_hotkey(actions[msg.wParam - 1][0])
                    except Exception:                       # a bad press must never kill the thread
                        log.exception("Hotkey handler failed")
        finally:
            for i in range(1, len(actions) + 1):
                user32.UnregisterHotKey(None, i)

    def stop(self) -> None:
        if sys.platform == "win32" and self._thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
