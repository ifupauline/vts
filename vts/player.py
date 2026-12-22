# SPDX-License-Identifier: Apache-2.0
"""
Playing with mpv (which asks yt-dlp for the streams), and downloading
with yt-dlp. vts starts them as programs, never through a shell, with
links it builds itself from checked identifiers, and follows mpv through
its JSON IPC (a socket, a named pipe on Windows) to know where you are
in each video.
"""

import http.client as http_client
import itertools
import math
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

from vts import log, platform, sites
from vts.config import QUALITY_AUDIO, QUALITY_BEST, SOUND_QUALITIES
from vts.rules import (Item, valid_channel_id, valid_playlist_id,
                       valid_video_id)
from vts.text import clean

CONNECT_TIME = 20.0  # how long mpv may take to open its socket
QUIT_TIME = 3.0  # and to quit when asked

QUALITIES = (QUALITY_BEST, 2160, 1440, 1080, 720, 480, 360, 240, 144,
             QUALITY_AUDIO)
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
LOSSLESS = ("flac", "wav")
# what each sound quality takes from YouTube (the stream whose bitrate
# is closest to it, in kbit/s; None: the best there is) and the bitrate
# of a conversion
_SOUND = {"high": (None, "0"), "medium": (128, "128K"), "low": (64, "64K")}
_LANG_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                        "0123456789-,")


def quality_name(q):
    """ "720p (HD)", "Sound only" """
    return {QUALITY_BEST: "Best", QUALITY_AUDIO: "Sound only",
            2160: "2160p (4K)", 1440: "1440p (2K)", 1080: "1080p (Full HD)",
            720: "720p (HD)"}.get(q, f"{q}p")


def sound_name(sound):
    """ "Medium (about 128 kbit/s)" """
    return {"high": "High (the best YouTube has)",
            "medium": "Medium (about 128 kbit/s)",
            "low": "Low (about 64 kbit/s, half the data)"}[sound]


def play_name(quality, sound="high"):
    """ "720p (HD)", "Sound only, low quality" """
    if quality == QUALITY_AUDIO:
        return f"Sound only, {sound} quality"
    return quality_name(quality)


def ytdl_format(quality):
    """the yt-dlp format for @quality"""
    if quality == QUALITY_AUDIO:
        return "bestaudio/best"
    if quality == QUALITY_BEST:
        return "bestvideo+bestaudio/best"
    # and when nothing fits under that height, whatever there is
    return (f"bestvideo[height<=?{quality}]+bestaudio/"
            f"best[height<=?{quality}]/best")


# the video_codec setting: how yt-dlp should rank YouTube's videos of a
# height. Always a file (DASH) rather than a playlist of pieces (HLS, as
# YouTube's "Premium" 1080p): mpv can only seek in those piece by piece,
# and the picture then runs out of step with the sound, a separate file.
# Then in the codec asked for, or an older one.
CODECS = {"vp9": "res,proto,vcodec:vp9", "h264": "res,proto,vcodec:h264",
          "av1": "res,proto", "any": None}


def ytdl_sort(quality, sound, codec="vp9"):
    """
    how yt-dlp should rank the streams, or None for its own order: for
    the sound only, near the bitrate of @sound (by bitrate alone, it would
    put a 70 kbit/s Opus before a 128 kbit/s M4A); for videos, the
    highest, then in @codec rather than a newer one (yt-dlp would take
    AV1 first, which most graphics cards can't decode: big videos then
    stutter and their picture lags behind the sound)
    """
    if quality == QUALITY_AUDIO:
        rate = _SOUND[sound][0]
        return f"abr~{rate}" if rate else None
    return CODECS.get(codec)


def video_url(it):
    """the page of @it on YouTube (or SOOP), built from its checked id"""
    ident = it["id"] if isinstance(it, Item) else it
    if isinstance(it, Item) and it.f.get("private"):
        # an add-on's: the address it gave
        url = str(it["url"] or "")
        if url.startswith("https://"):
            return url
        raise ValueError("not a video")
    if valid_video_id(ident):
        return f"https://www.youtube.com/watch?v={ident}"
    # a radio station: the address of its stream, asked just before
    if sites.is_radio(ident) and isinstance(it, Item) and \
            str(it["stream"] or "").startswith(("http://", "https://")):
        return it["stream"]
    # a past broadcast of SOOP: yt-dlp plays it from its page
    if sites.valid_video_id(ident) and not sites.is_live(ident):
        return sites.page_url(ident)
    raise ValueError("not a video")


def now_playing(meta):
    """what a radio plays now, from mpv's metadata: "Artist - Title" (as
    Icecast and Shoutcast send it), else the title and artist of the
    stream's tags; None if it says nothing"""
    if not isinstance(meta, dict):
        return None
    low = {str(k).lower(): v for k, v in meta.items() if isinstance(v, str)}
    now = low.get("icy-title") or low.get("streamtitle")
    if not now and low.get("title"):
        now = " - ".join(x for x in (low.get("artist"), low["title"]) if x)
    now = clean(now or "").strip(" -")
    return now or None


def langs_ok(s):
    """ "fr,en": letters, digits, - and commas only"""
    return bool(s) and set(s) <= _LANG_CHARS


class PlayOptions:
    def __init__(self, cfg=None):
        self.quality = cfg.quality if cfg else 1080
        self.speed = 1.0
        self.subs = (cfg.subtitles or None) if cfg else None
        self.no_subs = False  # none at all, whatever mpv would pick
        self.terminal = False  # draw the video in the terminal
        self.resume = True  # start where the history says you stopped
        # a broadcast still recorded (Twitch): from its start, not near its
        # end as mpv would take it (it looks live: it has no end yet)
        self.from_start = False
        self.start = -1  # seconds into the first video, -1 for none
        self.ytdl = cfg.downloader if cfg else None
        # for the sound only: high, medium or low
        self.sound = cfg.sound_quality if cfg else "high"
        # a Twitch or SOOP live stream's: best, a height or audio
        self.live_quality = "best"
        # Twitch's low-latency mode
        self.low_latency = bool(cfg.twitch_low_latency) if cfg else False
        # mpv's window for the sound only too, to pause, seek, close it
        self.sound_window = bool(cfg.sound_window) if cfg else True
        self.codec = cfg.video_codec if cfg else "vp9"
        self.hwdec = bool(cfg.hardware_decoding) if cfg else True
        self.precise_seek = bool(cfg.precise_seeking) if cfg else True
        self.steady_sound = bool(cfg.steady_sound) if cfg else True
        self.audio_delay = cfg.audio_delay if cfg else 0.0
        # SponsorBlock: the kinds of parts to skip, () for none
        from vts import sponsorblock
        self.sponsor = sponsorblock.categories(cfg) if cfg else ()

    def copy(self):
        o = PlayOptions()
        o.__dict__.update(self.__dict__)
        return o


class PlayError(Exception):
    pass


class _Track:
    __slots__ = ("item", "start", "pos", "len", "played")

    def __init__(self, item, start):
        self.item = item
        self.start = start
        self.pos = 0.0
        self.len = 0.0
        self.played = False


_count = itertools.count()


class Player:
    """
    mpv playing @items (videos or Shorts, one after the other). With @lib,
    where each video starts comes from the history (o.resume) and where it
    was left goes back into it.
    """

    def __init__(self, player, lib, items, o):
        if not items:
            raise PlayError("nothing to play")
        self.lib = lib
        self.player = player
        self.opts = o
        self.tracks = []
        self.feeder = None  # Streamlink, giving mpv a live stream
        self.feeder_log = None
        # a Twitch or SOOP live stream plays alone, through Streamlink
        if sites.is_live(items[0]["id"]):
            items = items[:1]
        for i, it in enumerate(items):
            local = "file" in it.f
            if not local and not sites.valid_video_id(it["id"]):
                raise PlayError("not a video")
            start = 0
            if i == 0 and o.start >= 0:
                start = o.start
            elif o.resume and lib and not local and "live" not in it.f:
                start = lib.hist_resume(it["id"])
            self.tracks.append(_Track(Item(it.kind, **it.f), start))
        self.cur = 0
        self.paused = False
        self.muted = False
        self.volume = None
        self.status = None
        # SponsorBlock's parts of each video, asked while it starts
        self.segments = {}
        self.skipped = set()
        self.notice = None  # what happened, for vts to say once
        if o.sponsor:
            self._ask_segments(o.sponsor)
        self.conn = None
        self.addr = platform.ipc_address(f"mpv-{next(_count)}")
        if not self.addr:
            raise PlayError("no folder for mpv's socket")
        if not platform.find_program(player):
            raise PlayError(f"{player} is not installed")
        ytdl = None
        if o.ytdl:
            # mpv plays YouTube through yt-dlp: without it, nothing
            ytdl = platform.find_program(o.ytdl)
            if not ytdl:
                raise PlayError(f"{o.ytdl} is not installed: mpv needs it "
                                "to play YouTube videos")
            # mpv reads its script options split at commas
            if "," in ytdl:
                ytdl = None
        self.log_file = None
        # an add-on's videos: nothing of them kept (mpv's log, for why
        # nothing played, only for that while)
        self.private = any(t.item.f.get("private") for t in self.tracks)
        d = platform.cache_dir()
        if self.private:
            import tempfile
            try:
                fd, self.log_file = tempfile.mkstemp(prefix="vts-",
                                                     suffix=".log")
                os.close(fd)
            except OSError:
                self.log_file = None
        elif d:
            try:
                platform.mkdirs(d)
                self.log_file = os.path.join(d, "mpv.log")
            except OSError:
                pass
        live = sites.is_live(self.tracks[0].item["id"])
        # songs: their picture in mpv's window
        self.covers = {}
        if not live and not o.terminal and not self.private and (
                o.sound_window or o.quality != QUALITY_AUDIO):
            from vts import thumbs
            self.covers = thumbs.covers([t.item for t in self.tracks])
        args = self._live_args(o) if live else self._args(o, ytdl)
        if not platform.WINDOWS:
            try:
                os.unlink(self.addr)
            except OSError:
                pass
        stdin = subprocess.DEVNULL
        if live:
            self.feeder = self._feed(o)
            stdin = self.feeder.stdout
        try:
            self.proc = subprocess.Popen(
                args, stdin=stdin,
                stdout=None if o.terminal else subprocess.DEVNULL,
                stderr=None if o.terminal else subprocess.DEVNULL,
                **platform._popen_flags(True))
        except OSError:
            self._stop_feeder()
            raise PlayError(f"can't start {player}") from None
        finally:
            if self.feeder:
                # mpv has it now: its end tells Streamlink to stop
                self.feeder.stdout.close()
        self.running = True
        self.started = time.monotonic()

    def _feed(self, o):
        """Streamlink, writing the live stream for mpv to read"""
        ident = self.tracks[0].item["id"]
        names = sites.stream_names(sites.site_of(ident), o.live_quality)
        err = subprocess.DEVNULL
        d = platform.cache_dir()
        if d:
            try:
                self.feeder_log = os.path.join(d, "streamlink.log")
                err = platform.open_append(self.feeder_log)
                err.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} "
                          f"{ident} {names}\n")
                err.flush()
            except OSError:
                self.feeder_log = None
                err = subprocess.DEVNULL
        extra = []
        if o.low_latency and sites.site_of(ident) == "twitch":
            extra.append("--twitch-low-latency")
        try:
            return subprocess.Popen(
                streamlink_command() + ["--stdout", "--loglevel", "error",
                                        *extra, sites.live_url(ident), names],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                **platform._popen_flags(True))
        except OSError:
            raise PlayError("can't start Streamlink") from None
        finally:
            if err is not subprocess.DEVNULL:
                err.close()

    def _stop_feeder(self):
        if not self.feeder or self.feeder.poll() is not None:
            return
        try:
            self.feeder.terminate()
            self.feeder.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self.feeder.kill()
            self.feeder.wait()

    def _live_args(self, o):
        """mpv reading the live stream Streamlink gives it"""
        it = self.tracks[0].item
        a = [self.player, f"--input-ipc-server={self.addr}"]
        if self.log_file:
            a.append(f"--log-file={self.log_file}")
        a.append("--force-media-title=" + clean(
            f"{it['channel'] or ''}: {it['title'] or ''}".strip(": ")))
        if o.low_latency and sites.site_of(it["id"]) == "twitch":
            a.append("--profile=low-latency")
        if o.hwdec and o.live_quality != "audio":
            # the graphics card decodes, as for the other videos
            a.append("--hwdec=auto-safe")
        if o.steady_sound:
            a.append("--audio-stream-silence=yes")
        if o.audio_delay:
            a.append(f"--audio-delay={o.audio_delay:+.2f}")
        if o.live_quality == "audio":
            a.append("--no-video")
            if o.sound_window and not o.terminal:
                a.append("--force-window=immediate")
        elif o.terminal:
            a += ["--vo=tct", "--really-quiet"]
        else:
            a.append("--force-window=immediate")
        a.append("-")
        return a

    def _args(self, o, ytdl):
        a = [self.player, f"--input-ipc-server={self.addr}"]
        if self.log_file:
            a.append(f"--log-file={self.log_file}")
        first = self.tracks[0].item
        if sites.is_radio(first["id"]):
            # a station's stream, played as it is (no yt-dlp); mpv's window
            # says what plays and where
            where = " · ".join(x for x in (first["title"], first["channel"])
                               if x)
            a += ["--ytdl=no", "--title=${?metadata/by-key/icy-title:"
                  "${metadata/by-key/icy-title} — }" + clean(where)]
            ytdl = None
        if self.private:
            # its window and its controls say "vts", mpv keeps nothing
            a += ["--title=vts", "--force-media-title=vts",
                  "--no-resume-playback", "--save-position-on-quit=no"]
        # the yt-dlp vts knows about, not an older one mpv may find first
        if ytdl:
            a.append(f"--script-opts=ytdl_hook-ytdl_path={ytdl}")
        # an add-on's own choice of streams, else the quality's
        own = first.f.get("format") if self.private else None
        a.append(f"--ytdl-format={own or ytdl_format(o.quality)}")
        if o.from_start:
            a.append("--demuxer-lavf-o-append=live_start_index=0")
        sort = None if own else ytdl_sort(o.quality, o.sound, o.codec)
        if sort:
            a.append(f"--ytdl-raw-options-append=format-sort={sort}")
        if o.hwdec and o.quality != QUALITY_AUDIO:
            # the graphics card decodes, where mpv knows it to be safe
            a.append("--hwdec=auto-safe")
        if o.steady_sound:
            # the sound device kept playing (silence) through seeks and
            # pauses: Bluetooth headphones otherwise start again with
            # their own delay, which mpv doesn't learn, and the sound
            # then lags behind the picture after each seek
            a.append("--audio-stream-silence=yes")
        if o.audio_delay:
            a.append(f"--audio-delay={o.audio_delay:+.2f}")
        if o.precise_seek:
            # every seek to the exact point, the seek bar's too: YouTube's
            # picture and sound are two streams, and a seek to the nearest
            # keyframe (mpv's way for arrows and the seek bar) can leave
            # the sound up to a second ahead of the picture
            a += ["--hr-seek=yes",
                  "--script-opts-append=osc-seekbarkeyframes=no"]
        if o.quality == QUALITY_AUDIO and not self.covers:
            # (songs with their picture: the sound only all the same, mpv
            # shows the picture as their video)
            a.append("--no-video")
        if o.speed > 0 and (o.speed < 0.999 or o.speed > 1.001):
            a.append(f"--speed={o.speed:.2f}")
        if o.no_subs:
            a.append("--sid=no")
        elif o.subs and langs_ok(o.subs):
            a += [f"--slang={o.subs}",
                  f"--ytdl-raw-options-append=sub-langs={o.subs}",
                  "--ytdl-raw-options-append=write-subs=",
                  "--ytdl-raw-options-append=write-auto-subs="]
        if o.terminal:
            a += ["--vo=tct", "--really-quiet"]
        elif o.quality != QUALITY_AUDIO or o.sound_window:
            a.append("--force-window=immediate")
        # each video with its own start; links built here, never options
        for i, t in enumerate(self.tracks):
            own = []
            if t.start > 0:
                own.append(f"--start={int(t.start)}")
            if i in self.covers:
                own.append(f"--cover-art-files-append={self.covers[i]}")
            if own:
                a += ["--{", *own]
            if "file" in t.item.f:
                # a downloaded file: its whole path, never an option
                a.append(os.path.abspath(t.item.f["file"]))
            else:
                a.append(video_url(t.item))
            if own:
                a.append("--}")
        return a

    # --- following it -----------------------------------------------------

    def current(self):
        """the video that plays (one of the items given)"""
        return self.tracks[self.cur].item if self.cur < len(self.tracks) \
            else None

    def now(self):
        """(index, position, length) of what plays, in seconds"""
        t = self.tracks[self.cur if self.cur < len(self.tracks) else 0]
        return self.cur, int(t.pos), int(t.len)

    def _send(self, obj):
        if not self.conn:
            return False
        try:
            self.conn.send(json.dumps(obj).encode() + b"\n")
            return True
        except OSError:
            return False

    def command(self, *words):
        """send mpv a command: "cycle", "pause"; False if it can't be"""
        return self._send({"command": list(words)})

    def append(self, it):
        """@it after the others: whether mpv took it"""
        if not valid_video_id(it["id"]):
            return False
        if not self.command("loadfile", video_url(it), "append"):
            return False
        self.tracks.append(_Track(Item(it.kind, **it.f), 0))
        return True

    def _connect(self):
        try:
            self.conn = platform.IpcConnection(self.addr)
        except OSError:
            self.conn = None
            return
        for n, name in enumerate(("playlist-pos", "time-pos", "duration",
                                  "media-title", "pause", "volume",
                                  "metadata", "mute"), 1):
            if not self._send({"command": ["observe_property", n, name]}):
                log.dbg("player: can't follow mpv")

    def _on_line(self, line):
        try:
            ev = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return
        if not isinstance(ev, dict) or ev.get("event") != "property-change":
            return
        name = ev.get("name")
        data = ev.get("data")
        number = isinstance(data, (int, float)) and not isinstance(data, bool)
        if name == "playlist-pos":
            if number and 0 <= data < len(self.tracks):
                self.cur = int(data)
            return
        if name == "pause":
            self.paused = data is True
            return
        if name == "mute":
            self.muted = data is True
            return
        if name == "volume":
            if number:
                self.volume = data
            return
        if name == "metadata":
            # a radio's: what it plays now (the song, the show)
            t = self.tracks[self.cur if self.cur < len(self.tracks) else 0]
            now = now_playing(data)
            if sites.is_radio(t.item["id"]) and now and \
                    now != t.item["now"]:
                t.item.f["now"] = now
            return
        t = self.tracks[self.cur if self.cur < len(self.tracks) else 0]
        if name == "time-pos" and number:
            t.pos = float(data)
            t.played = True
            self._skip(t)
        elif name == "duration" and number:
            t.len = float(data)
        elif (name == "media-title" and isinstance(data, str) and
              "title" not in t.item.f and not data.startswith("https://")):
            t.item.f["title"] = clean(data)

    def _ask_segments(self, cats):
        """SponsorBlock's parts of the YouTube videos, in the background"""
        from vts import sponsorblock
        videos = [t.item["id"] for t in self.tracks
                  if valid_video_id(t.item["id"])]

        def ask():
            for v in videos:
                self.segments[v] = sponsorblock.segments(v, cats)
        if videos:
            threading.Thread(target=ask, daemon=True).start()

    def _skip(self, t):
        """past a part SponsorBlock marked, once each"""
        from vts import sponsorblock
        for start, end, cat in self.segments.get(t.item["id"]) or ():
            key = (t.item["id"], start)
            if start <= t.pos < end - 1 and key not in self.skipped:
                self.skipped.add(key)
                self.command("seek", f"{end:.2f}", "absolute")
                what = sponsorblock.CATEGORIES.get(cat, cat)
                self.notice = f"Skipped the {what} ({int(end - start)} s)"
                self.command("show-text", self.notice)
                break

    def _read(self, timeout):
        try:
            lines = self.conn.read_lines(timeout)
        except (OSError, ConnectionError):
            # mpv closed its side: it is quitting
            self.conn.close()
            self.conn = None
            return
        for line in lines:
            self._on_line(line)

    def poll(self, timeout=0.0):
        """follow the player for up to @timeout seconds: whether it plays"""
        until = time.monotonic() + max(0.0, timeout)
        while self.running:
            left = until - time.monotonic()
            st = self.proc.poll()
            if st is not None:
                self.status = st
                # what is still in the socket
                if self.conn:
                    self._read(0)
                self.running = False
                break
            if not self.conn:
                if time.monotonic() - self.started < CONNECT_TIME:
                    self._connect()
                if not self.conn:
                    time.sleep(min(0.1, max(0.0, left)))
            else:
                self._read(min(0.2, max(0.0, left)))
            if until - time.monotonic() <= 0:
                break
        return self.running

    def restart(self, o):
        """
        a new player for what plays from where it is, and what comes after
        it, with @o (its quality, say); a live stream starts again from now
        """
        start = self.cur if self.cur < len(self.tracks) else 0
        items = [t.item for t in self.tracks[start:]]
        again = o.copy()
        again.start = -1 if "live" in items[0].f else int(
            self.tracks[start].pos)
        again.resume = False
        self.finish()
        return Player(self.player, self.lib, items, again)

    def finish(self):
        """
        stop it if it still plays, record the positions in the history;
        (exit status, why nothing played when it ended on its own)
        """
        ended = not self.running
        if self.running and self.conn:
            self.command("quit")
        t0 = time.monotonic()
        while self.running and time.monotonic() - t0 < QUIT_TIME:
            self.poll(0.1)
        if self.running:
            try:
                self.proc.terminate()
                self.status = self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
                self.status = self.proc.wait()
            self.running = False
        if self.conn:
            self.conn.close()
            self.conn = None
        self._stop_feeder()
        if not platform.WINDOWS:
            try:
                os.unlink(self.addr)
            except OSError:
                pass
        for t in self.tracks if self.lib else ():
            if not t.played or "file" in t.item.f or t.item.f.get("private"):
                continue
            ln = int(t.len)
            # a live stream has no length: nothing to resume
            try:
                self.lib.hist_record(t.item, int(t.pos) if ln > 0 else 0,
                                     ln if ln > 0 else 0)
            except Exception as e:  # the library: say it, go on
                log.warn(f"history: {e}")
        played = any(t.played for t in self.tracks)
        problem = None
        # it ended on its own, not stopped: say why if nothing played
        if ended and not played:
            problem = (self.feeder and why_no_stream(self.feeder_log)) or \
                why_nothing(self.log_file)
        if self.private and self.log_file:
            try:
                os.unlink(self.log_file)
            except OSError:
                pass
            self.log_file = None
        return self.status or 0, problem


def streamlink_command():
    """
    how to run Streamlink: the one that comes with vts (VTS_STREAMLINK, a
    program, for the tests)
    """
    other = os.environ.get("VTS_STREAMLINK", "")
    if other and os.path.isabs(other):
        return [other]
    return [sys.executable, "-m", "streamlink"]


def why_no_stream(log_file):
    """Streamlink's last error in @log_file ("This stream is offline")"""
    try:
        text = platform.read_file(log_file, 1 << 20) if log_file else ""
    except OSError:
        return None
    last = text.rsplit("\n--- ", 1)[-1]
    for line in reversed(last.splitlines()):
        if line.startswith("error: "):
            msg = clean(line[7:]).strip()
            if "No playable streams" in msg or "offline" in msg.lower():
                return "Not live right now"
            return msg[:200] or None
    return None


def _short_links(s):
    """@s with each link cut after its site: "https://host/…" """
    return re.sub(r"(://[^/ '\"]*)/[^ '\"]*", "\\1/…", s)


def why_nothing(log_file):
    """
    why mpv played nothing, from its log: the last error, yt-dlp's first
    ("[ytdl_hook] ERROR: [youtube] ...: Sign in to confirm you're not a
    bot"). Lines look like "[   1.234][e][ytdl_hook] text".
    """
    found = ytdl = None
    try:
        text = platform.read_file(log_file, 4 << 20) if log_file else ""
    except (OSError, ValueError):
        text = ""
    for line in text.split("\n"):
        i = line.find("][e][")
        if i < 0:
            continue
        j = line.find("]", i + 5)
        if j < 0 or line[j + 1:j + 2] != " ":
            continue
        msg = line[j + 2:]
        if line[i + 5:i + 14] == "ytdl_hook" and ytdl is None:
            ytdl = msg
        found = msg
    if ytdl is not None:
        found = ytdl
    if found is None:
        return "mpv played nothing (vts doctor checks yt-dlp)"
    return "mpv played nothing: " + _short_links(clean(found.rstrip(" \r")))


# --- downloads ---------------------------------------------------------------

# yt-dlp's numbers, "NA" when it doesn't know
PROGRESS_TAG = "vts-progress "
PROGRESS_TEMPLATE = ("download:" + PROGRESS_TAG +
                     "%(progress.downloaded_bytes)s "
                     "%(progress.total_bytes)s "
                     "%(progress.total_bytes_estimate)s "
                     "%(progress.speed)s %(progress.eta)s")


class Progress:
    def __init__(self):
        self.done = 0.0  # bytes of the file under way
        self.total = 0.0  # its size, 0 if unknown
        self.speed = 0.0  # bytes a second, 0 if unknown
        self.eta = -1  # seconds left, -1 if unknown
        self.files = 0  # files begun (a video and its sound: 2)
        self.item = 0  # a whole playlist or channel: the video under way
        self.items = 0  # of how many
        self.failed = 0  # videos that couldn't be downloaded
        self.finishing = False  # joining, converting: after the downloads
        self.error = ""  # yt-dlp's last error
        self.file = None  # the last file named
        self.pieces = []  # the files named for the video under way

    def percent(self):
        return int(self.done * 100 / self.total) if self.total > 0 else None

    def line(self, line):
        """take in one line of what yt-dlp says: whether it changed"""
        line = line.replace("\r", "")
        if line.startswith(PROGRESS_TAG):
            nums = []
            for w in line[len(PROGRESS_TAG):].split()[:5]:
                try:
                    v = float(w)
                    nums.append(v if v >= 0 and not math.isnan(v) else -1)
                except ValueError:
                    nums.append(-1)
            nums += [-1] * (5 - len(nums))
            done, total, estimate, speed, eta = nums
            self.done = done if done > 0 else 0
            self.total = total if total > 0 else (estimate if estimate > 0
                                                  else 0)
            self.speed = speed if speed > 0 else 0
            self.eta = int(eta) if 0 <= eta < 1e7 else -1
            if not self.files:
                self.files = 1
            return True
        m = re.match(r"\[download\] Downloading (?:item|video) (\d+) of "
                     r"(\d+)", line)
        if m:
            # the next video of a playlist
            self.item, self.items = int(m.group(1)), int(m.group(2))
            self.files = 0
            self.pieces = []
            self.done = self.total = self.speed = 0
            self.eta = -1
            self.finishing = False
            return True
        if line.startswith("[download] Destination:"):
            self.files += 1
            self.done = self.total = self.speed = 0
            self.eta = -1
            self.file = line[len("[download] Destination:"):].strip()
            self.pieces.append(self.file)
            return True
        m = re.match(r"\[(Merger|ExtractAudio|VideoConvertor|FixupM3u8)\]",
                     line)
        if m:
            # joining picture and sound, making the MP3...
            self.finishing = True
            for marker in ('Merging formats into "', "Destination: "):
                i = line.find(marker)
                if i >= 0:
                    self.file = line[i + len(marker):].rstrip('"').strip()
                    if self.file not in self.pieces:
                        self.pieces.append(self.file)
            return True
        m = re.match(r'\[download\] (.*) has already been downloaded', line)
        if m:
            self.file = m.group(1)
            return True
        if line.startswith("ERROR: "):
            self.error = clean(line[7:])[:159]
            self.failed += 1
            return True
        return False


# a piece of a video before its streams are joined: "TITLE [ID].f303.webm"
_INTERMEDIATE = re.compile(r"\.f[\w-]+\.\w+$")


def leftovers(pieces, finishing):
    """what a download stopped in the middle of a video leaves of it, to
    delete: nothing is kept for later (a download asked again starts from
    nothing). @pieces: the files yt-dlp named for that video, the last the
    joined or converted one when @finishing"""
    out = []
    for p in pieces:
        base, ext = os.path.splitext(p)
        out += [p + ".part", p + ".ytdl", base + ".temp" + ext]
        folder = os.path.dirname(p) or "."
        try:
            name = os.path.basename(p) + ".part-Frag"
            out += [os.path.join(folder, f) for f in os.listdir(folder)
                    if f.startswith(name)]
        except OSError:
            pass
    parts = pieces[:-1] if finishing else pieces
    if finishing and any(os.path.exists(p) for p in parts):
        # stopped while joining or converting: none of it is whole
        out += pieces
    else:
        # a stream downloaded whole, not yet joined to the other
        out += [p for p in parts if _INTERMEDIATE.search(p)]
    return out


def _stop_and_clean(proc, pieces, finishing):
    """yt-dlp and what it started stopped at once, then what it left of
    the video under way deleted (Windows lets go of the files a moment
    after the programs end: tried for 5 s, in the background)"""
    platform.kill_tree(proc)
    pieces = list(pieces)

    def clean_up():
        try:
            proc.wait(10)
        except (OSError, subprocess.SubprocessError):
            pass
        left = [f for f in leftovers(pieces, finishing) if f]
        for _ in range(50):
            left = [f for f in left if os.path.exists(f)]
            for f in left:
                try:
                    os.remove(f)
                except OSError:
                    pass
            if not any(os.path.exists(f) for f in left):
                return
            time.sleep(0.1)
    threading.Thread(target=clean_up, daemon=True).start()


class Whole:
    """a whole playlist or channel tab to download: its address, and the
    folder of its own it goes in (None: the downloads folder)"""

    def __init__(self, url, subfolder=None):
        self.url = url
        self.subfolder = subfolder


def whole_url(it, tab=None):
    """the address of a YouTube playlist, or of a channel's tab"""
    if sites.site_of(it["id"]) == "ytmusic":
        # an album or a playlist, by the playlist it plays as
        if it.kind == "playlist" and it["list"] and \
                valid_playlist_id(it["list"]):
            return f"https://music.youtube.com/playlist?list={it['list']}"
        raise ValueError("not an album or a playlist")
    if sites.site_of(it["id"]) == "soundcloud":
        # a playlist, or all of an artist's tracks, by their number
        if it.kind == "playlist" and sites.valid_playlist_id(it["id"]) or \
                it.kind == "channel" and tab in (None, "tracks") and \
                sites.valid_channel_id(it["id"]):
            return sites.page_url(it["id"])
        raise ValueError("not a playlist or an artist")
    if it.kind == "playlist" and valid_playlist_id(it["id"]):
        return f"https://www.youtube.com/playlist?list={it['id']}"
    if it.kind == "channel" and valid_channel_id(it["id"]) and tab in (
            "videos", "shorts", "live"):
        page = "streams" if tab == "live" else tab
        return f"https://www.youtube.com/channel/{it['id']}/{page}"
    raise ValueError("not a playlist or a channel's tab")


def download_args(ytdlp, folder, items, quality, audio_format=None,
                  quiet=False, sound="high", whole=None, sponsor=(),
                  codec="vp9"):
    if quality == QUALITY_AUDIO and audio_format and \
            audio_format not in AUDIO_FORMATS:
        raise ValueError(audio_format)
    if sound not in SOUND_QUALITIES:
        raise ValueError(sound)
    own = None  # an add-on's own choice of streams
    if whole:
        # all of it, on past the videos that can't be had (private ones)
        where = os.path.join(folder, whole.subfolder) if whole.subfolder \
            else folder
        a = [ytdlp, "--yes-playlist", "--ignore-errors", "-f",
             ytdl_format(quality), "-o",
             os.path.join(where, "%(title)s [%(id)s].%(ext)s")]
    else:
        if items[0].f.get("private"):
            own = items[0].f.get("format")
        a = [ytdlp, "--no-playlist", "-f", own or ytdl_format(quality), "-o",
             os.path.join(folder, "%(title)s [%(id)s].%(ext)s")]
    # nothing remembered from before: no half file taken up again, a file
    # already there downloaded again
    a += ["--no-continue", "--force-overwrites"]
    sort = None if own else ytdl_sort(quality, sound, codec)
    if sort:
        a += ["-S", sort]
    if quiet:
        # one line per step, in words vts reads
        a += ["--newline", "--progress-template", PROGRESS_TEMPLATE]
    if quality == QUALITY_AUDIO:
        a.append("--extract-audio")
        if audio_format:
            # the bitrate of the sound quality (lossless: the best)
            rate = "0" if audio_format in LOSSLESS else _SOUND[sound][1]
            a += ["--audio-format", audio_format, "--audio-quality", rate]
    urls = [whole.url] if whole else [video_url(it) for it in items]
    if sponsor and all(u.startswith("https://www.youtube.com/")
                       for u in urls):
        # SponsorBlock's parts cut out (with ffmpeg)
        a += ["--sponsorblock-remove", ",".join(sponsor)]
    # nothing after this is an option, whatever it looks like
    a.append("--")
    return a + urls


def download(ytdlp, folder, items, quality, audio_format=None,
             sound="high", sponsor=(), codec="vp9"):
    """download @items into @folder, yt-dlp showing it; its exit status"""
    path = platform.find_program(ytdlp)
    if not path:
        raise FileNotFoundError(ytdlp)
    p = subprocess.Popen(download_args(path, folder, items, quality,
                                       audio_format, sound=sound,
                                       sponsor=sponsor, codec=codec))
    try:
        return p.wait()
    except KeyboardInterrupt:
        p.terminate()
        p.wait()
        raise


class Download:
    """a download in the background, its progress read from yt-dlp"""

    def __init__(self, ytdlp, folder, item, quality, audio_format=None,
                 sound="high", whole=None, sponsor=(), codec="vp9"):
        path = platform.find_program(ytdlp)
        if not path:
            raise FileNotFoundError(ytdlp)
        self.item = item
        self.folder = folder
        self.quality = quality
        self.audio_format = audio_format
        self.whole = whole
        self.progress = Progress()
        self.status = None
        self.cancelled = False
        self.started = time.time()
        self._lines = queue.Queue()
        self.proc = subprocess.Popen(
            download_args(path, folder, [item], quality, audio_format, True,
                          sound, whole, sponsor, codec),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, **platform._popen_flags(True))
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for raw in self.proc.stdout:
            self._lines.put(raw.decode("utf-8", "replace").rstrip("\n"))
        self._lines.put(None)

    def poll(self):
        """take in what yt-dlp said: whether something changed"""
        changed = False
        while True:
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                break
            if line is None:
                self._reader.join(1)
                self.status = self.proc.wait()
                changed = True
                break
            changed |= self.progress.line(line)
        return changed

    def running(self):
        if self.status is None:
            self.poll()
        return self.status is None

    def cancel(self):
        """stopped at once, what it left of the video under way deleted"""
        self.cancelled = True
        if self.status is None:
            _stop_and_clean(self.proc, self.progress.pieces,
                            self.progress.finishing)

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.status is None:
            self.poll()
            if end is not None and time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def ok(self):
        return self.status == 0 and not self.cancelled

    def file(self):
        """the file made, as best yt-dlp said it (a whole playlist: its
        folder)"""
        if self.whole:
            return os.path.join(self.folder, self.whole.subfolder or "")
        f = self.progress.file
        if f and self.audio_format and self.quality == QUALITY_AUDIO:
            base, _ = os.path.splitext(f)
            if os.path.exists(f"{base}.{self.audio_format}"):
                return f"{base}.{self.audio_format}"
        if f and not os.path.isabs(f):
            f = os.path.join(self.folder, f)
        return f


def file_name(s, limit=80):
    """@s made fit for a file name on Linux and Windows"""
    s = "".join("_" if c in '/\\:*?"<>|' or ord(c) < 32 or ord(c) == 127
                else c for c in clean(s or ""))
    s = " ".join(s.split())[:limit].strip(". ")
    return s or "stream"


class Batch:
    """videos of any sites downloaded one after the other in the
    background (a playlist of yours, the videos of a channel's tab that
    yt-dlp can't list): one yt-dlp each, with what its site needs; read
    like a Download"""

    def __init__(self, ytdlp, folder, item, items, quality,
                 audio_format=None, sound="high", whole=None, sponsor=(),
                 codec="vp9"):
        path = platform.find_program(ytdlp)
        if not path:
            raise FileNotFoundError(ytdlp)
        if not items:
            raise ValueError("nothing to download")
        self.path = path
        self.item = item
        self.items = list(items)
        self.folder = folder
        self.where = os.path.join(folder, whole.subfolder) \
            if whole and whole.subfolder else folder
        self.quality = quality
        self.audio_format = audio_format
        self.sound = sound
        self.whole = whole or Whole(None)
        self.sponsor = sponsor
        self.codec = codec
        self.progress = Progress()
        self.progress.items = len(self.items)
        self.status = None
        self.cancelled = False
        self.started = time.time()
        self._failed = 0
        self._next = 0
        self.proc = None
        self._lines = None
        self._start_next()

    def _args(self, it):
        a = download_args(self.path, self.where, [it], self.quality,
                          self.audio_format, True, self.sound, None,
                          self.sponsor, self.codec)
        return a

    def _start_next(self):
        """the next video that can be started: whether there was one"""
        while self._next < len(self.items):
            it = self.items[self._next]
            self._next += 1
            p = self.progress
            p.item = self._next
            p.files = 0
            p.done = p.total = p.speed = 0
            p.eta = -1
            p.finishing = False
            p.pieces = []
            try:
                args = self._args(it)
                os.makedirs(self.where, exist_ok=True)
                self.proc = subprocess.Popen(
                    args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, **platform._popen_flags(True))
            except (OSError, ValueError) as e:
                self._failed += 1
                p.error = str(e)[:159]
                continue
            self._lines = queue.Queue()
            threading.Thread(target=self._read,
                             args=(self.proc, self._lines),
                             daemon=True).start()
            return True
        return False

    @staticmethod
    def _read(proc, lines):
        for raw in proc.stdout:
            lines.put(raw.decode("utf-8", "replace").rstrip("\n"))
        lines.put(None)

    def poll(self):
        """take in what yt-dlp said: whether something changed"""
        changed = False
        while self.status is None and self._lines is not None:
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                break
            if line is not None:
                changed |= self.progress.line(line)
                self.progress.failed = self._failed
                continue
            # this one is over
            changed = True
            if self.proc.wait() != 0:
                self._failed += 1
            self.progress.failed = self._failed
            self._lines = None
            if self.cancelled or not self._start_next():
                self._end()
        if self.status is None and self._lines is None and \
                not self.cancelled:
            # none could be started at all
            self._end()
        return changed

    def _end(self):
        self.progress.failed = self._failed
        self.progress.item = len(self.items)
        got = len(self.items) - self._failed
        self.status = 0 if got > 0 and not self.cancelled else 1

    def running(self):
        if self.status is None:
            self.poll()
        return self.status is None

    def cancel(self):
        """stopped at once, what it left of the video under way deleted"""
        self.cancelled = True
        if self.status is None and self.proc is not None:
            _stop_and_clean(self.proc, self.progress.pieces,
                            self.progress.finishing)
        if self._lines is None and self.status is None:
            self._end()

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.status is None:
            self.poll()
            if end is not None and time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def ok(self):
        return self.status == 0 and not self.cancelled

    def file(self):
        """where they went: their folder"""
        return self.where


def downloadable(it):
    """whether @it can be downloaded as a file: not a live stream on now,
    a coming one or a radio station"""
    if it is None or it.kind not in ("video", "short") or \
            "live" in it.f or "upcoming" in it.f or \
            sites.is_radio(it["id"]) or ":live:" in str(it["id"]):
        return False
    try:
        video_url(it)
    except ValueError:
        return False
    return True


class Recording:
    """
    a live stream written to a file by Streamlink until it ends or is
    stopped (stopping keeps what was recorded: like a Download for the app)
    """
    recording = True

    def __init__(self, folder, item, quality):
        ident = item["id"]
        site, _, name = sites.split(ident)
        self.item = item
        self.folder = folder
        self.quality = None  # not QUALITY_AUDIO: a video file
        self.progress = Progress()
        self.status = None
        self.cancelled = False
        self.started = time.time()
        stamp = time.strftime("%Y-%m-%d %H-%M")
        self.path = os.path.join(folder, file_name(
            f"{item['channel'] or name} {stamp} {item['title'] or ''}")
            + f" [{site} {name}].ts")
        self.progress.file = self.path
        self.proc = subprocess.Popen(
            streamlink_command() + [
                "--loglevel", "error", "--force", "--output", self.path,
                sites.live_url(ident),
                sites.stream_names(site, quality)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, **platform._popen_flags(True))
        self._err = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._last = (time.monotonic(), 0)

    def _read(self):
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("error: "):
                self._err.append(clean(line[7:])[:200])

    def poll(self):
        """the file's size so far: whether something changed"""
        changed = False
        try:
            size = os.path.getsize(self.path)
        except OSError:
            size = 0
        if size != self.progress.done:
            now = time.monotonic()
            t0, s0 = self._last
            if now - t0 >= 1:
                self.progress.speed = (size - s0) / (now - t0)
                self._last = (now, size)
            self.progress.done = size
            self.progress.files = 1
            changed = True
        if self.status is None and self.proc.poll() is not None:
            self._reader.join(1)
            self.status = self.proc.returncode
            if self._err:
                self.progress.error = self._err[-1]
            changed = True
        return changed

    def running(self):
        if self.status is None:
            self.poll()
        return self.status is None

    def cancel(self):
        """stop recording: what is in the file stays"""
        self.cancelled = True
        if self.status is None:
            try:
                self.proc.terminate()
            except OSError:
                pass

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.status is None:
            self.poll()
            if end is not None and time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def ok(self):
        """something was recorded"""
        return self.progress.done > 0

    def file(self):
        return self.path


# --- subtitles ---------------------------------------------------------------

INFO_MAX = 64 << 20  # yt-dlp's description of a video


class Subtitle:
    __slots__ = ("code", "name", "automatic")

    def __init__(self, code, name, automatic):
        self.code = code  # for PlayOptions.subs: "fr", "en-orig"
        self.name = name  # "French", "English (auto-generated)"
        self.automatic = automatic  # by YouTube: 1 as heard, 2 translated


def _subtitle(code, name, automatic):
    # the codes go on mpv's command line: checked like the settings
    if not langs_ok(code) or "," in code or len(code) > 20:
        return None
    name = clean(name or code)
    # "English (Original)": what is said, written by YouTube
    if name.endswith(" (Original)") and len(name) > 11:
        name = name[:-11]
    if automatic == 1:
        name += " (auto-generated)"
    elif automatic == 2:
        name += " (auto-translated)"
    return Subtitle(code, name, automatic)


def _track_name(tracks, code):
    lst = tracks.get(code)
    first = lst[0] if isinstance(lst, list) and lst else None
    name = first.get("name") if isinstance(first, dict) else None
    return name if isinstance(name, str) else None


def subtitles(ytdlp, ident, language):
    """
    the subtitles of the video @ident as yt-dlp finds them: those written
    for it, then YouTube's automatic ones in the language spoken and in
    @language (the settings', "fr"); PlayError
    """
    url = video_url(ident)
    path = platform.find_program(ytdlp)
    if not path:
        raise PlayError(f"{ytdlp} is not installed")
    try:
        p = subprocess.run([path, "-J", "--skip-download", "--no-playlist",
                            "--no-warnings", "--", url],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=120,
                           **platform._popen_flags(False))
    except subprocess.TimeoutExpired:
        raise PlayError(f"{ytdlp} took too long") from None
    except OSError as e:
        raise PlayError(f"{ytdlp}: {e.strerror}") from None
    if p.returncode:
        raise PlayError(f"{ytdlp} couldn't read the video")
    try:
        doc = json.loads(p.stdout[:INFO_MAX].decode("utf-8", "replace"))
    except ValueError:
        raise PlayError(f"{ytdlp}'s answer isn't JSON") from None
    if not isinstance(doc, dict):
        raise PlayError(f"{ytdlp}'s answer isn't JSON")
    # the settings' language, without its country: "fr" for "fr-CA"
    lang = re.split(r"[-_]", language or "")[0][:7]
    out = []
    manual = doc.get("subtitles")
    manual = manual if isinstance(manual, dict) else {}
    for code in manual:
        if code != "live_chat":
            s = _subtitle(code, _track_name(manual, code), 0)
            if s:
                out.append(s)
    # of the automatic ones (all languages, translated), two make sense
    autos = doc.get("automatic_captions")
    for code in autos if isinstance(autos, dict) else ():
        orig = len(code) > 5 and code.endswith("-orig")
        # a written one in the language comes first
        if orig or (lang and code == lang and lang not in manual):
            s = _subtitle(code, _track_name(autos, code), 1 if orig else 2)
            if s:
                out.append(s)
    return out


# --- the radio's recordings -------------------------------------------------

RADIO_MP3 = (320, 256, 192, 160, 128, 96, 64)
RADIO_OPUS = (160, 128, 96, 64, 48)
RADIO_READ = 16 * 1024
RADIO_META_MAX = 255 * 16
RADIO_TIMEOUT = 20

# what a stream is, by its type: the file it is copied to, as broadcast
_RADIO_TYPES = {"audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/aac": "aac",
                "audio/aacp": "aac", "audio/x-aac": "aac", "audio/ogg": "ogg",
                "application/ogg": "ogg", "audio/opus": "opus",
                "audio/flac": "flac", "audio/x-flac": "flac"}
_RADIO_CODECS = {"MP3": "mp3", "AAC": "aac", "AAC+": "aac", "Opus": "opus",
                 "Ogg Vorbis": "ogg", "FLAC": "flac"}


def radio_record_choices(v):
    """[(name, how, kbit/s)] a station's stream (quality @v) can be
    recorded in: as broadcast, or re-encoded in MP3 or Opus below its own
    bitrate (above it, nothing would be gained); only as broadcast when
    its bitrate isn't known"""
    out = [(f"As broadcast ({v['label']}), not re-encoded", "copy", None)]
    rate = v.get("kbps") or 0
    if rate:
        out += [(f"MP3, {k} kbit/s", "mp3", k) for k in RADIO_MP3
                if k < rate]
        out += [(f"Opus, {k} kbit/s", "opus", k) for k in RADIO_OPUS
                if k < rate]
    return out


def icy_title(meta):
    """the StreamTitle of a block of Icecast/Shoutcast metadata"""
    text = meta.rstrip(b"\0")
    try:
        s = text.decode("utf-8")
    except UnicodeDecodeError:
        s = text.decode("latin-1")
    m = re.search(r"StreamTitle='(.*?)';", s, re.S)
    return clean(m.group(1)).strip(" -") if m else None


class _RadioFile:
    """where a recording's sound goes: a file as broadcast, or ffmpeg
    re-encoding it into one"""

    def __init__(self, path, how, kbps):
        self.path = path
        self.proc = None
        self.f = None
        if how == "copy":
            self.f = open(path, "xb")  # noqa: SIM115 (closed in close())
            return
        ffmpeg = platform.find_program("ffmpeg")
        if not ffmpeg:
            raise OSError("ffmpeg is needed to record in another quality")
        codec = ["-c:a", "libmp3lame"] if how == "mp3" else \
            ["-c:a", "libopus"]
        self.proc = subprocess.Popen(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-i", "pipe:0",
             "-vn", *codec, "-b:a", f"{kbps}k", "-y", path],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, **platform._popen_flags(True))
        self.f = self.proc.stdin

    def write(self, data):
        self.f.write(data)

    def close(self):
        try:
            self.f.close()
        except OSError:
            pass
        if self.proc:
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class RadioRecording:
    """
    a radio station's stream written to files until it is stopped (what is
    in them stays): as broadcast, or re-encoded by ffmpeg; in one file, or
    in a file a song, cut where the station says a new title (Icecast's and
    Shoutcast's metadata). Like a Download for the app.
    """
    recording = True

    def __init__(self, folder, station, urls, how="copy", kbps=None,
                 split=False, variant=None):
        self.item = station
        self.urls = list(urls)
        self.how = how
        self.kbps = kbps
        self.split = split
        self.variant = variant or {}
        self.quality = QUALITY_AUDIO
        self.progress = Progress()
        self.status = None
        self.cancelled = False
        self.started = time.time()
        self.now = None  # what the station said it plays
        stamp = time.strftime("%Y-%m-%d %H-%M")
        self.base = file_name(f"{station['title']} {stamp}")
        self.folder = os.path.join(folder, self.base) if split else folder
        if split:
            os.makedirs(self.folder, exist_ok=True)
        self.path = None
        self.out = None
        self.count = 0
        self._resp = None
        self._last = (time.monotonic(), 0)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # --- the files -----------------------------------------------------

    def _ext(self, ctype):
        if self.how != "copy":
            return self.how
        t = (ctype or "").split(";")[0].strip().lower()
        return _RADIO_TYPES.get(t) or _RADIO_CODECS.get(
            self.variant.get("codec")) or "mka"

    def _open(self, title, ext):
        """the next file: the recording's, or the song's"""
        self._close()
        if self.split:
            self.count += 1
            name = f"{self.count:03d} " + file_name(title or "untitled")
        else:
            name = self.base
        path = os.path.join(self.folder, f"{name}.{ext}")
        n = 1
        while os.path.exists(path):
            n += 1
            path = os.path.join(self.folder, f"{name} ({n}).{ext}")
        self.out = _RadioFile(path, self.how, self.kbps)
        self.path = path
        self.progress.file = path
        self.progress.files += 1

    def _close(self):
        if self.out:
            self.out.close()
            self.out = None

    def _write(self, data):
        if data:
            self.out.write(data)
            self.progress.done += len(data)

    # --- the stream ----------------------------------------------------

    def _run(self):
        why = None
        for url in self.urls:
            if self.cancelled:
                break
            try:
                self._record(url)
            except (OSError, ValueError, http_client.HTTPException) as e:
                if not self.cancelled:
                    why = clean(str(e))[:200]
            except Exception as e:  # a stream closed under it: stopped
                if not self.cancelled:
                    why = clean(str(e))[:200]
            finally:
                self._close()
            if self.progress.done or self.cancelled:
                break
        if not self.progress.done and why:
            self.progress.error = why
        self.status = 0 if self.progress.done or self.cancelled else 1

    def _record(self, url):
        import urllib.request
        if ".m3u8" in url.split("?")[0].lower():
            self._record_hls(url)
            return
        req = urllib.request.Request(url, headers={
            "Icy-MetaData": "1", "User-Agent": "vts"})
        self._resp = resp = urllib.request.urlopen(req,
                                                   timeout=RADIO_TIMEOUT)
        try:
            metaint = int(resp.headers.get("icy-metaint") or 0)
        except ValueError:
            metaint = 0
        ext = self._ext(resp.headers.get("Content-Type"))
        if not self.split:
            self._open(None, ext)
        pending = b""  # a song's sound before its title is known
        while not self.cancelled:
            data = resp.read(metaint or RADIO_READ)
            if not data:
                break
            if not metaint:
                if not self.out:
                    self._open(None, ext)
                self._write(data)
                continue
            # metaint bytes of sound, then the length of the metadata
            # (in 16 bytes) and the metadata
            while len(data) < metaint and not self.cancelled:
                more = resp.read(metaint - len(data))
                if not more:
                    break
                data += more
            n = resp.read(1)
            meta = resp.read(n[0] * 16) if n and n[0] else b""
            if len(meta) > RADIO_META_MAX:
                raise ValueError("bad metadata")
            title = icy_title(meta) if meta else None
            if self.out:
                self._write(data)
            else:
                pending += data
            if title is not None and title != self.now:
                self.now = title
                if self.split:
                    self._open(title, ext)
            if self.split and self.out is None and (
                    title is not None or len(pending) > metaint * 4):
                # no title said yet: the first file without one
                self._open(self.now, ext)
            if self.out and pending:
                self._write(pending)
                pending = b""
        if pending and not self.cancelled:
            if not self.out:
                self._open(self.now, ext)
            self._write(pending)

    def _record_hls(self, url):
        """HLS (pieces of a playlist): ffmpeg reads it; no titles, one file"""
        ffmpeg = platform.find_program("ffmpeg")
        if not ffmpeg:
            raise OSError("ffmpeg is needed to record this station")
        ext = self.how if self.how != "copy" else "mka"
        path = os.path.join(self.folder, f"{self.base}.{ext}")
        codec = ["-c", "copy"] if self.how == "copy" else \
            ["-c:a", "libmp3lame" if self.how == "mp3" else "libopus",
             "-b:a", f"{self.kbps}k"]
        proc = subprocess.Popen(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-i", url, "-vn",
             *codec, "-y", path], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **platform._popen_flags(True))
        self.path = path
        self.progress.file = path
        self.progress.files = 1
        while proc.poll() is None:
            if self.cancelled:
                proc.terminate()
                break
            try:
                self.progress.done = os.path.getsize(path)
            except OSError:
                pass
            time.sleep(0.5)
        try:
            proc.wait(10)
            self.progress.done = os.path.getsize(path)
        except (OSError, subprocess.TimeoutExpired):
            pass

    # --- as a Download --------------------------------------------------

    def poll(self):
        """whether something changed"""
        now = time.monotonic()
        t0, s0 = self._last
        if now - t0 >= 1:
            self.progress.speed = (self.progress.done - s0) / (now - t0)
            self._last = (now, self.progress.done)
        return True

    def running(self):
        return self.status is None

    def cancel(self):
        """stop recording: what is in the files stays"""
        self.cancelled = True
        resp = self._resp
        if resp is not None:
            try:
                resp.close()
            except OSError:
                pass

    def wait(self, timeout=None):
        self._thread.join(timeout)
        return self.status is not None

    def ok(self):
        return self.progress.done > 0

    def file(self):
        return self.folder if self.split else self.path
