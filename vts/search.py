# SPDX-License-Identifier: Apache-2.0
"""Search, with the website's filters."""

import base64

from vts.rules import Page

# what the website's filters offer (their "Prioritize" is the sort)
SORTS = ("relevance", "popularity")
DATES = ("any", "today", "week", "month", "year")
TYPES = ("any", "video", "shorts", "channel", "playlist", "movie")
DURATIONS = ("any", "short", "medium", "long")
FEATURES = ("live", "4k", "hd", "subtitles", "cc", "360", "vr180", "3d", "hdr",
            "location")

VALUES = {
    "sort": "relevance, popularity",
    "date": "any, today, week, month, year",
    "type": "any, video, shorts, channel, playlist, movie",
    "duration": "any, short (under 3 min), medium (3-20 min), long (over 20 "
                "min)",
    "feature": "live, 4k, hd, subtitles, cc, 360, vr180, 3d, hdr, location",
}

# their names on the website
NAMES = {
    "relevance": "Relevance", "popularity": "Popularity", "any": "Any",
    "today": "Today", "week": "This week", "month": "This month",
    "year": "This year", "video": "Videos", "shorts": "Shorts",
    "channel": "Channels", "playlist": "Playlists", "movie": "Movies",
    "short": "Under 3 minutes", "medium": "3 - 20 minutes",
    "long": "Over 20 minutes", "live": "Live", "4k": "4K", "hd": "HD",
    "subtitles": "Subtitles", "cc": "Creative Commons", "360": "360°",
    "vr180": "VR180", "3d": "3D", "hdr": "HDR", "location": "Location",
}

# an older name still understood
ALIASES = {"sort": {"views": "popularity"}}

# what YouTube no longer does (2025): asked, they changed nothing
DROPPED = {"sort": {"date": "sort by date is gone: --date today or week "
                            "keeps the newest",
                    "rating": "sort by rating is gone"},
           "date": {"hour": "the last hour is gone: --date today"},
           "feature": {"purchased": "purchased needs an account"}}


class Dropped(ValueError):
    """a filter YouTube no longer has: why, and what instead"""


class Options:
    def __init__(self):
        self.sort = "relevance"
        self.date = "any"
        self.type = "any"
        self.duration = "any"
        self.features = set()

    def set(self, what, value):
        """set a filter; ValueError if @value isn't one of its values
        (Dropped if YouTube no longer has it)"""
        value = ALIASES.get(what, {}).get(value, value)
        if what == "feature":
            names = value.split(",") if value else []
            if value.endswith(","):
                names = names[:-1]
            for n in names:
                if n in DROPPED["feature"]:
                    raise Dropped(DROPPED["feature"][n])
                if n not in FEATURES:
                    raise ValueError(value)
            self.features |= set(names)
            return
        if value in DROPPED.get(what, {}):
            raise Dropped(DROPPED[what][value])
        table = {"sort": SORTS, "date": DATES, "type": TYPES,
                 "duration": DURATIONS}.get(what)
        if not table or value not in table:
            raise ValueError(value)
        setattr(self, what, value)

    def toggle(self, feature):
        """a feature on, or off again"""
        if feature in self.features:
            self.features.discard(feature)
        elif feature in FEATURES:
            self.features.add(feature)
        else:
            raise ValueError(feature)

    def is_default(self):
        return self.params() == ""

    def describe(self):
        """ "videos, this week, 4k" for people"""
        parts = []
        if self.type != "any":
            parts.append(self.type)
        if self.date != "any":
            parts.append({"today": "today", "week": "this week",
                          "month": "this month",
                          "year": "this year"}[self.date])
        if self.duration != "any":
            parts.append({"short": "under 3 min", "medium": "3-20 min",
                          "long": "over 20 min"}[self.duration])
        parts.extend(f for f in FEATURES if f in self.features)
        if self.sort != "relevance":
            parts.append(f"by {self.sort}")
        return ", ".join(parts)

    def params(self):
        """
        message SearchParams {
          uint32 sort = 1;  (popularity: 3)
          message Filter {
            uint32 date = 1; uint32 type = 2; uint32 duration = 3;
            bool hd = 4; bool subtitles = 5; bool creative_commons = 6;
            bool three_d = 7; bool live = 8;
            bool four_k = 14; bool three_sixty = 15; bool location = 23;
            bool hdr = 25; bool vr180 = 26;
          }
          Filter filters = 2;
        }
        as the website builds it, in base64
        """
        filters = b""
        if self.date != "any":
            filters += _field(1, {"today": 2, "week": 3, "month": 4,
                                  "year": 5}[self.date])
        if self.type != "any":
            filters += _field(2, {"video": 1, "channel": 2, "playlist": 3,
                                  "movie": 4, "shorts": 9}[self.type])
        if self.duration != "any":
            filters += _field(3, {"short": 4, "medium": 5,
                                  "long": 2}[self.duration])
        for name, number in (("hd", 4), ("subtitles", 5), ("cc", 6),
                             ("3d", 7), ("live", 8), ("4k", 14), ("360", 15),
                             ("location", 23), ("hdr", 25), ("vr180", 26)):
            if name in self.features:
                filters += _field(number, 1)
        msg = b""
        if self.sort == "popularity":
            msg += _field(1, 3)
        if filters:
            # field 2, wire type 2: length then bytes
            msg += _varint((2 << 3) | 2) + _varint(len(filters)) + filters
        return base64.b64encode(msg).decode() if msg else ""


def _varint(v):
    out = bytearray()
    while True:
        c = v & 0x7F
        v >>= 7
        if v:
            out.append(c | 0x80)
        else:
            out.append(c)
            return bytes(out)


def _field(number, v):
    return _varint(number << 3) + _varint(v)  # wire type 0


def search(yt, query, opts=None):
    """the first page of results for @query"""
    fields = {"query": query}
    params = opts.params() if opts else ""
    if params:
        fields["params"] = params
    page = Page()
    page = yt.rules.page(yt.call("search", fields), page)
    if not page.items and (not opts or opts.type in ("any", "channel")):
        it = as_handle(yt, query)
        if it:
            page.items.append(it)
    return page


def as_handle(yt, query):
    """
    the channel whose handle is @query, with or without its @, or None:
    YouTube's search often finds nothing for a handle (maetube0130)
    """
    from vts import channel as ch
    from vts.youtube import YouTubeError
    name = query.strip()
    if name.startswith("@"):
        name = name[1:]
    if not 3 <= len(name) <= 100 or not ch.handle_like(name):
        return None
    try:
        return ch.get(yt, ch.resolve(yt, "@" + name)).info
    except YouTubeError:
        return None


def more(yt, page):
    """the next page, added to @page; False when there is none"""
    if not page.continuation:
        return False
    yt.rules.page(yt.call("search", {"continuation": page.continuation}),
                  page)
    return True
