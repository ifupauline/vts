# SPDX-License-Identifier: Apache-2.0
"""
The sites vts reads: YouTube, Twitch, SOOP, SoundCloud, YouTube Music
and the Radio.

YouTube's ids are YouTube's own ("dQw4w9WgXcQ", "UC..."). The others carry
their site, so that one library holds them all:

    twitch:LOGIN          a Twitch channel        (twitch:esl_sc2)
    twitch:live:LOGIN     what it streams now
    twitch:vod:NUMBER     one of its past broadcasts (or highlights...)
    twitch:clip:SLUG      a clip
    soop:BJID             a SOOP channel          (soop:brainzerg7)
    soop:live:BJID        what it broadcasts now
    soop:vod:NUMBER       one of its past broadcasts
    twitch:cat:NUMBER     a category (a game): twitch:cat:11989
    soop:cat:NUMBER       soop:cat:00040001
    soundcloud:NUMBER     an artist
    soundcloud:track:N    one of its tracks
    soundcloud:set:N      a playlist or an album
    ytmusic:UC...         a YouTube Music artist
    ytmusic:track:VIDEO   a song (or a music video): a YouTube video
    ytmusic:set:ID        an album (MPREb_...) or a playlist
    radio:rb.UUID         a radio station of Radio Browser
    radio:rg.ID           ... of Radio Garden
    radio:soma.ID         ... of SomaFM
"""

import re

from vts import rules

SITES = ("youtube", "twitch", "soop", "soundcloud", "ytmusic", "radio")
NAMES = {"youtube": "YouTube", "twitch": "Twitch", "soop": "SOOP",
         "soundcloud": "SoundCloud", "ytmusic": "YouTube Music",
         "radio": "Radio"}
# the sites with live streams (SoundCloud has none)
LIVE_SITES = ("twitch", "soop")
# the sites of music: sound first, artists, albums, new tracks checked
MUSIC_SITES = ("soundcloud", "ytmusic")

_LOWER = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_")


def _login(s, low, high):
    return low <= len(s) <= high and all(c in _LOWER for c in s)


def twitch_login(s):
    """a Twitch login: esl_sc2"""
    return isinstance(s, str) and _login(s, 1, 25)


def soop_id(s):
    """a SOOP channel's id: brainzerg7"""
    return isinstance(s, str) and _login(s, 2, 40)


def _number(s):
    return isinstance(s, str) and s.isascii() and s.isdigit() and \
        1 <= len(s) <= 20


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-"
                   r"[0-9a-f]{12}")


def radio_station(s):
    """a radio station, by where it is listed: rb.UUID (Radio Browser),
    rg.ID (Radio Garden), soma.ID (SomaFM)"""
    if not isinstance(s, str) or not s.isascii():
        return False
    where, _, code = s.partition(".")
    if where == "rb":
        return bool(_UUID.fullmatch(code))
    if where == "rg":
        return 4 <= len(code) <= 20 and rules.id_chars(code)
    if where == "soma":
        return 1 <= len(code) <= 40 and code.isalnum() and code.islower()
    return False


# SoundCloud: an artist by the number SoundCloud gives (soundcloud:2976616);
# a radio station is a channel (a favourite) and what plays (the history)
_CHANNEL = {"twitch": twitch_login, "soop": soop_id, "soundcloud": _number,
            "ytmusic": rules.valid_channel_id, "radio": radio_station}


def _set(s):
    """an album or a playlist of YouTube Music"""
    return isinstance(s, str) and 2 <= len(s) <= 80 and rules.id_chars(s)


# more sites, while an add-on that brings one is open: key -> its Site
_EXTRA = {}


def add_extra(key, site, name):
    """@site (a Site with a valid(ident) of its own) among the sites, as
    @key, until remove_extra"""
    _EXTRA[key] = site
    NAMES[key] = name
    _made[key] = site


def remove_extra(key):
    _EXTRA.pop(key, None)
    NAMES.pop(key, None)
    _made.pop(key, None)


def extra(key):
    """the Site an add-on brought as @key, or None"""
    return _EXTRA.get(key)


def site_of(ident):
    """the site of an id: youtube, twitch or soop"""
    head = ident.split(":", 1)[0] if isinstance(ident, str) else ""
    return head if head in _CHANNEL or head in _EXTRA else "youtube"


def split(ident):
    """ "soop:vod:123" -> ("soop", "vod", "123"); "twitch:abc" ->
    ("twitch", "", "abc"); a YouTube id -> ("youtube", "", ident)"""
    site = site_of(ident)
    if site == "youtube":
        return site, "", ident
    rest = ident[len(site) + 1:]
    what, sep, name = rest.partition(":")
    return (site, what, name) if sep else (site, "", rest)


def channel_id(site, name):
    """the library's id of the channel @name of @site"""
    return name if site == "youtube" else f"{site}:{name}"


def valid_channel_id(s):
    """a channel of any site"""
    if rules.valid_channel_id(s):
        return True
    if site_of(s) in _EXTRA:
        return _EXTRA[site_of(s)].valid(s, "channel")
    site, what, name = split(s) if isinstance(s, str) else ("", "x", "")
    return site in _CHANNEL and not what and _CHANNEL[site](name)


def valid_video_id(s):
    """a video, a live stream or a past broadcast of any site"""
    if rules.valid_video_id(s):
        return True
    if not isinstance(s, str):
        return False
    site, what, name = split(s)
    if site in _EXTRA:
        return _EXTRA[site].valid(s, "video")
    if site == "twitch":
        if what == "vod":
            return name.isascii() and name.isdigit() and len(name) <= 20
        if what == "clip":
            return 1 <= len(name) <= 100 and rules.id_chars(name)
        return what == "live" and twitch_login(name)
    if site == "soop":
        if what == "live":
            return soop_id(name)
        return what == "vod" and name.isascii() and name.isdigit() and \
            len(name) <= 20
    if site == "soundcloud":
        return what == "track" and _number(name)
    if site == "ytmusic":
        return what == "track" and rules.valid_video_id(name)
    if site == "radio":
        return not what and radio_station(name)
    return False


def valid_playlist_id(s):
    """a playlist or album of SoundCloud (soundcloud:set:NUMBER) or of
    YouTube Music (ytmusic:set:ID)"""
    if not isinstance(s, str):
        return False
    site, what, name = split(s)
    if site == "ytmusic":
        return what == "set" and _set(name)
    return site == "soundcloud" and what == "set" and _number(name)


def category_id(site, code):
    return f"{site}:cat:{code}"


def valid_category_id(s):
    """a category of Twitch or SOOP: digits, as each numbers them"""
    if not isinstance(s, str):
        return False
    site, what, code = split(s)
    return site in LIVE_SITES and what == "cat" and code.isascii() and \
        code.isdigit() and 1 <= len(code) <= 20


def sql_filter(site, column):
    """an SQL condition keeping the rows of @site, by the id in @column"""
    if site is None:
        return "1", ()
    if site == "youtube":
        return f"instr({column}, ':') = 0", ()
    return f"{column} LIKE ? ESCAPE '\\'", (site + ":%",)


class Site:
    """
    What vts asks of the sites other than YouTube (YouTube keeps its own,
    larger code: youtube.py, search.py, channel.py, video.py, feed.py).
    Each answer is made of rules.Item: channels ("channel") and what they
    broadcast ("video", with "live" for a live stream), their ids as
    above.
    """
    key = ""  # in SITES
    name = ""  # for people

    def find(self, query):
        """the channels whose name or id is like @query"""
        raise NotImplementedError

    def categories(self, query):
        """the categories (games) named like @query, as Items
        ("category"), the most watched first"""
        raise NotImplementedError

    def category(self, ident, after=None, languages=()):
        """the live streams in the category @ident, the most watched
        first: a rules.Page (its continuation for the next ones)"""
        raise NotImplementedError

    def channel(self, ident):
        """the channel @ident as an Item; SiteError if there is none"""
        raise NotImplementedError

    def live(self, idents):
        """{channel id: its live stream as an Item} for those live now"""
        raise NotImplementedError

    def status(self, idents):
        """
        [(channel Item, its live stream Item or None)] for the channels
        @idents that exist, in that order
        """
        raise NotImplementedError

    def past(self, ident, page=1):
        """a page of the past broadcasts of @ident (rules.Page)"""
        return rules.Page()

    def link(self, text):
        """the channel or broadcast id a link of the site names, or None"""
        return None

    def stream_url(self, it):
        """the address Streamlink or yt-dlp plays @it from"""
        raise NotImplementedError


class SiteError(Exception):
    """a site couldn't be reached, or doesn't know what was asked"""


_made = {}


def forget(key):
    """@key's Site made again when next asked (a newer description)"""
    _made.pop(key, None)


def get(key):
    """the Site for @key (twitch or soop), made when first asked"""
    if key not in _made:
        if key == "twitch":
            from vts.sites.twitch import Twitch
            _made[key] = Twitch()
        elif key == "soop":
            from vts.sites.soop import Soop
            _made[key] = Soop()
        elif key == "soundcloud":
            from vts.sites.soundcloud import SoundCloud
            _made[key] = SoundCloud()
        elif key == "ytmusic":
            from vts.sites.ytmusic import YTMusic
            _made[key] = YTMusic()
        elif key == "radio":
            from vts.sites.radio import Radio
            _made[key] = Radio()
        else:
            raise KeyError(key)
    return _made[key]


# --- live streams: where they are, the qualities Streamlink names ---------

# the heights each site's live streams come in, highest first
LIVE_HEIGHTS = {"twitch": (1080, 720, 480, 360, 160),
                "soop": (1080, 720, 540, 360)}


def live_id(site, name):
    """the id of what the channel @name of @site streams now"""
    return f"{site}:live:{name}"


def live_url(ident):
    """the page Streamlink plays the live stream @ident from"""
    site, what, name = split(ident)
    if what != "live" or not _CHANNEL.get(site, lambda s: False)(name):
        raise ValueError("not a live stream")
    if site == "twitch":
        return f"https://www.twitch.tv/{name}"
    return f"https://play.sooplive.co.kr/{name}"


def page_url(ident):
    """the web page of a Twitch or SOOP channel, stream or broadcast"""
    site, what, name = split(ident)
    if site == "radio":
        where, _, code = name.partition(".")
        if where == "rg":
            return f"https://radio.garden/listen/-/{code}"
        if where == "soma":
            return f"https://somafm.com/{code}/"
        return f"https://www.radio-browser.info/history/{code}"
    if site == "ytmusic":
        if what == "track":
            return f"https://music.youtube.com/watch?v={name}"
        if what == "set":
            return f"https://music.youtube.com/playlist?list={name}" \
                if not name.startswith("MPREb") else \
                f"https://music.youtube.com/browse/{name}"
        return f"https://music.youtube.com/channel/{name}"
    if site == "soundcloud":
        # as yt-dlp knows them, by their number
        return "https://api.soundcloud.com/" + {
            "track": "tracks", "set": "playlists"}.get(what, "users") + \
            f"/{name}"
    if site == "twitch":
        if what == "vod":
            return f"https://www.twitch.tv/videos/{name}"
        if what == "clip":
            return f"https://clips.twitch.tv/{name}"
        return f"https://www.twitch.tv/{name}"
    if what == "live":
        return f"https://play.sooplive.co.kr/{name}"
    if what == "vod":
        # yt-dlp knows SOOP's broadcasts by this address
        return f"https://vod.sooplive.com/player/{name}"
    return f"https://www.sooplive.co.kr/station/{name}"


def web_url(ident):
    """a page a browser shows, of a Twitch, SOOP or SoundCloud id"""
    if site_of(ident) == "soundcloud":
        # SoundCloud's own player, by the track's number
        import urllib.parse
        return "https://w.soundcloud.com/player/?url=" + \
            urllib.parse.quote(page_url(ident), safe="")
    return page_url(ident)


def is_radio(ident):
    """whether @ident is a radio station"""
    return site_of(ident) == "radio" and valid_channel_id(ident)


def is_live(ident):
    """whether @ident is a Twitch or SOOP live stream"""
    return isinstance(ident, str) and split(ident)[1] == "live" and \
        valid_video_id(ident)


def stream_names(site, quality):
    """
    what to ask Streamlink for: the names of the streams it may pick, the
    first it has (720 -> 720p60, 720p, 720p30, then lower ones, then the
    lowest there is). @quality: best, a height or audio
    """
    if quality == "best":
        return "best"
    if quality == "audio":
        # SOOP has no sound-only stream: its lowest, mpv drops the picture
        return "audio_only,worst" if site == "twitch" else "worst"
    top = int(quality)
    names = []
    for h in LIVE_HEIGHTS.get(site, ()):
        if h <= top:
            names += [f"{h}p60", f"{h}p", f"{h}p30"]
    return ",".join(names + ["worst"])
