# SPDX-License-Identifier: Apache-2.0
"""
Thumbnails for the full screen app. They are downloaded from i.ytimg.com
while the app goes on (nothing waits for them), kept in
~/.cache/vts/thumbs for 30 days, and turned into what the terminal can
show: kitty or iTerm2 images, sixels, or coloured block characters
anywhere else. Only video identifiers leave vts: the addresses are built
here, never taken from YouTube's answers.

Pictures are decoded with Pillow; the blocks are vts' own octants (8
pixels a character, 2 colours) in the terminals that show them
(octants_shown: Windows Terminal, VTE's, Ghostty, kitty), elsewhere
chafa's when it is installed, else vts' own quarter blocks (4 pixels a
character); half blocks (2) for fonts without the quarters.
"""

import base64
import io
import os
import subprocess
import threading
import time
import urllib.parse

from vts import http, log, platform, sites
from vts.rules import valid_video_id

DEFAULT_IMAGE_BASE = "https://i.ytimg.com"
# YouTube's thumbnails are about 20 kB; other sites can send full-size
# pictures, made smaller before they are drawn
MAX_FILE = 4 * 1024 * 1024
MAX_SIDE = 8192  # pixels
MAX_PIXELS = 40_000_000
FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF")
RETRIES = 2  # more attempts at once, for an answer that may pass
TRY_AGAIN = 30  # seconds: a picture that failed that way, asked again
MAX_TRIES = 3  # times, while vts runs
MAX_DOWNLOADS = 6  # at once
MAX_RENDERED = 24  # kept ready to draw
KEEP_DAYS = 30
MODES = ("blocks", "octants", "quarters", "half-blocks", "sixel", "kitty",
         "iterm2")

KITTY_DELETE = "\x1b_Ga=d\x1b\\"


class Unavailable(Exception):
    pass


class Thumb:
    __slots__ = ("text", "cols", "rows", "lines")

    def __init__(self, text, cols, rows, lines):
        self.text = text  # for the terminal, as is
        self.cols = cols  # the cells it covers
        self.rows = rows
        self.lines = lines  # blocks: one line of text per row


# where the pictures of Twitch, SOOP, SoundCloud and YouTube Music come
# from
_SITE_HOSTS = (".jtvnw.net", ".twitch.tv", ".sooplive.co.kr",
               ".sooplive.com", ".afreecatv.com", ".sndcdn.com",
               ".googleusercontent.com", ".ggpht.com", ".ytimg.com")
LIVE_FRESH = 600  # a live stream's preview is fetched again after this


def site_picture(url):
    """@url if it is a picture of one of the sites (https), else None"""
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    test = os.environ.get("VTS_IMAGE_URL", "")
    if test and url.startswith(test + "/"):
        return url
    return url if host.endswith(_SITE_HOSTS) or (
        _extra_hosts and host.endswith(tuple(_extra_hosts))) else None


# an add-on's pictures, while it is open: kept in memory only
_extra_hosts = set()


def allow_hosts(hosts):
    """pictures from @hosts (and their subdomains) too, until forget_hosts"""
    _extra_hosts.update(h.lower() for h in hosts if isinstance(h, str) and
                        h.startswith("."))


def forget_hosts():
    _extra_hosts.clear()


def _private(ident):
    """an add-on's: never written to the disk"""
    return sites.extra(sites.site_of(ident)) is not None


# --- covers: the picture mpv shows while a song plays ----------------------

COVER_MAX = 4 * 1024 * 1024
COVERS_AT_ONCE = 4
COVER_WAIT = 6.0  # seconds, at most, before mpv starts without them


def cover_url(it):
    """the picture of a song of SoundCloud or YouTube Music, as big as the
    site gives it, or None"""
    site, what, name = sites.split(it["id"])
    # only from the sites' own picture hosts
    url = site_picture(it["thumbnail"])
    if site == "soundcloud" and url:
        return url.replace("-t300x300.", "-t500x500.").replace(
            "-large.", "-t500x500.")
    if site == "ytmusic" and what == "track":
        if url and ".googleusercontent.com/" in url:
            # an album's square picture, in a bigger size
            import re
            return re.sub(r"=w\d+-h\d+", "=w544-h544", url)
        # the video's own (a song's: its album's)
        return f"{DEFAULT_IMAGE_BASE}/vi/{name}/hqdefault.jpg"
    return None


def _image(data):
    """whether @data starts like a picture vts can draw"""
    return (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or data[:6] in (b"GIF87a", b"GIF89a")
            or (data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis")))


def _picture_kind(data):
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" \
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def covers(items):
    """
    {index in @items: a file of its picture} for the songs of SoundCloud
    and YouTube Music, downloaded into the cache (once for an album's
    songs, which share it), a few seconds at most; those that couldn't be
    had are left out
    """
    import hashlib
    d = platform.cache_dir()
    if not d:
        return {}
    folder = os.path.join(d, "covers")
    test = os.environ.get("VTS_IMAGE_URL", "")
    want = {}  # url: file
    which = {}
    for i, it in enumerate(items):
        url = cover_url(it)
        if not url:
            continue
        if test.startswith(("http://", "https://")) and \
                not url.startswith(test):
            # the tests' pictures, never the real sites'
            url = f"{test}/vi/sitepicture/mqdefault.jpg"
        name = hashlib.sha1(url.encode()).hexdigest()[:20] + ".jpg"
        want[url] = os.path.join(folder, name)
        which[i] = want[url]
    todo = [u for u, f in want.items() if not os.path.exists(f)]
    if todo:
        try:
            platform.mkdirs(folder)
        except OSError:
            return {}
        platform.prune_dir(folder, KEEP_DAYS * 86400)
        got = http.fetch_all([http.Request(u, max_size=COVER_MAX,
                                           timeout=COVER_WAIT)
                              for u in todo], COVERS_AT_ONCE)
        for u, r in zip(todo, got):
            if r.status == 200 and _picture_kind(r.body):
                try:
                    platform.write_atomic(want[u], r.body)
                except OSError:
                    pass
    return {i: f for i, f in which.items() if os.path.exists(f)}


def thumb_id(it):
    """the video whose thumbnail stands for @it (a video, Short, playlist)"""
    if sites.site_of(it["id"]) != "youtube":
        # the other sites': their own picture, by their id
        if site_picture(it["thumbnail"]) and (
                sites.valid_video_id(it["id"]) or
                sites.valid_channel_id(it["id"]) or
                sites.valid_playlist_id(it["id"])):
            return it["id"]
        return None
    if it.kind in ("video", "short"):
        return it["id"] if valid_video_id(it["id"]) else None
    if it.kind == "playlist":
        # the picture of a playlist is that of one of its videos
        prefix = "https://i.ytimg.com/vi/"
        url = it["thumbnail"] or ""
        if url.startswith(prefix) and url[len(prefix) + 11:][:1] == "/":
            ident = url[len(prefix):len(prefix) + 11]
            return ident if valid_video_id(ident) else None
    return None


def detect():
    """what the terminal shows best, from its name and environment"""
    env = os.environ
    term = env.get("TERM", "")
    prog = env.get("TERM_PROGRAM", "")
    if (prog == "ghostty" or term in ("xterm-ghostty", "xterm-kitty") or
            env.get("KITTY_WINDOW_ID") or env.get("KONSOLE_VERSION") or
            prog == "WezTerm"):
        return "kitty"
    if prog == "iTerm.app":
        return "iterm2"
    if term.startswith(("foot", "mlterm", "contour")) or prog in (
            "mintty",) or env.get("WT_SESSION"):
        return "sixel"
    return "blocks"


def _windows_vt():
    """have the Windows console obey escape sequences: whether it does"""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        out = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = wintypes.DWORD()
        if not k32.GetConsoleMode(out, ctypes.byref(mode)):
            return False
        # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return bool(mode.value & 4 or k32.SetConsoleMode(out,
                                                         mode.value | 4))
    except (AttributeError, OSError):
        return False


def colours():
    """the colours the terminal takes: 'full', '256' or '16'"""
    # Windows' consoles take them all (since Windows 10), and Windows
    # Terminal doesn't always say it is there (WT_SESSION)
    if os.environ.get("COLORTERM") in ("truecolor", "24bit") or \
            os.environ.get("WT_SESSION") or platform.WINDOWS:
        return "full"
    if "256" in os.environ.get("TERM", ""):
        return "256"
    return "16"


def cell_size():
    """(width, height) of a character cell in pixels, a guess if unknown"""
    if not platform.WINDOWS:
        try:
            import fcntl
            import struct
            import termios
            import sys
            ws = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ,
                             b"\0" * 8)
            rows, cols, xp, yp = struct.unpack("HHHH", ws)
            if cols and rows and xp and yp:
                w, h = xp // cols, yp // rows
                if w >= 2 and h >= 2:
                    return w, h
        except (OSError, ImportError, ValueError):
            pass
    # the usual shape: twice as high as wide
    return 10, 20


def fit(w, h, cols, rows, cw, ch):
    """the cells a @w x @h picture takes in @cols x @rows, keeping its shape"""
    ratio = (w / h) * (ch / cw)  # columns per row
    c = cols
    r = round(c / ratio)
    if r > rows:
        r = rows
        c = round(r * ratio)
    return max(1, min(cols, c)), max(1, min(rows, r))


# --- the pictures, as text ---------------------------------------------------

_SGR16 = [(0, 0, 0), (205, 0, 0), (0, 205, 0), (205, 205, 0), (0, 0, 238),
          (205, 0, 205), (0, 205, 205), (229, 229, 229), (127, 127, 127),
          (255, 0, 0), (0, 255, 0), (255, 255, 0), (92, 92, 255),
          (255, 0, 255), (0, 255, 255), (255, 255, 255)]


def _c256(r, g, b):
    def q(v):
        return 0 if v < 48 else 1 if v < 115 else (v - 35) // 40
    return 16 + 36 * q(r) + 6 * q(g) + q(b)


def _c16(r, g, b):
    best = min(range(16), key=lambda i: (_SGR16[i][0] - r) ** 2 +
               (_SGR16[i][1] - g) ** 2 + (_SGR16[i][2] - b) ** 2)
    return best


def _sgr(fg, bg, depth):
    if depth == "full":
        return f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};" \
               f"{bg[2]}m"
    if depth == "256":
        return f"\x1b[38;5;{_c256(*fg)};48;5;{_c256(*bg)}m"
    f, b = _c16(*fg), _c16(*bg)
    return f"\x1b[{30 + f if f < 8 else 82 + f};{40 + b if b < 8 else 92 + b}m"


def blocks_pillow(img, cols, rows, depth):
    """half blocks: the top pixel in front, the one under it behind"""
    img = img.convert("RGB").resize((cols, rows * 2))
    px = img.load()
    out = []
    for y in range(rows):
        line = []
        last = None
        for x in range(cols):
            fg, bg = px[x, 2 * y], px[x, 2 * y + 1]
            s = _sgr(fg, bg, depth)
            if s != last:
                line.append(s)
                last = s
            line.append("▀")
        line.append("\x1b[0m")
        out.append("".join(line))
    return "\n".join(out)


# mosaics: a character for each pattern of pixels in front, bit i set
# for the i-th pixel of the character, row by row, 2 a row:
#   0 1
#   2 3      (quarters: 2 rows)
#   4 5
#   6 7      (octants: 4 rows)
QUARTERS = (" \u2598\u259d\u2580\u2596\u258c\u259e\u259b"
            "\u2597\u259a\u2590\u259c\u2584\u2599\u259f\u2588")
# octants (Unicode 16): 230 at U+1CD00.., in the order of their patterns;
# the 26 others were there before: these
_OCTANTS_ELSEWHERE = {
    0: 0x20, 1: 0x1CEA8, 2: 0x1CEAB, 3: 0x1FB82, 5: 0x2598, 10: 0x259D,
    15: 0x2580, 20: 0x1FBE6, 40: 0x1FBE7, 63: 0x1FB85, 64: 0x1CEA3,
    80: 0x2596, 85: 0x258C, 90: 0x259E, 95: 0x259B, 128: 0x1CEA0,
    160: 0x2597, 165: 0x259A, 170: 0x2590, 175: 0x259C, 192: 0x2582,
    240: 0x2584, 245: 0x2599, 250: 0x259F, 252: 0x2586, 255: 0x2588}


def _octants():
    out, nxt = [], 0x1CD00
    for m in range(256):
        if m in _OCTANTS_ELSEWHERE:
            out.append(chr(_OCTANTS_ELSEWHERE[m]))
        else:
            out.append(chr(nxt))
            nxt += 1
    return "".join(out)


OCTANTS = _octants()


def _mean(pixels):
    n = len(pixels)
    return (sum(p[0] for p in pixels) // n, sum(p[1] for p in pixels) // n,
            sum(p[2] for p in pixels) // n)


def blocks_mosaic(img, cols, rows, depth, tall=2):
    """2 x @tall pixels a character (quarters: 2, octants: 4), the lighter
    ones in front, the darker behind, each side in its mean colour"""
    from PIL import Image
    chars = OCTANTS if tall == 4 else QUARTERS
    full = (1 << 2 * tall) - 1
    img = img.convert("RGB").resize((cols * 2, rows * tall),
                                    Image.Resampling.LANCZOS)
    px = img.load()
    out = []
    for y in range(rows):
        line = []
        last = None
        top = y * tall
        for x in range(cols):
            left = 2 * x
            p = [px[left + i % 2, top + i // 2] for i in range(2 * tall)]
            lum = [3 * r + 6 * g + b for r, g, b in p]
            mid = sum(lum) / len(lum)
            mask = 0
            for i, v in enumerate(lum):
                if v > mid:
                    mask |= 1 << i
            if mask in (0, full):  # all alike
                fg = bg = _mean(p)
                ch = "\u2580"
            else:
                fg = _mean([p[i] for i in range(2 * tall) if mask >> i & 1])
                bg = _mean([p[i] for i in range(2 * tall)
                            if not mask >> i & 1])
                ch = chars[mask]
            s = _sgr(fg, bg, depth)
            if s != last:
                line.append(s)
                last = s
            line.append(ch)
        line.append("\x1b[0m")
        out.append("".join(line))
    return "\n".join(out)


def blocks_quarters(img, cols, rows, depth):
    """quarter blocks: 2 x 2 pixels a character"""
    return blocks_mosaic(img, cols, rows, depth, 2)


def blocks_octants(img, cols, rows, depth):
    """octants: 2 x 4 pixels a character (fonts of 2024 on: Cascadia,
    Windows Terminal's)"""
    return blocks_mosaic(img, cols, rows, depth, 4)


VTE_OCTANTS = 8000  # VTE 0.80 (2025) on: it draws octants itself


def octants_shown():
    """whether the terminal shows octants, as far as one can tell: Windows
    Terminal (its font, Cascadia, has them), and the terminals that draw
    them themselves whatever the font: VTE's (GNOME Terminal, Xfce
    Terminal, Tilix, Terminator...), Ghostty, kitty. Not Konsole: it
    draws them badly"""
    env = os.environ
    if platform.WINDOWS or env.get("WT_SESSION"):
        return True
    try:
        if int(env.get("VTE_VERSION", "0")) >= VTE_OCTANTS:
            return True
    except ValueError:
        pass
    return env.get("TERM") in ("xterm-ghostty", "xterm-kitty") or \
        env.get("TERM_PROGRAM") == "ghostty"


def kitty(img, cols, rows, cw, ch):
    """kitty's own images: a PNG in pieces of 4096 bytes"""
    img = img.convert("RGB").resize((cols * cw, rows * ch))
    b = io.BytesIO()
    img.save(b, "PNG")
    data = base64.b64encode(b.getvalue()).decode()
    parts = [data[i:i + 4096] for i in range(0, len(data), 4096)]
    out = []
    for i, p in enumerate(parts):
        more = 1 if i < len(parts) - 1 else 0
        if i == 0:
            out.append(f"\x1b_Ga=T,f=100,q=2,c={cols},r={rows},m={more};"
                       f"{p}\x1b\\")
        else:
            out.append(f"\x1b_Gm={more};{p}\x1b\\")
    return "".join(out)


def iterm2(jpeg, cols, rows):
    """iTerm2's images: the file as it is"""
    return (f"\x1b]1337;File=inline=1;size={len(jpeg)};width={cols};"
            f"height={rows};preserveAspectRatio=1:"
            f"{base64.b64encode(jpeg).decode()}\a")


def sixel(img, cols, rows, cw, ch):
    """sixels: six rows of pixels a line, 255 colours"""
    w, h = cols * cw, rows * ch
    img = img.convert("RGB").resize((w, h)).quantize(255)
    pal = img.getpalette()[:255 * 3]
    px = img.load()
    out = ["\x1bPq", f'"1;1;{w};{h}']
    ncol = len(pal) // 3
    for i in range(ncol):
        r, g, b = pal[3 * i:3 * i + 3]
        out.append(f"#{i};2;{r * 100 // 255};{g * 100 // 255};"
                   f"{b * 100 // 255}")
    for band in range(0, h, 6):
        used = {}
        for x in range(w):
            for dy in range(6):
                y = band + dy
                if y < h:
                    used.setdefault(px[x, y], None)
        first = True
        for c in used:
            if not first:
                out.append("$")
            first = False
            out.append(f"#{c}")
            run_ch, run_n = None, 0
            row = []
            for x in range(w):
                bits = 0
                for dy in range(6):
                    y = band + dy
                    if y < h and px[x, y] == c:
                        bits |= 1 << dy
                chr_ = chr(63 + bits)
                if chr_ == run_ch:
                    run_n += 1
                else:
                    if run_ch:
                        row.append(f"!{run_n}{run_ch}" if run_n > 3
                                   else run_ch * run_n)
                    run_ch, run_n = chr_, 1
            if run_ch:
                row.append(f"!{run_n}{run_ch}" if run_n > 3
                           else run_ch * run_n)
            out.append("".join(row))
        out.append("-")
    out.append("\x1b\\")
    return "".join(out)


def blocks_chafa(chafa, path, cols, rows, depth):
    try:
        p = subprocess.run(
            [chafa, "--format=symbols", f"--size={cols}x{rows}",
             "--stretch", "--symbols=block+border+space-wide",
             f"--colors={depth}", "--animate=off", "--polite=on", path],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
            **platform._popen_flags(False))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode:
        return None
    text = p.stdout.decode("utf-8", "replace").rstrip("\n")
    # only colours and characters: what ncurses wouldn't expect goes
    return text.replace("\x1b[?25l", "").replace("\x1b[?25h", "")


class Thumbs:
    def __init__(self, mode="auto"):
        """@mode: a setting's value; Unavailable when nothing can show"""
        if mode == "no":
            raise Unavailable("off in the settings")
        try:
            import PIL.Image  # noqa: F401
        except ImportError:
            raise Unavailable("Pillow is missing (pip install pillow)") \
                from None
        if platform.WINDOWS and not _windows_vt():
            raise Unavailable("this console doesn't take escape sequences")
        self.mode = detect() if mode == "auto" else mode
        self.depth = colours()
        self.chafa = platform.find_program("chafa")
        self.tmux = bool(os.environ.get("TMUX"))
        base = os.environ.get("VTS_IMAGE_URL", "")
        self.base = base if base.startswith(("http://", "https://")) \
            else DEFAULT_IMAGE_BASE
        d = platform.cache_dir()
        if not d:
            raise Unavailable("no folder for them")
        self.dir = os.path.join(d, "thumbs")
        try:
            platform.mkdirs(self.dir)
        except OSError as e:
            raise Unavailable(f"{self.dir}: {e.strerror}") from None
        platform.prune_dir(self.dir, KEEP_DAYS * 86400)
        self._lock = threading.Lock()
        self._pending = {}
        self._done = []
        self._failed = {}  # id -> when to try again, None: never
        self._tries = {}  # id -> failed downloads that may pass
        self._rendered = {}  # (id, cols, rows, cell) -> Thumb
        self._urls = {}  # Twitch's and SOOP's: id -> their picture's address
        self._order = []
        self._memory = {}  # an add-on's pictures: id -> their bytes

    def close(self):
        # the downloads under way: daemon threads, left to the exit (a
        # pool's threads would hold vts open until they end)
        pass

    def busy(self):
        return bool(self._pending)

    def _path(self, ident):
        # no ":" in a file name (Windows)
        return os.path.join(self.dir, f"{ident.replace(':', '_')}.jpg")

    def _download(self, ident):
        url = self._urls.get(ident) or f"{self.base}/vi/{ident}/mqdefault.jpg"
        if self.base != DEFAULT_IMAGE_BASE and not url.startswith(self.base):
            # the tests' pictures: the other sites' from there too
            url = f"{self.base}/vi/sitepicture/mqdefault.jpg"
        r = http.fetch(http.Request(url, max_size=MAX_FILE, retries=RETRIES))
        why = None
        again = False  # a failure that may pass: asked again later
        if r.error:
            why = r.message
            again = r.error in (http.TIMEOUT_ERR, http.NOT_FOUND,
                                http.REFUSED, http.RESET, http.OTHER)
        elif r.status != 200:
            why = f"HTTP {r.status}"
            again = r.status in (408, 429) or r.status >= 500
        elif not _image(r.body):
            why = "not a picture vts can show"
        if not why and _private(ident):
            with self._lock:
                self._memory[ident] = r.body
        elif not why:
            try:
                platform.write_atomic(self._path(ident), r.body)
            except OSError as e:
                why = e.strerror
        with self._lock:
            self._done.append((ident, why, again))

    def poll(self):
        """take in the downloads that ended: how many"""
        with self._lock:
            done, self._done = self._done, []
        for ident, why, again in done:
            self._pending.pop(ident, None)
            if not why:
                self._tries.pop(ident, None)
                continue
            if not _private(ident):
                log.dbg(f"thumbnail {ident}: {why}")
            tries = self._tries.get(ident, 0) + 1
            self._tries[ident] = tries
            self._failed[ident] = time.monotonic() + TRY_AGAIN * tries \
                if again and tries < MAX_TRIES else None
        return len(done)

    def get(self, ident, cols, rows, url=None):
        """
        the thumbnail of @ident fitted in @cols x @rows cells: a Thumb,
        None while it is being downloaded, False if there is none (@url:
        where a Twitch or SOOP picture is)
        """
        if cols < 1 or rows < 1:
            return False
        fresh = 0
        if sites.site_of(ident) != "youtube":
            if not site_picture(url):
                return False
            self._urls[ident] = url
            if sites.is_live(ident):
                # a live stream's preview changes: again now and then
                fresh = int(time.time() // LIVE_FRESH)
                self._fresh(ident)
        elif not valid_video_id(ident):
            return False
        cw, ch = cell_size()
        key = (ident, cols, rows, cw, ch, fresh)
        t = self._rendered.get(key)
        if t:
            return t
        if ident in self._failed:
            when = self._failed[ident]
            if when is None or time.monotonic() < when:
                return False
            del self._failed[ident]  # its time to try again
        if ident in self._pending:
            return None
        path = None if _private(ident) else self._path(ident)
        try:
            if path is None:
                with self._lock:
                    data = self._memory.get(ident)
                if data is None:
                    raise FileNotFoundError(ident)
            else:
                data = platform.read_file(path, MAX_FILE, binary=True)
        except FileNotFoundError:
            if len(self._pending) < MAX_DOWNLOADS:
                t = threading.Thread(target=self._download, args=(ident,),
                                     daemon=True)
                self._pending[ident] = t
                t.start()
            return None
        except (OSError, ValueError):
            self._failed[ident] = None
            return False
        t = self._render(data, path, cols, rows, cw, ch)
        if not t:
            # broken: try once more from YouTube the next time
            try:
                if path:
                    os.unlink(path)
            except OSError:
                pass
            self._failed[ident] = None
            return False
        self._rendered[key] = t
        self._order.append(key)
        if len(self._order) > MAX_RENDERED:
            self._rendered.pop(self._order.pop(0), None)
        return t

    def forget_private(self):
        """an add-on's pictures gone from memory (it was closed)"""
        with self._lock:
            self._memory.clear()
        for key in [k for k in self._rendered if _private(k[0])]:
            self._rendered.pop(key, None)
        self._order = [k for k in self._order if k in self._rendered]
        for ident in [i for i in self._urls if _private(i)]:
            self._urls.pop(ident, None)
        self._failed = {i: w for i, w in self._failed.items()
                        if not _private(i)}
        self._tries = {i: n for i, n in self._tries.items()
                       if not _private(i)}

    def _fresh(self, ident):
        """a live stream's preview older than LIVE_FRESH: fetched again"""
        try:
            old = time.time() - os.path.getmtime(self._path(ident)) > \
                LIVE_FRESH
        except OSError:
            return
        if old and ident not in self._pending:
            try:
                os.unlink(self._path(ident))
            except OSError:
                pass
            self._failed.pop(ident, None)

    def _render(self, data, path, cols, rows, cw, ch):
        from PIL import Image
        try:
            img = Image.open(io.BytesIO(data))
            fmt = img.format
            w, h = img.size
            if fmt not in FORMATS or max(w, h) > MAX_SIDE or \
                    w * h > MAX_PIXELS:
                return None
            c, r = fit(w, h, cols, rows, cw, ch)
            if fmt == "JPEG":
                # a big one decoded smaller at once
                img.draft("RGB", (c * cw, r * ch))
            img.load()  # a GIF: its first picture
            if img.mode != "RGB":
                img = img.convert("RGB")
            # no bigger than what is drawn
            img.thumbnail((max(1, c * cw), max(1, r * ch)))
        except (OSError, ValueError, EOFError, SyntaxError,
                Image.DecompressionBombError):
            return None
        if self.mode == "kitty":
            text = kitty(img, c, r, cw, ch)
        elif self.mode == "iterm2":
            if fmt not in ("JPEG", "PNG") or len(data) > 512 * 1024:
                # what any iTerm2 shows, and not megabytes of it
                out = io.BytesIO()
                img.save(out, "JPEG", quality=88)
                data = out.getvalue()
            text = iterm2(data, c, r)
        elif self.mode == "sixel":
            text = sixel(img, c, r, cw, ch)
        elif self.mode == "half-blocks":
            return Thumb(blocks_pillow(img, c, r, self.depth), c, r, True)
        elif self.mode == "quarters":
            return Thumb(blocks_quarters(img, c, r, self.depth), c, r, True)
        elif self.mode == "octants" or octants_shown():
            return Thumb(blocks_octants(img, c, r, self.depth), c, r, True)
        else:
            text = None
            if self.chafa and path:
                text = blocks_chafa(self.chafa, path, c, r, self.depth)
            if not text:
                text = blocks_quarters(img, c, r, self.depth)
            return Thumb(text, c, r, True)
        if self.tmux:
            # through tmux to the terminal
            text = "\x1bPtmux;" + text.replace("\x1b", "\x1b\x1b") + "\x1b\\"
        return Thumb(text, c, r, False)
