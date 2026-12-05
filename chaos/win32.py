"""Thin Win32 layer (ctypes, no extra dependencies): low-level input hooks, focus, admin, screen.

Why low-level hooks (WH_KEYBOARD_LL / WH_MOUSE_LL):
- They run in this process and see input before any window, including raw input, so returning
  1 swallows the key or wheel tick for the game. Nothing is ever sent to the game.
- No driver, no DLL injection, nothing touches the WoWS process.
- Fail-open: if this process dies or stalls, Windows removes or times out the hook and input is
  normal again. The InputFilter watchdog adds a one-second fail-safe on top.

Only imported on Windows; the decision logic lives in ``inputs.py`` so it's tested everywhere.
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from .inputs import InputFilter

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
ULONG_PTR = wintypes.WPARAM

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
HC_ACTION = 0
WM_QUIT = 0x0012
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_MOUSEMOVE, WM_MOUSEWHEEL = 0x0200, 0x020A
MOUSE_BUTTONS = {
    0x0201: ("left", True), 0x0202: ("left", False),
    0x0204: ("right", True), 0x0205: ("right", False),
    0x0207: ("middle", True), 0x0208: ("middle", False),
}
LLKHF_INJECTED = 0x10

GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x8, 0x20, 0x80
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = -1
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


# ---- process / screen -----------------------------------------------------------------------

def set_dpi_aware() -> None:
    """Use physical pixels everywhere, so screen covers line up on scaled (125%/150%) displays."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)     # per-monitor aware
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def primary_screen_size() -> tuple[int, int]:
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


_name_cache: dict[int, str] = {}


def foreground_process() -> str:
    """Lower-case exe name of the focused window's process ('' if unknown)."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value in _name_cache:
        return _name_cache[pid.value]
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        name = buf.value.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(handle)
    if len(_name_cache) > 256:
        _name_cache.clear()
    _name_cache[pid.value] = name
    return name


def load_private_font(path: str) -> bool:
    """Make a .ttf usable by this process only (no install, gone when the app exits)."""
    try:
        return ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0) > 0   # FR_PRIVATE
    except Exception:
        return False


# ---- click-through overlay windows --------------------------------------------------------

def make_click_through(hwnd: int) -> None:
    """Never takes focus, never receives clicks, stays out of Alt+Tab. Call after Tk's layered setup."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def show_no_activate(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    user32.SetWindowPos(hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)


def hide(hwnd: int) -> None:
    user32.ShowWindow(hwnd, SW_HIDE)


GA_ROOT = 2


def toplevel_hwnd(tk_widget) -> int:
    """The real top-level window behind a Tk Toplevel (Tk nests its widgets in a wrapper window).
    Click-through styles must go on this one, or clicks on a cover would steal focus from the game."""
    return user32.GetAncestor(tk_widget.winfo_id(), GA_ROOT)


# ---- hooks ------------------------------------------------------------------------------------

class HookThread(threading.Thread):
    """Installs both low-level hooks on a dedicated thread with its own message loop."""

    def __init__(self, filt: InputFilter):
        super().__init__(name="chaos-hooks", daemon=True)
        self.filt = filt
        self.thread_id = 0
        self.ready = threading.Event()
        self.error: str | None = None
        # keep references, or the GC frees the callbacks while Windows still calls them
        self._kb_proc = HOOKPROC(self._keyboard)
        self._ms_proc = HOOKPROC(self._mouse)

    def _keyboard(self, n_code, w_param, l_param):
        if n_code == HC_ACTION:
            try:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if self.filt.on_key(kb.vkCode, down, bool(kb.flags & LLKHF_INJECTED)):
                    return 1
            except Exception:
                pass                                  # fail open
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _mouse(self, n_code, w_param, l_param):
        if n_code == HC_ACTION and w_param != WM_MOUSEMOVE:
            try:
                if w_param == WM_MOUSEWHEEL:
                    if self.filt.on_mouse("wheel", None):
                        return 1
                elif w_param in MOUSE_BUTTONS:
                    button, down = MOUSE_BUTTONS[w_param]
                    if self.filt.on_mouse(button, down):
                        return 1
            except Exception:
                pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def run(self) -> None:
        self.thread_id = kernel32.GetCurrentThreadId()
        module = kernel32.GetModuleHandleW(None)
        kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, module, 0)
        ms = user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_proc, module, 0)
        if not kb or not ms:
            self.error = f"SetWindowsHookExW failed (error {ctypes.get_last_error()})"
            for h in (kb, ms):
                if h:
                    user32.UnhookWindowsHookEx(h)
            self.ready.set()
            return
        self.ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(kb)
            user32.UnhookWindowsHookEx(ms)

    def stop(self) -> None:
        self.filt.clear()
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
        self.join(timeout=2)
