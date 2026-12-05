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

    def set(self, visible: bool, outline: bool = False, style: str = "solid", label: str = "",
            caption: str = "") -> None:
        now = time.monotonic()
        if not visible:
            if self.visible:
                win32.hide(self.hwnd)
                self.visible = False
            return
        want = (outline, style, label, caption)
        if want != self.drawn:
            self.canvas.delete("all")
            _, _, w, h = self.box
            if outline:
                self.canvas.configure(bg=KEY)
                self.canvas.create_rectangle(2, 2, w - 3, h - 3, outline="#ff3355", width=3)
                self.canvas.create_text(10, 10, anchor="nw", fill="#ff3355",
                                        font=("Consolas", -16, "bold"), text=f"DRY RUN · {label} · {style}")
            else:
                DRAW.get(style, draw_panel)(self.canvas, w, h, label=label, caption=caption)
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

    def apply(self, visible: dict[str, tuple[str, str, str]], outline: bool, focused: bool) -> None:
        """visible: region → (effect name, style, caption). ``focused`` False hides everything."""
        for name, win in self.windows.items():
            if focused and name in visible:
                label, style, caption = visible[name]
                win.set(True, outline, style, label, caption)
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

FONT = "Impact"                  # replaced by the bundled Anton once Tk has loaded it (see use_brand_font)
NAVY_TOP, NAVY_BOTTOM = (0x15, 0x16, 0x4a), (0x0b, 0x0c, 0x26)
SUNSET = [(0xff, 0x2f, 0xa0), (0xff, 0x5f, 0x6d), (0xff, 0xb3, 0x47)]
MUTED = "#b9bde8"


def use_brand_font(root: tk.Tk) -> None:
    """Use Anton (bundled, loaded privately on Windows) for cover text when Tk can see it."""
    global FONT
    from pathlib import Path
    from tkinter import font as tkfont
    win32.load_private_font(str(Path(__file__).parent / "web" / "fonts" / "Anton-Regular.ttf"))
    if "Anton" in tkfont.families(root):
        FONT = "Anton"


def _hex(rgb) -> str:
    r, g, b = (int(v) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(a, b, t: float):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _fit(text: str, max_w: float, size: int, family: str | None = None, min_size: int = 10) -> int:
    from tkinter import font as tkfont
    family = family or FONT
    while size > min_size and tkfont.Font(family=family, size=-size).measure(text) > max_w:
        size -= 2
    return size


def _outlined(c: tk.Canvas, x: float, y: float, text: str, size: int, fill: str = "white", **kw) -> None:
    for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-3, -3), (3, 3), (-3, 3), (3, -3), (6, 6)):
        c.create_text(x + dx, y + dy, text=text, fill="black", font=(FONT, -size), **kw)   # negative = pixels
    c.create_text(x, y, text=text, fill=fill, font=(FONT, -size), **kw)


def _sunset_strip(c: tk.Canvas, x0: float, y0: float, x1: float, h: float) -> None:
    steps = 48
    for i in range(steps):
        t = i / (steps - 1)
        col = _mix(SUNSET[0], SUNSET[1], t * 2) if t < .5 else _mix(SUNSET[1], SUNSET[2], (t - .5) * 2)
        c.create_rectangle(x0 + (x1 - x0) * i / steps, y0, x0 + (x1 - x0) * (i + 1) / steps + 1, y0 + h,
                           fill=_hex(col), outline="")


def _grid(c: tk.Canvas, w: float, h: float, top: float) -> None:
    """Faint synthwave floor grid (the channel banner's wireframe) from ``top`` to the bottom."""
    vx = w / 2
    for i in range(-12, 13):                                   # lines converging on the horizon
        c.create_line(vx + i * w * 0.02, top, vx + i * w * 0.16, h, fill="#2a2366", width=1)
    y, gap = top, max(3.0, (h - top) * 0.04)
    while y < h:                                               # rungs, further apart nearer the viewer
        c.create_line(0, y, w, y, fill="#3a1f5c", width=1)
        y += gap
        gap *= 1.35


def draw_black(c: tk.Canvas, w: int, h: int, **_) -> None:
    c.configure(bg="black")


def draw_panel(c: tk.Canvas, w: int, h: int, label: str = "", caption: str = "", **_) -> None:
    """A cover in the overlay's style: navy, scanlines, sunset edge, faint grid, one dry line."""
    bands = 32
    for i in range(bands):
        c.create_rectangle(0, h * i / bands, w, h * (i + 1) / bands + 1,
                           fill=_hex(_mix(NAVY_TOP, NAVY_BOTTOM, i / (bands - 1))), outline="")
    _grid(c, w, h, h * 0.70)
    for y in range(0, h, 4):                                   # scanlines
        c.create_line(0, y, w, y, fill="#1a1b50")
    strip = max(4, int(min(w, h) * 0.035))
    _sunset_strip(c, 0, 0, w, strip)
    c.create_rectangle(1, 1, w - 2, h - 2, outline="black", width=3)
    if label:
        size = max(11, min(int(h * 0.09), 22))
        c.create_text(max(10, w * 0.04), strip + size * 0.9, anchor="w", text=label, fill=MUTED,
                      font=(FONT, -size))
    if caption:
        biggest = int(min(h * 0.22, w * 0.11, c.winfo_screenheight() * 0.05))   # subtle on big covers
        size = _fit(caption, w * 0.84, biggest, min_size=12)
        c.create_text(w / 2 + 3, h * 0.52 + 3, text=caption, fill="black", font=(FONT, -size))
        c.create_text(w / 2, h * 0.52, text=caption, fill="white", font=(FONT, -size))


def draw_tunnel(c: tk.Canvas, w: int, h: int, caption: str = "", **_) -> None:
    c.configure(bg="black")
    rx, ry = w * 0.24, h * 0.30
    c.create_oval(w / 2 - rx, h / 2 - ry, w / 2 + rx, h / 2 + ry, fill=KEY, outline=KEY)
    if caption:
        c.create_text(w / 2, h * 0.9, text=caption, fill=MUTED, font=(FONT, -max(14, int(h * 0.028))))


def draw_letterbox(c: tk.Canvas, w: int, h: int, caption: str = "", **_) -> None:
    c.configure(bg="black")
    c.create_rectangle(0, h * 0.24, w, h * 0.76, fill=KEY, outline=KEY)
    top, _, bottom = caption.partition("|")
    if top:
        spaced = "   ".join(top)
        c.create_text(w / 2, h * 0.12, text=spaced, fill=MUTED, font=(FONT, -max(12, int(h * 0.018))))
    if bottom:
        c.create_text(w / 2, h * 0.88, text=bottom, fill=MUTED, font=(FONT, -max(14, int(h * 0.026))))


def draw_standby(c: tk.Canvas, w: int, h: int, **_) -> None:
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


def draw_buffering(c: tk.Canvas, w: int, h: int, **_) -> None:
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


def draw_blink(c: tk.Canvas, w: int, h: int, **_) -> None:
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


def draw_splash(c: tk.Canvas, w: int, h: int, **_) -> None:
    """A wave straight over the camera."""
    blues = ["#0a3d62", "#0c4f7a", "#1565a0", "#1e7fc4", "#3a9ad9", "#5fb3ea"]
    for i, col in enumerate(blues):
        c.create_rectangle(0, h * i / len(blues), w, h * (i + 1) / len(blues), fill=col, outline="")

    rnd = random.Random(7)
    for _ in range(40):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(h * 0.01, h * 0.05)
        c.create_oval(x - r, y - r, x + r, y + r, outline="#d6f0ff", width=2)
    _outlined(c, w / 2, h * 0.48, "SPLASH!", int(h * 0.16))


DRAW = {"solid": draw_panel, "black": draw_black, "tunnel": draw_tunnel, "letterbox": draw_letterbox,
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
