"""Screen covers (tkinter + Win32 click-through) and the calibration tool. Windows only.

One borderless, always-on-top, click-through window per region. They never take focus, so the
game keeps keyboard and mouse. Needs WoWS in borderless windowed mode: exclusive fullscreen
draws over everything.

In dry run the covers become red outlines labelled with the effect, so you can check placement
without losing the view.
"""

from __future__ import annotations

import math
import random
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
        self.drawn: tuple | None = None                       # (outline?, style, label) currently drawn
        self.visible = False
        self.shown_at = 0.0

    def set(self, visible: bool, outline: bool = False, style: str = "solid", label: str = "") -> None:
        now = time.monotonic()
        if not visible:
            if self.visible:
                win32.hide(self.hwnd)
                self.visible = False
            return
        want = (outline, style, label)
        if want != self.drawn:
            self.canvas.delete("all")
            _, _, w, h = self.box
            if outline:
                self.canvas.configure(bg=KEY)
                self.canvas.create_rectangle(2, 2, w - 3, h - 3, outline="#ff3355", width=3)
                self.canvas.create_text(10, 10, anchor="nw", fill="#ff3355",
                                        font=("Consolas", -16, "bold"), text=f"DRY RUN · {label} · {style}")
            else:
                DRAW.get(style, draw_black)(self.canvas, w, h)
            self.drawn = want
        if not self.visible or now - self.shown_at >= 1.0:   # re-assert topmost once a second
            x, y, w, h = self.box
            win32.show_no_activate(self.hwnd, x, y, w, h)
            self.visible, self.shown_at = True, now

    def destroy(self) -> None:
        try:
            self.top.destroy()
        except tk.TclError:
            pass


class MaskManager:
    def __init__(self, root: tk.Tk, regions: dict[str, Box]):
        self.windows = {name: MaskWindow(root, name, box) for name, box in regions.items()}

    def apply(self, visible: dict[str, tuple[str, str]], outline: bool, focused: bool) -> None:
        """visible: region → (effect name, style). Everything hides when the game isn't focused."""
        for name, win in self.windows.items():
            if focused and name in visible:
                label, style = visible[name]
                win.set(True, outline, style, label)
            else:
                win.set(False)

    def hide_all(self) -> None:
        for win in self.windows.values():
            win.set(False)

    def destroy(self) -> None:
        for win in self.windows.values():
            win.destroy()


# ---- cover drawings ---------------------------------------------------------------------------
# Keep these in step with web/masks.html, which draws the same thing for viewers.

FONT = "Impact"


def _outlined(c: tk.Canvas, x: float, y: float, text: str, size: int, fill: str = "white", **kw) -> None:
    for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-3, -3), (3, 3), (-3, 3), (3, -3), (6, 6)):
        c.create_text(x + dx, y + dy, text=text, fill="black", font=(FONT, -size), **kw)   # negative = pixels
    c.create_text(x, y, text=text, fill=fill, font=(FONT, -size), **kw)


def draw_black(c: tk.Canvas, w: int, h: int) -> None:
    c.configure(bg="black")


def draw_tunnel(c: tk.Canvas, w: int, h: int) -> None:
    c.configure(bg="black")
    rx, ry = w * 0.24, h * 0.30
    c.create_oval(w / 2 - rx, h / 2 - ry, w / 2 + rx, h / 2 + ry, fill=KEY, outline=KEY)


def draw_letterbox(c: tk.Canvas, w: int, h: int) -> None:
    c.configure(bg="black")
    c.create_rectangle(0, h * 0.24, w, h * 0.76, fill=KEY, outline=KEY)


def draw_standby(c: tk.Canvas, w: int, h: int) -> None:
    """Old TV test card: colour bars + PLEASE STAND BY."""
    c.configure(bg="#101010")
    bars = ["#c0c0c0", "#c0c000", "#00c0c0", "#00c000", "#c000c0", "#c00000", "#0000c0"]
    bw = w / len(bars)
    for i, col in enumerate(bars):
        c.create_rectangle(i * bw, 0, (i + 1) * bw, h * 0.67, fill=col, outline=col)
    for i, col in enumerate(reversed(bars)):
        shade = col if i % 2 else "#101010"
        c.create_rectangle(i * bw, h * 0.67, (i + 1) * bw, h * 0.75, fill=shade, outline="")
    c.create_rectangle(w * 0.22, h * 0.38, w * 0.78, h * 0.62, fill="black", outline="white", width=4)
    _outlined(c, w / 2, h * 0.47, "PLEASE STAND BY", int(h * 0.075))
    c.create_text(w / 2, h * 0.565, text="the captain has lost signal", fill="#bbbbbb",
                  font=("Consolas", -max(14, int(h * 0.024))))


def draw_buffering(c: tk.Canvas, w: int, h: int) -> None:
    """A spinner that never finishes, stuck at 99%."""
    c.configure(bg="#0b0c26")
    cx, cy, r = w / 2, h * 0.40, h * 0.09

    for i in range(12):
        a = math.tau * i / 12
        shade = 60 + i * 16
        col = f"#{shade:02x}{shade:02x}{min(255, shade + 30):02x}"
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        d = h * 0.014
        c.create_oval(x - d, y - d, x + d, y + d, fill=col, outline="")
    _outlined(c, cx, h * 0.58, "BUFFERING…", int(h * 0.07))
    bw = w * 0.36
    c.create_rectangle(cx - bw / 2, h * 0.66, cx + bw / 2, h * 0.685, outline="white", width=2)
    c.create_rectangle(cx - bw / 2 + 3, h * 0.66 + 3, cx - bw / 2 + bw * 0.99 - 3, h * 0.685 - 3,
                       fill="#2de2ff", outline="")
    c.create_text(cx, h * 0.72, text="loading captain's brain… 99%", fill="#b9bde8",
                  font=("Consolas", -max(14, int(h * 0.024))))


def draw_blink(c: tk.Canvas, w: int, h: int) -> None:
    """Two closed cartoon eyes. The captain blinked."""
    c.configure(bg="black")
    for cx in (w * 0.38, w * 0.62):
        ew, cy = w * 0.09, h * 0.45
        c.create_arc(cx - ew, cy - ew * 0.6, cx + ew, cy + ew * 0.6, start=200, extent=140,
                     style="arc", outline="white", width=max(4, int(h * 0.008)))
        for k in range(5):
            x = cx - ew * 0.7 + k * ew * 0.35
            c.create_line(x, cy + ew * 0.45, x + (k - 2) * ew * 0.08, cy + ew * 0.75, fill="white",
                          width=max(3, int(h * 0.005)))
    _outlined(c, w / 2, h * 0.70, "*blink*", int(h * 0.06))


def draw_splash(c: tk.Canvas, w: int, h: int) -> None:
    """A wave straight over the camera."""
    blues = ["#0a3d62", "#0c4f7a", "#1565a0", "#1e7fc4", "#3a9ad9", "#5fb3ea"]
    for i, col in enumerate(blues):
        c.create_rectangle(0, h * i / len(blues), w, h * (i + 1) / len(blues), fill=col, outline="")

    rnd = random.Random(7)
    for _ in range(40):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(h * 0.01, h * 0.05)
        c.create_oval(x - r, y - r, x + r, y + r, outline="#d6f0ff", width=2)
    _outlined(c, w / 2, h * 0.48, "SPLASH!", int(h * 0.16))


DRAW = {"solid": draw_black, "black": draw_black, "tunnel": draw_tunnel, "letterbox": draw_letterbox,
        "standby": draw_standby, "buffering": draw_buffering, "blink": draw_blink, "splash": draw_splash}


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
