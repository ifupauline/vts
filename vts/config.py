# SPDX-License-Identifier: Apache-2.0
"""
The settings: ~/.config/vts/config (on Windows %APPDATA%\\vts\\config),
lines of "key = value" and "# comments".
"""

import os

from vts import platform, util

CONFIG_MAX = 64 * 1024

QUALITY_BEST = -1
QUALITY_AUDIO = 0
HEIGHTS = (2160, 1440, 1080, 720, 480, 360, 240, 144)
THUMBNAILS = ("no", "auto", "blocks", "octants", "quarters", "half-blocks",
              "sixel", "kitty", "iterm2")
SOUND_QUALITIES = ("high", "medium", "low")
START_SITES = ("youtube", "twitch", "soop", "soundcloud", "ytmusic", "radio",
               "last")
# the qualities live streams and past broadcasts come in (Streamlink's
# names without "p"; audio: the sound only)
TWITCH_QUALITIES = ("best", "1080", "720", "480", "360", "160", "audio")
SOOP_QUALITIES = ("best", "1080", "720", "540", "360", "audio")
SECTIONS = ("General", "YouTube", "Twitch", "SOOP", "SoundCloud",
            "YouTube Music", "Radio")
PROGRAM_MAX = 255


class BadValue(ValueError):
    pass


def _letters(s):
    return s.isascii() and s.isalpha()


def check_language(v):
    """ "fr", "en-GB", "zh-Hant", written the way YouTube expects them"""
    main, dash, sub = v.partition("-")
    if (not 2 <= len(main) <= 3 or not _letters(main) or
            (dash and (not 2 <= len(sub) <= 4 or not _letters(sub)))):
        raise BadValue("expected a language code like fr, en-GB or pt-BR")
    out = main.lower()
    if dash:
        # regions upper case, scripts capitalised: zh-Hant
        out += "-" + (sub.upper() if len(sub) == 2 else sub.capitalize())
    return out


def check_region(v):
    if not v:
        return ""
    if len(v) != 2 or not _letters(v):
        raise BadValue("expected a two-letter country code like FR, "
                       "or nothing for automatic")
    return v.upper()


def check_quality(v):
    if v == "best":
        return QUALITY_BEST
    if v == "audio":
        return QUALITY_AUDIO
    h = util.parse_long(v, 1, 100000)
    if h in HEIGHTS:
        return h
    raise BadValue("expected best, audio, 2160, 1440, 1080, 720, 480, 360, "
                   "240 or 144")


def _one_of(choices):
    def check(v):
        if v in choices:
            return v
        raise BadValue("expected " + ", ".join(choices[:-1]) + " or " +
                       choices[-1])
    return check


def check_sound(v):
    if v in SOUND_QUALITIES:
        return v
    raise BadValue("expected high, medium or low")


def check_program(v):
    if not v or len(v.encode()) > PROGRAM_MAX:
        raise BadValue("expected the name or path of a program")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in v):
        raise BadValue("control characters are not allowed")
    return v


def check_subtitles(v):
    ok = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-,")
    if len(v) > 63 or not set(v) <= ok:
        raise BadValue("expected languages like fr,en, or nothing for none")
    return v


CHANNEL_TABS = ("videos", "shorts", "live", "playlists", "podcasts", "posts")


def check_channel_tabs(v):
    """ "videos,live,posts": a channel's tabs to show, in their order"""
    want = [t.strip().lower() for t in v.split(",") if t.strip()]
    if not want or any(t not in CHANNEL_TABS for t in want):
        raise BadValue("expected some of " + ",".join(CHANNEL_TABS))
    return ",".join(t for t in CHANNEL_TABS if t in want)


def parse_categories(v):
    """ "11989 StarCraft, 490422 StarCraft II" -> [("11989", "StarCraft"),
    ...]: the categories kept on a site's Home, their number and name"""
    out = []
    for part in (v or "").split(","):
        code, _, name = part.strip().partition(" ")
        if code:
            out.append((code, " ".join(name.split()) or code))
    return out


def format_categories(cats):
    return ", ".join(f"{code} {name.replace(',', ' ')}"
                     for code, name in cats)


def check_categories(v):
    cats = parse_categories(v)
    if any(not code.isdigit() or len(code) > 20 for code, _ in cats):
        raise BadValue("expected NUMBER NAME, with commas (f on a category "
                       "keeps it)")
    return format_categories(cats)


def check_languages(v):
    """ "en,ko": languages as two letters, or nothing for all"""
    langs = [x.strip().lower() for x in v.split(",") if x.strip()]
    if any(len(x) != 2 or not x.isalpha() or not x.isascii()
           for x in langs):
        raise BadValue("expected languages of two letters like en,ko, or "
                       "nothing for all")
    return ",".join(langs)


# the tabs of a Twitch or SOOP channel: what it streamed before, its posts
SITE_TABS = {"twitch": ("past", "highlights", "uploads", "clips"),
             "soop": ("past", "highlights", "catch", "all", "posts"),
             "soundcloud": ("tracks", "popular", "albums", "playlists",
                            "reposts", "likes"),
             "ytmusic": ("songs", "albums", "singles", "videos",
                         "playlists")}


def _tabs_of(site):
    def check(v):
        want = [t.strip().lower() for t in v.split(",") if t.strip()]
        if any(t not in SITE_TABS[site] for t in want):
            raise BadValue("expected some of " + ",".join(SITE_TABS[site]))
        return ",".join(t for t in SITE_TABS[site] if t in want)
    return check


LIVE_SITE_NAMES = ("youtube", "twitch", "soop")
ALL_SITES = ("youtube", "twitch", "soop", "soundcloud", "ytmusic", "radio")
RADIO_QUALITIES = ("best", "320", "256", "192", "128", "96", "64", "32")


def check_sites(v):
    """ "youtube,twitch": the sites the app shows, at least one"""
    want = [t.strip().lower() for t in v.split(",") if t.strip()]
    if not want or any(t not in ALL_SITES for t in want):
        raise BadValue("expected some of " + ", ".join(ALL_SITES) +
                       ", with commas (one at least)")
    return ",".join(t for t in ALL_SITES if t in want)


def check_replay_sites(v):
    """ "soop": some of the sites with past broadcasts, or none"""
    want = [t.strip().lower() for t in v.split(",") if t.strip()]
    if any(t not in ("twitch", "soop") for t in want):
        raise BadValue("expected some of twitch, soop, with commas, or "
                       "nothing")
    return ",".join(t for t in ("twitch", "soop") if t in want)


SPONSOR_CATEGORIES = ("sponsor", "selfpromo", "interaction", "intro",
                      "outro", "preview", "music_offtopic", "filler")


def check_sponsor_categories(v):
    want = [t.strip().lower() for t in v.split(",") if t.strip()]
    if not want or any(t not in SPONSOR_CATEGORIES for t in want):
        raise BadValue("expected some of " + ", ".join(SPONSOR_CATEGORIES)
                       + ", with commas")
    return ",".join(t for t in SPONSOR_CATEGORIES if t in want)


def check_delay(v):
    """ "0.2": seconds, from -2 to 2"""
    try:
        d = float(v.strip().replace(",", "."))
    except ValueError:
        raise BadValue("expected seconds, from -2 to 2: 0.2, -0.1") from None
    # (not a number: never between)
    if not -2 <= d <= 2:
        raise BadValue("expected seconds, from -2 to 2: 0.2, -0.1")
    return round(d, 2)


def check_live_sites(v):
    """ "twitch,soop": some of the sites with live streams, or none"""
    want = [t.strip().lower() for t in v.split(",") if t.strip()]
    if any(t not in LIVE_SITE_NAMES for t in want):
        raise BadValue("expected some of youtube, twitch, soop, with commas, "
                       "or nothing")
    return ",".join(t for t in LIVE_SITE_NAMES if t in want)


def check_category_streams(v):
    n = util.parse_long(v.strip(), 0, 10)
    if n is None:
        raise BadValue("expected a number from 0 to 10")
    return n


def check_bool(v):
    b = util.parse_bool(v)
    if b is None:
        raise BadValue("expected yes or no")
    return b


def check_thumbnails(v):
    if v in THUMBNAILS:
        return v
    b = util.parse_bool(v)
    if b is not None:
        return "auto" if b else "no"
    raise BadValue("expected auto, blocks, octants, quarters, half-blocks, "
                   "sixel, kitty, iterm2 or no")


def check_downloads(v):
    # a folder from the root or from home; empty: the usual one
    if (v and not v.startswith("/") and not v.startswith("~/") and v != "~"
            and not (platform.WINDOWS and (os.path.isabs(v) or
                                           v.startswith("~\\")))):
        raise BadValue("expected a folder like ~/Videos or /media/videos")
    if len(v.encode()) > 1023:
        raise BadValue("too long")
    return v


def quality_name(q):
    if q == QUALITY_BEST:
        return "best"
    if q == QUALITY_AUDIO:
        return "audio"
    return str(q)


def quality_label(q):
    """ "1080p", "best", "sound only" """
    if q == QUALITY_BEST:
        return "best"
    if q == QUALITY_AUDIO:
        return "sound only"
    return f"{q}p" if q != 2160 else "2160p (4K)"


class Setting:
    def __init__(self, key, check, values, default, about, choices=None,
                 section="YouTube"):
        self.key = key
        # where it is kept: twitch.quality in twitch_quality
        self.attr = key.replace(".", "_")
        self.section = section  # in SECTIONS
        self.check = check
        self.values = values  # what can be written, for people
        self.default = default  # what the default is, for people
        self.about = about  # what it does
        self.choices = choices  # the values to pick from, when a list


# in the order of `vts config`, with what they mean
# settings that existed once, still found in old settings files: ignored
# without a word (downloads_skip: downloads remember nothing since
# 2026-12-22)
RETIRED = frozenset({"downloads_skip"})

SETTINGS = (
    Setting("language", check_language, "a language code: fr, en, en-GB, "
            "pt-BR, zh-Hant...", "from your system (LANG), else en",
            "The language of YouTube's texts: dates (\"3 days ago\"), "
            "numbers of views, and the order of results, as on the "
            "website in that language."),
    Setting("region", check_region, "a two-letter country code: FR, US, "
            "GB... or nothing", "from your system (LANG), else YouTube's "
            "guess", "The country whose results YouTube gives: what is "
            "popular there, and the videos available there."),
    Setting("quality", lambda v: check_quality(v), "best, 2160, 1440, "
            "1080, 720, 480, 360, 240, 144 or audio", "1080",
            "The highest quality videos play in (p plays in it, the menus "
            "of Q and d start on it). When a video has nothing that high, "
            "the best it has plays. best: the highest there is; audio: "
            "the sound only, without picture.",
            ["best", "2160", "1440", "1080", "720", "480", "360", "240",
             "144", "audio"]),
    Setting("video_codec", _one_of(("vp9", "h264", "av1", "any")),
            "vp9, h264, av1 or any", "vp9",
            "The kind of video YouTube's are played and downloaded in, when "
            "there's a choice. vp9: decoded by nearly every graphics card, "
            "up to 4K. h264: by any, up to 1080p. av1: smaller, but only "
            "recent cards decode it: on others big videos stutter and the "
            "picture lags behind the sound. any: as yt-dlp picks (AV1 "
            "first).", ["vp9", "h264", "av1", "any"]),
    Setting("sound_quality", check_sound, "high, medium or low", "high",
            "The quality of the sound when only the sound plays (a, or "
            "quality = audio) or is downloaded; Q and d ask. high: the best "
            "YouTube has; medium: about 128 kbit/s; low: about 64 kbit/s, "
            "half the data. MP3, M4A and Opus downloads are made at that "
            "bitrate too.", list(SOUND_QUALITIES)),
    Setting("player", check_program, "the name or path of a program",
            "mpv", "The program that plays videos. vts talks to it while it "
            "plays (position, pause, next), which only mpv can do.",
            section="General"),
    Setting("hardware_decoding", check_bool, "yes or no", "yes",
            "Let the graphics card decode the videos (mpv's hwdec=auto-safe)"
            ": smooth big videos, a cool computer, the picture in time "
            "with the sound. no: as mpv's own settings say.",
            ["yes", "no"], "General"),
    Setting("steady_sound", check_bool, "yes or no", "yes",
            "Keep the sound device playing (silence) through seeks and "
            "pauses, so that Bluetooth headphones and some amplifiers don't "
            "start again late, the sound behind the picture. no: mpv stops "
            "it each time.", ["yes", "no"], "General"),
    Setting("audio_delay", check_delay, "seconds, from -2 to 2: 0.2, -0.1",
            "0",
            "Play the sound this much later (or earlier, below 0) than the "
            "picture, for a sound system with its own delay. While playing, "
            "Ctrl and + or - in mpv's window try other values (0.1 s each).",
            None, "General"),
    Setting("precise_seeking", check_bool, "yes or no", "yes",
            "Every seek (arrows, the seek bar, , and .) goes to the exact "
            "point, picture and sound together. no: to the nearest "
            "keyframe, a little faster, but the sound of YouTube's videos "
            "can then run ahead of the picture.", ["yes", "no"],
            "General"),
    Setting("sound_window", check_bool, "yes or no", "yes",
            "Show mpv's window when only the sound plays (a song, a "
            "SoundCloud track, a for the sound only), to pause, seek or "
            "close it there. no: no window, the keys of vts control it.",
            ["yes", "no"], "General"),
    Setting("downloader", check_program, "the name or path of a program",
            "yt-dlp", "The program that finds the streams of a video (for "
            "mpv too) and downloads them. vts keeps it up to date when you "
            "installed it yourself.", section="General"),
    Setting("subtitles", check_subtitles, "languages, most wanted first: "
            "fr,en or de-DE, or nothing", "nothing: no subtitles",
            "The subtitles shown by default, when a video has them in one "
            "of these languages (written for it, or made by YouTube). u "
            "picks others for one video."),
    Setting("comments", _one_of(("top", "newest")), "top or newest",
            "top", "The order comments come in: YouTube's top ones first, or "
            "the newest first (o switches on the comments; vts comments "
            "--top or --newest).", ["top", "newest"]),
    Setting("sponsorblock", check_bool, "yes or no", "no",
            "Skip the parts of YouTube videos that people marked on "
            "SponsorBlock (sponsor.ajay.app) while they play, and leave "
            "them out of downloads (sponsorblock_categories says which). "
            "yes sends SponsorBlock the first 4 characters of a hash of "
            "each video played (nothing else).", ["yes", "no"]),
    Setting("sponsorblock_categories", check_sponsor_categories,
            "some of " + ", ".join(SPONSOR_CATEGORIES) + ", with commas",
            "sponsor,selfpromo,interaction",
            "The parts SponsorBlock skips: sponsor (paid ads), selfpromo "
            "(the channel's own merchandise...), interaction (reminders to "
            "like and subscribe), intro, outro (end cards), preview "
            "(recaps), music_offtopic (talk in music videos), filler "
            "(tangents).", None),
    Setting("dislikes", check_bool, "yes or no", "no",
            "Show how many dislike a video (an estimate of Return YouTube "
            "Dislike, a public service: YouTube hides them). yes sends the "
            "id of each video you open (nothing else) to "
            "returnyoutubedislikeapi.com.", ["yes", "no"]),
    Setting("channel_tabs", check_channel_tabs,
            "some of " + ", ".join(CHANNEL_TABS) + ", with commas",
            ",".join(CHANNEL_TABS),
            "The tabs of a channel Tab goes through: its videos, Shorts, "
            "live streams, playlists, podcasts and posts (what it writes "
            "for its viewers).", None),
    Setting("compact", check_bool, "yes or no", "no",
            "Lists of videos one line each (the title, its length, when, "
            "how far you got) instead of two: twice as many on the screen.",
            ["yes", "no"], "General"),
    Setting("thumbnails", check_thumbnails, "auto, blocks, octants, "
            "quarters, half-blocks, sixel, kitty, iterm2 or no", "auto",
            "The pictures of videos in the app (when the terminal is 100 "
            "columns wide or more). auto: real pictures in the terminals "
            "that can show them (kitty, Ghostty, WezTerm, foot, Konsole, "
            "iTerm2), coloured blocks elsewhere. blocks: coloured blocks, "
            "for every terminal (and inside tmux): octants in the "
            "terminals that show them (Windows Terminal, GNOME Terminal "
            "and the other VTE ones), quarters elsewhere. octants: 8 "
            "pixels a character (fonts of 2024 on). quarters: 4. "
            "half-blocks: 2, for a font "
            "that shows the finer ones as boxes or gaps. sixel, kitty, "
            "iterm2: that kind of picture, when auto guesses wrong. no: "
            "none.",
            list(THUMBNAILS[1:]) + ["no"], "General"),
    Setting("notifications", check_bool, "yes or no", "yes",
            "Desktop notifications of what the timer of `vts check` (`vts "
            "check --install`, every 30 minutes) finds new: the videos of "
            "your favourite channels, the tracks and songs of your "
            "favourite artists, past broadcasts (new_replays) and who goes "
            "live (live_notify). n on Favourites leaves one out. no: none, "
            "it only notes them, for Home. By hand, `vts check --notify` "
            "asks for them.", ["yes", "no"], "General"),
    Setting("notifier", check_program, "the name or path of a program",
            "notify-send" if not platform.WINDOWS else "(Windows' own)",
            "The program that shows notifications on Linux. On Windows, "
            "Windows' own notifications are used.", section="General"),
    Setting("downloads", check_downloads, "a folder: ~/Videos/YouTube, "
            "/media/disk/videos" + (", D:\\Videos" if platform.WINDOWS
                                    else "") + ", or nothing",
            "your Downloads folder", "Where d puts what it downloads and "
            "records, and `vts download` without -d. It is made if it "
            "doesn't exist. nothing: your Downloads folder in the app, the "
            "current folder for `vts download`.",
            section="General"),
    Setting("downloads_folders", check_bool, "yes or no", "yes",
            "D downloads a whole playlist or channel: into a folder of its "
            "own, named after it, in the downloads folder. no: with the "
            "other downloads.", ["yes", "no"], "General"),
    Setting("updates", check_bool, "yes or no", "yes",
            "Once a day, fetch the latest description of the sites' "
            "pages and APIs (so that vts keeps working when they change "
            "them) and install a newer vts after you quit; "
            "once a week, update Streamlink and have yt-dlp update itself. "
            "no: never (vts update still does it when you ask).",
            ["yes", "no"], "General"),
    Setting("live_sites", check_live_sites,
            "some of youtube, twitch, soop, with commas",
            "youtube,twitch,soop",
            "The sites L (Live now) and vts check ask who of your "
            "favourites is live. YouTube is the slowest: one question for "
            "each favourite channel.", None, "General"),
    Setting("category_streams", check_category_streams,
            "a number from 0 to 10", "3",
            "On Twitch's and SOOP's Home, under your favourites: the most "
            "watched live streams of each category you keep (f on a "
            "category), this many. 0: none.", None, "General"),
    Setting("live_notify", check_live_sites,
            "some of youtube, twitch, soop, with commas, or nothing",
            "nothing", "A desktop notification when a favourite goes live, "
            "for these sites, with the timer of vts check (its minutes), "
            "once a stream: each check then asks who is live. n on "
            "Favourites leaves a channel out, as for its new videos.",
            None, "General"),
    Setting("new_replays", check_replay_sites,
            "some of twitch, soop, with commas, or nothing", "twitch,soop",
            "vts check (and r on the site's Home) looks for the new past "
            "broadcasts of your favourites of these sites: printed, "
            "notified like new videos (n on Favourites leaves a channel "
            "out), listed on the site's Home. One question a favourite.",
            None, "General"),
    Setting("sites", check_sites,
            "some of " + ", ".join(ALL_SITES) + ", with commas",
            ",".join(ALL_SITES),
            "The sites in the top bar, that b goes through (Alt+1 to Alt+6 "
            "name them in this order: YouTube, Twitch, SOOP, SoundCloud, "
            "YouTube Music, Radio). Leave out those you don't use.", None,
            "General"),
    Setting("start_site", _one_of(START_SITES),
            "youtube, twitch, soop, soundcloud, ytmusic, radio or last",
            "youtube",
            "The site vts opens on (b switches between them). last: the "
            "one you were on when you quit.", list(START_SITES), "General"),
    Setting("twitch.quality", _one_of(TWITCH_QUALITIES),
            "best, 1080, 720, 480, 360, 160 or audio", "best",
            "The quality Twitch's live streams play in, from their start "
            "too (R) (p plays in it, Q starts on it). When a stream has "
            "nothing that high, the best it has plays. audio: the sound "
            "only.", list(TWITCH_QUALITIES), "Twitch"),
    Setting("twitch.vod_quality", _one_of(TWITCH_QUALITIES),
            "best, 1080, 720, 480, 360, 160 or audio", "best",
            "The quality Twitch's past broadcasts, highlights, uploads "
            "and clips play in (p plays in it, Q starts on it). When one "
            "has nothing that high, the best it has plays. audio: the "
            "sound only.", list(TWITCH_QUALITIES), "Twitch"),
    Setting("twitch.low_latency", check_bool, "yes or no", "no",
            "Play Twitch's live streams a few seconds closer to live "
            "(Streamlink's low-latency mode, mpv's low-latency profile). "
            "The stream may pause more often on a slow connection.",
            ["yes", "no"], "Twitch"),
    Setting("twitch.categories", check_categories,
            "NUMBER NAME, with commas (f on a category keeps it)",
            "none", "The categories (games) on Twitch's Home: Enter lists "
            "their live streams, the most watched first. / finds one, f "
            "keeps it, - on Home lets it go.", None, "Twitch"),
    Setting("twitch.tabs", _tabs_of("twitch"),
            "some of past, highlights, uploads, clips, with commas",
            "past,highlights,clips", "The tabs of a Twitch channel's page "
            "(Tab goes through them): its past broadcasts, highlights, "
            "uploaded videos, clips (the most watched first).", None,
            "Twitch"),
    Setting("twitch.rewind", check_bool, "yes or no", "no",
            "p plays a Twitch live stream from its start (when the channel "
            "keeps its broadcasts), not from now. R does it for one.",
            ["yes", "no"], "Twitch"),
    Setting("twitch.languages", check_languages,
            "languages of two letters: en,ko, or nothing", "nothing: all",
            "The languages of the live streams a category lists.", None,
            "Twitch"),
    Setting("soop.categories", check_categories,
            "NUMBER NAME, with commas (f on a category keeps it)",
            "none", "The categories on SOOP's Home (스타크래프트...): Enter "
            "lists their live streams, the most watched first. / finds "
            "one, f keeps it, - on Home lets it go.", None, "SOOP"),
    Setting("soop.tabs", _tabs_of("soop"),
            "some of past, highlights, catch, all, posts, with commas",
            "past,highlights,catch,all,posts", "The tabs of a SOOP "
            "channel's page (Tab goes through them): its past broadcasts "
            "(다시보기), highlights, Catch, all its videos (uploads and clips "
            "too) and its posts (방송국 게시판).", None, "SOOP"),
    Setting("soop.quality", _one_of(SOOP_QUALITIES),
            "best, 1080, 720, 540, 360 or audio", "best",
            "The quality SOOP's live streams play in (p plays in it, Q "
            "starts on it). audio: the sound only.", list(SOOP_QUALITIES),
            "SOOP"),
    Setting("soop.vod_quality", _one_of(SOOP_QUALITIES),
            "best, 1080, 720, 540, 360 or audio", "best",
            "The quality SOOP's past broadcasts play in.",
            list(SOOP_QUALITIES), "SOOP"),
    Setting("soundcloud.tabs", _tabs_of("soundcloud"),
            "some of tracks, popular, albums, playlists, reposts, likes, "
            "with commas", "tracks,popular,albums,playlists,reposts,likes",
            "The tabs of a SoundCloud artist's page (Tab goes through "
            "them): its tracks, the most played ones, its albums, "
            "playlists, reposts and likes.", None, "SoundCloud"),
    Setting("ytmusic.tabs", _tabs_of("ytmusic"),
            "some of songs, albums, singles, videos, playlists, with commas",
            "songs,albums,singles,videos,playlists",
            "The tabs of a YouTube Music artist's page (Tab goes through "
            "them): its songs, albums, singles and EPs, music videos and "
            "playlists.", None, "YouTube Music"),
    Setting("ytmusic.video", check_bool, "yes or no", "no",
            "Play music videos with their picture (in the quality of the "
            "quality setting). no: the sound only, as for songs; Q still "
            "offers the picture.", ["yes", "no"], "YouTube Music"),
    Setting("radio.quality", _one_of(RADIO_QUALITIES),
            "best, 320, 256, 192, 128, 96, 64 or 32", "best",
            "The quality a station plays in, of those it has: the best, or "
            "the best not above so many kbit/s (to spare a slow or metered "
            "connection). Q chooses another for once.",
            list(RADIO_QUALITIES), "Radio"),
    Setting("radio.split", check_bool, "yes or no", "no",
            "What d offers first for a recording: one file a song (cut "
            "where the station says a new title, each named Artist - "
            "Title), or one file for all.", ["yes", "no"], "Radio"),
)

_BY_KEY = {s.key: s for s in SETTINGS}


def setting(key):
    return _BY_KEY.get(key)


class Config:
    def __init__(self):
        self.language = "en"
        self.region = ""
        self.quality = 1080
        self.sound_quality = "high"
        self.sound_window = True
        self.hardware_decoding = True
        self.precise_seeking = True
        self.steady_sound = True
        self.audio_delay = 0.0
        self.video_codec = "vp9"
        self.player = "mpv"
        self.downloader = "yt-dlp"
        self.subtitles = ""
        self.thumbnails = "auto"
        self.compact = False
        self.category_streams = 3
        self.comments = "top"
        self.dislikes = False
        self.sponsorblock = False
        self.sponsorblock_categories = "sponsor,selfpromo,interaction"
        self.channel_tabs = ",".join(CHANNEL_TABS)
        self.notifications = True
        self.notifier = "notify-send"
        self.downloads = ""
        self.downloads_folders = True
        self.updates = True
        self.sites = ",".join(ALL_SITES)
        self.start_site = "youtube"
        self.live_sites = "youtube,twitch,soop"
        self.live_notify = ""
        self.new_replays = "twitch,soop"
        self.twitch_quality = "best"
        self.twitch_vod_quality = "best"
        self.twitch_low_latency = False
        self.twitch_categories = ""
        self.twitch_tabs = "past,highlights,clips"
        self.twitch_rewind = False
        self.soop_tabs = "past,highlights,catch,all,posts"
        self.soundcloud_tabs = "tracks,popular,albums,playlists,reposts,likes"
        self.ytmusic_tabs = "songs,albums,singles,videos,playlists"
        self.ytmusic_video = False
        self.radio_quality = "best"
        self.radio_split = False
        self.twitch_languages = ""
        self.soop_categories = ""
        self.soop_quality = "best"
        self.soop_vod_quality = "best"
        # from the command line
        self.config_file = None
        self.verbose = False
        self.offline = False
        self._defaults_from_locale()

    def _defaults_from_locale(self):
        """ "fr_FR.UTF-8@euro": language fr, region FR"""
        loc = None
        for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
            loc = os.environ.get(var) or None
            if loc:
                break
        if not loc and platform.WINDOWS:
            loc = _windows_locale()
        if not loc:
            return
        n = len(loc)
        for i, c in enumerate(loc):
            if c in "_.@-":
                n = i
                break
        lang = loc[:n]
        if not 2 <= n <= 3 or not lang.islower():
            return
        try:
            self.language = check_language(lang)
        except BadValue:
            return
        rest = loc[n + 1:] if n < len(loc) and loc[n] in "_-" else ""
        region = rest
        for i, c in enumerate(rest):
            if c in ".@":
                region = rest[:i]
                break
        if len(region) == 2:
            try:
                self.region = check_region(region)
            except BadValue:
                pass

    def set(self, key, value):
        """set @key; KeyError when unknown, BadValue with why"""
        s = _BY_KEY.get(key)
        if not s:
            raise KeyError(key)
        setattr(self, s.attr, s.check(_nothing(s, value)))

    def get(self, key):
        """the value of @key as written in the file"""
        v = getattr(self, _BY_KEY[key].attr if key in _BY_KEY else key)
        if key == "quality":
            return quality_name(v)
        if isinstance(v, bool):
            return "yes" if v else "no"
        if isinstance(v, float):
            return f"{v:g}"
        return v

    def load(self, path):
        """
        read @path; returns the messages (warnings) and raises BadSettings
        with all of them when a value is wrong; OSError when unreadable
        """
        data = platform.read_file(path, CONFIG_MAX, binary=True)
        if b"\0" in data:
            raise BadSettings([f"{path}: not a settings file"])
        msgs = []
        bad = False
        for n, raw in enumerate(data.decode("utf-8", "replace").split("\n"),
                                1):
            line = raw.rstrip("\r").strip(" \t")
            if not line or line.startswith("#"):
                continue
            key, eq, value = line.partition("=")
            if not eq:
                msgs.append(f"{path}:{n}: expected key = value")
                bad = True
                continue
            key = key.strip(" \t")
            value = value.strip(" \t")
            # "a value" may be quoted, to keep its spaces visible
            if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
                value = value[1:-1]
            if key in RETIRED:
                # a setting vts no longer has: said nowhere, it changes
                # nothing
                continue
            try:
                self.set(key, value)
            except KeyError:
                msgs.append(f"{path}:{n}: unknown setting '{key}': ignored")
            except BadValue as e:
                msgs.append(f"{path}:{n}: bad value for '{key}': {e}")
                bad = True
        if bad:
            raise BadSettings(msgs)
        return msgs

    def write(self):
        """the settings as a settings file"""
        out = []
        for s in SETTINGS:
            v = self.get(s.key)
            out.append(f"{s.key} =" + (f" {v}" if v != "" else "") + "\n")
        return "".join(out)

    def downloads_dir(self):
        """the folder for downloads, made if missing; None without a home"""
        d = self.downloads
        if not d:
            return platform.downloads_dir()
        if d == "~" or d.startswith("~/") or d.startswith("~\\"):
            home = platform.home()
            if not home:
                return None
            d = home + d[1:]
        # "~/Videos/" and "~/Videos" alike
        while len(d) > 1 and d[-1] in "/\\" and not d.endswith(":\\"):
            d = d[:-1]
        platform.mkdirs(d)
        return d


class BadSettings(Exception):
    def __init__(self, msgs):
        super().__init__("\n".join(msgs))
        self.msgs = msgs


def _windows_locale():
    try:
        import locale
        loc = locale.getlocale()[0] or ""
    except (ValueError, AttributeError):
        return None
    # "French_France" on some versions: not a code, nothing to take
    return loc if "_" in loc and loc[:2].islower() else None


def default_path(cfg):
    """the settings file used: -c FILE, or the usual one (None if no home)"""
    if cfg.config_file:
        return cfg.config_file
    d = platform.config_dir()
    return os.path.join(d, "config") if d else None


def takes_nothing(s):
    """whether Setting @s can be left empty (its explanation then says
    "or nothing")"""
    try:
        s.check("")
    except BadValue:
        return False
    return True


def _nothing(s, value):
    """ "nothing" or "none", as the explanations and defaults say it: the
    empty value, for the settings that take one ("subtitles = nothing" is
    no subtitles, not a language called "nothing")"""
    if isinstance(value, str) and value.strip(" \t").lower() in (
            "nothing", "none") and takes_nothing(s):
        return ""
    return value


def edit_file(path, key, value):
    """
    set @key to @value in the settings file @path, keeping the rest of it
    (comments too): the line of the setting is changed, or one is added;
    with @value None, it goes and the default applies
    """
    try:
        lines = platform.read_file(path, CONFIG_MAX).split("\n")
    except FileNotFoundError:
        lines = []
    new = None if value is None else (f"{key} = {value}" if value != ""
                                      else f"{key} =")
    done = value is None  # None: the line goes, the default applies
    out = []
    for raw in lines:
        k, eq, _ = raw.strip(" \t").partition("=")
        if eq and not raw.lstrip().startswith("#") and k.strip() == key:
            if not done:
                out.append(new)
                done = True
            continue
        out.append(raw)
    lines = out
    if not done:
        while lines and lines[-1] == "":
            lines.pop()
        lines.append(new)
    text = "\n".join(lines).rstrip("\n") + "\n"
    d = os.path.dirname(path)
    if d:
        platform.mkdirs(d)
    platform.write_atomic(path, text)


def init_text(cfg):
    """a settings file with every setting explained, the current values"""
    import textwrap
    out = ["# vts settings: `key = value`, one per line; # starts a comment.",
           "# `vts config --help` explains them, `vts config` shows them.",
           ""]
    for s in SETTINGS:
        for line in textwrap.wrap(s.about, 74):
            out.append("# " + line)
        out.append(f"# values: {s.values}")
        out.append(f"# default: {s.default}")
        v = cfg.get(s.key)
        out.append(f"{s.key} = {v}" if v != "" else f"{s.key} =")
        out.append("")
    return "\n".join(out)


USAGE = """\
Usage: vts [OPTION]... [COMMAND [ARGUMENT]...]
Video Terminal Shell, a terminal client for YouTube.
Without a command, the full screen app starts (? shows its keys).

Options:
  -c, --config FILE  read the settings from FILE instead of
                     {config}
  -v, --verbose      say more about what happens
      --offline      no updates of the rules or yt-dlp
  -h, --help         show this help and exit
  -V, --version      show the version and exit

Commands:
  play VIDEO...      play videos or playlists with mpv
                     (vts play --help)
  download VIDEO...  download them with yt-dlp
  search WORDS...    search, with the website's filters
                     (vts search --help)
  suggest WORDS...   what the search box suggests
  info VIDEO         the video page: details, description,
                     chapters, what comes next
  comments VIDEO     its comments (vts comments --help)
  channel CHANNEL    a channel's videos, Shorts, live streams,
                     playlists, or search it (vts channel --help)
  playlist PLAYLIST  the videos of a playlist
  feed CHANNEL       a channel's latest uploads, from its feed
  fav ...            your favourite channels (vts fav --help)
  history ...        what you watched, where you stopped
  later ...          Watch later
  check              new videos of your favourites, with desktop
                     notifications (vts check --help)
  list ...           your playlists (vts list --help)
  config             show the settings in use; what each one does
                     and its values (vts config --help)
  subtitles VIDEO    its subtitles, for play --subs
  update             update the rules and yt-dlp now
  doctor             check that everything works
"""


def usage():
    where = ("%APPDATA%\\vts\\config" if platform.WINDOWS
             else "~/.config/vts/config")
    return USAGE.format(config=where)
