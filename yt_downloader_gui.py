import ctypes
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import zipfile
from tkinter import font as tkfont

# ---------- Colors ----------
APP_BG = "#f4f3f4"
CARD = "#ffffff"
BORDER = "#e8e4e5"
SHADOW = "#e9e6e7"
TRACK = "#f2eeef"
RED = "#e0102a"
TEXT = "#18181b"
MUTED = "#76767d"
FAINT = "#b3b1b5"
GREEN = "#15803d"
GREEN_SOFT = "#e3f6ea"
CONSOLE_BG = "#151517"
CONSOLE_FG = "#d4d4d8"
CONSOLE_DIM = "#7c7c84"
CONSOLE_ERR = "#ff6b7d"
CONSOLE_WARN = "#f5b86b"
CONSOLE_OK = "#5ee08f"

# Accent colors per mode; widgets read THEME at draw time so switching modes can fade between them.
THEMES = {
    "youtube": {"accent": "#e0102a", "hover": "#c70d24", "press": "#a90b1e", "soft": "#fde8eb",
                "on_accent": "#ffffff", "accent_text": "#d00f27", "glow1": "#e8263d",
                "glow2": "#d20d26", "header_text": "#ffffff", "header_sub": "#ffd3d9",
                "log": "#ff8796"},
    "spotify": {"accent": "#1ed760", "hover": "#1cc458", "press": "#17a94b", "soft": "#e2f8ea",
                "on_accent": "#06140b", "accent_text": "#12813b", "glow1": "#3be477",
                "glow2": "#1cc458", "header_text": "#06140b", "header_sub": "#0f4425",
                "log": "#5ee08f"},
}
THEME = dict(THEMES["youtube"])


def T(key):
    return lambda: THEME[key]


def col(c):
    return c() if callable(c) else c


ACCENT_BTN = {"fill": T("accent"), "hover": T("hover"), "press": T("press"), "fg": T("on_accent")}

PROGRESS_TAG = "@@P|"
YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
YTDLP_SUMS_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
FFMPEG_ZIP = "ffmpeg-master-latest-win64-gpl.zip"
FFMPEG_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/" + FFMPEG_ZIP
FFMPEG_SUMS_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/checksums.sha256"
USER_AGENT = {"User-Agent": "YT-Downloader"}
BROWSER_AGENT = {"User-Agent": "Mozilla/5.0"}
SPOTIFY_TRACK_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[\w-]+/)?track/|spotify:track:)([A-Za-z0-9]{22})")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

SCALE = 1.0


def px(v):
    return int(round(v * SCALE))


def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_yt_dlp(app_dir):
    for name in ("yt-dlp.exe", "yt-dlp"):
        path = os.path.join(app_dir, name)
        if os.path.isfile(path):
            return path
    return None


def find_ffmpeg(app_dir):
    for name in ("ffmpeg.exe", "ffmpeg"):
        if os.path.isfile(os.path.join(app_dir, name)):
            return app_dir
    return None


def is_spotify_link(link):
    return "spotify.com" in link or link.startswith("spotify:")


def fmt_bytes(n):
    if n is None:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_eta(seconds):
    if seconds is None:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def clean_title(path):
    name = os.path.basename(path.strip().strip('"'))
    name = re.sub(r"(\.f[\w-]+)?\.\w+$", "", name)
    return re.sub(r"\s*\[[\w-]{6,}\]$", "", name)


def safe_filename(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".")
    return name[:150] or "song"


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def fetch_text(url, headers=USER_AGENT):
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def fetch_file(url, dest, headers=BROWSER_AGENT):
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def checksum_for(sums_url, filename):
    for line in fetch_text(sums_url).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0]
    raise ValueError(f"no published checksum for {filename}")


def fetch_spotify_track(track_id):
    html = fetch_text(f"https://open.spotify.com/embed/track/{track_id}", BROWSER_AGENT)
    match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    try:
        entity = json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError("Spotify didn't return the song details. Check the link.")
    images = (entity.get("visualIdentity") or {}).get("image") or []
    cover = max(images, key=lambda i: i.get("maxWidth") or 0)["url"] if images else None
    artists = [a["name"] for a in entity.get("artists", []) if a.get("name")]
    return {
        "title": entity.get("title") or entity.get("name", ""),
        "artists": artists,
        "duration": (entity.get("duration") or 0) / 1000,
        "year": ((entity.get("releaseDate") or {}).get("isoString") or "")[:4],
        "cover": cover,
    }


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
           x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2,
           x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r,
           x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, splinesteps=24, **kw)


def make_icon():
    n, r = 32, 7
    img = tk.PhotoImage(width=n, height=n)
    img.put(RED, to=(0, 0, n, n))
    for y in range(9, 24):
        width = int((7 - abs(y - 16)) * 1.75)
        if width > 0:
            img.put("white", to=(12, y, 12 + width, y + 1))
    for y in range(n):
        for x in range(n):
            cx = min(max(x, r), n - 1 - r)
            cy = min(max(y, r), n - 1 - r)
            if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
                img.transparency_set(x, y, True)
    return img


# ---------- Widgets ----------

class Card(tk.Canvas):
    """Rounded white panel; widgets go in .inner. fixed=True sizes to content, else fills."""

    def __init__(self, parent, bg_parent, fill=CARD, outline=BORDER, radius=16, pad=18,
                 fixed=True, shadow=True):
        super().__init__(parent, bg=bg_parent, highlightthickness=0, bd=0,
                         width=px(200), height=px(120))
        self.fill, self.outline, self.radius = fill, outline, radius
        self.pad, self.fixed, self.shadow = pad, fixed, shadow
        self.inner = tk.Frame(self, bg=fill)
        self._win = self.create_window(px(pad), px(pad), window=self.inner, anchor="nw")
        self.bind("<Configure>", self._redraw)
        if fixed:
            self.inner.bind("<Configure>", self._fit_height)

    def _fit_height(self, _=None):
        h = self.inner.winfo_reqheight() + 2 * px(self.pad) + (px(3) if self.shadow else 0)
        if int(self.cget("height")) != h:
            self.config(height=h)

    def _redraw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("bg")
        bottom = h - 1
        if self.shadow:
            round_rect(self, 1, px(3), w - 2, bottom, px(self.radius), fill=SHADOW, outline=SHADOW, tags="bg")
            bottom -= px(3)
        round_rect(self, 1, 1, w - 2, bottom, px(self.radius), fill=self.fill,
                   outline=self.outline or self.fill, tags="bg")
        self.tag_lower("bg")
        p = px(self.pad)
        self.itemconfig(self._win, width=max(1, w - 2 * p))
        if not self.fixed:
            self.itemconfig(self._win, height=max(1, bottom - 2 * p))


class RoundedButton(tk.Canvas):
    def __init__(self, parent, text, command, bg_parent, font, fill=ACCENT_BTN["fill"],
                 hover=ACCENT_BTN["hover"], press=ACCENT_BTN["press"], fg=ACCENT_BTN["fg"],
                 outline=None, width=None, height=40, radius=10):
        self.font = font
        self.bw = px(width) if width else font.measure(text) + px(28)
        self.bh = px(height)
        super().__init__(parent, width=self.bw, height=self.bh, bg=bg_parent,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.radius = text, command, radius
        self.colors = {"fill": fill, "hover": hover, "press": press, "fg": fg, "outline": outline}
        self._hovering = False
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", lambda e: self._draw(self.colors["press"]))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _set_hover(self, on):
        self._hovering = on
        self._draw()

    def _release(self, e):
        inside = 0 <= e.x <= self.bw and 0 <= e.y <= self.bh
        self._draw()
        if inside and self.command:
            self.command()

    def _draw(self, fill=None):
        c = self.colors
        fill = col(fill or (c["hover"] if self._hovering else c["fill"]))
        self.delete("all")
        round_rect(self, 0, 0, self.bw - 1, self.bh - 1, px(self.radius), fill=fill,
                   outline=col(c["outline"]) or fill)
        self.create_text(self.bw / 2, self.bh / 2, text=self.text, fill=col(c["fg"]), font=self.font)

    def restyle(self, text=None, **colors):
        if text is not None:
            self.text = text
        self.colors.update(colors)
        self._draw()


class Segmented(tk.Canvas):
    def __init__(self, parent, options, variable, bg_parent, font, command=None,
                 seg_width=118, height=42):
        self.options, self.var, self.font, self.command = options, variable, font, command
        self.seg_w, self.pad = px(seg_width), px(4)
        self.bw = self.seg_w * len(options) + 2 * self.pad
        self.bh = px(height)
        super().__init__(parent, width=self.bw, height=self.bh, bg=bg_parent,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._pill_x = self._target_x()
        self._anim = None
        self.bind("<Button-1>", self._click)
        self._draw()

    def _target_x(self):
        values = [v for v, _ in self.options]
        return self.pad + values.index(self.var.get()) * self.seg_w

    def _click(self, e):
        i = min(len(self.options) - 1, max(0, int((e.x - self.pad) // self.seg_w)))
        self.select(self.options[i][0])

    def select(self, value):
        if value == self.var.get():
            return
        self.var.set(value)
        if self._anim:
            self.after_cancel(self._anim)
        self._animate()
        if self.command:
            self.command(value)

    def _animate(self):
        target = self._target_x()
        delta = target - self._pill_x
        if abs(delta) < 1:
            self._pill_x, self._anim = target, None
        else:
            self._pill_x += delta * 0.35
            self._anim = self.after(12, self._animate)
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h, p = self.bw, self.bh, self.pad
        accent = THEME["accent"]
        round_rect(self, 0, 0, w - 1, h - 1, px(11), fill=TRACK, outline=TRACK)
        round_rect(self, self._pill_x, p, self._pill_x + self.seg_w, h - 1 - p, px(8),
                   fill=accent, outline=accent)
        for i, (_, label) in enumerate(self.options):
            seg_x = p + i * self.seg_w
            covered = abs(self._pill_x - seg_x) < self.seg_w / 2
            self.create_text(seg_x + self.seg_w / 2, h / 2, text=label, font=self.font,
                             fill=THEME["on_accent"] if covered else MUTED)


class ProgressBar(tk.Canvas):
    def __init__(self, parent, bg_parent, height=10):
        super().__init__(parent, height=px(height), width=px(100), bg=bg_parent,
                         highlightthickness=0, bd=0)
        self.value = self.target = 0.0
        self.color = None
        self._anim = None
        self._indeterminate = False
        self._phase = 0.0
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, frac, instant=False):
        self._indeterminate = False
        self.target = max(0.0, min(1.0, frac))
        if instant:
            self.value = self.target
            self._draw()
        elif not self._anim:
            self._tick()

    def indeterminate(self):
        self._indeterminate = True
        if not self._anim:
            self._tick()

    def set_color(self, color):
        """None follows the current theme accent."""
        self.color = color
        self._draw()

    def _tick(self):
        if self._indeterminate:
            self._phase = (self._phase + 0.012) % 1.0
        else:
            delta = self.target - self.value
            if abs(delta) < 0.001:
                self.value, self._anim = self.target, None
                self._draw()
                return
            self.value += delta * 0.2
        self._draw()
        self._anim = self.after(16, self._tick)

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        r = h / 2
        color = self.color or THEME["accent"]
        round_rect(self, 0, 0, w - 1, h - 1, r, fill=TRACK, outline=TRACK)
        if self._indeterminate:
            seg = w * 0.28
            x = -seg + (w + seg) * self._phase
            x1, x2 = max(0, x), min(w - 1, x + seg)
            if x2 - x1 > h:
                round_rect(self, x1, 0, x2, h - 1, r, fill=color, outline=color)
        elif self.value > 0:
            fw = max(h - 1, (w - 1) * self.value)
            round_rect(self, 0, 0, fw, h - 1, r, fill=color, outline=color)


class Chip(tk.Canvas):
    def __init__(self, parent, bg_parent, font):
        self.font = font
        self._last = None
        super().__init__(parent, height=px(26), width=px(80), bg=bg_parent,
                         highlightthickness=0, bd=0)

    def set(self, text, fg, bg):
        self._last = (text, fg, bg)
        self.redraw()

    def redraw(self):
        if not self._last:
            return
        text, fg, bg = self._last[0], col(self._last[1]), col(self._last[2])
        h = px(26)
        w = self.font.measure(text) + px(32)
        self.config(width=w)
        self.delete("all")
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=bg, outline=bg)
        d, cx = px(6), px(13)
        self.create_oval(cx - d / 2, h / 2 - d / 2, cx + d / 2, h / 2 + d / 2, fill=fg, outline=fg)
        self.create_text(px(22), h / 2, text=text, anchor="w", font=self.font, fill=fg)


class RoundedEntry(tk.Canvas):
    def __init__(self, parent, bg_parent, font, btn_font, placeholder, on_submit, on_paste, height=50):
        super().__init__(parent, height=px(height), width=px(200), bg=bg_parent,
                         highlightthickness=0, bd=0, cursor="xterm")
        self.placeholder = placeholder
        self._showing_placeholder = False
        self._focused = False
        self.entry = tk.Entry(self, font=font, relief="flat", bd=0, bg="white", fg=TEXT,
                              insertbackground=TEXT, highlightthickness=0,
                              selectbackground=THEME["soft"], selectforeground=TEXT)
        self.paste_btn = RoundedButton(self, "Paste", on_paste, "white", btn_font, fill=TRACK,
                                       hover="#e9e4e6", press="#ddd7d9", fg=TEXT, height=34, radius=8)
        self._entry_win = self.create_window(0, 0, window=self.entry, anchor="w")
        self._btn_win = self.create_window(0, 0, window=self.paste_btn, anchor="e")
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        self.entry.bind("<Return>", lambda e: on_submit())
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.bind("<Configure>", self._draw)
        self._show_placeholder()

    def _draw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("frame")
        color = THEME["accent"] if self._focused else BORDER
        round_rect(self, 1, 1, w - 2, h - 2, px(12), fill="white", outline=color,
                   width=px(2) if self._focused else 1, tags="frame")
        self.tag_lower("frame")
        pad = px(16)
        self.coords(self._entry_win, pad, h / 2)
        self.itemconfig(self._entry_win, width=max(10, w - 2 * pad - self.paste_btn.bw - px(8)))
        self.coords(self._btn_win, w - px(9), h / 2)

    def retheme(self):
        self.entry.config(selectbackground=THEME["soft"])
        self._draw()

    def set_placeholder(self, text):
        self.placeholder = text
        if self._showing_placeholder:
            self.entry.delete(0, "end")
            self._showing_placeholder = False
            self._show_placeholder()

    def _show_placeholder(self):
        if not self.entry.get():
            self.entry.insert(0, self.placeholder)
            self.entry.config(fg=FAINT)
            self._showing_placeholder = True

    def _hide_placeholder(self):
        if self._showing_placeholder:
            self.entry.delete(0, "end")
            self.entry.config(fg=TEXT)
            self._showing_placeholder = False

    def _focus_in(self, _):
        self._focused = True
        self._hide_placeholder()
        self._draw()

    def _focus_out(self, _):
        self._focused = False
        self._show_placeholder()
        self._draw()

    def get(self):
        return "" if self._showing_placeholder else self.entry.get().strip()

    def set(self, text):
        self._hide_placeholder()
        self.entry.delete(0, "end")
        self.entry.insert(0, text)

    def clear(self):
        self.entry.delete(0, "end")
        self._showing_placeholder = False
        if not self._focused:
            self._show_placeholder()


# ---------- App ----------

MODE_TEXT = {
    "youtube": {
        "label": "Video link",
        "hint": "Mix and playlist links download only the linked video",
        "placeholder": "Paste a YouTube link here...",
        "idle": "Paste a YouTube link above, pick a format and press Download.",
    },
    "spotify": {
        "label": "Spotify song link",
        "hint": "Finds the song on YouTube and adds the Spotify album cover",
        "placeholder": "Paste a Spotify song link here...",
        "idle": "Paste a Spotify song link above and press Download to get an MP3.",
    },
}


class DownloaderApp:
    def __init__(self, root):
        self.root = root
        self.app_dir = get_app_dir()
        self.running = False
        self.process = None
        self.cancelled = False
        self.setup_mode = False
        self.setup_running = False
        self.fmt = "mp4"
        self._theme_name = "youtube"
        self._theme_anim = None

        root.title("YT Downloader")
        root.geometry(f"{px(780)}x{px(780)}")
        root.minsize(px(640), px(600))
        root.configure(bg=APP_BG)
        ico = os.path.join(getattr(sys, "_MEIPASS", self.app_dir), "icon.ico")
        if os.name == "nt" and os.path.isfile(ico):
            root.iconbitmap(default=ico)
        else:
            self.icon = make_icon()
            root.iconphoto(True, self.icon)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        families = set(tkfont.families())
        ui = "Segoe UI Variable Text" if "Segoe UI Variable Text" in families else "Segoe UI"
        display = "Segoe UI Variable Display" if "Segoe UI Variable Display" in families else ui
        mono = "Cascadia Mono" if "Cascadia Mono" in families else "Consolas"
        self.f_title = tkfont.Font(family=display, size=17, weight="bold")
        self.f_sub = tkfont.Font(family=ui, size=10)
        self.f_label = tkfont.Font(family=ui, size=11, weight="bold")
        self.f_body = tkfont.Font(family=ui, size=10)
        self.f_small = tkfont.Font(family=ui, size=9)
        self.f_input = tkfont.Font(family=ui, size=11)
        self.f_btn = tkfont.Font(family=ui, size=10, weight="bold")
        self.f_big = tkfont.Font(family=display, size=22, weight="bold")
        self.f_mono = tkfont.Font(family=mono, size=9)

        self._title_full = ""
        self._build_ui()
        self._check_tools()

    # ----- layout -----

    def _build_ui(self):
        self.header = tk.Canvas(self.root, height=px(96), bg=THEME["accent"], highlightthickness=0, bd=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", self._draw_header)

        body = tk.Frame(self.root, bg=APP_BG)
        body.pack(fill="both", expand=True, padx=px(22), pady=(px(18), px(20)))

        # Link + format card
        card = Card(body, APP_BG)
        card.pack(fill="x")
        c = card.inner
        top = tk.Frame(c, bg=CARD)
        top.pack(fill="x")
        text = MODE_TEXT["youtube"]
        self.link_label = tk.Label(top, text=text["label"], font=self.f_label, bg=CARD, fg=TEXT)
        self.link_label.pack(side="left")
        self.hint_label = tk.Label(top, text=text["hint"], font=self.f_small, bg=CARD, fg=MUTED)
        self.hint_label.pack(side="right")

        self.link_box = RoundedEntry(c, CARD, self.f_input, self.f_btn, text["placeholder"],
                                     on_submit=self.start_download, on_paste=self._paste)
        self.link_box.pack(fill="x", pady=(px(10), 0))

        row = tk.Frame(c, bg=CARD)
        row.pack(fill="x", pady=(px(14), 0))
        self.format_var = tk.StringVar(value="mp4")
        self.format_switch = Segmented(
            row, [("mp4", "MP4  ·  Video"), ("mp3", "MP3  ·  Audio"), ("spotify", "Spotify")],
            self.format_var, CARD, self.f_btn, command=self._on_format_change)
        self.format_switch.pack(side="left")
        self.download_btn = RoundedButton(row, "Download", self._on_download_click, CARD,
                                          self.f_btn, width=150, height=42, radius=11)
        self.download_btn.pack(side="right")

        # Progress card
        pcard = Card(body, APP_BG)
        pcard.pack(fill="x", pady=(px(14), 0))
        p = pcard.inner
        r1 = tk.Frame(p, bg=CARD)
        r1.pack(fill="x")
        self.stage_label = tk.Label(r1, text="Ready", font=self.f_label, bg=CARD, fg=TEXT)
        self.stage_label.pack(side="left")
        self.chip = Chip(r1, CARD, self.f_small)
        self.chip.pack(side="right")
        self.title_label = tk.Label(p, text="", font=self.f_body, bg=CARD, fg=MUTED,
                                    anchor="w", width=1)
        self.title_label.pack(fill="x", pady=(px(4), px(12)))
        self.title_label.bind("<Configure>", self._fit_title)
        self.progress = ProgressBar(p, CARD)
        self.progress.pack(fill="x")
        r3 = tk.Frame(p, bg=CARD)
        r3.pack(fill="x", pady=(px(8), 0))
        self.percent_label = tk.Label(r3, text="0%", font=self.f_big, bg=CARD, fg=TEXT)
        self.percent_label.pack(side="left")
        self.detail_label = tk.Label(r3, text="", font=self.f_small, bg=CARD, fg=MUTED, anchor="e")
        self.detail_label.pack(side="right", anchor="s", pady=(0, px(6)))

        # Activity log card
        lcard = Card(body, APP_BG, fixed=False)
        lcard.pack(fill="both", expand=True, pady=(px(14), 0))
        l = lcard.inner
        hdr = tk.Frame(l, bg=CARD)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Activity", font=self.f_label, bg=CARD, fg=TEXT).pack(side="left")
        ghost = dict(fill=CARD, hover=TRACK, press="#e6e1e3", fg=TEXT, outline=BORDER,
                     height=32, radius=8)
        RoundedButton(hdr, "Open folder", self._open_folder, CARD, self.f_small, **ghost).pack(side="right")
        RoundedButton(hdr, "Clear", self._clear_log, CARD, self.f_small, **ghost).pack(
            side="right", padx=(0, px(8)))

        console_card = Card(l, CARD, fill=CONSOLE_BG, outline=CONSOLE_BG, radius=12, pad=12,
                            fixed=False, shadow=False)
        console_card.pack(fill="both", expand=True, pady=(px(12), 0))
        self.console = tk.Text(
            console_card.inner, bg=CONSOLE_BG, fg=CONSOLE_FG, font=self.f_mono, relief="flat",
            bd=0, highlightthickness=0, wrap="word", state="disabled", width=1, height=1,
            insertbackground=CONSOLE_FG, selectbackground="#3a3a40", spacing1=px(1), spacing3=px(1), pady=px(2)
        )
        self.console.pack(fill="both", expand=True)
        for tag, color in (("dim", CONSOLE_DIM), ("error", CONSOLE_ERR), ("warn", CONSOLE_WARN),
                           ("success", CONSOLE_OK), ("accent", THEME["log"])):
            self.console.tag_config(tag, foreground=color)

    def _draw_header(self, _=None):
        c = self.header
        c.delete("all")
        c.config(bg=THEME["accent"])
        w, h = c.winfo_width(), c.winfo_height()
        c.create_oval(w - px(190), -px(130), w + px(90), px(150), fill=THEME["glow1"], outline="")
        c.create_oval(w - px(330), px(36), w - px(160), px(206), fill=THEME["glow2"], outline="")
        x, cy, s = px(24), h / 2, px(48)
        round_rect(c, x, cy - s / 2, x + s, cy + s / 2, px(13), fill="white", outline="white")
        tx = x + s * 0.39
        c.create_polygon(tx, cy - s * 0.2, tx, cy + s * 0.2, tx + s * 0.33, cy,
                         fill=THEME["accent"], outline=THEME["accent"])
        c.create_text(x + s + px(16), cy - px(11), text="YT Downloader", anchor="w",
                      font=self.f_title, fill=THEME["header_text"])
        c.create_text(x + s + px(16), cy + px(14), text=f"Saving to  {self.app_dir}", anchor="w",
                      font=self.f_sub, fill=THEME["header_sub"])

    # ----- modes and theme -----

    def _on_format_change(self, value):
        name = "spotify" if value == "spotify" else "youtube"
        if name == self._theme_name:
            return
        self._theme_name = name
        text = MODE_TEXT[name]
        self.link_label.config(text=text["label"])
        self.hint_label.config(text=text["hint"])
        self.link_box.set_placeholder(text["placeholder"])
        if self.stage_label.cget("text") == "Ready":
            self._set_title(text["idle"])
        self._fade_theme(THEMES[name])

    def _fade_theme(self, target, steps=14):
        if self._theme_anim:
            self.root.after_cancel(self._theme_anim)
        start = dict(THEME)

        def step(i):
            t = i / steps
            t = t * t * (3 - 2 * t)
            for key, value in target.items():
                THEME[key] = mix(start[key], value, t)
            self._retheme()
            self._theme_anim = self.root.after(16, step, i + 1) if i < steps else None

        step(1)

    def _retheme(self):
        self._draw_header()
        self.download_btn._draw()
        self.format_switch._draw()
        self.link_box.retheme()
        self.progress._draw()
        self.chip.redraw()
        self.console.tag_config("accent", foreground=THEME["log"])

    def _match_mode(self, link):
        if is_spotify_link(link):
            self.format_switch.select("spotify")
        elif self.format_var.get() == "spotify":
            self.format_switch.select("mp3")
            self._log("That isn't a Spotify link, so I switched to MP3.", "dim")

    # ----- small helpers -----

    def _set_state(self, stage, chip_text, chip_fg, chip_bg):
        self.stage_label.config(text=stage)
        self.chip.set(chip_text, chip_fg, chip_bg)

    def _set_title(self, text):
        self._title_full = text
        self._fit_title()

    def _fit_title(self, _=None):
        text = self._title_full
        width = self.title_label.winfo_width() - px(4)
        if width > 0 and self.f_body.measure(text) > width:
            while text and self.f_body.measure(text + "…") > width:
                text = text[:-1]
            text += "…"
        self.title_label.config(text=text)

    def _log(self, text, tag=None):
        self.console.config(state="normal")
        self.console.insert("end", text + "\n", tag or ())
        self.console.see("end")
        self.console.config(state="disabled")

    def _clear_log(self):
        self.console.config(state="normal")
        self.console.delete("1.0", "end")
        self.console.config(state="disabled")

    def _open_folder(self):
        if os.name == "nt":
            os.startfile(self.app_dir)
        else:
            subprocess.Popen(["xdg-open", self.app_dir])

    def _paste(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if text:
            self.link_box.set(text)
            if not self.running:
                self._match_mode(text)

    def _check_tools(self):
        missing = [name for name, found in (("yt-dlp", find_yt_dlp(self.app_dir)),
                                            ("ffmpeg", find_ffmpeg(self.app_dir))) if not found]
        self.setup_mode = bool(missing) and os.name == "nt"
        if not missing:
            self._set_state("Ready", "Idle", MUTED, TRACK)
            self._set_title(MODE_TEXT[self._theme_name]["idle"])
            self.download_btn.restyle("Download", **ACCENT_BTN)
            return
        names = " and ".join(missing)
        self._set_state(f"{names} not installed", "Setup needed", "white", RED)
        if self.setup_mode:
            self._set_title(f"Press Install tools to download {names} into {self.app_dir}")
            self.download_btn.restyle("Install tools", **ACCENT_BTN)
        else:
            self._set_title(f"Put {names} in {self.app_dir}")
        self._log(f"Missing: {names}", "warn")

    # ----- first-run tool install -----

    def _start_setup(self):
        self.setup_running = True
        self.download_btn.restyle("Installing...", fill=FAINT, hover=FAINT, press=FAINT, fg="white")
        self.progress.set_color(None)
        self.progress.set(0, instant=True)
        self.percent_label.config(text="0%", fg=TEXT)
        threading.Thread(target=self._run_setup, daemon=True).start()

    def _run_setup(self):
        post = self.root.after
        try:
            if not find_yt_dlp(self.app_dir):
                expected = checksum_for(YTDLP_SUMS_URL, "yt-dlp.exe")
                self._download_file(YTDLP_URL, os.path.join(self.app_dir, "yt-dlp.exe"),
                                    "Downloading yt-dlp", expected)
            if not find_ffmpeg(self.app_dir):
                expected = checksum_for(FFMPEG_SUMS_URL, FFMPEG_ZIP)
                zip_path = os.path.join(self.app_dir, "ffmpeg-download.zip")
                self._download_file(FFMPEG_URL, zip_path, "Downloading ffmpeg", expected)
                post(0, self._setup_stage, "Unpacking ffmpeg", True)
                try:
                    with zipfile.ZipFile(zip_path) as z:
                        for member in z.namelist():
                            name = member.rsplit("/", 1)[-1]
                            if name in ("ffmpeg.exe", "ffprobe.exe") and member.endswith("/bin/" + name):
                                target = os.path.join(self.app_dir, name)
                                with z.open(member) as src, open(target + ".part", "wb") as dst:
                                    shutil.copyfileobj(src, dst)
                                os.replace(target + ".part", target)
                finally:
                    os.remove(zip_path)
            post(0, self._on_setup_done, None)
        except Exception as e:
            post(0, self._on_setup_done, str(e))

    def _download_file(self, url, dest, stage, expected_sha256):
        self.root.after(0, self._setup_stage, stage, False)
        tmp = dest + ".part"
        digest = hashlib.sha256()
        try:
            request = urllib.request.Request(url, headers=USER_AGENT)
            with urllib.request.urlopen(request, timeout=30) as resp, open(tmp, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0) or None
                done, last = 0, 0.0
                while chunk := resp.read(256 * 1024):
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    now = time.monotonic()
                    if now - last >= 0.1:
                        self.root.after(0, self._setup_progress, done, total)
                        last = now
            if digest.hexdigest().lower() != expected_sha256.lower():
                raise ValueError(f"checksum mismatch for {os.path.basename(dest)}")
            os.replace(tmp, dest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def _setup_stage(self, stage, indeterminate):
        self._set_state(stage, "Installing", T("accent_text"), T("soft"))
        self._set_title(f"Saving to {self.app_dir}")
        self._log(stage + "...", "dim")
        if indeterminate:
            self.progress.indeterminate()
            self.detail_label.config(text="")
        else:
            self.progress.set(0, instant=True)

    def _setup_progress(self, done, total):
        if total:
            frac = min(1.0, done / total)
            self.progress.set(frac)
            self.percent_label.config(text=f"{frac * 100:.0f}%")
        self.detail_label.config(text=f"{fmt_bytes(done)} of {fmt_bytes(total)}")

    def _on_setup_done(self, error):
        self.setup_running = False
        self.progress.set(0, instant=True)
        self.percent_label.config(text="0%")
        if error:
            self._set_state("Install failed", "Failed", "white", RED)
            self.detail_label.config(text="Check your internet connection and try again")
            self._log(f"Install failed: {error}", "error")
            self.download_btn.restyle("Install tools", **ACCENT_BTN)
        else:
            self.detail_label.config(text="")
            self._log("Tools installed.", "success")
            self._check_tools()

    # ----- download flow -----

    def _on_download_click(self):
        if self.setup_running:
            return
        if self.setup_mode:
            self._start_setup()
        elif self.running:
            self._cancel()
        else:
            self.start_download()

    def start_download(self):
        if self.running or self.setup_mode or self.setup_running:
            return
        link = self.link_box.get()
        if not link:
            self._set_state("Paste a link first", "Waiting", T("accent_text"), T("soft"))
            return
        yt_dlp = find_yt_dlp(self.app_dir)
        if not yt_dlp:
            self._check_tools()
            return

        self._match_mode(link)
        self.fmt = self.format_var.get()
        track_id = None
        if self.fmt == "spotify":
            match = SPOTIFY_TRACK_RE.search(link)
            if not match:
                self._set_state("Only Spotify song links work", "Waiting", T("accent_text"), T("soft"))
                self._set_title("Albums and playlists aren't supported. Open a single song and copy its link.")
                return
            track_id = match.group(1)

        self.running = True
        self.cancelled = False
        self.saw_403 = False
        self.stream_index = 0
        self.stream_total = 1

        self.download_btn.restyle("Cancel", fill=TEXT, hover="#2c2c31", press="#000000", fg="white")
        self.progress.set_color(None)
        self.progress.set(0, instant=True)
        self.percent_label.config(text="0%", fg=TEXT)
        self.detail_label.config(text="")
        self._set_state("Starting...", "Working", T("accent_text"), T("soft"))
        self._set_title(link)
        self._log(f"> {self.fmt.upper()}  {link}", "accent")

        if track_id:
            threading.Thread(target=self._run_spotify, args=(yt_dlp, track_id), daemon=True).start()
            return
        if "list=" in link or "start_radio" in link:
            self._log("Mix or playlist link: downloading only this video.", "dim")
        command = self._build_command(yt_dlp, self.fmt, link)
        threading.Thread(target=self._run_download, args=(command,), daemon=True).start()

    def _base_command(self, yt_dlp_path):
        template = (PROGRESS_TAG + "%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
                    "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s")
        command = [yt_dlp_path, "--newline", "--encoding", "utf-8",
                   "--progress-template", "download:" + template]
        ffmpeg_dir = find_ffmpeg(self.app_dir)
        if ffmpeg_dir:
            command += ["--ffmpeg-location", ffmpeg_dir]
        return command

    def _build_command(self, yt_dlp_path, fmt, link):
        command = self._base_command(yt_dlp_path) + ["--no-playlist"]
        if fmt == "mp3":
            command += ["-x", "--audio-format", "mp3"]
        else:
            command += ["-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*+ba/b",
                        "--merge-output-format", "mp4"]
        command.append(link)
        return command

    def _stream(self, command):
        """Run yt-dlp, feeding its output to the UI. Returns the exit code."""
        post = self.root.after
        self.process = subprocess.Popen(
            command, cwd=self.app_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", bufsize=1, creationflags=NO_WINDOW
        )
        last_post, pending = 0.0, None
        for raw in self.process.stdout:
            line = raw.rstrip("\r\n")
            if line.startswith(PROGRESS_TAG):
                pending = line[len(PROGRESS_TAG):]
                now = time.monotonic()
                if now - last_post >= 0.1:
                    post(0, self._on_progress, pending)
                    pending, last_post = None, now
                continue
            if pending:
                post(0, self._on_progress, pending)
                pending = None
            if line:
                post(0, self._handle_line, line)
        return self.process.wait()

    def _run_download(self, command):
        post = self.root.after
        try:
            post(0, self._on_finish, self._stream(command))
        except Exception as e:
            post(0, self._log, f"Error: {e}", "error")
            post(0, self._on_finish, -1)

    # ----- Spotify: read song details from Spotify, fetch the audio from YouTube -----

    def _run_spotify(self, yt_dlp, track_id):
        post = self.root.after
        base = f"spotify-{track_id}"
        temp_audio = os.path.join(self.app_dir, base + ".mp3")
        cover = os.path.join(self.app_dir, base + ".jpg")
        try:
            post(0, self._work_stage, "Reading song details from Spotify")
            meta = fetch_spotify_track(track_id)
            if not meta["title"] or not meta["artists"]:
                raise ValueError("Spotify didn't return the song name.")
            name = f"{', '.join(meta['artists'])} - {meta['title']}"
            post(0, self._spotify_found, name, meta)
            if meta["cover"]:
                fetch_file(meta["cover"], cover)
            if self.cancelled:
                post(0, self._on_finish, -1)
                return

            command = self._base_command(yt_dlp) + [
                "-x", "--audio-format", "mp3", "--audio-quality", "0",
                "--max-downloads", "1", "-o", base + ".%(ext)s"]
            if meta["duration"]:
                d = meta["duration"]
                command += ["--match-filter", f"duration>={d - 15:.0f} & duration<={d + 15:.0f}"]
            command.append(f"ytsearch10:{meta['artists'][0]} - {meta['title']} audio")
            code = self._stream(command)

            if self.cancelled:
                post(0, self._on_finish, -1)
                return
            # yt-dlp exits with 101 when --max-downloads stops it, which means it found a match
            if code not in (0, 101):
                post(0, self._on_finish, code)
                return
            if not os.path.isfile(temp_audio):
                post(0, self._on_finish, 1, "Couldn't find a matching song on YouTube.")
                return

            post(0, self._work_stage, "Adding album cover and tags")
            final = os.path.join(self.app_dir, safe_filename(name) + ".mp3")
            self._tag_mp3(temp_audio, cover if os.path.isfile(cover) else None, meta, final)
            post(0, self._set_title, os.path.basename(final))
            post(0, self._on_finish, 0)
        except Exception as e:
            post(0, self._on_finish, -1, str(e))
        finally:
            for path in glob.glob(os.path.join(glob.escape(self.app_dir), glob.escape(base) + ".*")):
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _tag_mp3(self, source, cover, meta, dest):
        ffmpeg = os.path.join(self.app_dir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        command = [ffmpeg, "-v", "error", "-y", "-i", source]
        if cover:
            command += ["-i", cover, "-map", "0:a", "-map", "1:v", "-disposition:v", "attached_pic",
                        "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
        else:
            command += ["-map", "0:a"]
        command += ["-c", "copy", "-map_metadata", "-1", "-id3v2_version", "3",
                    "-metadata", f"title={meta['title']}",
                    "-metadata", f"artist={', '.join(meta['artists'])}"]
        if meta["year"]:
            command += ["-metadata", f"date={meta['year']}"]
        command.append(dest)
        result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                creationflags=NO_WINDOW)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "ffmpeg couldn't add the cover")

    def _work_stage(self, stage):
        self._set_state(stage, "Working", T("accent_text"), T("soft"))
        self.progress.indeterminate()
        self.detail_label.config(text="")
        self._log(stage + "...", "dim")

    def _spotify_found(self, name, meta):
        self._set_title(name)
        self._log(f"Found on Spotify: {name} ({fmt_eta(meta['duration'])})", "accent")
        self._log("Searching YouTube for a version with the same length...", "dim")

    # ----- yt-dlp output -----

    def _handle_line(self, line):
        if line.startswith("[info]") and "Downloading" in line and "format(s):" in line:
            self.stream_total = len(line.rsplit(":", 1)[1].strip().split("+"))
            self._log(line, "dim")
        elif line.startswith("[download] Destination:"):
            self.stream_index += 1
            if self.fmt != "spotify":
                self._set_title(clean_title(line.split(":", 1)[1]))
            if self.fmt in ("mp3", "spotify") or (self.stream_total > 1 and self.stream_index > 1):
                stage = "Downloading audio"
            else:
                stage = "Downloading video"
            if self.stream_total > 1:
                stage += f"  ({self.stream_index} of {self.stream_total})"
            self._set_state(stage, "Downloading", T("accent_text"), T("soft"))
            self.progress.set(0, instant=True)
            self._log(line, "dim")
        elif line.startswith("[download]") and "has already been downloaded" in line:
            self.progress.set(1)
            self.percent_label.config(text="100%")
            self._log(line, "dim")
        elif line.startswith("[Merger]"):
            match = re.search(r'into "(.+)"', line)
            if match:
                self._set_title(clean_title(match.group(1)))
            self._set_state("Merging video and audio into MP4", "Processing", T("accent_text"), T("soft"))
            self.progress.indeterminate()
            self.detail_label.config(text="")
            self._log(line, "dim")
        elif line.startswith("[ExtractAudio]"):
            self._set_state("Converting to MP3", "Processing", T("accent_text"), T("soft"))
            self.progress.indeterminate()
            self.detail_label.config(text="")
            self._log(line, "dim")
        elif "ERROR" in line:
            if "HTTP Error 403" in line:
                self.saw_403 = True
            self._log(line, "error")
        elif "WARNING" in line:
            self._log(line, "warn")
        else:
            self._log(line)

    def _on_progress(self, data):
        def num(s):
            try:
                return float(s)
            except ValueError:
                return None

        parts = (data.split("|") + ["NA"] * 5)[:5]
        done, total, estimate, speed, eta = (num(s) for s in parts)
        total = total or estimate
        if done is None:
            return
        if total:
            frac = min(1.0, done / total)
            self.progress.set(frac)
            self.percent_label.config(text=f"{frac * 100:.0f}%")
        details = [f"{fmt_bytes(done)} of {fmt_bytes(total)}"]
        if speed:
            details.append(f"{fmt_bytes(speed)}/s")
        details.append(f"ETA {fmt_eta(eta)}")
        self.detail_label.config(text="   ·   ".join(details))

    def _cancel(self):
        if not self.running or self.cancelled:
            return
        self.cancelled = True
        self._set_state("Cancelling...", "Stopping", MUTED, TRACK)
        if not self.process:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
                           capture_output=True, creationflags=NO_WINDOW)
        else:
            self.process.terminate()

    def _on_finish(self, code, error=None):
        self.running = False
        self.process = None
        self.download_btn.restyle("Download", **ACCENT_BTN)

        if self.cancelled:
            self.progress.set(0, instant=True)
            self.percent_label.config(text="0%")
            self.detail_label.config(text="")
            self._set_state("Download cancelled", "Cancelled", MUTED, TRACK)
            self._log("Cancelled.", "dim")
        elif code == 0:
            self.progress.set_color(GREEN)
            self.progress.set(1)
            self.percent_label.config(text="100%", fg=GREEN)
            self.detail_label.config(text="Saved. Click Open folder to find it")
            self._set_state("Download complete", "Done", GREEN, GREEN_SOFT)
            self._log("Done.", "success")
            self.link_box.clear()
        else:
            self.progress.set(0, instant=True)
            self.detail_label.config(text=error or "See the activity log for details")
            self._set_state("Download failed", "Failed", "white", RED)
            self._log(error or f"Failed (exit code {code}).", "error")
            if self.saw_403:
                self._log("HTTP 403 usually means yt-dlp is out of date. Update it with: yt-dlp.exe -U", "warn")

    def _on_close(self):
        if self.running:
            self._cancel()
        self.root.destroy()


def main():
    global SCALE
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    SCALE = root.winfo_fpixels("1i") / 96
    DownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
