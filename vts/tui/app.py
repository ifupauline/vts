# SPDX-License-Identifier: Apache-2.0
"""
The frame of the full screen app: the screens, lists, input, keys, the
player and the downloads. The screens themselves are in screens.py.
"""

import base64
import curses
import os
import sys
import threading
import time

from vts import (config, log, platform, player, sites, sponsorblock,
                 update, util)
from vts import text as T
from vts.library import EXISTS, WATCH_LATER, LibError, Library
from vts.rules import BadRules, Item, valid_channel_id
from vts.tui import draw as D
from vts.youtube import Client, YouTubeError

TICK = 0.25
MESSAGE_TIME = 4.0
STARTUP_MESSAGE_TIME = 20.0
DONE_MESSAGE_TIME = 10.0
BATCH_ASK = 50  # more videos than this: asked first
MAX_PLAYERS = 4  # playing at once (O)
SUGGEST_IDLE = 0.3
THUMB_TICK = 0.05  # while thumbnails are on their way
PANE_MIN_COLS = 100  # the preview needs a terminal this wide
MAX_DEPTH = 32
SEEK = 10  # seconds, , and .
QUALITY_SETTING = None  # as the settings say
RADIO_FALLBACKS = 4  # a station's qualities tried, the one asked first

_KEYS = {
    curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN", curses.KEY_LEFT: "LEFT",
    curses.KEY_RIGHT: "RIGHT", curses.KEY_NPAGE: "PGDN",
    curses.KEY_PPAGE: "PGUP", curses.KEY_HOME: "HOME", curses.KEY_END: "END",
    curses.KEY_ENTER: "ENTER", curses.KEY_BACKSPACE: "BACKSPACE",
    curses.KEY_DC: "DELETE", curses.KEY_BTAB: "BTAB",
    curses.KEY_MOUSE: "MOUSE", curses.KEY_RESIZE: "RESIZE",
}
_CHARS = {"\n": "ENTER", "\r": "ENTER", "\x7f": "BACKSPACE",
          "\x08": "BACKSPACE", "\x1b": "ESC"}
ENTER_KEYS = ("ENTER", "RIGHT", "l")
# Alt with a digit in PDCurses (Windows): ALT_0 to ALT_9
PDC_ALT_0 = 0x197


def read_key(timeout):
    """the next key, or None after @timeout seconds; Alt with a key as
    "M-1" """
    D.scr.timeout(int(timeout * 1000) if timeout >= 0 else -1)
    try:
        k = D.scr.get_wch()
    except curses.error:
        return None
    except KeyboardInterrupt:
        return "INTERRUPT"
    if isinstance(k, int):
        if platform.WINDOWS and PDC_ALT_0 <= k <= PDC_ALT_0 + 9:
            return f"M-{k - PDC_ALT_0}"
        return _KEYS.get(k, f"KEY{k}")
    if k == "\x1b":
        # terminals send Alt+1 as Esc then 1, together
        D.scr.timeout(0)
        try:
            k2 = D.scr.get_wch()
        except (curses.error, KeyboardInterrupt):
            return "ESC"
        if isinstance(k2, str) and k2.isprintable() and k2 != " ":
            return f"M-{k2}"
        try:
            (curses.ungetch if isinstance(k2, int) else curses.unget_wch)(k2)
        except (curses.error, OverflowError):
            pass
        return "ESC"
    return _CHARS.get(k, k)


# Esc twice within this (seconds), on an add-on's site: closed
PANIC_TIME = 0.5
# Alt+1 to Alt+6: the site
ALT_SITES = {f"M-{i + 1}": s for i, s in enumerate(sites.SITES)}
# in the top bar
SHORT_NAMES = {"ytmusic": "YT Music"}


def as_live(it):
    """a Twitch or SOOP channel that is live: its live stream; else @it"""
    if it.kind != "channel" or "live" not in it.f:
        return it
    site, what, name = sites.split(it["id"])
    if site == "youtube" or what:
        return it
    from vts.rules import Item
    return Item("video", id=sites.live_id(site, name),
                title=it["stream_title"] or it["title"], channel=it["title"],
                channel_id=it["id"], views=it["views"], game=it["game"],
                thumbnail=it["stream_thumbnail"], live=True)


def height(q):
    """a quality of the settings of Twitch or SOOP (best, 720, audio) as
    the app's quality"""
    if q == "best":
        return config.QUALITY_BEST
    if q == "audio":
        return config.QUALITY_AUDIO
    return int(q)


def live_label(q):
    """ "best", "720p", "sound only" """
    return {"best": "best", "audio": "sound only"}.get(q, f"{q}p")


# a channel's tabs, in "Download all of Kurzgesagt, videos"
TAB_LABELS = {"videos": "videos", "shorts": "Shorts", "live": "live streams"}


class DownloadJob:
    def __init__(self, dl, item, folder, label):
        self.dl = dl
        self.item = item
        self.title = item.get("title")
        self.folder = folder
        self.label = label
        # an add-on's: seen only while it is open, kept in no list
        self.private = bool(item.f.get("private"))

    def state(self):
        """ "45% 2.1 MB/s 0:32 left" for the top bar"""
        p = self.dl.progress
        if getattr(self.dl, "recording", False):
            # how long, how big
            return (f"● rec {util.format_time(time.time() - self.dl.started)}"
                    f" {p.done / 1e6:.1f} MB")
        if p.finishing:
            return "finishing"
        if not p.files:
            return "starting"
        s = (f"{int(p.done * 100 / p.total)}%" if p.total > 0
             else f"{p.done / 1e6:.1f} MB")
        if p.files > 1:
            s += f" (part {p.files})"
        if p.items > 1:
            s = f"{p.item}/{p.items} " + s
        if p.speed > 0:
            s += f" {p.speed / 1e6:.1f} MB/s"
        if p.eta >= 0:
            s += f" {util.format_time(p.eta)} left"
        return s


class Shown:
    """the thumbnail on the screen, if any"""

    def __init__(self, ident=None, y=0, x=0, thumb=None):
        self.ident = ident
        self.y = y
        self.x = x
        self.thumb = thumb

    def same(self, o):
        return (self.ident == o.ident and (not self.ident or (
            self.y == o.y and self.x == o.x and self.thumb is o.thumb)))


HELP = (
    "Moving around",
    "  Up/Down j/k, PgUp/PgDn, Home/End g/G   move in the list",
    "  Enter                                   open",
    "  Backspace h Esc                         back",
    "  1 Home  2 Favourites  3 Library  4 Settings  L live now",
    "  b                                       the next site: YouTube,"
    " Twitch, SOOP, SoundCloud, YT Music, Radio",
    "  Alt+1 to Alt+6                          YouTube, Twitch, SOOP, "
    "SoundCloud, YT Music, Radio",
    "  /  s                                    search (recent ones first)",
    "  r                                       refresh (on a Home: also "
    "new videos, tracks, past broadcasts, who is live)",
    "On a video",
    "  p  play        P  play all from here   a  sound only",
    "  Q  play in a quality you choose        d  download (video or sound)",
    "  u  play with the subtitles you choose  A  add to what plays",
    "  O  play it beside what plays (up to 4) W  what plays: choose, "
    "pause, stop",
    "  w  Watch later +  add to a playlist    y  copy the link",
    "  c  its channel f  favourite channel    R  a Twitch live stream "
    "from its start",
    "  Y  the lyrics of a YouTube Music song (or of the one playing)",
    "While playing",
    "  Space  pause   < >  previous, next     x  stop",
    "  , .  back, forward 10 s   9 0  volume   m  mute",
    "  T  go to a chapter   V  another quality   u  other subtitles",
    "Downloads, recordings: X (or a click on them in the top bar) stops "
    "one",
    "On a video page: C comments  t chapters  D whole description",
    "On a channel: Tab next tab, / search in it, f favourite",
    "On a playlist (yours too), a channel: D downloads all of it (or of "
    "the tab)",
    "In your lists, History, Favourites, Downloads: - or Delete removes",
    "In History: C clears it all",
    "In Favourites: N add a channel, i import, e export",
    "In Settings: Enter change, d the default, Update now, Check now",
    "q quit   ? this help",
)


class App:
    def __init__(self, cfg, lib, yt):
        self.cfg = cfg
        self.lib = lib
        self.yt = yt
        self.stack = []
        self.player = None  # the one the keys act on
        self.others = []  # those playing beside it (O), the last chosen last
        self.playing = None  # title of what plays
        self.quality = cfg.quality  # and in which quality
        self.sound = cfg.sound_quality  # of the sound, for the sound only
        self.subs = ""  # with which subtitles ("" as the settings say)
        self.no_subs = False  # or none
        self.downloads = []  # DownloadJob
        # the list D kept until 2026-12-22 (downloads_skip): downloads
        # remember nothing now
        d = platform.data_dir()
        if d:
            try:
                os.remove(os.path.join(d, "downloaded.txt"))
            except OSError:
                pass
        self.downloads_x = None  # where they are in the top bar
        self.message = ""
        self.message_error = False
        self.message_until = 0.0
        self.cols = 80  # for the screen's own drawing: less with the pane
        self.quit = False
        self.help = False
        self.overlay = False  # a prompt or a menu over the screen
        self.thumbs = None
        self.shown = Shown()
        self.entry_y = []  # where each entry was drawn, for the mouse
        self.entry_first = 0
        self.live = None  # the quality of the live stream that plays
        self.streamlink_now = False  # Update now: Streamlink when it quits
        self.site = "youtube"  # the one shown: in sites.SITES
        self.stacks = {}  # site -> its screens, while another is shown
        self.marks = {}  # video id -> (position, length, watched)
        self.chapters = {}  # video id -> chapters, for T
        self._updating = None
        self.addon = None  # what an open add-on brought, until vts quits
        self.kept_here = []  # its temporary playlist: in memory only
        self._esc_at = 0.0

    # --- screens -----------------------------------------------------------

    # --- sites: YouTube, Twitch, SOOP, SoundCloud, YouTube Music --------

    def home_of(self, site):
        """the Home of @site"""
        from vts.tui import screens as S
        if self.addon and site == self.addon.key:
            return self.addon.home(self)
        if site == "radio":
            from vts.tui import radio as R
            return R.home(self)
        return S.home(self) if site == "youtube" else S.site_home(self, site)

    def go_site(self, site):
        """to @site, where it was left (its Home the first time)"""
        if site == self.site and self.stack:
            return
        self.hide_thumb()
        if self.stack:
            self.stacks[self.site] = self.stack
        self.site = site
        D.theme(site)
        self.stack = self.stacks.get(site) or []
        if not self.stack:
            self.root(self.home_of(site))
        elif site in sites.LIVE_SITES and len(self.stack) == 1:
            # who is live now, not when it was left (r looks for new past
            # broadcasts too)
            self.stack[0].load(self)
        if site in sites.SITES:
            save_last_site(site)

    # --- add-ons -------------------------------------------------------------

    def open_addon(self, text):
        """the add-on @text is the key of opened, as one more site until
        vts quits: whether it was one"""
        from vts import addons, thumbs
        got = addons.open_with(text)
        if not got:
            return False
        if self.addon:
            self.go_site(self.addon.key)
            return True
        opened, by_phrase = got
        if not by_phrase and not self.choose_passphrase(opened):
            return True
        try:
            a = opened.load()
        except Exception as e:  # noqa: BLE001 an add-on's own trouble
            self.say(f"It didn't open ({type(e).__name__})", True)
            return True
        self.addon = a
        sites.add_extra(a.key, a.site, a.name)
        SHORT_NAMES[a.key] = a.short
        D.THEMES[a.key] = a.theme
        thumbs.allow_hosts(a.picture_hosts)
        self.go_site(a.key)
        return True

    def choose_passphrase(self, opened, again=False):
        """a passphrase chosen for @opened, typed twice: whether it was"""
        from vts import addons
        while True:
            one = self.prompt("A new passphrase" if not again else
                              "The new passphrase", secret=True)
            if not one or not one.strip():
                return False
            two = self.prompt("The same once more", secret=True)
            if two is None:
                return False
            if one.strip() == two.strip():
                break
            self.say("They differ: once more", True)
        try:
            opened.set_passphrase(one.strip())
        except addons.AddonError as e:
            self.say(str(e), True)
            return False
        self.say("From now on, that passphrase")
        return True

    def addon_key(self, s, key):
        """keys of an open add-on's pages, before the pages: + keeps a video
        in its temporary playlist (in memory, gone when it closes), 3 shows
        it, D downloads it, or all the videos of the page"""
        from vts.tui import screens as S
        it = s.selected() if s.items else None
        mine = it is not None and it.f.get("private") and \
            it.kind in ("video", "short")
        if key == "+" and mine:
            if any(k["id"] == it["id"] for k in self.kept_here):
                self.say("Already in the temporary playlist")
            else:
                self.kept_here.append(it)
                self.say(f"In the temporary playlist "
                         f"({len(self.kept_here)}): 3 shows it, gone when "
                         "this closes")
            return True
        if key == "3":
            self.root(S.KeptHere(self.kept_here))
            return True
        if key == "D":
            videos = [v for v in s.items if v.f.get("private") and
                      v.kind in ("video", "short")]
            if not videos:
                self.say("Nothing here to download", True)
            else:
                self.download_batch(s.title or "Videos", videos,
                                    self.addon.key, private=True)
            return True
        return False

    def lock(self):
        """the add-on closed: what plays of it stops, its site goes, back
        to YouTube's Home"""
        from vts import thumbs
        a = self.addon
        if not a:
            return
        for p in [p for p in self.others if p.private]:
            self.others.remove(p)
            p.finish()
        if self.player and self.player.private:
            self.stop_player(promote=True)
        self.kept_here.clear()
        self.hide_thumb()
        try:
            a.lock(self)
        except Exception:  # noqa: BLE001,S110 closed all the same
            pass
        if self.thumbs:
            self.thumbs.forget_private()
        thumbs.forget_hosts()
        self.stacks.pop(a.key, None)
        if self.site == a.key:
            self.stack = []
        self.site = None
        self.go_site("youtube")
        self.stack = self.stack[:1]
        sites.remove_extra(a.key)
        SHORT_NAMES.pop(a.key, None)
        D.THEMES.pop(a.key, None)
        self.addon = None
        self.message = ""

    def addon_settings(self):
        """the open add-on's own settings, for the Settings screen: Items
        whose data is what Enter does (with the app)"""
        if not self.addon:
            return []
        try:
            return list(self.addon.settings(self))
        except Exception:  # noqa: BLE001 none, then
            return []

    def shown_sites(self):
        """the sites of the top bar, that b goes through (the sites
        setting)"""
        want = self.cfg.sites.split(",")
        shown = [s for s in sites.SITES if s in want] or ["youtube"]
        return shown + [self.addon.key] if self.addon else shown

    def next_site(self):
        """b: the next of the sites shown"""
        shown = self.shown_sites()
        i = shown.index(self.site) if self.site in shown else -1
        self.go_site(shown[(i + 1) % len(shown)])

    def push(self, s):
        # a screen that couldn't load has already said why
        if s is None:
            return
        if len(self.stack) == MAX_DEPTH:
            # forget the oldest, keep the root
            del self.stack[1]
        self.stack.append(s)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    def root(self, s):
        if s is not None:
            self.stack = [s]

    def top(self):
        return self.stack[-1] if self.stack else None

    # --- messages ----------------------------------------------------------

    def say(self, msg, error=False, seconds=MESSAGE_TIME):
        self.message = T.clean(str(msg))
        self.message_error = error
        self.message_until = time.monotonic() + seconds

    def failed(self, e):
        self.say(str(e), True)

    def draw_bottom(self, s, error=False):
        y = D.lines() - 1
        D.clear_line(y)
        D.text(y, 0, s, D.cols(), D.pair(D.C_ERROR) | curses.A_BOLD
               if error else D.pair(D.C_DIM))

    @staticmethod
    def key_hints(hints):
        """("p", "play")... of "p play  Q quality ..." (two spaces between
        them; "Esc Esc" is one key)"""
        out = []
        for raw in hints.split("  "):
            seg = raw.strip()
            if not seg:
                continue
            if seg.startswith("Esc Esc "):
                key, desc = "Esc Esc", seg[8:]
            else:
                key, _, desc = seg.partition(" ")
            out.append((key, desc))
        return out

    def draw_keys(self, y, x, hints, width, lines=1):
        """@hints with their keys as small tags and the words dim, from @y,
        @x, on up to @lines lines of @width: the lines it took"""
        tag = D.selected(accent=True) | curses.A_BOLD
        cx, used = x, 1
        for key, desc in self.key_hints(hints):
            kw, dw = T.width(key) + 2, T.width(desc)
            need = kw + (1 + dw if dw else 0)
            if cx > x and cx + need > x + width:
                if used == lines:
                    break
                used += 1
                cx = x
                y += 1
            if need > width:
                break
            D.text(y, cx, f" {key} ", kw, tag)
            if dw:
                D.text(y, cx + kw + 1, desc, dw, D.pair(D.C_DIM))
            cx += need + 2
        return used

    def stop_hint(self):
        """"X stop download  " first in the keys at the bottom while a
        download or a recording goes on"""
        jobs = [j for j in self.shown_downloads() if j.dl.running()]
        if not jobs:
            return ""
        if all(getattr(j.dl, "recording", False) for j in jobs):
            return "X stop recording  "
        return "X stop download  "

    def busy(self, what):
        """say "Loading..." now, before something that takes a while"""
        self.draw_bottom(what)
        D.refresh()

    # --- drawing -----------------------------------------------------------

    def draw_top(self):
        D.hline(0, 0, D.cols(), D.pair(D.C_BAR))
        # the sites, the one shown standing out, then where it is
        x = 0
        D.text(0, x, " vts ", D.cols(), D.pair(D.C_BAR) | curses.A_BOLD)
        x += 5
        shown = self.shown_sites()
        if self.site not in shown:
            shown = [s for s in sites.SITES if s in shown or
                     s == self.site]
        roomy = D.cols() >= 47 + sum(len(SHORT_NAMES.get(s, sites.NAMES[s]))
                                     + 2 for s in shown)
        for site in shown:
            if not roomy and site != self.site:
                continue
            name = f" {SHORT_NAMES.get(site, sites.NAMES[site])} "
            attr = D.pair(D.C_BAR) | (curses.A_REVERSE | curses.A_BOLD
                                      if site == self.site else 0)
            D.text(0, x, name, D.cols() - x, attr)
            x += len(name)
        left = "".join(f" › {s.title}" for s in self.stack)
        right = ""
        shown = self.shown_downloads()
        if shown:
            # the first one, and how many more
            right = "⬇ " + shown[0].state()
            if len(shown) > 1:
                right += f" +{len(shown) - 1}"
            right += " "
        # downloads first; where it is in what is left (at least its
        # start); what plays has a line of its own at the bottom
        room = max(0, D.cols() - x)
        w = min(T.width(right), max(room // 2, room - 18))
        D.text(0, x, left, D.cols() - x - w - 1,
               D.pair(D.C_BAR) | curses.A_BOLD)
        if w:
            D.text(0, D.cols() - w, right, w, D.pair(D.C_BAR))
        # where a click stops a download
        self.downloads_x = D.cols() - w if shown and w else None

    def draw_playing(self, y):
        """the line of what plays, at @y: play or pause, its title, how far
        (a bar), the time, the volume, how many play beside it"""
        p = self.player
        if not p:
            return
        cols = D.cols()
        bar = D.selected()
        D.hline(y, 0, cols, bar)
        _, pos, length = p.now()
        cur = p.current()
        title = self.playing or (cur.get("title") if cur is not None
                                 else "")
        radio = cur is not None and sites.is_radio(cur["id"])
        live = cur is not None and sites.is_live(cur["id"])
        if radio or live:
            # no length: how long it played (and the radio's song)
            when = ("LIVE " if live else "") + \
                util.format_time(max(0, pos))
            if radio and cur["now"]:
                title = f"{title} \u266a {cur['now']}"
        else:
            when = f"{util.format_time(max(0, pos))} / " + (
                util.format_time(length) if length else "--")
        extra = []
        if p.muted:
            extra.append("muted")
        elif p.volume is not None:
            extra.append(f"vol {int(p.volume)}")
        if self.others:
            extra.append(f"(+{len(self.others)})")
        right = "  ".join([when] + extra) + " "
        rw = T.width(right)
        mark = " \u275a\u275a " if p.paused else " \u25b6 "
        D.text(y, 0, mark, 4, D.selected(accent=True) | curses.A_BOLD)
        room = cols - 4 - rw - 1
        has_bar = not (radio or live) and length and room > 30
        tw = min(T.width(title), room - 22 if has_bar else room)
        D.text(y, 4, title, max(0, tw), bar | curses.A_BOLD)
        if has_bar:
            bw = room - tw - 2
            D.text(y, 4 + tw + 2, util.progress_bar(pos, length, bw), bw,
                   D.selected(accent=True))
        D.text(y, cols - rw, right, rw, D.selected(dim=True))

    def mark(self, it):
        """ "watched" or "stopped at 3:20" for a video in the history"""
        m = self.marks.get(it["id"])
        if not m or (it["published"] or "").startswith(("stopped at",
                                                        "watched")):
            return None
        pos, length, watched = m
        if watched:
            return "✓ watched"
        if pos > 0:
            return f"stopped at {util.format_time(pos)}"
        return None

    def badge(self, it):
        """ " LIVE " for a stream on now, " SOON " for one to come, or "" """
        if "live" in it.f:
            return " LIVE "
        if "upcoming" in it.f:
            return " SOON "
        return ""

    def draw_badge(self, y, x, it, width, selected=False):
        """the badge of @it at @y, @x: the columns it took, with a space"""
        b = self.badge(it)
        if not b or width < len(b) + 10:
            return 0
        if b == " LIVE ":
            attr = D.pair(D.C_LIVE) | curses.A_BOLD
        else:
            attr = D.pair(D.C_ACCENT) | curses.A_REVERSE
        D.put(y, x, b, attr)
        D.put(y, x + len(b), " ", D.selected() if selected else 0)
        return len(b) + 1

    def details(self, it, badge=False):
        """
        the second line of a result: what it is, how long, who, how seen
        (without "LIVE" or "upcoming" when the @badge says it)
        """
        def parts(*ss):
            return " · ".join(s for s in ss if s)
        other = sites.site_of(it["id"]) != "youtube"
        if sites.site_of(it["id"]) == "radio":
            if it.kind == "category":
                return it["views"] or ""
            # a station: where, how good, what it plays
            return parts(it["channel"], it["views"] or it["quality"],
                         it["genres"], "▶ playing" if self.radio_playing(it)
                         else None)
        if it.kind == "channel" and other:
            if "live" in it.f:
                return parts(None if badge else "LIVE", it["locked"],
                             it["game"], it["views"])
            # its handle only when it says more than its name
            handle = it["handle"] if (it["handle"] or "").lower() != \
                (it["title"] or "").lower() else None
            last = it["last_live"]
            return parts(handle, it["subscribers"],
                         ("offline" + (f", last live {last}" if last else ""))
                         if "offline" in it.f else
                         (f"last live {last}" if last else None))
        if it.kind == "channel":
            return parts("channel", it["handle"], it["subscribers"])
        if it.kind == "category":
            return parts("category", it["views"], "on Home"
                         if self.category_kept(it) else None)
        if it.kind == "playlist" and sites.site_of(it["id"]) == "ytmusic":
            # an album, a single, an EP or a playlist, and its year
            return parts((it["game"] or "playlist").lower(), it["channel"],
                         it["published"], it["videos"], it["views"])
        if it.kind == "playlist":
            return parts("playlist", it["videos"], it["channel"])
        if it.kind in ("setting", "doctor", "download", "action"):
            return it.get("details")
        when = it["published"]
        if not when and it["date"]:
            when = util.ago(it["date"]) or it["date"]
        length = ("LIVE" if "live" in it.f else "upcoming"
                  if "upcoming" in it.f else it["duration"])
        if badge and self.badge(it):
            length = None
        return parts("Short" if it.kind == "short" else None, length,
                     it["locked"], it["channel"], it["game"], it["views"],
                     when, self.mark(it))

    @staticmethod
    def videoish(it):
        """a video, a short, a past broadcast, a song: shown in columns"""
        return it.kind in ("video", "short") and \
            not sites.is_radio(it["id"])

    def columns(self, s, it, badge=False):
        """(right of the title, the line under it, right of that line) of a
        video: its length; who, how seen, when; how far you got"""
        def parts(*ss):
            return " · ".join(x for x in ss if x)
        when = it["published"]
        if not when and it["date"]:
            when = util.ago(it["date"]) or it["date"]
        length = it["duration"]
        if not badge:
            length = ("LIVE" if "live" in it.f else "upcoming"
                      if "upcoming" in it.f else length)
        channel = None if getattr(s, "one_channel", False) else \
            it["channel"]
        views = util.tidy_views(it["views"])
        if "live" in it.f:
            # a stream on now: how many watch, on the right
            length, views = views, None
        under = parts("Short" if it.kind == "short" else None, it["locked"],
                      channel, it["game"], views, util.tidy_ago(when))
        return length or "", under, self.progress(it)

    def progress(self, it, bar=10):
        """ "━━━━────── 3:20" (stopped there), "✓ watched", or "" """
        m = self.marks.get(it["id"])
        if not m or (it["published"] or "").startswith(("stopped at",
                                                        "watched")):
            return ""
        pos, length, watched = m
        if watched:
            return "✓ watched"
        if pos > 0:
            drawn = util.progress_bar(pos, length, bar)
            return f"{drawn} {util.format_time(pos)}" if drawn else \
                f"stopped at {util.format_time(pos)}"
        return ""

    def entry_draw(self, s, i, y, rows, selected):
        it = s.items[i]
        width = self.cols
        sel = D.selected() if selected else 0
        dim = D.selected(True) if selected else D.pair(D.C_DIM)
        attr = curses.A_BOLD | sel
        if "offline" in it.f:
            attr = curses.A_DIM | sel
        D.put(y, 0, "▌" if selected else " ",
              D.pair(D.C_ACCENT) | curses.A_BOLD)
        if selected:
            # a bar across the whole entry
            for r in range(rows):
                D.hline(y + r, 1, width - 1, sel)
        b = self.draw_badge(y, 1, it, width - 2, selected)
        if self.videoish(it):
            right, under, mark = self.columns(s, it, bool(b))
        else:
            right, under, mark = "", self.details(it, bool(b)), ""
        if rows == 1 and self.videoish(it):
            # one line: the title, then in columns its length, when, how
            # far you got
            when = util.tidy_ago(it["published"] or (
                util.ago(it["date"]) if it["date"] else None)) or ""
            short = self.progress(it, 6)
            right = f"{right:>8}  {T.pad('' if short else when, 16)}"
        else:
            short = ""
        rw = T.width(right)
        D.text(y, 1 + b, it.get("title"),
               width - 2 - b - (rw + 2 if rw else 0), attr)
        if rw:
            D.text(y, width - 1 - rw, right, rw, dim)
        if short:
            # where you stopped, in the place of when it came out
            D.text(y, width - 1 - 16, short, 16, D.selected(accent=True)
                   if selected else D.pair(D.C_ACCENT))
        if rows > 1:
            mw = T.width(mark)
            D.text(y + 1, 3, under, width - 4 - (mw + 2 if mw else 0), dim)
            if mw:
                D.text(y + 1, width - 1 - mw, mark, mw,
                       D.selected(accent=True) if selected
                       else D.pair(D.C_ACCENT))

    def label_rows(self, s, i):
        """the lines of the label above entry @i: none, it, or a blank line
        then it (screens with label_gap, past the first)"""
        if i not in s.labels:
            return 0
        return 2 if s.label_gap and i > 0 else 1

    def entry_rows(self, s, i):
        return s.entry_rows(self, i) + self.label_rows(s, i)

    def scroll_to(self, s, rows):
        """make the selection visible in @rows lines"""
        s.top = min(s.top, s.sel)
        while True:
            used = sum(self.entry_rows(s, i)
                       for i in range(s.top, min(s.sel + 1, len(s.items))))
            if used <= rows or s.top >= s.sel:
                break
            s.top += 1

    def draw_list(self, s, y0, rows):
        self.entry_first = s.top
        self.entry_y = []
        if not s.items:
            D.text(y0 + 1, 2, getattr(s, "nothing_text", "Nothing here.")
                   if s.done else "",
                   self.cols - 4, D.pair(D.C_DIM))
            return
        self.scroll_to(s, rows)
        # a list of one channel's videos: its name not said each time
        vids = [it for it in s.items[:200] if self.videoish(it)]
        s.one_channel = len(vids) > 1 and bool(vids[0]["channel"]) and \
            all(it["channel"] == vids[0]["channel"] for it in vids)
        y = y0
        for i in range(s.top, len(s.items)):
            label = s.labels.get(i)
            above = self.label_rows(s, i)
            r = self.entry_rows(s, i) - above
            if y + r + above > y0 + rows:
                break
            if label is not None:
                y += above - 1
                D.text(y, 1, label, self.cols - 2,
                       D.pair(D.C_ACCENT) | curses.A_BOLD)
                y += 1
            self.entry_y.append(y)
            if s.draws_entries:
                s.entry_draw(self, i, y, r, i == s.sel)
            else:
                self.entry_draw(s, i, y, r, i == s.sel)
            y += r

    def draw_help(self):
        D.erase()
        D.text(0, 0, " vts – keys", D.cols(),
               D.pair(D.C_BAR) | curses.A_BOLD)
        for i, line in enumerate(HELP):
            if i + 2 >= D.lines() - 1:
                break
            D.text(i + 2, 1, line, D.cols() - 2,
                   0 if line.startswith(" ") else curses.A_BOLD)
        self.draw_bottom("Any key to go back")

    # --- the preview on the right, with the thumbnail ---------------------

    def pane_width(self):
        if D.cols() < PANE_MIN_COLS:
            return 0
        return 40 if D.cols() < 160 else 52

    def has_pictures(self, s):
        from vts import thumbs
        if s.draws_entries:
            return False  # comments
        return any(thumbs.thumb_id(it) for it in s.items[:50])

    def term_write(self, data):
        platform.term_write(data)

    def hide_thumb(self):
        """
        take the thumbnail off the screen: curses doesn't know it is there,
        so it repaints everything, and kitty's images go away on their own
        command
        """
        if not self.shown.ident:
            return
        if self.thumbs and self.thumbs.mode == "kitty":
            from vts.thumbs import KITTY_DELETE
            self.term_write(KITTY_DELETE)
        th, y, x = self.shown.thumb, self.shown.y, self.shown.x
        if th:
            # blanks where it was: a curses that keeps what it drew last
            # (Windows') repaints only what it thinks changed
            blank = " " * th.cols
            self.term_write("\x1b7\x1b[0m" + "".join(
                f"\x1b[{y + r + 1};{x + 1}H{blank}" for r in range(th.rows))
                + "\x1b8")
        D.scr.redrawwin()
        self.shown = Shown()

    def put_thumb(self, th, y, x):
        """write @th at @y, @x, where curses drew nothing"""
        # ESC 7 and ESC 8: where curses left the cursor, and back
        out = ["\x1b7"]
        rows = th.text.split("\n") if th.lines else [th.text]
        for row, part in enumerate(rows):
            out.append(f"\x1b[{y + row + 1};{x + 1}H{part}")
        out.append("\x1b[0m\x1b8")
        self.term_write("".join(out))

    def draw_pane(self, s, w):
        from vts import thumbs
        want = Shown()
        it = s.items[s.sel] if s.items else None
        x = D.cols() - w + 1
        cols = w - 2
        bottom = D.lines() - 1 - (1 if self.player else 0)
        for y in range(1, bottom):
            D.text(y, D.cols() - w - 1, "│", 1, D.pair(D.C_DIM))
        y = 2
        if not it:
            return want
        cw, ch = thumbs.cell_size()
        # the room of a 16:9 picture
        rows = min((cols * 9 * cw) // (16 * ch), D.lines() // 2)
        ident = thumbs.thumb_id(it)
        got = self.thumbs.get(ident, cols, rows, it["thumbnail"]) \
            if ident else False
        if got:
            want = Shown(ident, y, x + (cols - got.cols) // 2, got)
            y += got.rows + 1
        elif got is None:
            D.text(y + rows // 2, x + cols // 2 - 1, "…", 1,
                   D.pair(D.C_DIM))
            y += rows + 1
        if self.draw_badge(y, x, it, cols):
            y += 1
        y += D.wrapped(y, x, it.get("title"), cols, 4, curses.A_BOLD)
        if self.videoish(it):
            y = self.pane_video(it, y, x, cols)
        else:
            y += D.wrapped(y, x, self.details(it, bool(self.badge(it))),
                           cols, 3, D.pair(D.C_DIM))
        keys = ""
        if self.videoish(it) and not it.f.get("private"):
            # what can be done with it, at the bottom of the pane
            keys = ("p play  O beside  a sound only  Q quality  "
                    + ("d record  " + ("R from its start  " if
                                       sites.site_of(it["id"]) == "twitch"
                                       else "") + "c channel"
                       if "live" in it.f else
                       "d download  w later  + playlist  c channel"))
        k = 3 if keys else 0
        if it["description"] and y + 1 < bottom - k - 1:
            D.wrapped(y + 1, x, it["description"], cols,
                      bottom - k - 2 - (y + 1))
        if keys and bottom - k > y + 1:
            self.draw_keys(bottom - k, x, keys, cols, k)
        return want

    def pane_video(self, it, y, x, cols):
        """the facts of a video under its title in the pane: who, how
        long, how seen, when; how far you got: the next line"""
        def parts(*ss):
            return " · ".join(v for v in ss if v)
        if it["channel"]:
            D.text(y, x, it["channel"], cols,
                   D.pair(D.C_ACCENT) | curses.A_BOLD)
            y += 1
        when = it["published"]
        if not when and it["date"]:
            when = util.ago(it["date"]) or it["date"]
        live = "live" in it.f
        facts = parts("Short" if it.kind == "short" else None,
                      None if live else it["duration"], it["locked"],
                      it["game"], util.tidy_views(it["views"]),
                      util.tidy_ago(when))
        y += D.wrapped(y, x, facts, cols, 3, D.pair(D.C_DIM))
        m = self.marks.get(it["id"])
        if m:
            pos, length, watched = m
            if watched:
                D.text(y + 1, x, "\u2713 watched", cols,
                       D.pair(D.C_ACCENT))
                y += 2
            elif pos > 0:
                bar = util.progress_bar(pos, length, cols) if length \
                    else ""
                if bar:
                    D.text(y + 1, x, bar, cols, D.pair(D.C_ACCENT))
                D.text(y + 2, x, f"stopped at {util.format_time(pos)}" + (
                    f" of {util.format_time(length)}" if length else ""),
                    cols, D.pair(D.C_DIM))
                y += 3
        return y

    def _load_marks(self, s):
        ids = [it["id"] for it in s.items[s.top:s.top + 60]
               if it.kind in ("video", "short") and it["id"] not in
               self.marks]
        if ids:
            try:
                got = self.lib.hist_marks(ids)
            except LibError:
                got = {}
            for i in ids:
                self.marks[i] = got.get(i)

    def draw(self):
        s = self.top()
        if self.help:
            self.hide_thumb()
            self.draw_help()
            D.refresh()
            return
        w = 0
        if self.thumbs and s and self.has_pictures(s):
            w = self.pane_width()
        self.cols = D.cols() - w - 1 if w else D.cols()
        if s and hasattr(s, "refresh"):
            s.refresh(self)  # what changes by itself: what plays
        if s:
            self._load_marks(s)
        D.erase()
        self.draw_top()
        y = 1
        if s:
            y = s.header(self, 1)
        rows = D.lines() - 1 - y - (1 if self.player else 0)
        if s and rows > 0:
            self.draw_list(s, y, rows)
        want = Shown()
        if w:
            want = self.draw_pane(s, w)
        if self.player:
            self.draw_playing(D.lines() - 2)
        if time.monotonic() < self.message_until:
            self.draw_bottom(self.message, self.message_error)
        else:
            D.clear_line(D.lines() - 1)
            self.draw_keys(D.lines() - 1, 0, self.stop_hint() + (
                s.hints if s and s.hints else "? help  q quit"), D.cols())
        if self.overlay:
            want = Shown()  # it would cover the menu
        if not want.same(self.shown):
            self.hide_thumb()
        D.refresh()
        if want.ident and not self.shown.ident:
            self.put_thumb(want.thumb, want.y, want.x)
            self.shown = want

    # --- input -------------------------------------------------------------

    def prompt(self, label, initial="", suggest=False, recent=False,
               secret=False):
        """
        a line of text asked at the bottom of the screen; with @suggest,
        YouTube's search suggestions; with @recent, the recent searches;
        @secret: shown as dots. The text, or None when cancelled.
        """
        buf = list(initial or "")
        cur = len(buf)
        typed = 0.0
        sugg = []  # (text, is_recent)
        pick = -1
        asked = [None, None]  # [the text asked for, its answer]
        lock = threading.Lock()
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        overlay = self.overlay
        self.overlay = True

        def recents(prefix):
            if not recent:
                return []
            try:
                return [(q, True) for q in self.lib.searches(
                    prefix, 8 if not prefix else 3) if q != prefix]
            except LibError:
                return []

        def fetch(q):
            try:
                got = self.yt.suggest(q)
            except YouTubeError:
                got = []
            with lock:
                if asked[0] == q:
                    asked[1] = got

        sugg = recents("")
        result = None
        try:
            while True:
                text = "".join(buf)
                with lock:
                    if asked[1] is not None and asked[0] == text:
                        seen = {q for q, _ in sugg if _}
                        sugg = [x for x in sugg if x[1]] + [
                            (q, False) for q in asked[1] if q not in seen]
                        sugg = sugg[:10]
                        asked[1] = None
                lw = T.width(label) + 2
                n = len(sugg)
                self.draw()
                # suggestions above the input line
                for i in range(min(n, D.lines() - 3)):
                    y = D.lines() - 2 - n + i
                    D.clear_line(y)
                    q, is_recent = sugg[i]
                    attr = curses.A_REVERSE if i == pick else 0
                    if is_recent:
                        D.text(y, 2, "↺ " + q, D.cols() - 4,
                               attr | D.pair(D.C_DIM))
                    else:
                        D.text(y, 2, q, D.cols() - 4, attr)
                y = D.lines() - 1
                D.clear_line(y)
                D.text(y, 0, label, D.cols(), curses.A_BOLD)
                D.put(y, T.width(T.fit(label, D.cols())), ": ")
                D.text(y, lw, "•" * len(text) if secret else text,
                       D.cols() - lw - 1)
                # how to get out, while there is room for it
                if not text and D.cols() - lw > 40:
                    D.text(y, lw, "Enter to go, Esc or Backspace to cancel",
                           D.cols() - lw - 1, D.pair(D.C_DIM))
                try:
                    D.scr.move(y, min(D.cols() - 1, lw + (
                        cur if secret else T.width("".join(buf[:cur])))))
                except curses.error:
                    pass
                D.refresh()
                key = read_key(TICK)
                if key is None:
                    if suggest and typed and \
                            time.monotonic() - typed >= SUGGEST_IDLE:
                        typed = 0.0
                        pick = -1
                        sugg = recents(text)
                        if text:
                            with lock:
                                asked[0] = text
                                asked[1] = None
                            threading.Thread(target=fetch, args=(text,),
                                             daemon=True).start()
                    continue
                if key == "ENTER":
                    if pick >= 0:
                        buf = list(sugg[pick][0])
                    result = "".join(buf) or None
                    break
                if key in ("ESC", "\x07", "INTERRUPT"):
                    break
                if key == "BACKSPACE":
                    # nothing left to erase: back where it was
                    if not buf:
                        break
                    if cur:
                        del buf[cur - 1]
                        cur -= 1
                    typed = time.monotonic()
                    pick = -1
                elif key == "DELETE":
                    if 0 <= pick < n and sugg[pick][1]:
                        # a recent search forgotten
                        try:
                            self.lib.search_remove(sugg[pick][0])
                        except LibError:
                            pass
                        del sugg[pick]
                        pick = min(pick, len(sugg) - 1)
                    elif cur < len(buf):
                        del buf[cur]
                        typed = time.monotonic()
                elif key == "LEFT":
                    cur = max(0, cur - 1)
                elif key == "RIGHT":
                    cur = min(len(buf), cur + 1)
                elif key in ("HOME", "\x01"):
                    cur = 0
                elif key in ("END", "\x05"):
                    cur = len(buf)
                elif key == "\x15":
                    buf = []
                    cur = 0
                    typed = time.monotonic()
                elif key == "UP":
                    if n:
                        pick = n - 1 if pick <= 0 else pick - 1
                elif key in ("DOWN", "\t"):
                    if n:
                        pick = 0 if pick >= n - 1 else pick + 1
                elif len(key) == 1 and ord(key) >= 0x20 and key != "\x7f":
                    buf.insert(cur, key)
                    cur += 1
                    typed = time.monotonic()
                    pick = -1
        finally:
            try:
                curses.curs_set(0)
            except curses.error:
                pass
            self.overlay = overlay
        return result

    def choose(self, title, choices, current=0):
        """pick one of @choices: its index, or -1 when cancelled"""
        overlay = self.overlay
        self.overlay = True
        try:
            return self._choose(title, choices, current)
        finally:
            self.overlay = overlay

    def _choose(self, title, choices, current):
        n = len(choices)
        if not n:
            return -1
        sel = current if 0 <= current < n else 0
        top = 0
        w = max([T.width(title) + 4] + [T.width(c) + 6 for c in choices])
        while True:
            w2 = min(w, D.cols() - 2)
            h = min(n + 2, D.lines() - 2)
            x = (D.cols() - w2) // 2
            y = (D.lines() - h) // 2
            self.draw()
            for i in range(h):
                D.hline(y + i, x, w2, D.pair(D.C_BAR))
            D.text(y, x + 1, title, w2 - 2, D.pair(D.C_BAR) | curses.A_BOLD)
            # more choices than room: the selected one stays in view
            if sel < top:
                top = sel
            elif h > 2 and sel >= top + h - 2:
                top = sel - (h - 3)
            for i in range(top, min(n, top + h - 2)):
                D.text(y + 1 + i - top, x + 2, choices[i], w2 - 4,
                       D.pair(D.C_BAR) | (curses.A_REVERSE if i == sel
                                          else 0))
            D.refresh()
            key = read_key(-1)
            if key in ("UP", "k"):
                sel = sel - 1 if sel else n - 1
            elif key in ("DOWN", "j", "\t"):
                sel = 0 if sel == n - 1 else sel + 1
            elif key in ("HOME", "g"):
                sel = 0
            elif key in ("END", "G"):
                sel = n - 1
            elif key == "PGDN":
                sel = min(n - 1, sel + max(1, h - 3))
            elif key == "PGUP":
                sel = max(0, sel - max(1, h - 3))
            elif key == "ENTER":
                return sel
            elif key in ("ESC", "q", "BACKSPACE", "INTERRUPT"):
                return -1
            elif key and len(key) == 1 and "1" <= key <= "9" and \
                    int(key) - 1 < n:
                return int(key) - 1

    def confirm(self, question):
        return self.choose(question, ["No", "Yes"], 0) == 1

    # --- actions -----------------------------------------------------------

    def open(self, it):
        from vts.tui import screens as S
        if not it:
            return
        site = sites.site_of(it["id"])
        if site == "radio":
            from vts.tui import radio as R
            if it.kind == "category":
                R.open_node(self, it)
            elif sites.is_radio(it["id"]):
                self.play_radio(it)
            return
        if site != "youtube":
            if it.kind == "category":
                self.push(S.site_category(self, it["id"], it["title"]))
            elif it.kind == "channel":
                self.push(S.site_channel(self, it["id"]))
            elif it.kind == "playlist":
                self.push(S.site_playlist(self, it["id"]))
            elif sites.is_live(it["id"]):
                self.play_live(it)
            elif it.kind == "video":
                # SOOP's past broadcasts have no page of their own here
                self.play([it])
            return
        if it.kind == "channel":
            self.push(S.channel(self, it["id"]))
        elif it.kind == "playlist":
            self.push(S.playlist(self, it["id"]))
        elif it.kind in ("video", "short"):
            self.push(S.video(self, it["id"]))

    def open_link(self, q):
        """
        a link or a @handle typed in the search box opens what it names
        (YouTube's search often finds nothing for them): whether it was one
        """
        from vts import channel as ch
        from vts import video as video_mod
        from vts.tui import screens as S
        q = q.strip()
        if not q or any(c.isspace() for c in q):
            return False
        # a link of another site: what it names, on its site
        for site in sites.SITES[1:]:
            try:
                ident = sites.get(site).link(q)
            except (KeyError, sites.SiteError):
                continue
            if not ident:
                continue
            self.go_site(site)
            if sites.is_radio(ident):
                self.play_radio(Item("channel", id=ident, title=q))
            elif sites.valid_channel_id(ident):
                self.push(S.site_channel(self, ident))
            elif sites.valid_playlist_id(ident):
                self.push(S.site_playlist(self, ident))
            elif sites.valid_video_id(ident):
                self.play([Item("video", id=ident, title=q)])
            return True
        if self.site != "youtube":
            return False
        link = "/" in q or "youtu" in q
        if link and video_mod.ref(q):
            self.push(S.video(self, video_mod.ref(q)))
            return True
        if link and ch.playlist_ref(q):
            self.push(S.playlist(self, ch.playlist_ref(q)))
            return True
        if not (q.startswith("@") or (link and any(
                k in q for k in ("/@", "/channel/", "/c/", "/user/")))):
            return False
        self.busy(f"Looking for {q}...")
        try:
            ident = ch.resolve(self.yt, q)
        except YouTubeError as e:
            self.failed(e)
            return True
        self.push(S.channel(self, ident))
        return True

    def stop_player(self, promote=False):
        """whether mpv ended on its own without playing (said); @promote:
        then the keys act on the one playing beside it last chosen"""
        if not self.player:
            return False
        private = getattr(self.player, "private", False)
        _, problem = self.player.finish()
        self.player = None
        self.playing = None
        self.marks.clear()
        if promote and self.others:
            self.player = self.others.pop()
            self.playing = getattr(self.player, "vts_title", None)
        if problem:
            if not private:
                log.warn(problem)
            self.say(problem, True)
            return True
        return False

    def choose_sound(self, current):
        """high, medium or low, from a menu; None when given up"""
        qs = config.SOUND_QUALITIES
        i = self.choose("Sound quality?", [player.sound_name(q) for q in qs],
                        qs.index(current) if current in qs else 0)
        return None if i < 0 else qs[i]

    def choose_quality(self, title, current, sound):
        """(quality, sound quality) from a menu, or None when given up"""
        names = [player.quality_name(q) for q in player.QUALITIES]
        cur = player.QUALITIES.index(current) if current in \
            player.QUALITIES else 0
        i = self.choose(title, names, cur)
        if i < 0:
            return None
        q = player.QUALITIES[i]
        if q == config.QUALITY_AUDIO:
            sound = self.choose_sound(sound)
            if sound is None:
                return None
        return q, sound

    # --- Twitch's and SOOP's live streams -----------------------------------

    def live_quality(self, ident):
        """the quality setting of the site of the live stream @ident"""
        site = sites.site_of(ident)
        return self.cfg.twitch_quality if site == "twitch" else \
            self.cfg.soop_quality

    def choose_live(self, title, ident, current=None):
        """a quality for the live stream @ident, from a menu, or None"""
        site = sites.site_of(ident)
        qs = config.TWITCH_QUALITIES if site == "twitch" else \
            config.SOOP_QUALITIES
        names = [live_label(q) for q in qs]
        current = current or self.live_quality(ident)
        i = self.choose(title, names, qs.index(current) if current in qs
                        else 0)
        return None if i < 0 else qs[i]

    def locked(self, it):
        """a live stream vts can't play without an account: says why"""
        if not it["locked"]:
            return False
        self.say(f"This live stream is {it['locked']}: it needs a SOOP "
                 "account, which vts doesn't use", True)
        return True

    def rewind(self, it, quality=None, asked=True):
        """R on a Twitch live stream: from its start, through the broadcast
        Twitch records while it goes on (when the channel keeps them)"""
        it = as_live(it) if it else it
        if not it or not sites.is_live(it["id"]):
            if asked:
                self.say("R plays a Twitch live stream from its start", True)
            return False
        if sites.site_of(it["id"]) != "twitch":
            if asked:
                self.say("SOOP keeps a broadcast only once it is over", True)
            return False
        self.busy("Looking for the start...")
        try:
            vod = sites.get("twitch").recording(it["id"])
        except sites.SiteError as e:
            self.failed(e)
            return False
        if not vod:
            self.say(f"{it['channel'] or 'This channel'} doesn't keep its "
                     "broadcasts: it plays from now", asked)
            return False
        self.stop_player()
        o = self.play_opts(height(quality or self.live_quality(it["id"])))
        o.resume = False
        o.from_start = True
        past = Item("video", id=vod, title=it["title"],
                    channel=it["channel"], channel_id=it["channel_id"],
                    thumbnail=it["thumbnail"])
        self.subs = ""
        self.no_subs = False
        self.quality, self.sound = o.quality, o.sound
        try:
            self.player = player.Player(self.cfg.player, self.lib, [past],
                                        o)
        except player.PlayError as e:
            self.say(str(e), True)
            return False
        self.live = None
        self.playing = past["title"] or past["channel"]
        self.say("Playing from its start (still being streamed)")
        return True

    def play_live(self, it, quality=None):
        """@it, a live stream, through Streamlink"""
        if self.locked(it):
            return
        if self.cfg.twitch_rewind and sites.site_of(it["id"]) == "twitch" \
                and self.rewind(it, quality, asked=False):
            return
        self.stop_player()
        o = self.play_opts(self.quality)
        o.live_quality = quality or self.live_quality(it["id"])
        o.resume = False
        try:
            self.player = player.Player(self.cfg.player, self.lib, [it], o)
        except player.PlayError as e:
            self.say(str(e), True)
            return
        self.live = o.live_quality
        self.playing = it["title"] or it["channel"]
        self.say(f"Playing live, {live_label(o.live_quality)}")

    def record(self, it):
        """d on a live stream: written to a file until stopped"""
        if self.locked(it):
            return
        q = self.choose_live("Record in which quality?", it["id"])
        if q is None:
            return
        try:
            folder = self.cfg.downloads_dir()
        except OSError:
            folder = None
        if not folder:
            self.say("the folder for downloads can't be made: see downloads "
                     "in the settings", True)
            return
        try:
            rec = player.Recording(folder, it, q)
        except OSError:
            self.say("Streamlink didn't start", True)
            return
        self.downloads.append(DownloadJob(rec, it, folder,
                                          f"Recording, {live_label(q)}"))
        self.say("Recording: the top bar follows it; X (or a click on it) "
                 "stops it")

    def lyrics(self, it):
        """Y: the lyrics of a YouTube Music song (the one selected, else the
        one playing)"""
        from vts.tui import screens as S
        song = it if it and sites.split(it["id"])[:2] == ("ytmusic",
                                                          "track") else None
        if song is None and self.player:
            t = self.player.tracks[min(self.player.cur,
                                       len(self.player.tracks) - 1)]
            if sites.split(t.item["id"])[:2] == ("ytmusic", "track"):
                song = t.item
        if song is None:
            self.say("Y shows the lyrics of a YouTube Music song", True)
            return
        self.push(S.lyrics(self, song))

    def play_choose(self, it):
        it = as_live(it) if it else it
        if not it or it.kind not in ("video", "short"):
            self.say("only videos can be played", True)
            return
        if sites.is_live(it["id"]):
            q = self.choose_live("Play in which quality?", it["id"])
            if q:
                self.play_live(it, q)
            return
        site = sites.site_of(it["id"])
        if site == "soundcloud":
            # the sound, as SoundCloud has it: its only quality
            if self.choose_soundcloud("Play in which quality?"):
                self.play([it])
            return
        if site not in ("youtube", "ytmusic"):
            q = self.choose_live("Play in which quality?", f"{site}:live:x",
                                 self.cfg.soop_vod_quality if site == "soop"
                                 else self.cfg.twitch_vod_quality)
            if q:
                self.play([it], height(q))
            return
        got = self.choose_quality("Play in which quality?", self.cfg.quality,
                                  self.cfg.sound_quality)
        if got:
            self.play([it], *got)

    def play_opts(self, quality, sound=None):
        """the options of what plays now: its quality and subtitles"""
        o = player.PlayOptions(self.cfg)
        o.quality = quality
        o.sound = sound or self.sound
        if self.no_subs:
            o.no_subs = True
            o.subs = None
        elif self.subs:
            o.subs = self.subs
        return o

    def restart(self, o):
        """what plays, again with @o, from where it is"""
        try:
            self.player = self.player.restart(o)
            return True
        except player.PlayError as e:
            self.player = None
            self.playing = None
            self.say(str(e), True)
            return False

    def subtitles(self, it):
        now = self.player.current() if self.player else None
        if it and it.kind not in ("video", "short"):
            it = None
        # while a video plays, its subtitles; otherwise those of @it
        playing = now is not None
        if playing:
            it = now
        if not it:
            self.say("Choose a video first", True)
            return
        self.busy("Looking for subtitles...")
        try:
            subs = player.subtitles(self.cfg.downloader, it["id"],
                                    self.cfg.language)
        except player.PlayError as e:
            self.say(str(e), True)
            return
        if not subs:
            self.say("This video has no subtitles")
            return
        names = ["No subtitles"] + [s.name for s in subs]
        current = 0
        if playing and not self.no_subs:
            for i, s in enumerate(subs):
                if s.code == self.subs:
                    current = i + 1
        pick = self.choose("Subtitles", names, current)
        if pick < 0:
            return
        sub = subs[pick - 1] if pick else None
        self.no_subs = sub is None
        self.subs = sub.code if sub else ""
        if playing and self.player:
            if self.restart(self.play_opts(self.quality)):
                self.say(f"Subtitles: {names[pick]}")
        else:
            self.play_with([it], QUALITY_SETTING)

    def change_quality(self):
        """what plays, again in another quality, from where it is"""
        if not self.player:
            self.say("Nothing is playing")
            return
        it = self.player.current()
        if it is not None and sites.is_live(it["id"]):
            q = self.choose_live("Go on in which quality?", it["id"],
                                 self.live)
            if q and self.player:
                self.play_live(it, q)
            return
        if it is not None and sites.site_of(it["id"]) == "soundcloud":
            if self.choose_soundcloud("Go on in which quality?"):
                self.say("Already playing in it")
            return
        got = self.choose_quality("Go on in which quality?", self.quality,
                                  self.sound)
        if got is None or not self.player:
            return
        q, sound = got
        if self.restart(self.play_opts(q, sound)):
            self.quality, self.sound = q, sound
            self.say(f"Playing in {player.play_name(q, sound)}")

    # --- the radio ---------------------------------------------------------

    def radio_playing(self, it):
        cur = self.player.current() if self.player else None
        return cur is not None and it is not None and cur["id"] == it["id"]

    def radio_key(self, it, key):
        """Enter, p, a, Q, d and f on a radio station"""
        if key == "f":
            self.favourite(it["id"], it["title"], it["channel"])
        elif key == "d":
            self.record_radio(it)
        elif key == "Q":
            st = self.radio_station(it)
            if st is None:
                return
            pick = self.choose_radio_quality(st, "Play in which quality?")
            if pick is not None:
                self.play_radio(st, pick)
        else:
            self.play_radio(it)

    def radio_station(self, it):
        """@it with its qualities (variants): asked when a favourite or what
        was played lately doesn't have them"""
        if it["variants"]:
            return it
        self.busy("Asking for the station...")
        try:
            st = sites.get("radio").station(it["id"])
        except sites.SiteError as e:
            self.failed(e)
            return None
        return st

    def choose_soundcloud(self, title):
        """the menu of a SoundCloud track's qualities: SoundCloud gives one
        without an account, shown as the other sites' are; whether it was
        chosen"""
        return self.choose(title, ["As SoundCloud has it (the only one "
                                   "listed)"], 0) >= 0

    def choose_radio_quality(self, st, title):
        """the index of one of the station's qualities, from a menu"""
        names = [v["label"] for v in st["variants"]]
        if len(names) == 1:
            names[0] += " (the only one listed)"
        pick = self.choose(title, names, self.radio_default(st))
        return pick if pick >= 0 else None

    def radio_default(self, st):
        """the quality the radio.quality setting asks for: the best one not
        above it"""
        cap = self.cfg.radio_quality
        vs = st["variants"]
        if cap == "best" or not vs:
            return 0
        cap = int(cap)
        for i, v in enumerate(vs):
            if v["kbps"] and v["kbps"] <= cap:
                return i
        return len(vs) - 1

    def play_radio(self, it, pick=None):
        """a station: the address of the quality asked (the setting's by
        default) asked now, the others after it in case it fails"""
        st = self.radio_station(it)
        if st is None:
            return
        if pick is None:
            pick = self.radio_default(st)
        vs = st["variants"]
        order = [vs[pick]] + [v for i, v in enumerate(vs) if i != pick]
        tracks = []
        why = None
        self.busy(f"Tuning in to {st['title']}...")
        for v in order[:RADIO_FALLBACKS]:
            try:
                urls = sites.get("radio").streams(v)
            except sites.SiteError as e:
                why = why or e
                continue
            for u in urls[:3]:
                tracks.append(Item(
                    "video", id=st["id"], title=st["title"],
                    channel=st["channel"], live=True, stream=u,
                    quality=v["label"], genres=st["genres"]))
        if not tracks:
            self.failed(why or sites.SiteError("no stream for this station"))
            return
        self.stop_player()
        o = self.play_opts(config.QUALITY_AUDIO, self.cfg.sound_quality)
        o.resume = False
        try:
            self.player = player.Player(self.cfg.player, self.lib, tracks, o)
        except player.PlayError as e:
            self.say(str(e), True)
            return
        self.quality, self.sound = o.quality, o.sound
        self.playing = st["title"]
        self.say(f"Playing {st['title']}, {tracks[0]['quality']}"
                 + (f" ({len(tracks) - 1} more addresses if it fails)"
                    if len(tracks) > 1 else ""))

    def record_radio(self, it):
        """d on a station: its stream written to files, as broadcast or
        in a lower quality, in one file or a file a song"""
        st = self.radio_station(it)
        if st is None:
            return
        pick = 0
        if len(st["variants"]) > 1:
            pick = self.choose_radio_quality(st, "Record which stream?")
            if pick is None:
                return
        v = st["variants"][pick]
        ways = player.radio_record_choices(v)
        names = [w[0] for w in ways]
        n = self.choose(f"Record {st['title']} ({v['label']}) as", names, 0)
        if n < 0:
            return
        how = ways[n]
        split = self.choose(
            "In", ["One file", "One file a song (cut where the station "
                   "says a new title)"], 1 if self.cfg.radio_split else 0)
        if split < 0:
            return
        try:
            urls = sites.get("radio").streams(v)
            folder = self.cfg.downloads_dir()
        except sites.SiteError as e:
            self.failed(e)
            return
        except OSError:
            folder = None
        if not folder:
            self.say("the folder for downloads can't be made: see downloads "
                     "in the settings", True)
            return
        try:
            rec = player.RadioRecording(folder, st, urls, how[1], how[2],
                                        split == 1, v)
        except OSError as e:
            self.say(f"The recording didn't start: {e}", True)
            return
        self.downloads.append(DownloadJob(rec, st, folder,
                                          f"Recording, {how[0]}"))
        self.say("Recording: the top bar follows it; X (or a click on it) "
                 "stops it")

    def play(self, items, quality=QUALITY_SETTING, sound=None):
        # a new video: the subtitles of the settings
        self.subs = ""
        self.no_subs = False
        self.play_with(items, quality, sound=sound)

    def play_with(self, items, quality, start=-1, sound=None):
        # a Twitch or SOOP channel that is live: its stream
        items = [as_live(it) for it in items[:1]] + list(items[1:])
        # only videos and Shorts: a queue skips the rest
        videos = [it for it in items if it.kind in ("video", "short")]
        if not videos:
            self.say("nothing to play here", True)
            return
        if sites.is_live(videos[0]["id"]):
            self.play_live(videos[0])
            return
        if sites.site_of(videos[0]["id"]) == "soundcloud":
            # SoundCloud's protected tracks can't play: said, left out
            ok = [it for it in videos if not str(it["locked"] or "")
                  .startswith("protected")]
            if not ok:
                from vts.sites.soundcloud import PROTECTED
                self.say(f"{videos[0]['title']}: {PROTECTED}", True)
                return
            videos = ok
            quality = config.QUALITY_AUDIO
        if sites.site_of(videos[0]["id"]) == "ytmusic" and \
                quality is QUALITY_SETTING:
            # the sound of songs; music videos too, unless ytmusic.video
            quality = None if self.cfg.ytmusic_video and \
                videos[0]["music"] == "video" else config.QUALITY_AUDIO
        if quality is QUALITY_SETTING and \
                sites.site_of(videos[0]["id"]) not in ("youtube", "ytmusic"):
            quality = height(self.cfg.soop_vod_quality if sites.site_of(
                videos[0]["id"]) == "soop" else self.cfg.twitch_vod_quality)
        self.stop_player()
        o = self.play_opts(quality if quality is not None
                           else self.cfg.quality,
                           sound or self.cfg.sound_quality)
        o.start = start
        self.quality, self.sound = o.quality, o.sound
        try:
            self.player = player.Player(self.cfg.player, self.lib, videos, o)
        except player.PlayError as e:
            self.say(str(e), True)
            return
        self.playing = videos[0]["title"]
        self.say(f"Playing{' a queue' if len(videos) > 1 else ''}, "
                 f"{player.play_name(o.quality, o.sound)}")

    def play_file(self, path, title):
        """a file downloaded before, with mpv"""
        if not os.path.isfile(path):
            self.say(f"The file is gone: {path}", True)
            return
        self.stop_player()
        from vts.rules import Item
        o = player.PlayOptions(self.cfg)
        o.ytdl = None
        o.resume = False
        try:
            self.player = player.Player(self.cfg.player, None, [
                Item("video", id="file", title=title, file=path)], o)
        except player.PlayError as e:
            self.say(str(e), True)
            return
        self.playing = title
        self.say("Playing the file")

    def enqueue(self, it):
        """add @it after what plays"""
        if not it or it.kind not in ("video", "short"):
            return
        if not self.player:
            self.play([it])
            return
        if self.player.append(it):
            self.say(f"Added to what plays: {it.get('title')}")
        else:
            self.say("mpv didn't take it", True)

    def poll_player(self):
        if self.player and not self.player.poll(0) and \
                not self.stop_player(promote=True):
            self.say("Finished playing" + (f": the keys act on "
                                           f"{self.playing}" if self.player
                                           and self.playing else ""))
        elif self.player and self.player.notice:
            # SponsorBlock skipped a part
            self.say(self.player.notice)
            self.player.notice = None
        for p in list(self.others):
            if not p.poll(0):
                self.others.remove(p)
                _, problem = p.finish()
                self.say(problem or f"Finished playing: "
                         f"{getattr(p, 'vts_title', None) or 'one of them'}",
                         bool(problem))
            elif p.notice:
                self.say(p.notice)
                p.notice = None

    def players(self):
        """all those playing: the chosen one first"""
        return ([self.player] if self.player else []) + self.others[::-1]

    def play_beside(self, it):
        """O: @it plays in another player, beside what plays (the keys then
        act on it)"""
        if it is None:
            return
        if not self.player:
            self.play_item(it)
            return
        if len(self.others) + 1 >= MAX_PLAYERS:
            self.say(f"{MAX_PLAYERS} play at once already: W stops one",
                     True)
            return
        old, title = self.player, self.playing
        self.player, self.playing = None, None
        self.play_item(it)
        if self.player is None:
            # it didn't start: as it was
            self.player, self.playing = old, title
            return
        old.vts_title = title
        self.others.append(old)
        self.say(f"Playing beside {title or 'the other'}: the keys act on "
                 "it, W chooses another")

    def play_item(self, it):
        """p on @it"""
        if sites.is_radio(it["id"]):
            self.radio_key(it, "p")
        else:
            self.play([it])

    def choose_player(self, p):
        """the keys act on @p from now on"""
        if p is self.player or p not in self.others:
            return
        self.player.vts_title = self.playing
        self.others.remove(p)
        self.others.append(self.player)
        self.player = p
        self.playing = getattr(p, "vts_title", None)

    def stop_one(self, p):
        """@p stopped, whichever it is"""
        if p is self.player:
            self.stop_player(promote=True)
        elif p in self.others:
            self.others.remove(p)
            p.finish()

    def player_key(self, key):
        """the keys of what plays; whether @key was one"""
        p = self.player
        if key == "x" and p:
            self.stop_player(promote=True)
            self.say("Stopped" + (f": the keys act on {self.playing}"
                                  if self.player and self.playing else ""))
        elif key == " " and p:
            p.command("cycle", "pause")
        elif key == ">" and p:
            p.command("playlist-next")
        elif key == "<" and p:
            p.command("playlist-prev")
        elif key in (",", ".") and p:
            p.command("seek", str(-SEEK if key == "," else SEEK),
                      "relative")
        elif key in ("9", "0") and p:
            p.command("add", "volume", "-5" if key == "9" else "5")
            if p.volume is not None:
                self.say(f"Volume {int(p.volume) + (-5 if key == '9' else 5)}")
        elif key == "m" and p:
            p.command("cycle", "mute")
        elif key == "T":
            self.chapter_of_playing()
        elif key == "V":
            self.change_quality()
        elif key in (" ", ">", "<", ",", ".", "9", "0", "m", "x"):
            self.say("Nothing is playing")
        else:
            return False
        return True

    def chapter_of_playing(self):
        from vts import video
        now = self.player.current() if self.player else None
        if not now or now["id"] == "file":
            self.say("Nothing is playing")
            return
        ch = self.chapters.get(now["id"])
        if ch is None:
            self.busy("Loading the chapters...")
            try:
                ch = video.get(self.yt, now["id"]).chapters
            except YouTubeError as e:
                self.failed(e)
                return
            self.chapters[now["id"]] = ch
        if not ch:
            self.say("No chapters")
            return
        pick = self.choose("Go to", [f"{util.format_time(c.start):>8}  "
                                     f"{c.title}" for c in ch])
        if pick >= 0 and self.player:
            self.player.command("seek", str(ch[pick].start), "absolute")

    # --- downloads ---------------------------------------------------------

    SOUND = (None, "mp3", "m4a", "opus", "flac")
    SOUND_NAMES = ("Sound only, as YouTube has it", "Sound only, MP3",
                   "Sound only, M4A", "Sound only, Opus", "Sound only, FLAC")

    def download(self, it):
        """the video in a quality, or the sound, chosen from a menu"""
        it = as_live(it) if it else it
        if not it or it.kind not in ("video", "short"):
            self.say("only videos can be downloaded", True)
            return
        if sites.is_live(it["id"]):
            self.record(it)
            return
        if str(it["locked"] or "").startswith("protected"):
            from vts.sites.soundcloud import PROTECTED
            self.say(f"{it['title']}: {PROTECTED}", True)
            return
        how = self.choose_download("Download", sites.site_of(it["id"]))
        if how is None:
            return
        quality, fmt, sound, name = how
        folder = self.downloads_folder()
        if not folder:
            return
        try:
            dl = player.Download(self.cfg.downloader, folder, it, quality,
                                 fmt, sound,
                                 sponsor=sponsorblock.categories(self.cfg),
                                 codec=self.cfg.video_codec)
        except FileNotFoundError:
            self.say(f"{self.cfg.downloader} is not installed", True)
            return
        except OSError:
            self.say(f"{self.cfg.downloader} didn't start", True)
            return
        self.downloads.append(DownloadJob(dl, it, folder, name))
        self.say(f"Downloading ({name}): the top bar follows it")

    def choose_download(self, title, site="youtube"):
        """(quality, sound format, sound quality, its name), from a menu;
        None if nothing was chosen. SoundCloud's tracks: the sound only;
        YouTube Music's: the sound first"""
        if site == "ytmusic":
            names = list(self.SOUND_NAMES) + ["The video, as the quality "
                                              "setting says"]
            pick = self.choose(title, names, 0)
            if pick < 0:
                return None
            if pick == len(names) - 1:
                return self.cfg.quality, None, "high", names[pick]
            sound = self.choose_sound(self.cfg.sound_quality)
            if sound is None:
                return None
            return (config.QUALITY_AUDIO, self.SOUND[pick], sound,
                    f"{names[pick]}, {sound} quality")
        if site == "soundcloud":
            names = ["As SoundCloud has it"] + list(self.SOUND_NAMES[1:])
            pick = self.choose(title, names, 0)
            if pick < 0:
                return None
            return (config.QUALITY_AUDIO, self.SOUND[pick], "high",
                    names[pick])
        qs = player.QUALITIES[:-1]
        names = [f"Video, {player.quality_name(q)}" for q in qs] + \
            list(self.SOUND_NAMES)
        cur = (len(qs) if self.cfg.quality == config.QUALITY_AUDIO
               else qs.index(self.cfg.quality) if self.cfg.quality in qs
               else 0)
        pick = self.choose(title, names, cur)
        if pick < 0:
            return None
        sound = "high"
        name = names[pick]
        if pick < len(qs):
            return qs[pick], None, sound, name
        sound = self.choose_sound(self.cfg.sound_quality)
        if sound is None:
            return None
        return (config.QUALITY_AUDIO, self.SOUND[pick - len(qs)], sound,
                f"{name}, {sound} quality")

    def downloads_folder(self):
        try:
            folder = self.cfg.downloads_dir()
        except OSError:
            folder = None
        if not folder:
            self.say("the folder for downloads can't be made: see downloads "
                     "in the settings", True)
        return folder

    def download_all(self, it, tab=None):
        """D: all the videos of a playlist, or of a channel's tab, in one
        go (yt-dlp goes through them)"""
        if not it or sites.site_of(it["id"]) not in ("youtube",
                                                      "soundcloud",
                                                      "ytmusic"):
            self.say("D downloads a whole playlist, album or channel of "
                     "YouTube, SoundCloud or YouTube Music", True)
            return
        if sites.site_of(it["id"]) == "ytmusic" and it.kind == "playlist" \
                and not it["list"]:
            # an album: the playlist it plays as, asked
            try:
                info, _ = sites.get("ytmusic").playlist(it["id"])
            except sites.SiteError as e:
                self.failed(e)
                return
            it = info
        try:
            url = player.whole_url(it, tab)
        except ValueError:
            self.say("D downloads a whole playlist, or a channel's videos, "
                     "Shorts or live streams", True)
            return
        what = it["title"] or it["id"]
        if tab:
            what += f", {TAB_LABELS.get(tab, tab)}"
        how = self.choose_download(f"Download all of {what}",
                                   sites.site_of(it["id"]))
        if how is None:
            return
        quality, fmt, sound, name = how
        folder = self.downloads_folder()
        if not folder:
            return
        whole = player.Whole(url, player.file_name(what) if
                             self.cfg.downloads_folders else None)
        owner = it["channel"] or (it["title"] if it.kind == "channel"
                                  else None)
        job_it = Item(it.kind, id=it["id"], title=what, channel=owner)
        try:
            dl = player.Download(self.cfg.downloader, folder, job_it,
                                 quality, fmt, sound, whole,
                                 sponsorblock.categories(self.cfg),
                                 self.cfg.video_codec)
        except FileNotFoundError:
            self.say(f"{self.cfg.downloader} is not installed", True)
            return
        except OSError:
            self.say(f"{self.cfg.downloader} didn't start", True)
            return
        self.downloads.append(DownloadJob(dl, job_it, folder, name))
        self.say(f"Downloading all of {what} ({name}): the top bar follows "
                 "it")

    def download_batch(self, what, items, site="youtube", private=False):
        """D on a list vts has (a playlist of yours, a channel's tab): its
        videos that can be downloaded, one after the other, into a folder
        named @what (downloads_folders)"""
        items = [it for it in items if player.downloadable(it)]
        if not items:
            self.say(f"Nothing in {what} can be downloaded (live streams "
                     "and radio stations can be recorded, with d)", True)
            return
        n = len(items)
        if n > BATCH_ASK and not self.confirm(
                f"Download all {n} videos of {what}?"):
            return
        how = self.choose_download(f"Download all of {what} ({n})", site)
        if how is None:
            return
        quality, fmt, sound, name = how
        folder = self.downloads_folder()
        if not folder:
            return
        whole = player.Whole(None, player.file_name(what) if
                             self.cfg.downloads_folders else None)
        job_it = Item("playlist", id=items[0]["id"], title=what)
        if private:
            job_it.f["private"] = True
        try:
            dl = player.Batch(self.cfg.downloader, folder, job_it, items,
                              quality, fmt, sound, whole,
                              () if private else
                              sponsorblock.categories(self.cfg),
                              self.cfg.video_codec)
        except FileNotFoundError:
            self.say(f"{self.cfg.downloader} is not installed", True)
            return
        self.downloads.append(DownloadJob(dl, job_it, folder, name))
        self.say(f"Downloading all of {what} ({n}, {name}): the top bar "
                 "follows it")

    def shown_downloads(self):
        """the downloads to show: an add-on's only while it is open"""
        return [j for j in self.downloads if not j.private or self.addon]

    def poll_downloads(self):
        for job in list(self.downloads):
            if job.dl.running():
                continue
            # what it said last
            job.dl.poll()
            self.downloads.remove(job)
            p = job.dl.progress
            if job.private:
                # in no list; said only while it is open
                if self.addon and job.dl.cancelled:
                    self.say("Download stopped")
                elif self.addon and job.dl.status == 0:
                    self.say(f"✓ Downloaded, in {job.folder}", False,
                             DONE_MESSAGE_TIME)
                elif self.addon:
                    self.say("Download failed", True, DONE_MESSAGE_TIME)
                continue
            if getattr(job.dl, "recording", False):
                self.recorded(job)
            elif job.dl.cancelled:
                self.say(f"Download stopped: {job.title}")
            elif job.dl.whole and p.items:
                # some videos of a playlist may not be had: said, the rest
                # kept
                got = max(0, p.item - p.failed) if p.item else 0
                # "[youtube] abc: Private video": the reason
                why = p.error.split(": ", 1)[-1] if p.error.startswith(
                    "[") else p.error
                self.say(f"✓ Downloaded {job.title}"
                         + (f" ({p.failed} of {p.items} couldn't be: {why})"
                            if p.failed else "") + f", in {job.dl.file()}",
                         bool(p.failed and not got), DONE_MESSAGE_TIME)
                try:
                    self.lib.download_add(job.item, job.dl.file(),
                                          job.dl.quality ==
                                          config.QUALITY_AUDIO)
                except LibError as e:
                    log.warn(f"downloads: {e}")
            elif job.dl.status and p.error:
                # the reason first: a title can fill the line
                self.say(f"Download failed, {p.error}: {job.title}", True,
                         DONE_MESSAGE_TIME)
            elif job.dl.status:
                self.say(f"Download failed: {job.title}", True,
                         DONE_MESSAGE_TIME)
            else:
                self.say(f"✓ Downloaded: {job.title}, in {job.folder}",
                         False, DONE_MESSAGE_TIME)
                try:
                    self.lib.download_add(job.item, job.dl.file() or
                                          job.folder, job.dl.quality ==
                                          config.QUALITY_AUDIO)
                except LibError as e:
                    log.warn(f"downloads: {e}")

    def recorded(self, job):
        """a recording ended: stopped, or the stream did"""
        if not job.dl.ok():
            why = job.dl.progress.error
            self.say(f"Nothing recorded{', ' + why if why else ''}: "
                     f"{job.title}", True, DONE_MESSAGE_TIME)
            return
        self.say(f"✓ Recorded: {job.title}, in {job.folder}", False,
                 DONE_MESSAGE_TIME)
        try:
            self.lib.download_add(job.item, job.dl.file(), False)
        except LibError as e:
            log.warn(f"downloads: {e}")

    # --- more actions ------------------------------------------------------

    def copy_link(self, it):
        """the link, to the terminal's clipboard (OSC 52)"""
        ident = it["id"] if it else None
        if not ident:
            return
        if sites.site_of(ident) != "youtube":
            url = sites.page_url(ident)
        elif it.kind == "channel":
            url = f"https://www.youtube.com/channel/{ident}"
        elif it.kind == "playlist":
            url = f"https://www.youtube.com/playlist?list={ident}"
        else:
            url = f"https://youtu.be/{ident}"
        self.term_write(f"\x1b]52;c;{base64.b64encode(url.encode()).decode()}"
                        "\a")
        self.say(f"Copied {url}")

    def watch_later(self, it):
        if not it or it.kind not in ("video", "short"):
            return
        try:
            self.lib.list_add(WATCH_LATER, it)
            self.say("Added to Watch later")
        except LibError as e:
            self.say(str(e), e.kind != EXISTS)

    def add_to_list(self, it):
        if not it or it.kind not in ("video", "short"):
            return
        try:
            lists = [pl.name for pl in self.lib.lists()]
        except LibError as e:
            self.failed(e)
            return
        pick = self.choose("Add to", lists + ["New playlist..."])
        name = None
        if pick == len(lists):
            name = self.prompt("Name of the new playlist")
            if name:
                try:
                    self.lib.list_create(name)
                except LibError as e:
                    self.failed(e)
                    if e.kind != EXISTS:
                        return
        elif pick >= 0:
            name = lists[pick]
        if not name:
            return
        try:
            self.lib.list_add(name, it)
            self.say(f"Added to {name}")
        except LibError as e:
            if e.kind == EXISTS:
                self.say(f"Already in {name}")
            else:
                self.failed(e)

    # --- the categories kept on a site's Home (a setting) ------------------

    def kept_categories(self, site):
        return config.parse_categories(getattr(self.cfg,
                                               f"{site}_categories", ""))

    def category_kept(self, it):
        site, _, code = sites.split(it["id"])
        return any(c == code for c, _ in self.kept_categories(site))

    def keep_category(self, it):
        """f on a category: on its site's Home, or off it"""
        if not it or not sites.valid_category_id(it["id"]):
            return
        site, _, code = sites.split(it["id"])
        cats = self.kept_categories(site)
        name = it["title"] or code
        if any(c == code for c, _ in cats):
            if not self.confirm(f"Take {name} off {sites.NAMES[site]}'s "
                                "Home?"):
                return
            cats = [(c, n) for c, n in cats if c != code]
            said = f"{name} is off {sites.NAMES[site]}'s Home"
        else:
            cats.append((code, name))
            said = f"{name} is on {sites.NAMES[site]}'s Home"
        if self.save_setting(f"{site}.categories",
                             config.format_categories(cats)):
            self.say(said)

    def save_setting(self, key, value):
        """@key = @value, now and in the settings file: whether it went"""
        path = config.default_path(self.cfg)
        if not path:
            self.say("no home folder: nowhere to keep the settings", True)
            return False
        attr = config.setting(key).attr
        old = getattr(self.cfg, attr)
        try:
            self.cfg.set(key, value)
            config.edit_file(path, key, self.cfg.get(key) or None)
        except config.BadValue as e:
            self.say(f"{key}: {e}", True)
            return False
        except OSError as e:
            setattr(self.cfg, attr, old)
            self.say(f"{path}: {e.strerror}", True)
            return False
        return True

    def favourite(self, channel_id, name, handle=None):
        if not sites.valid_channel_id(channel_id):
            self.say("no channel to keep", True)
            return
        site = sites.site_of(channel_id)
        fav = self.lib.fav(channel_id)
        if fav:
            if self.confirm(f"Remove {fav.name} from favourites?"):
                try:
                    self.lib.fav_remove(channel_id)
                    self.say(f"Removed {fav.name}")
                except LibError as e:
                    self.failed(e)
            return
        try:
            self.lib.fav_add(channel_id, name or channel_id, handle)
            self.say(f"{name or channel_id} is a favourite: its new videos "
                     "will be on Home" if site == "youtube" else
                     f"{name or channel_id} is a favourite, on "
                     f"{sites.NAMES[site]}'s Home")
        except LibError as e:
            self.failed(e)

    # --- the keys of every list --------------------------------------------

    def list_key(self, s, key):
        n = len(s.items)
        it = s.items[s.sel] if n else None
        page = max(1, D.lines() // 4)
        if key in ("DOWN", "j"):
            if s.sel + 1 < n:
                s.sel += 1
        elif key in ("UP", "k"):
            if s.sel:
                s.sel -= 1
        elif key == "PGDN":
            s.sel = min(s.sel + page, max(0, n - 1))
        elif key == "PGUP":
            s.sel = max(0, s.sel - page)
        elif key in ("HOME", "g"):
            s.sel = 0
        elif key in ("END", "G"):
            s.sel = max(0, n - 1)
        elif it is not None and sites.is_radio(it["id"]) and \
                key in ENTER_KEYS + ("p", "a", "Q", "d", "f"):
            self.radio_key(it, key)
        elif key in ENTER_KEYS:
            self.open(it)
        elif key == "p":
            if it:
                self.play([it])
        elif key == "O":
            self.play_beside(it)
        elif key == "a":
            if it and sites.is_live(as_live(it)["id"]):
                self.play_live(as_live(it), "audio")
            elif it:
                self.play([it], config.QUALITY_AUDIO)
        elif key == "Q":
            self.play_choose(it)
        elif key == "u":
            self.subtitles(it)
        elif key == "P":
            if it:
                self.play(s.items[s.sel:])
        elif key == "A":
            self.enqueue(it)
        elif key == "w":
            self.watch_later(it)
        elif key == "+":
            self.add_to_list(it)
        elif key == "d":
            self.download(it)
        elif key == "R":
            self.rewind(it)
        elif key == "Y":
            self.lyrics(it)
        elif key == "D" and it and it.kind == "playlist":
            self.download_all(it)
        elif key == "y":
            self.copy_link(it)
        elif key == "c":
            from vts.tui import screens as S
            if it and it.kind != "channel" and valid_channel_id(
                    it["channel_id"]):
                self.push(S.channel(self, it["channel_id"]))
            elif it and it.kind != "channel" and sites.valid_channel_id(
                    it["channel_id"]):
                self.push(S.site_channel(self, it["channel_id"]))
        elif key == "f" and it and it.kind == "category":
            self.keep_category(it)
        elif key == "f":
            if it and it.kind == "channel":
                self.favourite(it["id"], it["title"], it["handle"])
            elif it:
                self.favourite(it["channel_id"], it["channel"])
        else:
            return False
        return True

    def on_mouse(self, s):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error:
            return
        up = getattr(curses, "BUTTON4_PRESSED", 0)
        down = getattr(curses, "BUTTON5_PRESSED", 0)
        if up and bstate & up:
            self.list_key(s, "UP")
            return
        if down and bstate & down:
            self.list_key(s, "DOWN")
            return
        if not bstate & (curses.BUTTON1_CLICKED |
                         curses.BUTTON1_DOUBLE_CLICKED) or mx >= self.cols:
            return
        if my == 0 and self.downloads_x is not None and \
                mx >= self.downloads_x:
            # the downloads in the top bar
            self.stop_download()
            return
        for i in range(len(self.entry_y), 0, -1):
            if my >= self.entry_y[i - 1]:
                s.sel = self.entry_first + i - 1
                if bstate & curses.BUTTON1_DOUBLE_CLICKED:
                    self.on_key("ENTER")
                return

    def on_key(self, key):
        from vts.tui import screens as S
        s = self.top()
        if self.help:
            self.help = False
            return
        if key == "MOUSE":
            self.on_mouse(s)
            return
        if key == "RESIZE":
            curses.update_lines_cols()
            # curses paints the whole screen again
            self.hide_thumb()
            return
        if key == "ESC" and self.addon and self.site == self.addon.key:
            # twice quickly: closed, YouTube's Home
            now = time.monotonic()
            if now - self._esc_at < PANIC_TIME:
                self.lock()
                return
            self._esc_at = now
        if key == "M-7" and self.addon:
            self.go_site(self.addon.key)
            return
        if self.addon and self.site == self.addon.key and \
                self.addon_key(s, key):
            return
        if s.key(self, key) or self.list_key(s, key):
            self.more(self.top())
            return
        if key == "q":
            if len(self.stack) > 1:
                self.pop()
            else:
                self.quit = True
        elif key in ("BACKSPACE", "LEFT", "h", "ESC"):
            self.pop()
        elif key == "?":
            self.help = True
        elif key == "b":
            self.next_site()
        elif key in ALT_SITES:
            if ALT_SITES[key] in self.shown_sites():
                self.go_site(ALT_SITES[key])
            else:
                self.say(f"{sites.NAMES[ALT_SITES[key]]} is left out: the "
                         "sites setting (4, General)", True)
        elif key == "1":
            self.root(self.home_of(self.site))
        elif key == "2":
            self.root(S.favourites(self, self.site))
        elif key == "3":
            self.root(S.library(self))
        elif key == "4":
            self.root(S.settings(self))
        elif key == "L":
            if not isinstance(s, S.LiveNow):
                self.push(S.live_now(self))
        elif key == "W":
            if not isinstance(s, S.Players):
                self.push(S.Players(self))
        elif key in ("/", "s") and self.addon and \
                self.site == self.addon.key:
            q = self.prompt("Search")
            if q and q.strip():
                self.addon.search(self, q.strip())
        elif key in ("/", "s"):
            yt = self.site == "youtube"
            q = self.prompt(
                "Search" if yt else "Find a SoundCloud artist, track or "
                "playlist (or a link)" if self.site == "soundcloud" else
                "Find a YouTube Music artist, song, album or playlist (or a "
                "link)" if self.site == "ytmusic" else
                "Find a radio station or a city (or a radio.garden link)"
                if self.site == "radio" else
                f"Find a {sites.NAMES[self.site]} channel (its name, or a "
                "link)", suggest=yt, recent=yt)
            if q and self.site == "radio" and self.open_addon(q):
                # the radio's search: an add-on's key opens it, before
                # anything is asked of anyone
                pass
            elif q:
                if yt:
                    try:
                        self.lib.search_add(q)
                    except LibError:
                        pass
                if self.open_link(q):
                    pass
                elif self.site == "radio":
                    from vts.tui import radio as R
                    R.search(self, q)
                else:
                    self.push(S.search(self, q) if yt else
                              S.site_search(self, self.site, q))
        elif key == "r":
            s.sel = s.top = 0
            s.reload(self)
        elif key == "u":
            # screens without a list of videos: what plays
            self.subtitles(None)
        elif key == "X":
            self.stop_download()
        else:
            self.player_key(key)

    def stop_download(self):
        """X, or a click on the top bar's downloads: one of those under way
        stopped (a recording keeps what it recorded)"""
        jobs = [j for j in self.shown_downloads() if j.dl.running()]
        if not jobs:
            self.say("Nothing is downloading or recording")
            return
        what = ["the recording" if getattr(j.dl, "recording", False)
                else "the download" for j in jobs]
        if len(jobs) == 1:
            if not self.confirm(f"Stop {what[0]} of {jobs[0].title}?"):
                return
            stop = jobs
        else:
            names = [f"{j.title} · {j.state()}" for j in jobs]
            pick = self.choose("Stop which one?", names + ["All of them"])
            if pick < 0:
                return
            stop = jobs if pick == len(jobs) else [jobs[pick]]
        for j in stop:
            j.dl.cancel()
        self.say("Stopping...")

    def more(self, s):
        """the end of the list: its next page"""
        if s and not s.done and s.items and s.sel + 3 >= len(s.items):
            self.busy("Loading more...")
            if not s.more(self):
                s.done = True

    # --- updates in the background -----------------------------------------

    def start_updates(self):
        """the rules once a day, yt-dlp once a week, without waiting"""
        if self.cfg.offline or not self.cfg.updates:
            return
        if update.due("rules", update.RULES_EVERY):
            update.done("rules")
            rev = self.yt.rules.revision

            def rules():
                try:
                    new = update.update_rules(rev)
                    if new:
                        log.info(f"rules updated to revision {new.revision}")
                        self.yt.set_rules(new)
                except (update.UpdateError, BadRules) as e:
                    log.dbg(f"rules update: {e}")
            self._updating = threading.Thread(target=rules, daemon=True)
            self._updating.start()
        if update.due("sites", update.RULES_EVERY):
            update.done("sites")
            threading.Thread(target=update.update_sites, daemon=True).start()
        # vts itself, installed when it quits
        from vts import selfupdate
        threading.Thread(target=selfupdate.check, daemon=True).start()
        if update.due("yt-dlp", update.YTDLP_EVERY):
            update.done("yt-dlp")
            try:
                update.ytdlp_update(self.cfg.downloader, background=True)
            except PermissionError:
                log.dbg("yt-dlp not updated: the system's")
            except OSError as e:
                log.dbg(f"yt-dlp not updated: {e}")

    def update_now(self):
        """what `vts update` does, waited for: the rules, then yt-dlp"""
        if self.cfg.offline:
            self.say("Not with --offline", True)
            return
        said, bad = [], False
        prog = os.path.basename(self.cfg.downloader)
        self.busy("Updating the description of YouTube's pages...")
        rev = self.yt.rules.revision
        try:
            new = update.update_rules(rev)
            if new:
                self.yt.set_rules(new)
                said.append(f"YouTube's pages: revision {new.revision}")
            else:
                said.append("YouTube's pages: up to date")
        except (update.UpdateError, BadRules) as e:
            said.append(f"YouTube's pages: {e}")
            bad = True
        update.done("rules")
        self.busy(f"Updating {prog}...")
        try:
            path, status, out = update.ytdlp_update(self.cfg.downloader)
            lines = [line for line in out.splitlines() if line.strip()]
            if status:
                said.append(f"{prog}: it failed")
                bad = True
            else:
                said.append(lines[-1] if lines else f"{prog}: done")
        except FileNotFoundError:
            said.append(f"{prog} is not installed")
            bad = True
        except PermissionError:
            said.append(f"{prog}: the system's, its packages update it")
        except OSError as e:
            said.append(f"{prog}: {e.strerror}")
            bad = True
        update.done("yt-dlp")
        self.busy("Updating how vts reads the other sites...")
        for name, got in update.update_sites().items():
            if isinstance(got, str):
                bad = True
                said.append(f"{name}: {got}")
            elif got:
                said.append(f"{name}: revision {got}")
        update.done("sites")
        self.busy("Looking for a newer vts...")
        said.append(self.update_itself())
        self.say("; ".join(said), bad, DONE_MESSAGE_TIME)

    def update_itself(self):
        """a newer vts, installed when it quits, and Streamlink with it"""
        from vts import selfupdate
        commit, ok = selfupdate.installed()
        if not ok:
            return "vts: run from its source, not updated"
        update.done("vts")
        self.streamlink_now = True
        new = selfupdate.latest()
        if new is None:
            return "vts: GitHub didn't answer"
        if new == commit:
            return "vts: up to date"
        try:
            platform.write_atomic(selfupdate._data("vts-pending"), new + "\n")
        except (OSError, TypeError):
            return "vts: can't keep the update for later"
        return "vts: a newer version, installed when you quit"

    def confirm_quit(self):
        """downloads under way: quit anyway?"""
        state = self.downloads[0].state()
        if len(self.downloads) > 1:
            q = (f"{len(self.downloads)} downloads are not finished "
                 f"({state}...): stop them and quit?")
        else:
            q = f"A download is not finished ({state}): stop it and quit?"
        return self.confirm(q)

    def run(self):
        start = self.cfg.start_site
        if start == "last":
            start = load_last_site()
        if start not in self.shown_sites():
            start = self.shown_sites()[0]
        self.go_site(start)
        # say now, not after a video failed, when nothing can play
        problem = update.can_play(self.cfg.player, self.cfg.downloader)
        if problem:
            self.say(problem, True, STARTUP_MESSAGE_TIME)
        else:
            # what the helper did after the last quit
            from vts import selfupdate
            done = selfupdate.report()
            if done:
                self.say(done, "couldn't" in done, STARTUP_MESSAGE_TIME)
        self.start_updates()
        try:
            self._loop()
        except KeyboardInterrupt:
            pass
        self.hide_thumb()

    def _loop(self):
        while not self.quit:
            self.draw()
            key = read_key(THUMB_TICK if self.thumbs and self.thumbs.busy()
                           else TICK)
            if key == "INTERRUPT":
                break
            self.poll_player()
            self.poll_downloads()
            if self.thumbs:
                self.thumbs.poll()
            if key:
                try:
                    self.on_key(key)
                except LibError as e:
                    self.failed(e)
                except Exception as e:  # noqa: BLE001 the app goes on
                    import traceback
                    if self.addon and self.site == self.addon.key:
                        # an add-on's: nothing of it in the log
                        self.say(f"Something went wrong ({type(e).__name__})",
                                 True)
                    else:
                        log.err("".join(traceback.format_exception(e)))
                        self.say(f"Something went wrong ({e!r}), in "
                                 "~/.cache/vts/vts.log", True)
            # quitting would stop them
            if self.quit:
                self.poll_downloads()  # one may have just ended
                if self.downloads and not self.confirm_quit():
                    self.quit = False


def _last_site_path():
    d = platform.data_dir()
    return os.path.join(d, "last-site") if d else None


def save_last_site(site):
    """kept for start_site = last"""
    path = _last_site_path()
    if not path:
        return
    try:
        platform.mkdirs(os.path.dirname(path))
        platform.write_atomic(path, site + "\n")
    except OSError:
        pass


def load_last_site():
    path = _last_site_path()
    try:
        site = platform.read_file(path, 64).strip() if path else ""
    except OSError:
        site = ""
    return site if site in sites.SITES else "youtube"


def run(cfg):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        log.err("the full screen app needs a terminal; see 'vts --help' for "
                "commands")
        return 1
    try:
        lib = Library()
    except (LibError, OSError) as e:
        log.err(f"the library: {e}")
        return 1
    yt = Client(cfg)
    # messages go to a file while the screen is ours
    d = platform.cache_dir()
    if d:
        try:
            platform.mkdirs(d)
            log.set_file(os.path.join(d, "vts.log"))
        except OSError:
            pass
    app = App(cfg, lib, yt)
    if cfg.thumbnails != "no":
        from vts import thumbs
        try:
            app.thumbs = thumbs.Thumbs(cfg.thumbnails)
            log.dbg(f"thumbnails: {app.thumbs.mode}")
        except thumbs.Unavailable as e:
            log.dbg(f"thumbnails: {e}")
    os.environ.setdefault("ESCDELAY", "25")
    try:
        curses.wrapper(_main, app)
    finally:
        for p in app.players():
            p.finish()
        for job in app.downloads:
            job.dl.cancel()
            job.dl.wait(5)
        if app.thumbs:
            app.thumbs.close()
        lib.close()
        if not cfg.offline and cfg.updates:
            # what is pending, installed now that it quits
            from vts import selfupdate
            selfupdate.after_exit(force=app.streamlink_now)
        log.close()
    return 0


def _main(scr, app):
    D.scr = scr
    try:
        curses.set_escdelay(25)
    except (AttributeError, curses.error):
        pass
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    curses.cbreak()
    curses.noecho()
    try:
        curses.nonl()
    except curses.error:
        pass
    scr.keypad(True)
    mask = curses.BUTTON1_CLICKED | curses.BUTTON1_DOUBLE_CLICKED | \
        getattr(curses, "BUTTON4_PRESSED", 0) | \
        getattr(curses, "BUTTON5_PRESSED", 0)
    curses.mousemask(mask)
    D.colours()
    app.cols = curses.COLS
    app.run()
