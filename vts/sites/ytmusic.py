# SPDX-License-Identifier: Apache-2.0
"""
YouTube Music, without an account: songs, albums, singles, artists,
playlists and music videos, found by name; an artist's page (its songs,
albums, singles, videos, playlists); an album or a playlist whole; and
the newest releases of favourite artists (for vts check). What to ask and
where is in vts/ytmusic.json, updated like the rules.

It asks YouTube Music's own API (InnerTube, the WEB_REMIX client of
music.youtube.com) as its website does. Its answers are read loosely: the
songs, albums, artists and playlists are found wherever they are in the
answer, by what they link to (an album's page, an artist's, a song to
play), rather than by where YouTube Music puts them today. Songs are
YouTube videos: yt-dlp plays and downloads them.
"""

import json
import os
import re

from vts import http
from vts.rules import Item, Page, id_chars
from vts.rules import valid_channel_id as yt_channel
from vts.rules import valid_video_id as yt_video
from vts.sites import Site, SiteError, channel_id, split
from vts.text import clean

DESC_MAX = 64 * 1024
ANSWER_MAX = 8 * 1024 * 1024

# the tabs of an artist's page, as the setting names them
KINDS = ("songs", "albums", "singles", "videos", "playlists")
SEARCHES = ("songs", "videos", "albums", "artists", "playlists",
            "featured")

# what an album or a playlist says it is, first in its line
RELEASES = ("Album", "Single", "EP", "Playlist", "Audiobook")
_DURATION = re.compile(r"^(?:\d+:)?\d{1,2}:\d\d$")
_YEAR = re.compile(r"^(?:19|20)\d\d$")


def load_description(path=None):
    """ytmusic.json: the one given, else the one built into vts"""
    path = path or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "ytmusic.json")
    with open(path, "rb") as f:
        data = f.read(DESC_MAX + 1)
    if len(data) > DESC_MAX:
        raise ValueError("ytmusic.json: too big")
    d = json.loads(data)
    client = d.get("client") if isinstance(d, dict) else None
    search = d.get("search") if isinstance(d, dict) else None
    shelves = d.get("shelves") if isinstance(d, dict) else None
    if not str(d.get("api", "")).startswith("https://") or \
            not isinstance(client, dict) or \
            not isinstance(client.get("clientName"), str) or \
            not isinstance(client.get("clientVersion"), str) or \
            not isinstance(search, dict) or \
            any(not isinstance(search.get(k), str) for k in SEARCHES) or \
            not isinstance(shelves, dict) or \
            any(not isinstance(shelves.get(k), list) for k in KINDS):
        raise ValueError("ytmusic.json: not a description of YouTube Music")
    return d


# --- ids ----------------------------------------------------------------


def valid_set(name):
    """an album (MPREb_...) or a playlist (PL..., OLAK5uy_..., RDCLAK...)"""
    return isinstance(name, str) and 2 <= len(name) <= 80 and \
        id_chars(name)


def track_id(video):
    return f"ytmusic:track:{video}"


def set_id(name):
    return f"ytmusic:set:{name}"


# --- reading the answers ------------------------------------------------


def _text(x):
    """the text of a "runs" or "simpleText" of YouTube"""
    if not isinstance(x, dict):
        return ""
    if isinstance(x.get("simpleText"), str):
        return x["simpleText"]
    return "".join(r.get("text", "") for r in x.get("runs") or ()
                   if isinstance(r, dict) and isinstance(r.get("text"),
                                                         str))


def _runs(x):
    return [r for r in (x or {}).get("runs") or () if isinstance(r, dict)
            and isinstance(r.get("text"), str)] if isinstance(x, dict) \
        else []


def _browse(nav):
    """(browse id, page type) a navigation endpoint leads to"""
    b = (nav or {}).get("browseEndpoint") if isinstance(nav, dict) else None
    if not isinstance(b, dict) or not isinstance(b.get("browseId"), str):
        return None, None
    kind = (((b.get("browseEndpointContextSupportedConfigs") or {})
             .get("browseEndpointContextMusicConfig") or {})
            .get("pageType") or "")
    return b["browseId"], kind


def _watch(nav):
    """(video id, music video type) a navigation endpoint plays"""
    w = (nav or {}).get("watchEndpoint") if isinstance(nav, dict) else None
    if not isinstance(w, dict) or not yt_video(w.get("videoId")):
        return None, None
    kind = (((w.get("watchEndpointMusicSupportedConfigs") or {})
             .get("watchEndpointMusicConfig") or {})
            .get("musicVideoType") or "")
    return w["videoId"], kind


def _thumbnail(x):
    best = None
    for t in _find_key(x, "thumbnails", 4):
        for th in t if isinstance(t, list) else ():
            if isinstance(th, dict) and str(th.get("url", "")).startswith(
                    "https://"):
                best = th["url"]
        if best:
            break
    return best


def _find_key(o, key, depth):
    """the values of @key in @o, down to @depth levels"""
    out = []
    if depth < 0:
        return out
    if isinstance(o, dict):
        if key in o:
            out.append(o[key])
        for v in o.values():
            if isinstance(v, (dict, list)):
                out += _find_key(v, key, depth - 1)
    elif isinstance(o, list):
        for v in o:
            out += _find_key(v, key, depth - 1)
    return out


def _page_kind(kind):
    """an Item's kind and id maker for a page type, or None"""
    if kind == "MUSIC_PAGE_TYPE_ARTIST":
        return "channel"
    if kind in ("MUSIC_PAGE_TYPE_ALBUM", "MUSIC_PAGE_TYPE_AUDIOBOOK"):
        return "album"
    if kind == "MUSIC_PAGE_TYPE_PLAYLIST":
        return "playlist"
    return None


def _subtitle(it, runs):
    """the artist, the album, the duration, the year or the plays a line
    of runs gives, put in @it"""
    words = []
    for r in runs:
        t = r["text"].strip()
        if not t or t in ("•", "·", "&", ","):
            continue
        bid, kind = _browse(r.get("navigationEndpoint"))
        if kind == "MUSIC_PAGE_TYPE_ARTIST" and yt_channel(bid):
            if not it["channel_id"]:
                it.f["channel_id"] = channel_id("ytmusic", bid)
                it.f["channel"] = clean(t)
            else:
                it.f["channel"] = f"{it['channel']}, {clean(t)}"
            continue
        if kind == "MUSIC_PAGE_TYPE_ALBUM" and valid_set(bid):
            it.f["album"] = clean(t)
            it.f["album_id"] = set_id(bid)
            continue
        if _DURATION.match(t):
            it.f["duration"] = t
            continue
        if _YEAR.match(t):
            it.f["published"] = t
            it.f["date"] = f"{t}-01-01T00:00:00+00:00"
            continue
        if re.search(r"\d.*\b(plays|views|listeners|audience|"
                     r"subscribers)\b", t):
            it.f["views" if "audience" not in t and "subscribers" not in t
                 else "subscribers"] = clean(t)
            continue
        words.append(clean(t))
    return words


def list_item(r):
    """an Item from a musicResponsiveListItemRenderer (a row of a list:
    a song, an album, an artist, a playlist), or None"""
    if not isinstance(r, dict):
        return None
    cols = [c.get("musicResponsiveListItemFlexColumnRenderer", {}).get(
        "text") for c in r.get("flexColumns") or () if isinstance(c, dict)]
    fixed = [c.get("musicResponsiveListItemFixedColumnRenderer", {}).get(
        "text") for c in r.get("fixedColumns") or () if isinstance(c, dict)]
    if not cols:
        return None
    title = clean(_text(cols[0]))
    bid, kind = _browse(r.get("navigationEndpoint"))
    video, vtype = None, None
    data = r.get("playlistItemData")
    if isinstance(data, dict) and yt_video(data.get("videoId")):
        video = data["videoId"]
    for run in _runs(cols[0]):
        v, t = _watch(run.get("navigationEndpoint"))
        if v:
            video, vtype = v, t
    if not video and not bid:
        for nav in _find_key(r.get("overlay"), "playNavigationEndpoint", 6):
            video, vtype = _watch(nav)
            if video:
                break
    rest = [run for c in cols[1:] + fixed for run in _runs(c)]
    return _make(title, bid, kind, video, vtype, rest, _thumbnail(
        r.get("thumbnail")))


def two_row_item(r):
    """an Item from a musicTwoRowItemRenderer (a square of a carousel: an
    album, a single, an artist, a playlist, a video), or None"""
    if not isinstance(r, dict):
        return None
    title = clean(_text(r.get("title")))
    bid, kind = _browse(r.get("navigationEndpoint"))
    video, vtype = _watch(r.get("navigationEndpoint"))
    return _make(title, bid, kind, video, vtype, _runs(r.get("subtitle")),
                 _thumbnail(r.get("thumbnailRenderer")))


def _make(title, bid, kind, video, vtype, runs, thumbnail):
    what = _page_kind(kind) if bid else None
    if video and not what:
        it = Item("video", id=track_id(video), title=title or video,
                  thumbnail=thumbnail)
        # a song (its sound), or a music video
        it.f["music"] = "video" if vtype in (
            "MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_UGC") else "song"
        words = _subtitle(it, runs)
        if words and words[0] in ("Song", "Video", "Episode"):
            words = words[1:]
        if not it["channel"] and words:
            it.f["channel"] = words[0]
        return it
    if what == "channel" and yt_channel(bid):
        it = Item("channel", id=channel_id("ytmusic", bid),
                  title=title or bid, thumbnail=thumbnail)
        _subtitle(it, runs)
        return it
    if what in ("album", "playlist"):
        name = bid[2:] if bid.startswith("VL") else bid
        if not valid_set(name):
            return None
        it = Item("playlist", id=set_id(name), title=title or name,
                  thumbnail=thumbnail)
        words = _subtitle(it, runs)
        if words and words[0] in RELEASES:
            # Album, Single, EP, Playlist: what it is
            it.f["game"] = words.pop(0)
        if words and not it["channel"] and not re.match(r"^\d", words[0]):
            it.f["channel"] = words[0]
        if not it["game"]:
            it.f["game"] = "Album" if what == "album" else "Playlist"
        for w in words:
            if re.match(r"^\d[\d,.]* (songs|tracks|videos)$", w):
                it.f["videos"] = w
        return it
    return None


_RENDERERS = {"musicResponsiveListItemRenderer": list_item,
              "musicTwoRowItemRenderer": two_row_item}


def items_in(o, depth=40):
    """the Items found anywhere in @o, in order"""
    out = []
    if depth < 0:
        return out
    if isinstance(o, dict):
        for k, v in o.items():
            if k in _RENDERERS:
                it = _RENDERERS[k](v)
                if it:
                    out.append(it)
            elif isinstance(v, (dict, list)):
                out += items_in(v, depth - 1)
    elif isinstance(o, list):
        for v in o:
            out += items_in(v, depth - 1)
    return out


def continuation_in(o):
    """the token of the next page, wherever the answer has it"""
    for c in _find_key(o, "nextContinuationData", 30):
        if isinstance(c, dict) and isinstance(c.get("continuation"), str):
            return c["continuation"]
    for c in _find_key(o, "continuationCommand", 30):
        if isinstance(c, dict) and isinstance(c.get("token"), str):
            return c["token"]
    return None


class YTMusic(Site):
    key = "ytmusic"
    name = "YouTube Music"

    def __init__(self, description=None):
        if description is None:
            from vts import update
            description = update.best_site("ytmusic")
        self.d = description
        # the tests' own YouTube Music: TEST/ytmusic/ENDPOINT
        self.test = os.environ.get("VTS_YTMUSIC_URL", "")

    # --- asking -------------------------------------------------------

    def _post(self, endpoint, body):
        url = (self.test + "/ytmusic/" if self.test else
               self.d["api"] + "/") + endpoint + "?prettyPrint=false"
        client = dict(self.d["client"])
        body = dict(body, context={"client": client})
        headers = {"User-Agent": self.d.get("user_agent", "Mozilla/5.0")}
        if self.d.get("origin"):
            headers["Origin"] = self.d["origin"]
            headers["Referer"] = self.d["origin"] + "/"
        r = http.fetch(http.Request(
            url, body=json.dumps(body).encode(),
            content_type="application/json", cookie="SOCS=CAI",
            headers=headers, max_size=ANSWER_MAX, retries=1))
        if r.error:
            raise SiteError(f"YouTube Music: {r.message}")
        if r.status == 404:
            raise SiteError("YouTube Music: not found")
        if r.status != 200:
            raise SiteError(f"YouTube Music answered {r.status}")
        try:
            a = json.loads(r.body)
        except ValueError:
            raise SiteError("YouTube Music: not an answer") from None
        if not isinstance(a, dict):
            raise SiteError("YouTube Music: not an answer")
        return a

    def _list(self, endpoint, body, after=None):
        """a Page of what @endpoint answers (@after: its next page)"""
        a = self._post(endpoint, {"continuation": after} if after else body)
        p = Page()
        for it in items_in(a.get("continuationContents") or
                           a.get("onResponseReceivedActions") or
                           a.get("contents")):
            p.add(it)
        p.continuation = continuation_in(
            a.get("continuationContents") or
            a.get("onResponseReceivedActions") or a.get("contents")) \
            if p.items else None
        return p

    # --- the Site's questions -------------------------------------------

    def _search(self, query, what, after=None):
        return self._list("search", {"query": query.strip(),
                                     "params": self.d["search"][what]},
                          after)

    def find(self, query):
        """artists named like @query"""
        return [it for it in self._search(query, "artists").items
                if it.kind == "channel"]

    def search_videos(self, query, ident=None, after=None):
        """songs with these words (@after: the next page); music videos
        when there are no songs"""
        p = self._search(query, "songs", after)
        if not p.items and not after:
            p = self._search(query, "videos")
        p.items = [it for it in p.items if it.kind == "video"]
        return p

    def search_sets(self, query):
        """albums, then playlists, with these words"""
        out = []
        for what in ("albums", "featured", "playlists"):
            try:
                out += [it for it in self._search(query, what).items
                        if it.kind == "playlist"]
            except SiteError:
                if not out:
                    raise
        seen = set()
        return [it for it in out if not (it["id"] in seen or
                                         seen.add(it["id"]))]

    def _artist(self, ident):
        if split(ident)[0] != "ytmusic" or not yt_channel(split(ident)[2]):
            raise SiteError(f"not a YouTube Music artist: {ident}")
        a = self._post("browse", {"browseId": split(ident)[2]})
        head = a.get("header") or {}
        h = next((v for v in head.values() if isinstance(v, dict)), {}) \
            if isinstance(head, dict) else {}
        title = clean(_text(h.get("title")))
        if not title:
            raise SiteError("YouTube Music: no such artist")
        desc = ""
        for s in _find_key(a.get("contents"), "musicDescriptionShelfRenderer",
                           12):
            desc = desc or _text((s or {}).get("description"))
        desc = desc or _text(h.get("description"))
        subs = None
        for b in _find_key(h, "subscriberCountText", 6):
            subs = _text(b)
        it = Item("channel", id=ident, title=title,
                  subscribers=f"{subs} subscribers" if subs else None,
                  description=clean(desc, True) or None,
                  thumbnail=_thumbnail(h.get("thumbnail")))
        return it, self._shelves(a.get("contents"))

    def _shelves(self, contents):
        """{kind: (Items, more)} of an artist's page"""
        found = {}
        names = self.d["shelves"]
        for title, items, more in _shelves_ordered(contents):
            kind = next((k for k in KINDS if any(
                title.lower().startswith(n.lower()) for n in names[k])),
                None)
            if kind is None:
                # by what it holds
                kinds = {it.kind for it in items}
                games = {str(it["game"]).lower() for it in items}
                if kinds == {"video"}:
                    kind = "songs" if all(it["music"] == "song"
                                          for it in items) else "videos"
                elif kinds == {"playlist"} and games <= {"album"}:
                    kind = "albums"
                elif kinds == {"playlist"} and games & {"single", "ep"}:
                    kind = "singles"
            if kind and kind not in found:
                found[kind] = (items, more)
        return found

    def channel(self, ident):
        return self._artist(ident)[0], None

    def status(self, idents):
        # no live streams here
        return []

    def videos(self, ident, kind="songs", after=None):
        """a page of the artist @ident's @kind (KINDS): all of it when YouTube
        Music has a page of them, else what the artist's page shows"""
        if kind not in KINDS:
            raise SiteError(f"no YouTube Music {kind}")
        if after:
            bid, _, params = after.partition(" ")
            if bid == "+":
                return self._list("browse", {}, params)
            body = {"browseId": bid}
            if params:
                body["params"] = params
            p = self._list("browse", body)
            if p.continuation:
                p.continuation = "+ " + p.continuation
            return p
        _, found = self._artist(ident)
        items, more = found.get(kind, ([], None))
        p = Page()
        for it in items:
            if kind in ("songs", "videos") and it.kind == "video" or \
                    kind not in ("songs", "videos") and \
                    it.kind == "playlist":
                p.add(it)
        if more and more[0]:
            p.continuation = more[0] + (" " + more[1] if more[1] else "")
        return p

    def newest(self, ident):
        """the songs of the artist @ident's newest releases (albums,
        singles), for vts check and Home"""
        _, found = self._artist(ident)
        releases = [it for k in ("singles", "albums")
                    for it in found.get(k, ([], None))[0]
                    if it.kind == "playlist"]
        releases.sort(key=lambda it: it["published"] or "", reverse=True)
        out = []
        for rel in releases[:self.d.get("newest_releases", 2)]:
            try:
                _, p = self.playlist(rel["id"])
            except SiteError:
                continue
            for it in p.items:
                it.f["channel_id"] = it["channel_id"] or ident
                it.f["date"] = rel["date"]
                it.f["published"] = rel["published"]
                out.append(it)
        return out

    def playlist(self, ident):
        """(the album or playlist @ident, a Page of its songs)"""
        site, what, name = split(ident)
        if site != "ytmusic" or what != "set" or not valid_set(name):
            raise SiteError(f"not a YouTube Music album or playlist: "
                            f"{ident}")
        bid = name if name.startswith("MPREb") else "VL" + name
        a = self._post("browse", {"browseId": bid})
        heads = _find_key(a, "musicResponsiveHeaderRenderer", 12) + \
            _find_key(a, "musicDetailHeaderRenderer", 6)
        h = next((x for x in heads if isinstance(x, dict)), {})
        info = Item("playlist", id=ident,
                    title=clean(_text(h.get("title"))) or name,
                    thumbnail=_thumbnail(h.get("thumbnail")))
        words = _subtitle(info, _runs(h.get("straplineTextOne")) +
                          _runs(h.get("subtitle")))
        if words:
            info.f["game"] = words[0]
        for part in clean(_text(h.get("secondSubtitle"))).split("•"):
            w = part.strip()
            if re.match(r"^\d[\d,.]* (songs|tracks|videos|episodes)$", w):
                info.f["videos"] = w
            elif re.search(r"\d.* views$", w):
                info.f["views"] = w
        desc = _find_key(h.get("description"), "description", 4)
        if desc:
            info.f["description"] = clean(_text(desc[0]), True) or None
        # the playlist an album plays as: yt-dlp downloads it whole
        m = re.search(r"OLAK5uy_[0-9A-Za-z_-]{20,60}", json.dumps(
            a.get("microformat") or a.get("header") or h))
        info.f["list"] = m.group(0) if m else (None if name.startswith(
            "MPREb") else name)
        p = Page()
        for it in items_in(a.get("contents")):
            if it.kind != "video":
                continue
            # an album's rows: the album's artist
            if not it["channel_id"]:
                it.f["channel_id"] = info["channel_id"]
            if not it["channel"] or it["channel"] == it["duration"]:
                it.f["channel"] = info["channel"]
            it.f["album"] = info["title"] if info["game"] != "Playlist" \
                else it["album"]
            it.f["thumbnail"] = it["thumbnail"] or info["thumbnail"]
            p.add(it)
        if not p.items and not h:
            raise SiteError("YouTube Music: no such album or playlist")
        p.continuation = continuation_in(a.get("contents"))
        return info, p

    def lyrics(self, ident):
        """(the lyrics of the song @ident, where they come from) or None
        when YouTube Music has none"""
        site, what, video = split(ident)
        if site != "ytmusic" or what != "track" or not yt_video(video):
            raise SiteError(f"not a YouTube Music song: {ident}")
        a = self._post("next", {"videoId": video})
        page = None
        for b in _find_key(a.get("contents"), "browseEndpoint", 20):
            if isinstance(b, dict) and str(b.get("browseId", "")).startswith(
                    "MPLY") and id_chars(b["browseId"]):
                page = b["browseId"]
                break
        if not page:
            return None
        a = self._post("browse", {"browseId": page})
        for s in _find_key(a.get("contents"), "musicDescriptionShelfRenderer",
                           8):
            text = _text((s or {}).get("description"))
            if text.strip():
                text = clean(text.replace("\r\n", "\n"), True)
                return text, clean(_text(s.get("footer"))) or None
        return None

    def more_tracks(self, token):
        """the next songs of a long playlist"""
        return self._list("browse", {}, token)

    def link(self, text):
        """the id of what a YouTube Music link names (an artist, a song,
        an album, a playlist); None if it isn't one"""
        import urllib.parse
        try:
            u = urllib.parse.urlsplit(text.strip())
        except ValueError:
            return None
        if (u.hostname or "").lower() != "music.youtube.com":
            return None
        q = urllib.parse.parse_qs(u.query)
        path = u.path.rstrip("/")
        if path == "/watch" and yt_video((q.get("v") or [""])[0]):
            return track_id(q["v"][0])
        if path == "/playlist" and valid_set((q.get("list") or [""])[0]):
            return set_id(q["list"][0])
        if path.startswith("/channel/") and yt_channel(path[9:]):
            return channel_id("ytmusic", path[9:])
        if path.startswith("/browse/") and valid_set(path[8:]) and \
                path[8:].startswith("MPREb"):
            return set_id(path[8:])
        return None


def _shelves_ordered(contents):
    """the shelves of a page in the order it has them"""
    out = []

    def walk(o, depth):
        if depth < 0:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("musicShelfRenderer", "musicCarouselShelfRenderer",
                         "musicPlaylistShelfRenderer") and \
                        isinstance(v, dict):
                    out.append(_shelf(v))
                elif isinstance(v, (dict, list)):
                    walk(v, depth - 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth - 1)
    walk(contents, 16)
    return out


def _shelf(s):
    head = s.get("header") or {}
    basic = head.get("musicCarouselShelfBasicHeaderRenderer") or {}
    title_x = s.get("title") or basic.get("title")
    more = None
    navs = [r.get("navigationEndpoint") for r in _runs(title_x)]
    navs.append(s.get("bottomEndpoint"))
    navs.append(((basic.get("moreContentButton") or {}).get(
        "buttonRenderer") or {}).get("navigationEndpoint"))
    for nav in navs:
        b = nav.get("browseEndpoint") if isinstance(nav, dict) else None
        if isinstance(b, dict) and isinstance(b.get("browseId"), str):
            more = (b["browseId"], b.get("params") if isinstance(
                b.get("params"), str) else None)
            break
    return clean(_text(title_x)), items_in(s.get("contents")), more

