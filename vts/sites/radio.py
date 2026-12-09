# SPDX-License-Identifier: Apache-2.0
"""
Radio stations of the whole world, from three directories, no account:

- Radio Browser (radio-browser.info): a free community list of some 50,000
  stations, open to any program; by country, region, genre (its tags) or
  name, with each stream's codec and bitrate. Its servers check every
  station each day: the address it gives is the one that works now.
- Radio Garden (radio.garden): some 40,000 stations by city, as on its
  globe, through the questions its own website asks. Its address for a
  station sends to wherever the station broadcasts today.
- SomaFM (somafm.com): its own list of its channels, each in several
  qualities, from San Francisco.

vts keeps only a station's id (radio:rb.UUID, radio:rg.ID, radio:soma.ID),
never the address of its stream: that is asked when it plays, so a station
that moves isn't vts' problem. Where to ask is in vts/radio.json, updated
like the other sites'.
"""

import json
import os
import re
import time
import unicodedata
import urllib.parse

from vts import http, platform
from vts.rules import Item, Page, id_chars
from vts.sites import Site, SiteError, radio_station, split
from vts.text import clean

DESC_MAX = 64 * 1024
ANSWER_MAX = 16 * 1024 * 1024
PLACES_KEEP = 24 * 3600  # Radio Garden's cities, kept a day
SOMA_KEEP = 3600

# a variant of a station's stream: how good, from what a directory says
CODECS = {"MP3": "MP3", "AAC": "AAC", "AAC+": "AAC+", "AACP": "AAC+",
          "HE-AAC": "AAC+", "OGG": "Ogg Vorbis", "OPUS": "Opus",
          "FLAC": "FLAC", "MP4": "AAC", "WMA": "WMA"}

# what in a station's name only says its quality ("FIP (128k AAC)")
_QUALITY_WORDS = re.compile(
    r"\(([^)]*\b(\d+\s*k(bps|b/s)?|aac\+?|mp3|ogg|opus|flac|hls|hifi|hi-fi|"
    r"lo-?fi|metadata|low|high|stereo|mono|surround|kbps|m3u8)\b[^)]*)\)"
    r"|\[[^\]]*\]"
    r"|\b\d+\s*k(bps|b/s)?\b|\b(aac\+?|mp3|ogg|opus|flac|hls|hifi|m3u8)\b",
    re.I)


def load_description(path=None):
    """radio.json: the one given, else the one built into vts"""
    path = path or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "radio.json")
    with open(path, "rb") as f:
        data = f.read(DESC_MAX + 1)
    if len(data) > DESC_MAX:
        raise ValueError("radio.json: too big")
    d = json.loads(data)
    rb = d.get("radio_browser") if isinstance(d, dict) else None
    rg = d.get("radio_garden") if isinstance(d, dict) else None
    soma = d.get("somafm") if isinstance(d, dict) else None
    if not isinstance(rb, dict) or not isinstance(rb.get("servers"), list) \
            or not rb["servers"] or \
            not all(isinstance(s, str) and re.fullmatch(r"[a-z0-9.-]+", s)
                    for s in rb["servers"]) or \
            not isinstance(rg, dict) or \
            not str(rg.get("api", "")).startswith("https://") or \
            not isinstance(soma, dict) or \
            not str(soma.get("channels", "")).startswith("https://") or \
            not isinstance(d.get("countries", {}), dict):
        raise ValueError("radio.json: not a description of the radios")
    return d


# --- ids ------------------------------------------------------------------

def station_id(where, code):
    return f"radio:{where}.{code}"


def where_of(ident):
    """("rb", UUID), ("rg", ID) or ("soma", ID) of a station's id"""
    site, what, name = split(ident)
    if site != "radio" or what or not radio_station(name):
        raise SiteError(f"not a radio station: {ident}")
    where, _, code = name.partition(".")
    return where, code


def node(kind, title, **f):
    """a place to go to: a country, a city, a region, a genre"""
    ident = "radio:node." + urllib.parse.quote(
        f"{kind}/{f.get('code') or f.get('cc') or ''}/{title}", safe="")
    return Item("category", id=ident, title=title, node=kind, **f)


# --- qualities --------------------------------------------------------------

def kbps(v):
    """a bitrate in kbit/s, from what a directory says (some say bit/s)"""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    if n > 10000:
        n //= 1000
    return n if 0 < n <= 10000 else 0


def codec_name(v):
    v = str(v or "").strip().upper()
    return CODECS.get(v, v if v and v != "UNKNOWN" else "")


def quality_label(codec, rate):
    """ "AAC 192 kbit/s", "MP3", "HLS" """
    return " ".join(x for x in (codec, f"{rate} kbit/s" if rate else "")
                    if x) or "quality unknown"


def base_name(name):
    """a station's name without what only says its quality"""
    s = _QUALITY_WORDS.sub(" ", name or "")
    s = re.sub(r"[\s\-–|:·]+$", "", re.sub(r"\s+", " ", s)).strip()
    return s or (name or "").strip()


def _plain(s):
    """ "méxico" as "mexico": to compare names"""
    return "".join(c for c in unicodedata.normalize("NFKD", str(s).lower())
                   if not unicodedata.combining(c)).strip()


def _host(url):
    try:
        h = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


# --- Radio Browser -----------------------------------------------------------

def rb_variant(s):
    rate = kbps(s.get("bitrate"))
    codec = "HLS" if s.get("hls") == 1 and not codec_name(s.get("codec")) \
        else codec_name(s.get("codec"))
    return {"id": station_id("rb", s["stationuuid"]), "codec": codec,
            "kbps": rate, "label": quality_label(codec, rate)}


def rb_location(s, countries=None):
    """ "Paris, France" from a station of Radio Browser"""
    country = clean(s.get("country") or "")
    country = (countries or {}).get(country, country)
    state = clean(s.get("state") or "")
    if state and state.lower() == country.lower():
        state = ""
    return ", ".join(x for x in (state, country) if x)


def rb_item(s, countries=None):
    """an Item of a station of Radio Browser (its own quality only)"""
    if not isinstance(s, dict) or not isinstance(s.get("stationuuid"), str) \
            or not radio_station("rb." + s["stationuuid"]):
        return None
    v = rb_variant(s)
    tags = [t.strip() for t in str(s.get("tags") or "").split(",")
            if t.strip()]
    country = clean(s.get("country") or "")
    return Item("channel", id=v["id"], title=clean(s.get("name") or "")
                or "?", channel=rb_location(s, countries),
                country=(countries or {}).get(country, country),
                city=clean(s.get("state") or "") or None,
                genres=", ".join(tags[:4]) or None,
                homepage=s.get("homepage") or None,
                views=v["label"], variants=[v], where="Radio Browser",
                broken=s.get("lastcheckok") == 0)


def group(items):
    """the stations Radio Browser lists once a quality made one station
    with its qualities (variants), the best first; in the first one's
    place"""
    out, by_key = [], {}
    for it in items:
        key = (base_name(it["title"]).lower(), _host(it["homepage"]),
               it["country"])
        if key[1] and key in by_key:
            first = by_key[key]
            seen = {v["id"] for v in first["variants"]}
            first.f["variants"] += [v for v in it["variants"]
                                    if v["id"] not in seen]
            continue
        by_key[key] = it
        out.append(it)
    for it in out:
        it.f["variants"].sort(key=lambda v: -v["kbps"])
        if len(it["variants"]) > 1:
            it.f["title"] = base_name(it["title"])
            best = it["variants"][0]
            it.f["views"] = best["label"] + \
                f" (and {len(it['variants']) - 1} more)"
    return out


# --- Radio Garden -----------------------------------------------------------

_LISTEN = re.compile(r"/listen/[^/]+/([A-Za-z0-9_-]{4,20})$")
_VISIT = re.compile(r"/visit/[^/]+/([A-Za-z0-9_-]{4,20})$")


def _rg_channels(o, found, depth=0):
    """the channels (stations) anywhere in an answer of Radio Garden"""
    if depth > 12:
        return
    if isinstance(o, dict):
        url = o.get("url") or o.get("href")
        m = _LISTEN.search(url) if isinstance(url, str) else None
        if m and isinstance(o.get("title"), str):
            found.append(o)
            return
        for v in o.values():
            _rg_channels(v, found, depth + 1)
    elif isinstance(o, list):
        for v in o:
            _rg_channels(v, found, depth + 1)


def rg_item(c, place=None, country=None):
    m = _LISTEN.search(c.get("url") or c.get("href") or "")
    if not m:
        return None
    code = m.group(1)
    city = clean(((c.get("place") or {}).get("title")) or place or "")
    land = clean(((c.get("country") or {}).get("title")) or country or "")
    if not city and isinstance(c.get("subtitle"), str):
        # search: "Paris, France"
        city, _, land2 = clean(c["subtitle"]).partition(", ")
        land = land or land2
    v = {"id": station_id("rg", code), "codec": "", "kbps": 0,
         "label": "as Radio Garden has it"}
    return Item("channel", id=v["id"], title=clean(c.get("title") or "")
                or code, channel=", ".join(x for x in (city, land) if x),
                city=city or None, country=land or None,
                homepage=c.get("website") or None, views="Radio Garden",
                variants=[v], where="Radio Garden")


# --- SomaFM -----------------------------------------------------------------

def soma_rate(url, fmt):
    """the bitrate of one of SomaFM's playlists, by its name
    (groovesalad256.pls, groovesalad130.pls: 128 AAC)"""
    m = re.search(r"(\d+)\.pls$", url or "")
    n = int(m.group(1)) if m else 128
    return 128 if n == 130 else n


def soma_item(c, d):
    if not isinstance(c, dict) or not isinstance(c.get("id"), str) or \
            not radio_station("soma." + c["id"]):
        return None
    variants = []
    for p in c.get("playlists") or ():
        if not isinstance(p, dict) or not str(p.get("url", "")).startswith(
                "https://"):
            continue
        codec = {"mp3": "MP3", "aac": "AAC", "aacp": "AAC+"}.get(
            p.get("format"), codec_name(p.get("format")))
        rate = soma_rate(p["url"], p.get("format"))
        variants.append({"id": station_id("soma", c["id"]), "codec": codec,
                         "kbps": rate, "label": quality_label(codec, rate),
                         "playlist": p["url"]})
    variants.sort(key=lambda v: -v["kbps"])
    if not variants:
        return None
    city, country = d.get("city"), d.get("country")
    return Item("channel", id=station_id("soma", c["id"]),
                title=clean(c.get("title") or c["id"]),
                channel=", ".join(x for x in (city, country) if x),
                city=city, country=country,
                genres=clean(str(c.get("genre") or "").replace("|", ", "))
                or None, description=clean(c.get("description") or "")
                or None, homepage=f"{d.get('site', '')}/{c['id']}/",
                views=variants[0]["label"] + (
                    f" (and {len(variants) - 1} more)" if len(variants) > 1
                    else ""),
                variants=variants, where="SomaFM",
                listeners=str(c.get("listeners") or "") or None,
                playing=clean(c.get("lastPlaying") or "") or None)


def parse_playlist(text):
    """the stream addresses of a .pls or .m3u playlist"""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if re.match(r"^File\d+=", line, re.I):
            line = line.split("=", 1)[1].strip()
        if line.startswith(("http://", "https://")) and line not in out:
            out.append(line)
    return out


class Radio(Site):
    key = "radio"
    name = "Radio"

    def __init__(self, description=None):
        if description is None:
            from vts import update
            description = update.best_site("radio")
        self.d = description
        # the tests' own directories: TEST/radio/rb|rg|soma/...
        self.test = os.environ.get("VTS_RADIO_URL", "")
        self._soma = None
        self._places = None
        self._server = None

    # --- asking -------------------------------------------------------

    def _get(self, url, binary=False, max_size=ANSWER_MAX, what="the radios"):
        r = http.fetch(http.Request(
            url, headers={"User-Agent": self.d.get("user_agent", "vts")},
            max_size=max_size, retries=1))
        if r.error:
            raise SiteError(f"{what}: {r.message}")
        if r.status == 404:
            raise SiteError(f"{what}: not found")
        if r.status != 200:
            raise SiteError(f"{what} answered {r.status}")
        if binary:
            return r.body
        try:
            return json.loads(r.body)
        except ValueError:
            raise SiteError(f"{what}: not an answer") from None

    def _rb(self, path, **params):
        """an answer of Radio Browser, from the first of its servers that
        answers (the last one that did first)"""
        q = urllib.parse.urlencode(
            [(k, v) for k, v in params.items() if v is not None])
        path = path + (f"?{q}" if q else "")
        if self.test:
            return self._get(f"{self.test}/radio/rb{path}",
                             what="Radio Browser")
        servers = list(self.d["radio_browser"]["servers"])
        if self._server in servers:
            servers.remove(self._server)
            servers.insert(0, self._server)
        why = None
        for s in servers:
            try:
                a = self._get(f"https://{s}{path}", what="Radio Browser")
            except SiteError as e:
                why = e
                continue
            self._server = s
            return a
        raise why or SiteError("Radio Browser: no server answered")

    def _rg(self, path):
        base = f"{self.test}/radio/rg" if self.test else \
            self.d["radio_garden"]["api"]
        return self._get(base + path, what="Radio Garden")

    def _countries(self):
        return self.d.get("countries") or {}

    def _stations(self, path, **params):
        params.setdefault("hidebroken", "true")
        params.setdefault("limit", self.d["radio_browser"].get("page", 100))
        a = self._rb(path, **params)
        if not isinstance(a, list):
            raise SiteError("Radio Browser: not an answer")
        return group([it for it in (rb_item(s, self._countries())
                                    for s in a) if it])

    # --- browsing -----------------------------------------------------

    def countries(self):
        """the countries with stations, by name, as nodes"""
        a = self._rb("/json/countries", order="name", hidebroken="true")
        names = self._countries()
        out = []
        for c in a if isinstance(a, list) else ():
            if not isinstance(c, dict) or not c.get("stationcount"):
                continue
            cc = str(c.get("iso_3166_1") or "")
            if not re.fullmatch(r"[A-Z]{2}", cc):
                continue
            name = clean(c.get("name") or cc)
            name = names.get(name, name)
            n = int(c["stationcount"])
            out.append(node("country", name, cc=cc,
                            views=f"{n:,} station{'' if n == 1 else 's'}"))
        out.sort(key=lambda it: it["title"].lower())
        return out

    def country(self, cc, name):
        """(its cities on Radio Garden, its regions on Radio Browser, its
        most listened stations); a directory that can't be read is left
        out"""
        cities = []
        try:
            cities = self.cities(name)
        except SiteError:
            pass
        regions = []
        try:
            land = urllib.parse.quote(self._rb_country(cc, name))
            a = self._rb(f"/json/states/{land}/", order="stationcount",
                         reverse="true", hidebroken="true")
            for s in a if isinstance(a, list) else ():
                if not isinstance(s, dict) or s.get("countrycode") != cc:
                    continue
                st = clean(s.get("name") or "")
                n = int(s.get("stationcount") or 0)
                if st and n and st.lower() != name.lower():
                    regions.append(node("region", st, cc=cc, country=name,
                                        views=f"{n:,} station"
                                        f"{'' if n == 1 else 's'}"))
        except (SiteError, ValueError):
            pass
        top = self._stations("/json/stations/search", countrycode=cc,
                             order="clickcount", reverse="true")
        return cities, regions, top

    def _rb_country(self, cc, name):
        """Radio Browser's own name of a country"""
        for rb_name, ours in self._countries().items():
            if ours == name:
                return rb_name
        return name

    def region(self, cc, state, offset=0):
        p = Page()
        for it in self._stations("/json/stations/search", countrycode=cc,
                                 state=state, order="clickcount",
                                 reverse="true", offset=offset or None):
            p.add(it)
        return p

    def genres(self):
        """the genres (Radio Browser's tags) with enough stations, A to Z
        (their "count" to sort them by size); not the tags that only say
        where (a country, a continent, a language) or nothing ("radio",
        "fm")"""
        least = self.d["radio_browser"].get("min_tag_stations", 20)
        a = self._rb("/json/tags", order="stationcount", reverse="true",
                     hidebroken="true", limit=500)
        skip = {_plain(x) for x in
                self.d["radio_browser"].get("not_genres") or ()}
        for rb_name, ours in self._countries().items():
            skip |= {_plain(rb_name), _plain(ours)}
        try:
            for c in self.countries():
                skip.add(_plain(c["title"]))
        except SiteError:
            pass
        out = []
        for t in a if isinstance(a, list) else ():
            if not isinstance(t, dict):
                continue
            name = clean(t.get("name") or "")
            try:
                n = int(t.get("stationcount") or 0)
            except (TypeError, ValueError):
                continue
            if name and n >= least and 2 < len(name) <= 40 and \
                    _plain(name) not in skip:
                out.append(node("genre", name, code=name, count=n,
                                views=f"{n:,} stations"))
        out.sort(key=lambda it: (_plain(it["title"]), it["title"]))
        return out

    def genre(self, tag, offset=0):
        p = Page()
        for it in self._stations("/json/stations/search", tag=tag,
                                 tagExact="true", order="clickcount",
                                 reverse="true", offset=offset or None):
            p.add(it)
        return p

    # --- Radio Garden's cities ------------------------------------------

    def places(self):
        """Radio Garden's places (cities): [{id, title, country, size}],
        kept in the cache a day"""
        if self._places is not None:
            return self._places
        cache = platform.cache_dir()
        path = os.path.join(cache, "radio-places.json") if cache else None
        data = None
        try:
            if path and time.time() - os.path.getmtime(path) < PLACES_KEEP:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
        except (OSError, ValueError):
            data = None
        if not isinstance(data, list):
            a = self._rg("/ara/content/places")
            raw = ((a.get("data") or {}).get("list")) if isinstance(a, dict) \
                else None
            data = []
            for p in raw if isinstance(raw, list) else ():
                if not isinstance(p, dict) or \
                        not isinstance(p.get("id"), str) or \
                        not id_chars(p["id"]):
                    continue
                data.append({"id": p["id"],
                             "title": clean(p.get("title") or ""),
                             "country": clean(p.get("country") or ""),
                             "size": int(p.get("size") or 0)})
            if path:
                try:
                    platform.mkdirs(cache)
                    platform.write_atomic(path, json.dumps(data).encode())
                except OSError:
                    pass
        self._places = data
        return data

    def cities(self, country):
        """the cities of @country on Radio Garden, the biggest first"""
        want = country.lower()
        out = [node("city", p["title"], code=p["id"], country=p["country"],
                    views=f"{p['size']} station{'' if p['size'] == 1 else 's'}"
                    if p["size"] else None)
               for p in self.places() if p["country"].lower() == want]
        out.sort(key=lambda it: -int((it["views"] or "0").split()[0]))
        return out

    def city(self, place):
        """the stations of a city of Radio Garden"""
        if not id_chars(place):
            raise SiteError("not a city of Radio Garden")
        a = self._rg(f"/ara/content/page/{place}/channels")
        data = a.get("data") if isinstance(a, dict) else None
        title = clean((data or {}).get("title") or "") or None
        land = clean((data or {}).get("subtitle") or "") or None
        found = []
        _rg_channels(data, found)
        p = Page()
        for c in found:
            it = rg_item(c, title, land)
            if it:
                p.add(it)
        return p

    # --- SomaFM -------------------------------------------------------

    def soma(self):
        """SomaFM's channels, each with its qualities"""
        if self._soma and time.monotonic() - self._soma[0] < SOMA_KEEP:
            return list(self._soma[1])
        url = f"{self.test}/radio/soma/channels.json" if self.test else \
            self.d["somafm"]["channels"]
        a = self._get(url, what="SomaFM")
        out = [it for it in (soma_item(c, self.d["somafm"])
                             for c in (a.get("channels") if isinstance(a, dict)
                                       else None) or ()) if it]
        out.sort(key=lambda it: it["title"].lower())
        self._soma = (time.monotonic(), out)
        return list(out)

    # --- one station ----------------------------------------------------

    def find(self, query):
        """(the stations named like @query, the countries and cities named
        so) from the three directories; those that can't be read are left
        out"""
        q = query.strip()
        stations, cities, failed = [], [], []
        try:
            stations += self._stations("/json/stations/search", name=q,
                                       order="clickcount", reverse="true",
                                       limit=60)
        except SiteError as e:
            failed.append(str(e))
        try:
            a = self._rg("/search?" + urllib.parse.urlencode({"q": q}))
            hits = ((a.get("hits") or (a.get("data") or {}).get("hits")
                     or {}).get("hits")) if isinstance(a, dict) else None
            for h in hits if isinstance(hits, list) else ():
                src = (h or {}).get("_source") if isinstance(h, dict) else None
                if not isinstance(src, dict):
                    continue
                kind = src.get("type")
                if isinstance(src.get("page"), dict):
                    # {"type": "channel", "page": {"url", "title"...}}
                    src = src["page"]
                    kind = kind or src.get("type")
                url = src.get("url") or ""
                if kind == "channel":
                    it = rg_item(src)
                    if it:
                        stations.append(it)
                elif kind == "place" and _VISIT.search(url):
                    land = clean(src.get("subtitle") or "")
                    cities.append(node("city", clean(src.get("title") or ""),
                                       code=_VISIT.search(url).group(1),
                                       country=land, views=land or None))
        except SiteError as e:
            failed.append(str(e))
        try:
            # SomaFM's channels first: each word in its name, its genres,
            # its description or "SomaFM" ("soma" finds them all)
            words = _plain(q).split()
            soma = self.soma()
            # the other directories' copies of them: older addresses
            stations = [it for it in stations
                        if not _host(it["homepage"]).endswith("somafm.com")
                        and not _plain(it["title"]).replace(" ", "")
                        .startswith("somafm")]
            stations[:0] = [it for it in soma if words and all(
                w in _plain(" ".join(("somafm", it["title"],
                                      it["genres"] or "",
                                      it["description"] or "")))
                for w in words)]
        except SiteError as e:
            failed.append(str(e))
        try:
            low = _plain(q)
            cities[:0] = [c for c in self.countries()
                          if low and low in _plain(c["title"])]
        except SiteError as e:
            failed.append(str(e))
        if not stations and not cities and failed:
            raise SiteError(failed[0])
        return stations, cities

    def station(self, ident):
        """the station @ident as an Item, its qualities with it"""
        where, code = where_of(ident)
        if where == "soma":
            for it in self.soma():
                if it["id"] == ident:
                    return it
            raise SiteError("SomaFM: no such channel")
        if where == "rg":
            a = self._rg(f"/ara/content/channel/{code}")
            c = a.get("data") if isinstance(a, dict) else None
            if not isinstance(c, dict):
                raise SiteError("Radio Garden: no such station")
            c = dict(c, url=c.get("url") or f"/listen/-/{code}")
            it = rg_item(c)
            if not it:
                raise SiteError("Radio Garden: no such station")
            return it
        a = self._rb(f"/json/stations/byuuid/{code}")
        it = rb_item(a[0], self._countries()) if isinstance(a, list) and a \
            else None
        if not it:
            raise SiteError("Radio Browser: no such station")
        # its other qualities: the stations of the same name and site
        try:
            same = self._rb("/json/stations/search",
                            name=base_name(it["title"]), hidebroken="true",
                            limit=40)
            others = [o for o in (rb_item(s, self._countries())
                                  for s in same if isinstance(same, list))
                      if o and o["id"] != ident]
            it = group([it] + others)[0]
        except SiteError:
            pass
        return it

    def channel(self, ident):
        return self.station(ident), None

    def status(self, idents):
        return []

    def streams(self, variant):
        """the addresses to play a quality (variant) of a station from, the
        first one first: asked now, never kept"""
        ident = variant["id"]
        where, code = where_of(ident)
        if where == "rg":
            base = f"{self.test}/radio/rg" if self.test else \
                self.d["radio_garden"]["api"]
            # it sends to where the station broadcasts today
            return [f"{base}/ara/content/listen/{code}/channel.mp3"]
        if where == "soma":
            url = variant.get("playlist") or ""
            if not url.startswith("https://"):
                raise SiteError("SomaFM: no such quality")
            if self.test:
                url = f"{self.test}/radio/soma/" + url.rsplit("/", 1)[1]
            body = self._get(url, binary=True, max_size=64 * 1024,
                             what="SomaFM")
            got = parse_playlist(body.decode("utf-8", "replace"))
            if not got:
                raise SiteError("SomaFM: no stream in its playlist")
            return got
        # Radio Browser: its address checked today (asking so counts a
        # listen, as it asks programs to)
        a = self._rb(f"/json/url/{code}")
        url = a.get("url") if isinstance(a, dict) else None
        if not isinstance(url, str) or not url.startswith(("http://",
                                                           "https://")):
            raise SiteError("Radio Browser: no address for this station")
        return [url]

    def link(self, text):
        """the station a radio.garden or somafm.com link names"""
        try:
            u = urllib.parse.urlsplit(text.strip())
        except ValueError:
            return None
        host = (u.hostname or "").lower()
        path = u.path.rstrip("/")
        if host == "radio.garden":
            m = _LISTEN.search(path)
            return station_id("rg", m.group(1)) if m else None
        if host in ("somafm.com", "www.somafm.com"):
            code = path.strip("/").split("/")[0] if path else ""
            if code and radio_station("soma." + code):
                return station_id("soma", code)
        return None
