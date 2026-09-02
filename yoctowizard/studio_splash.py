"""Launch splash shown before the Rocket Linux studio window."""

from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

DATA = Path(__file__).resolve().parent / "data"
SPLASH_PNG = DATA / "rocket-studio-splash.png"
ICON_PNG = DATA / "rocket-studio-icon.png"

NAVY = "#0b1220"
GOLD = "#e0b13a"
TEXT = "#f4f7fb"
MUTED = "#c5d0e0"


def load_photo(path: Path, *, subsample: int = 1) -> tk.PhotoImage | None:
    if not path.is_file():
        return None
    try:
        image = tk.PhotoImage(file=str(path))
    except tk.TclError:
        return None
    if subsample > 1:
        image = image.subsample(subsample, subsample)
    return image


def load_icon() -> tk.PhotoImage | None:
    return load_photo(ICON_PNG, subsample=16)


class SplashScreen(tk.Toplevel):
    """Borderless launch screen with artwork, title, and status."""

    def __init__(self, master: tk.Tk) -> None:
        super().__init__(master)
        self.overrideredirect(True)
        self.configure(bg=NAVY)
        self.attributes("-topmost", True)
        self._photos: list[tk.PhotoImage] = []
        self._shown_at = time.monotonic()
        self._build()
        self._center()
        self.bind("<Escape>", lambda _e: None)
        self.focus_force()

    def _build(self) -> None:
        art = load_photo(SPLASH_PNG, subsample=2)
        width, height = (768, 512)
        if art is not None:
            width, height = art.width(), art.height()
            self._photos.append(art)
        self.canvas = tk.Canvas(
            self,
            width=width,
            height=height,
            highlightthickness=0,
            bd=0,
            bg=NAVY,
        )
        self.canvas.pack()
        if art is not None:
            self.canvas.create_image(0, 0, image=art, anchor="nw")
        else:
            _paint_fallback(self.canvas, width, height)
        self.canvas.create_rectangle(
            0, height - 118, width, height, fill=NAVY, outline="", stipple="gray50"
        )
        self.canvas.create_rectangle(0, height - 118, width, height, fill=NAVY, outline="")
        self.canvas.create_text(
            36,
            height - 88,
            anchor="w",
            text="ROCKET LINUX",
            fill=GOLD,
            font=("Segoe UI", 22, "bold"),
        )
        self.canvas.create_text(
            36,
            height - 58,
            anchor="w",
            text="Studio",
            fill=TEXT,
            font=("Segoe UI", 13),
        )
        self.status = self.canvas.create_text(
            36,
            height - 28,
            anchor="w",
            text="Starting…",
            fill=MUTED,
            font=("Segoe UI", 10),
        )
        style = ttk.Style(self)
        style.configure(
            "Splash.Horizontal.TProgressbar",
            troughcolor="#1a2436",
            background=GOLD,
            bordercolor=NAVY,
            lightcolor=GOLD,
            darkcolor=GOLD,
        )
        self.bar = ttk.Progressbar(
            self,
            style="Splash.Horizontal.TProgressbar",
            mode="indeterminate",
            length=220,
        )
        self.canvas.create_window(width - 36, height - 30, window=self.bar, anchor="e")
        self.bar.start(12)

    def _center(self) -> None:
        self.update_idletasks()
        w = self.winfo_width()
        h = self.winfo_height()
        x = max(0, (self.winfo_screenwidth() - w) // 2)
        y = max(0, (self.winfo_screenheight() - h) // 2)
        self.geometry(f"+{x}+{y}")

    def set_status(self, text: str) -> None:
        try:
            self.canvas.itemconfigure(self.status, text=text)
            self.update_idletasks()
        except tk.TclError:
            pass

    def close_after(self, minimum_seconds: float, then) -> None:
        wait_ms = max(0, int((minimum_seconds - (time.monotonic() - self._shown_at)) * 1000))
        self.after(wait_ms, then)

    def dismiss(self) -> None:
        try:
            self.bar.stop()
        except tk.TclError:
            pass
        self.destroy()


def _paint_fallback(canvas: tk.Canvas, width: int, height: int) -> None:
    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(8 + t * 18)
        g = int(14 + t * 12)
        b = int(28 + t * 16)
        if t > 0.7:
            gold = (t - 0.7) / 0.3
            r = min(255, int(r + gold * 90))
            g = min(255, int(g + gold * 50))
        canvas.create_line(0, y, width, y, fill=f"#{r:02x}{g:02x}{b:02x}")
    canvas.create_oval(width - 220, height - 180, width + 40, height + 40, fill="#3a2a10", outline="")
