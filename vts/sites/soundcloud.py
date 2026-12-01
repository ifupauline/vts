# SPDX-License-Identifier: Apache-2.0
"""
SoundCloud, without an account: artists, their tracks, albums, playlists,
reposts and likes, search, and the newest tracks of favourite artists (for
vts check). What to ask and where is in vts/soundcloud.json, updated like
the rules.

SoundCloud's API (api-v2.soundcloud.com, the one of its website) wants
the key its own pages carry ("client_id"): read from its mobile page, kept
a few days in the cache, read again when SoundCloud refuses it. Tracks
play and download with yt-dlp, by their number. Some tracks only stream
encrypted (music from labels): neither yt-dlp nor mpv can play them, and
they say so; those of SoundCloud Go+ play as a 30 s preview.
"""

import json
import os
import re
import time
import urllib.parse

from vts import http, platform, util
from vts.rules import Item, Page
from vts.sites import (Site, SiteError, channel_id, split,
                       valid_channel_id, valid_playlist_id, valid_video_id)
from vts.text import clean

DESC_MAX = 64 * 1024
ANSWER_MAX = 8 * 1024 * 1024
PAGE_MAX = 4 * 1024 * 1024
KEY_FILE = "soundcloud-key"
TRACKS_AT_ONCE = 50  # tracks?ids=: SoundCloud's most

# what SoundCloud calls each kind of list of an artist
KINDS = ("tracks", "popular", "albums", "playlists", "reposts", "likes")


def load_description(path=None):
    """soundcloud.json: the one given, else the one built into vts"""
    path = path or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "soundcloud.json")
    with open(path, "rb") as f:
        data = f.read(DESC_MAX + 1)
    if len(data) > DESC_MAX:
        raise ValueError("soundcloud.json: too big")
    d = json.loads(data)
    paths = d.get("paths") if isinstance(d, dict) else None
    if not str(d.get("api", "")).startswith("https://") or \
            not isinstance(paths, dict) or \
            any(not isinstance(paths.get(k), str) for k in KINDS) or \
            not isinstance(d.get("key_pages"), list) or \
            not isinstance(d.get("key_pattern"), str):
        raise ValueError("soundcloud.json: not a description of SoundCloud")
    re.compile(d["key_pattern"])
    re.compile(d.get("key_scripts") or "x")
    return d


def _picture(url):
    """a picture of SoundCloud, in the size worth showing"""
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    return url.replace("-large.", "-t300x300.")


def _count(n, what):
    return f"{n:,} {what}" if isinstance(n, int) and \
        not isinstance(n, bool) else None


def _number(v):
    s = str(v) if isinstance(v, int) and not isinstance(v, bool) else ""
    return s if s.isdigit() else None


def user_item(u):
    """an artist (SoundCloud's user) as a channel Item"""
    if not isinstance(u, dict) or not _number(u.get("id")):
        return None
    return Item("channel", id=channel_id("soundcloud", _number(u["id"])),
                title=clean(u.get("username") or u.get("permalink") or "")
                or _number(u["id"]),
                handle=clean(u.get("permalink") or "") or None,
                subscribers=_count(u.get("followers_count"), "followers"),
                videos=_count(u.get("track_count"), "tracks"),
                description=clean(u.get("description") or "", True) or None,
                thumbnail=_picture(u.get("avatar_url")))


def track_item(t):
    """a track as a "video" Item; "locked" when it can't be played whole"""
    if not isinstance(t, dict) or not _number(t.get("id")) or \
            "title" not in t:
        return None
    user = t.get("user") if isinstance(t.get("user"), dict) else {}
    ms = t.get("full_duration") or t.get("duration")
    secs = ms // 1000 if isinstance(ms, int) and ms > 0 else None
    when = t.get("display_date") or t.get("created_at")
    it = Item("video", id=f"soundcloud:track:{_number(t['id'])}",
              title=clean(t.get("title") or "") or "Track",
              channel=clean(user.get("username") or "") or None,
              channel_id=channel_id("soundcloud", _number(user.get("id")))
              if _number(user.get("id")) else None,
              duration=util.format_time(secs) if secs else None,
              views=_count(t.get("playback_count"), "plays"),
              published=util.ago(when) if isinstance(when, str) else None,
              # as feeds give it: Home's order
              date=when if isinstance(when, str) else None,
              game=clean(t.get("genre") or "") or None,
              description=clean(t.get("description") or "", True) or None,
              thumbnail=_picture(t.get("artwork_url") or
                                 user.get("avatar_url")))
    media = t.get("media") if isinstance(t.get("media"), dict) else {}
    protocols = {((x.get("format") or {}).get("protocol"))
                 for x in media.get("transcodings") or ()
                 if isinstance(x, dict)}
    if t.get("policy") == "SNIP":
        it.f["locked"] = "30 s preview (Go+)"
    elif protocols and not protocols & {"progressive", "hls"}:
        it.f["locked"] = "protected"
    return it


# why a protected track can't play, when asked to
PROTECTED = ("protected: music of a label, only SoundCloud's own player "
             "plays it")


def set_item(p):
    """a playlist or an album as a "playlist" Item"""
    if not isinstance(p, dict) or not _number(p.get("id")):
        return None
    user = p.get("user") if isinstance(p.get("user"), dict) else {}
    album = p.get("is_album") or p.get("set_type") in ("album", "ep",
                                                        "single")
    return Item("playlist", id=f"soundcloud:set:{_number(p['id'])}",
                title=clean(p.get("title") or "") or "Playlist",
                channel=clean(user.get("username") or "") or None,
                channel_id=channel_id("soundcloud", _number(user.get("id")))
                if _number(user.get("id")) else None,
                videos=_count(p.get("track_count"), "tracks"),
                game="album" if album else None,
                published=util.ago(p.get("display_date") or
                                   p.get("created_at"))
                if p.get("display_date") or p.get("created_at") else None,
                thumbnail=_picture(p.get("artwork_url") or
                                   user.get("avatar_url")))


def _item(x):
    """what a list holds: a track, a playlist, or one in a repost or a
    like"""
    if not isinstance(x, dict):
        return None
    for k in ("track", "playlist"):
        if isinstance(x.get(k), dict):
            return _item(x[k])
    kind = x.get("kind")
    if kind == "user" or "username" in x:
        return user_item(x)
    if kind in ("playlist", "system-playlist") or "track_count" in x:
        return set_item(x)
    return track_item(x)


class SoundCloud(Site):
    key = "soundcloud"
    name = "SoundCloud"

    def __init__(self, description=None):
        if description is None:
            from vts import update
            description = update.best_site("soundcloud")
        self.d = description
        # the tests' own SoundCloud: https://HOST/PATH -> TEST/HOST/PATH
        self.test = os.environ.get("VTS_SOUNDCLOUD_URL", "")
        self.client_id = None

    # --- asking -------------------------------------------------------

    def _url(self, url):
        if self.test and url.startswith("https://"):
            url = self.test + "/soundcloud/" + url[len("https://"):]
        return url

    def _fetch(self, url, size=ANSWER_MAX):
        return http.fetch(http.Request(self._url(url), headers={
            "User-Agent": self.d.get("user_agent", "Mozilla/5.0")},
            max_size=size, retries=1))

    def _key_path(self):
        d = platform.cache_dir()
        return os.path.join(d, KEY_FILE) if d else None

    def _find_key(self):
        """the key from SoundCloud's own pages (or its scripts)"""
        pattern = re.compile(self.d["key_pattern"])
        for page in self.d["key_pages"]:
            r = self._fetch(page, PAGE_MAX)
            if r.error or r.status != 200:
                continue
            text = r.text()
            m = pattern.search(text)
            if m:
                return m.group(1)
            # its scripts, the last ones first
            for src in reversed(re.findall(self.d.get("key_scripts") or
                                           "(?!)", text)[-4:]):
                s = self._fetch(src)
                m = pattern.search(s.text()) if s.status == 200 else None
                if m:
                    return m.group(1)
        raise SiteError("SoundCloud: its key can't be found (vts update "
                        "may bring the new way)")

    def _key(self, again=False):
        if self.client_id and not again:
            return self.client_id
        path = self._key_path()
        if path and not again:
            try:
                with open(path) as f:
                    key, when = f.read().split()
                if time.time() - float(when) < \
                        self.d.get("key_days", 3) * 86400 and \
                        re.fullmatch(r"[0-9a-zA-Z]{32}", key):
                    self.client_id = key
                    return key
            except (OSError, ValueError):
                pass
        self.client_id = self._find_key()
        if path:
            try:
                platform.mkdirs(os.path.dirname(path))
                platform.write_atomic(path, f"{self.client_id} "
                                      f"{time.time():.0f}\n".encode())
            except OSError:
                pass
        return self.client_id

    def _get(self, path_or_url):
        """the answer of the API to @path_or_url (a path of the API, or the
        next page SoundCloud gave), the key added"""
        url = path_or_url if path_or_url.startswith("https://") \
            else self.d["api"] + path_or_url
        if not url.startswith(self.d["api"] + "/"):
            raise SiteError("SoundCloud: not its API")
        for again in (False, True):
            sep = "&" if "?" in url else "?"
            r = self._fetch(f"{url}{sep}client_id={self._key(again)}")
            if r.error:
                raise SiteError(f"SoundCloud: {r.message}")
            if r.status in (401, 403) and not again:
                # a key SoundCloud changed: its pages again
                continue
            if r.status == 404:
                raise SiteError("SoundCloud: not found")
            if r.status != 200:
                raise SiteError(f"SoundCloud answered {r.status}")
            try:
                return json.loads(r.body)
            except ValueError:
                raise SiteError("SoundCloud: not an answer") from None
        raise SiteError("SoundCloud refuses its key")

    def _path(self, name, **values):
        return self.d["paths"][name].format(**{
            k: urllib.parse.quote(str(v), safe=",")
            for k, v in values.items()})

    def _page(self, a):
        """a list SoundCloud gave, and where its next page is"""
        p = Page()
        if not isinstance(a, dict):
            return p
        for x in a.get("collection") or ():
            it = _item(x)
            if it:
                p.add(it)
        nxt = a.get("next_href")
        p.continuation = nxt if isinstance(nxt, str) and \
            nxt.startswith(self.d["api"] + "/") and p.items else None
        return p

    # --- the Site's questions -------------------------------------------

    def find(self, query):
        return self._page(self._get(self._path("search_users",
                                                query=query.strip()))).items

    def search_videos(self, query, ident=None, after=None):
        """tracks with these words (@after: the next page)"""
        return self._page(self._get(after or self._path(
            "search_tracks", query=query.strip())))

    def search_sets(self, query):
        """playlists and albums with these words"""
        return self._page(self._get(self._path("search_sets",
                                                query=query.strip()))).items

    def channel(self, ident):
        if not valid_channel_id(ident) or split(ident)[0] != "soundcloud":
            raise SiteError(f"not a SoundCloud artist: {ident}")
        it = user_item(self._get(self._path("user", id=split(ident)[2])))
        if not it:
            raise SiteError("SoundCloud: no such artist")
        return it, None

    def status(self, idents):
        # no live streams on SoundCloud
        return []

    def videos(self, ident, kind="tracks", after=None):
        """a page of the artist @ident's @kind (KINDS), the newest first
        (popular: the most played)"""
        if kind not in KINDS:
            raise SiteError(f"no SoundCloud {kind}")
        return self._page(self._get(after or self._path(
            kind, id=split(ident)[2])))

    def newest(self, ident):
        """the newest tracks of the artist @ident, for vts check and Home"""
        return self._page(self._get(self._path(
            "newest", id=split(ident)[2]))).items

    def playlist(self, ident):
        """(the playlist or album @ident, a Page of all its tracks)"""
        if not valid_playlist_id(ident):
            raise SiteError(f"not a SoundCloud playlist: {ident}")
        a = self._get(self._path("set", id=split(ident)[2]))
        info = set_item(a)
        if not info:
            raise SiteError("SoundCloud: no such playlist")
        # past the first ones, only their numbers: asked by fifties
        tracks = [t for t in a.get("tracks") or () if isinstance(t, dict)]
        bare = [_number(t.get("id")) for t in tracks if "title" not in t
                and _number(t.get("id"))]
        full = {}
        for i in range(0, len(bare), TRACKS_AT_ONCE):
            got = self._get(self._path("tracks_by_id", ids=",".join(
                bare[i:i + TRACKS_AT_ONCE])))
            for t in got if isinstance(got, list) else ():
                if isinstance(t, dict) and _number(t.get("id")):
                    full[_number(t["id"])] = t
        p = Page()
        for t in tracks:
            it = track_item(t if "title" in t else
                            full.get(_number(t.get("id")), {}))
            if it:
                p.add(it)
        return info, p

    def link(self, text):
        """the id of what a SoundCloud link names (an artist, a track, a
        playlist), asked of SoundCloud; None if it isn't one"""
        try:
            u = urllib.parse.urlsplit(text.strip())
        except ValueError:
            return None
        host = (u.hostname or "").lower()
        if host.removeprefix("www.").removeprefix("m.") != \
                "soundcloud.com" and host != "on.soundcloud.com":
            return None
        if not u.path.strip("/"):
            return None
        url = f"https://soundcloud.com{u.path}" if host != \
            "on.soundcloud.com" else text.strip()
        try:
            a = self._get(self._path("resolve", url=url))
        except SiteError:
            return None
        it = _item(a)
        return it["id"] if it and (valid_video_id(it["id"]) or
                                   valid_channel_id(it["id"]) or
                                   valid_playlist_id(it["id"])) else None
