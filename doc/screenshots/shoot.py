#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Make the screenshots of the README: runs vts on a pseudo terminal against
the test server (the recorded answers of YouTube, Twitch, SOOP,
SoundCloud, YouTube Music and the radio directories, made-up thumbnails;
tests/fake_mpv.py plays), reads its screen with
pyte and writes each one as an SVG picture (and as PNG, for pages that
don't show SVG, when rsvg-convert is there).

usage: shoot.py VTS [OUTDIR]   (OUTDIR: this folder)
"""
import os
import pty
import fcntl
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
from xml.sax.saxutils import escape

import pyte

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "..", "..", "tests")
COLS, ROWS = 120, 32
CELL_W, CELL_H, FONT = 8.4, 17, 14

# a dark theme for the 16 colours, then the terminal's own
PALETTE = {
    "black": "#1d1f21", "red": "#e2504c", "green": "#98c379",
    "brown": "#e5c07b", "yellow": "#e5c07b", "blue": "#61afef",
    "magenta": "#c678dd", "cyan": "#7ec7d6", "white": "#d0d0d0",
}
FG, BG = "#d0d0d0", "#16181c"


def colour(name, default):
    if name == "default":
        return default
    if name in PALETTE:
        return PALETTE[name]
    if len(name) == 6:
        return "#" + name
    return default


def svg(screen, title):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'width="{COLS * CELL_W + 24:.0f}" height="{ROWS * CELL_H + 52}" '
           f'font-family="DejaVu Sans Mono, Menlo, Consolas, monospace" '
           f'font-size="{FONT}">',
           f'<title>{escape(title)}</title>',
           f'<rect width="100%" height="100%" rx="8" fill="{BG}"/>',
           '<circle cx="18" cy="16" r="5" fill="#ed6a5e"/>'
           '<circle cx="34" cy="16" r="5" fill="#f5bf4f"/>'
           '<circle cx="50" cy="16" r="5" fill="#61c554"/>',
           '<g transform="translate(12,32)">']
    for y in range(ROWS):
        line = screen.buffer[y]
        x = 0
        while x < COLS:
            ch = line[x]
            fg, bg = colour(ch.fg, FG), colour(ch.bg, BG)
            if ch.reverse:
                fg, bg = (bg if ch.bg != "default" else BG,
                          fg if ch.fg != "default" else FG)
            # a run of cells with the same look
            run = x + 1
            while run < COLS and (line[run].fg, line[run].bg,
                                  line[run].bold, line[run].reverse) == \
                    (ch.fg, ch.bg, ch.bold, ch.reverse):
                run += 1
            if bg != BG:
                out.append(f'<rect x="{x * CELL_W:.1f}" y="{y * CELL_H}" '
                           f'width="{(run - x) * CELL_W + 0.6:.1f}" '
                           f'height="{CELL_H + 0.5}" fill="{bg}"/>')
            for i in range(x, run):
                c = line[i].data
                if not c or c == " ":
                    continue
                if 0x2580 <= ord(c[0]) <= 0x259f:
                    # block characters: drawn, fonts differ too much
                    out.append(block(c, i, y, fg))
                    continue
                weight = ' font-weight="bold"' if ch.bold else ""
                out.append(f'<text x="{i * CELL_W:.1f}" '
                           f'y="{y * CELL_H + 13}" fill="{fg}"{weight}>'
                           f'{escape(c)}</text>')
            x = run
    out.append("</g></svg>")
    return "\n".join(out) + "\n"


def block(c, x, y, fg):
    """the block elements as rectangles of the cell"""
    cp = ord(c)
    x0, y0 = x * CELL_W, y * CELL_H
    w, h = CELL_W + 0.6, CELL_H + 0.5
    if cp == 0x2580:                       # upper half
        r = [(0, 0, 1, 0.5)]
    elif 0x2581 <= cp <= 0x2588:           # lower eighths
        f = (cp - 0x2580) / 8
        r = [(0, 1 - f, 1, f)]
    elif 0x2589 <= cp <= 0x258f:           # left eighths
        f = (0x2590 - cp) / 8
        r = [(0, 0, f, 1)]
    elif cp == 0x2590:
        r = [(0.5, 0, 0.5, 1)]
    elif cp == 0x2594:
        r = [(0, 0, 1, 0.125)]
    elif cp == 0x2595:
        r = [(0.875, 0, 0.125, 1)]
    else:                                  # quadrants
        q = {0x2596: "3", 0x2597: "4", 0x2598: "1", 0x2599: "134",
             0x259a: "14", 0x259b: "123", 0x259c: "124", 0x259d: "2",
             0x259e: "23", 0x259f: "234"}.get(cp, "1234")
        pos = {"1": (0, 0), "2": (0.5, 0), "3": (0, 0.5), "4": (0.5, 0.5)}
        r = [(*pos[k], 0.5, 0.5) for k in q]
    return "".join(f'<rect x="{x0 + a * w:.1f}" y="{y0 + b * h:.1f}" '
                   f'width="{c_ * w:.1f}" height="{d * h:.1f}" fill="{fg}"/>'
                   for a, b, c_, d in r)


class Term:
    def __init__(self, vts, env):
        sys.path.insert(0, TESTS)
        from test_cli import teach_pyte
        teach_pyte(pyte)
        self.screen = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execve(vts, [vts], env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ,
                    struct.pack("HHHH", ROWS, COLS, 0, 0))

    def text(self):
        return "\n".join(self.screen.display)

    def pump(self, until=None, timeout=6.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    self.stream.feed(os.read(self.fd, 1 << 16))
                except OSError:
                    return
            if until and until in self.text():
                # let the rest of the screen arrive
                self.pump(None, 0.6)
                return
        if until:
            sys.exit(f"never shown: {until!r}\n{self.text()}")

    def keys(self, k, until=None):
        os.write(self.fd, k.encode())
        self.pump(until)


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__.strip())
    vts = os.path.abspath(sys.argv[1])
    outdir = sys.argv[2] if len(sys.argv) == 3 else HERE
    work = tempfile.mkdtemp(prefix="vts-shots-")
    port = os.path.join(work, "port")
    server = subprocess.Popen([sys.executable,
                               os.path.join(TESTS, "fake_server.py"), port,
                               os.path.join(TESTS, "fixtures", "youtube")])
    while not os.path.exists(port):
        time.sleep(0.05)
    url = "http://127.0.0.1:" + open(port).read().strip()
    env = {"PATH": os.environ["PATH"], "HOME": work, "LANG": "en_US.UTF-8",
           "TERM": "xterm-256color", "COLORTERM": "truecolor",
           "XDG_CONFIG_HOME": os.path.join(work, ".config"),
           "XDG_DATA_HOME": os.path.join(work, ".local", "share"),
           "XDG_CACHE_HOME": os.path.join(work, ".cache"),
           "XDG_RUNTIME_DIR": os.path.join(work, "run"),
           "VTS_BASE_URL": url, "VTS_IMAGE_URL": url,
           "VTS_TWITCH_URL": url + "/gql", "VTS_SOOP_URL": url,
           "VTS_SOUNDCLOUD_URL": url, "VTS_YTMUSIC_URL": url,
           "VTS_RADIO_URL": url,
           # the radio's player: what it says it plays, 12:34 in
           "FAKE_PLAN": "[[754, 0]]", "FAKE_WAIT": "1",
           "FAKE_METADATA": '{"icy-title": "Massive Attack - Teardrop"}'}
    conf = os.path.join(work, ".config", "vts")
    os.makedirs(conf)
    with open(os.path.join(conf, "config"), "w") as f:
        f.write(f"player = {os.path.join(TESTS, 'fake_mpv.py')}\n")
    # a favourite, so Home has something
    subprocess.run([vts, "fav", "add", "-g", "Science", "@kurzgesagt"],
                   env=env, check=True, capture_output=True)
    subprocess.run([vts, "check", "-q", "-n"], env=env,
                   capture_output=True)

    shots = []
    t = Term(vts, env)
    try:
        t.pump("Kurzgesagt")
        shots.append(("home", "vts: Home", svg(t.screen, "Home")))
        t.keys("/", None)
        t.keys("linus tor", "linus torvalds interview")
        shots.append(("suggestions", "vts: search suggestions",
                      svg(t.screen, "Suggestions")))
        t.keys("\x15linus torvalds\r", "53:44")
        t.pump(None, 2)
        shots.append(("search", "vts: search results",
                      svg(t.screen, "Search results")))
        t.keys("\r", "Up next")
        t.pump(None, 2)
        shots.append(("video", "vts: a video page",
                      svg(t.screen, "A video page")))
        t.keys("4", "Saved in")
        # down to YouTube's quality
        for _ in range(60):
            if "The highest quality" in t.text():
                break
            os.write(t.fd, b"j")
            t.pump(None, 0.2)
        t.pump("The highest quality")
        shots.append(("settings", "vts: the settings",
                      svg(t.screen, "Settings")))
        # Twitch: two favourites, one live
        t.keys("1b", "No Twitch favourites yet.")
        t.keys("/", "Find a Twitch channel")
        t.keys("esl_sc2\r", "watching")
        t.keys("f", "is a favourite")
        t.keys("/", "Find a Twitch channel")
        t.keys("comebacktv\r", "followers")
        t.keys("f", "is a favourite")
        # a category kept: its most watched streams under them
        t.keys("/", "Find a Twitch channel")
        t.keys("starcraft\r", "Categories")
        t.keys("j", None)
        t.keys("f", "on Twitch's Home")
        t.keys("1", "Top in")
        t.pump(None, 2)
        shots.append(("twitch", "vts: Twitch's Home",
                      svg(t.screen, "Twitch")))
        # SOOP: a channel, live, and its past broadcasts
        t.keys("b", "No SOOP favourites yet.")
        t.keys("/", "Find a SOOP channel")
        t.keys("김정우\r", "effort김정우")
        t.keys("\r", "fans")
        t.pump(None, 2)
        shots.append(("soop", "vts: a SOOP channel",
                      svg(t.screen, "SOOP")))
        # SoundCloud: an artist's page, its tabs
        t.keys("\x1b4", "No SoundCloud artists yet.")
        t.keys("/", "Find a SoundCloud artist")
        t.keys("flume\r", "followers")
        t.keys("\r", "Tracks  Popular")
        t.keys("\t", "Never Be Like You")
        t.pump(None, 2)
        shots.append(("soundcloud", "vts: a SoundCloud artist",
                      svg(t.screen, "SoundCloud")))
        # Live now: favourites of three sites, those live
        favs = os.path.join(work, "favourites.csv")
        with open(favs, "w") as f:
            f.write("Channel Id,Channel Url,Channel Title\n"
                    "UCSJ4gkVC6NrvII8umztf0Ow,,Lofi Girl\n"
                    "soop:momo130,,effort김정우\n")
        subprocess.run([vts, "fav", "import", favs], env=env, check=True,
                       capture_output=True)
        t.keys("\x1b1", None)
        t.keys("1", "Kurzgesagt")
        t.keys("L", "effort김정우")
        t.pump(None, 2)
        shots.append(("live", "vts: Live now",
                      svg(t.screen, "Live now")))
        # YouTube Music: an artist's page
        t.keys("\x1b5", "No YouTube Music artists yet.")
        t.keys("/", "Find a YouTube Music artist")
        t.keys("daft punk\r", "monthly audience")
        t.keys("\r", "Singles & EPs")
        t.pump(None, 2)
        shots.append(("ytmusic", "vts: a YouTube Music artist",
                      svg(t.screen, "YouTube Music")))
        # the Radio: a favourite station, one played (in Paris), its Home
        t.keys("\x1b6", "Countries")
        t.keys("/", "Find a radio station")
        t.keys("fip\r", "(and 2 more)")
        t.keys("f", "is a favourite")
        t.keys("/", "Find a radio station")
        t.keys("\x15franc\r", "3,056 stations")
        t.keys("\r", "Most listened")
        for _ in range(20):
            os.write(t.fd, b"j")
            t.pump(None, 0.05)
        t.keys("\r", "The stations of Paris")
        t.keys("\r", "Teardrop")
        t.keys("x", "Stopped")
        t.keys("j\r", "3615 Radio ♪")
        t.keys("1", "Played lately")
        t.pump(None, 2)
        shots.append(("radio", "vts: the Radio",
                      svg(t.screen, "Radio")))
        t.keys("x", "Stopped")
        # Home quits
        os.write(t.fd, b"q")
        os.waitpid(t.pid, 0)
    finally:
        server.terminate()
    import shutil
    png = shutil.which("rsvg-convert")
    for name, title, text in shots:
        path = os.path.join(outdir, name + ".svg")
        with open(path, "w") as f:
            f.write(text)
        print(f"{name}.svg  {title}")
        if png:
            subprocess.run([png, "-z", "1.5", "-o", path[:-4] + ".png",
                            path], check=True)


if __name__ == "__main__":
    main()
