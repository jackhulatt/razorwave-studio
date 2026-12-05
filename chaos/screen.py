"""Screen covers (tkinter + Win32 click-through) and the calibration tool. Windows only.

One borderless, always-on-top, click-through window per region. They never take focus, so the
game keeps keyboard and mouse. Needs WoWS in borderless windowed mode: exclusive fullscreen
draws over everything.

In dry run the covers become red outlines labelled with the effect, so you can check placement
without losing the view.
"""

from __future__ import annotations

import time
import tkinter as tk

from . import win32
from .config import Box

KEY = "#ff00fe"          # transparent colour key for dry-run outlines


class MaskWindow:
    def __init__(self, root: tk.Tk, name: str, box: Box):
        self.name, self.box = name, box
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-transparentcolor", KEY)       # makes it a layered window first
        x, y, w, h = box
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        self.canvas = tk.Canvas(self.top, width=w, height=h, highlightthickness=0, bg="black")
        self.canvas.pack(fill="both", expand=True)
        self.top.update_idletasks()
        self.hwnd = win32.toplevel_hwnd(self.top)
        win32.make_click_through(self.hwnd)
        win32.hide(self.hwnd)
        self.mode: str | None = None                          # None (hidden) / "solid" / "outline"
        self.shown_at = 0.0

    def set(self, mode: str | None, label: str = "") -> None:
        now = time.monotonic()
        if mode == self.mode and (mode is None or now - self.shown_at < 1.0):
            return                                            # re-assert topmost once a second
        x, y, w, h = self.box
        if mode is None:
            win32.hide(self.hwnd)
        else:
            if mode != self.mode:
                self.canvas.delete("all")
                if mode == "solid":
                    self.canvas.configure(bg="black")
                else:
                    self.canvas.configure(bg=KEY)
                    self.canvas.create_rectangle(2, 2, w - 3, h - 3, outline="#ff3355", width=3)
                    self.canvas.create_text(10, 10, anchor="nw", fill="#ff3355",
                                            font=("Consolas", 12, "bold"), text=f"DRY RUN · {label}")
            win32.show_no_activate(self.hwnd, x, y, w, h)
            self.shown_at = now
        self.mode = mode

    def destroy(self) -> None:
        try:
            self.top.destroy()
        except tk.TclError:
            pass


class MaskManager:
    def __init__(self, root: tk.Tk, regions: dict[str, Box]):
        self.windows = {name: MaskWindow(root, name, box) for name, box in regions.items()}

    def apply(self, visible: dict[str, str], outline: bool, focused: bool) -> None:
        """visible: region → label. Everything hides when the game isn't focused."""
        for name, win in self.windows.items():
            if focused and name in visible:
                win.set("outline" if outline else "solid", visible[name])
            else:
                win.set(None)

    def hide_all(self) -> None:
        for win in self.windows.values():
            win.set(None)

    def destroy(self) -> None:
        for win in self.windows.values():
            win.destroy()


def calibrate(region: str) -> Box | None:
    """Full-screen, see-through picker on the primary monitor: drag a box, Enter saves, Esc cancels."""
    win32.set_dpi_aware()
    sw, sh = win32.primary_screen_size()
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{sw}x{sh}+0+0")
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.35)
    canvas = tk.Canvas(root, bg="#101820", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    canvas.create_text(sw // 2, 40, fill="white", font=("Consolas", 20, "bold"),
                       text=f"Calibrating '{region}': drag a box · Enter = save · Esc = cancel")
    state: dict = {"start": None, "rect": None, "box": None}

    def press(e):
        state["start"] = (e.x, e.y)
        if state["rect"]:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="#00e5ff", width=3,
                                                fill="#00e5ff", stipple="gray25")

    def drag(e):
        if state["start"]:
            x0, y0 = state["start"]
            canvas.coords(state["rect"], x0, y0, e.x, e.y)
            x, y = min(x0, e.x), min(y0, e.y)
            state["box"] = (x, y, abs(e.x - x0), abs(e.y - y0))

    def finish(_e=None):
        root.destroy()

    def cancel(_e=None):
        state["box"] = None
        root.destroy()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    root.bind("<Return>", finish)
    root.bind("<Escape>", cancel)
    root.focus_force()
    root.mainloop()
    box = state["box"]
    return box if box and box[2] > 4 and box[3] > 4 else None
