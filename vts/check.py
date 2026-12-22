# SPDX-License-Identifier: Apache-2.0
"""
New videos of favourite channels: every favourite's feed is read (a few
at a time), each entry not seen before is new. The first time a channel
is checked, what its feed holds is only noted, so adding a favourite
doesn't bring fifteen notifications.

The favourite artists of SoundCloud and YouTube Music the same way: their
newest tracks (YouTube Music: the songs of their newest releases), each
not seen before new.

The new past broadcasts of favourites, on the sites of new_replays (SOOP
and Twitch by default), the same way too.

And who is live now among the favourites of the sites of live_sites:
said by vts check by hand; with the timer, notified only for the sites of
live_notify (none by default), once a stream.
"""

from concurrent.futures import ThreadPoolExecutor

from vts import feed, log, notify, sites
from vts.library import LibError
from vts.rules import Page
from vts.youtube import AGAIN, YouTubeError

MAX_NOTES = 8  # at most this many notifications at once, then a sum up
PARALLEL = 8  # feeds read at the same time


class Check:
    def __init__(self):
        self.fresh = Page()  # the new videos, newest first per channel
        self.channels = 0  # favourites checked
        self.failed = 0  # feeds that couldn't be read
        self.first = 0  # channels checked for the first time


def _take_feed(lib, fav, data, c):
    try:
        page, _ = feed.parse(data)
    except feed.BadFeed:
        log.warn(f"{fav.name}: its feed can't be read")
        c.failed += 1
        return
    first = not lib.seen_any(fav.id)
    c.first += first
    for it in page.items:
        # the feed's channel is the favourite, whatever it says
        it.f["channel_id"] = fav.id
        it.f.setdefault("channel", fav.name)
        fresh = lib.seen_add(it)
        if not fresh or first or (not fav.shorts and it.kind == "short"):
            continue
        c.fresh.add(it)


def _take_items(lib, fav, items, c):
    """what a site gave for the favourite @fav: as a feed's entries"""
    first = not lib.seen_any(fav.id)
    c.first += first
    for it in items:
        it.f["channel_id"] = fav.id
        it.f.setdefault("channel", fav.name)
        try:
            fresh = lib.seen_add(it)
        except LibError:
            continue
        if fresh and not first:
            c.fresh.add(it)


def run_music(lib, c=None, key="soundcloud"):
    """the newest tracks of the favourite artists of SoundCloud or YouTube
    Music (@key); LibError"""
    c = c or Check()
    favs = lib.favs(key)
    if not favs:
        return c
    c.channels += len(favs)
    site = sites.get(key)

    def newest(f):
        try:
            return site.newest(f.id)
        except sites.SiteError as e:
            return e
    with ThreadPoolExecutor(PARALLEL) as pool:
        got = list(pool.map(newest, favs))
    for f, r in zip(favs, got):
        if isinstance(r, sites.SiteError):
            log.warn(f"{f.name}: its tracks can't be read ({r})")
            c.failed += 1
            continue
        _take_items(lib, f, r, c)
    return c


REPLAYS_KEPT = 10  # the newest past broadcasts of a channel, each check


def run_replays(lib, c=None, key="soop"):
    """the newest past broadcasts of the favourites of Twitch or SOOP
    (@key), those not seen before new; LibError"""
    c = c or Check()
    favs = lib.favs(key)
    if not favs:
        return c
    c.channels += len(favs)
    site = sites.get(key)

    def past(f):
        try:
            got = site.videos(f.id, "past").items
        except sites.SiteError as e:
            return e
        # a broadcast still going on is a live stream, not a replay yet
        return [it for it in got if it.kind == "video" and
                not it["recording"]][:REPLAYS_KEPT]
    with ThreadPoolExecutor(PARALLEL) as pool:
        got = list(pool.map(past, favs))
    for f, r in zip(favs, got):
        if isinstance(r, sites.SiteError):
            log.warn(f"{f.name}: its past broadcasts can't be read ({r})")
            c.failed += 1
            continue
        _take_items(lib, f, r, c)
    return c


def run(yt, lib, replays=()):
    """check every favourite, of YouTube, SoundCloud and YouTube Music;
    LibError"""
    c = Check()
    for key in sites.MUSIC_SITES:
        run_music(lib, c, key)
    for key in replays:
        run_replays(lib, c, key)
    favs = lib.favs()
    c.channels += len(favs)
    if not favs:
        return c
    # without Shorts when they don't count: a feed of its own
    paths = [feed.url("", f.id, not f.shorts) for f in favs]
    for f, r in zip(favs, yt.get_all(paths, feed.FEED_MAX, PARALLEL)):
        if isinstance(r, YouTubeError):
            log.warn(f"{f.name}: its feed can't be read ("
                     + ("automated traffic check" if r.kind == AGAIN
                        else str(r)) + ")")
            c.failed += 1
            continue
        _take_feed(lib, f, r, c)
    # what was seen of channels no longer favourites, after two months
    lib.seen_prune(60)
    return c


def tell(lib, c, notifier, actions=True):
    """
    a notification for each new video of the channels that want them, up
    to MAX_NOTES; how many were sent. FileNotFoundError when the program
    that notifies isn't installed.
    """
    sent = left = 0
    for it in c.fresh.items:
        fav = lib.fav(it["channel_id"])
        if not fav or not fav.notify:
            continue
        if sent >= MAX_NOTES:
            left += 1
            continue
        summary = fav.name + (" (Short)" if it.kind == "short" else "")
        notify.send(notifier, summary, it["title"] or it["id"],
                    it["id"] if actions else None)
        sent += 1
    if left:
        notify.send(notifier, "vts", f"{left} more new video"
                    f"{'' if left == 1 else 's'}")
        sent += 1
    return sent


# --- live now ----------------------------------------------------------------

LIVE_PER_CHANNEL = 3  # a channel live on many streams at once: the first


class Live:
    def __init__(self):
        self.found = {site: [] for site in sites.SITES}  # live streams
        self.more = {}  # channel id: how many more live streams
        self.channels = 0  # favourites asked
        self.failed = []  # why, for each site or channel


def _youtube_live(yt, fav):
    from vts import channel
    b = channel.get(yt, fav.id, "live")
    on = [it for it in b.page.items if it.kind == "video" and
          "live" in it.f and it["channel_id"] in (None, fav.id)]
    for it in on:
        it.f["channel_id"] = fav.id
        it.f["channel"] = fav.name
    return on


def live(yt, lib, which=None, only=None):
    """the live streams of the favourites of the sites @which (all those
    with live streams by default), of those @only keeps if given;
    LibError"""
    from vts.youtube import YouTubeError
    which = ("youtube",) + sites.LIVE_SITES if which is None else which
    keep = only or (lambda f: True)
    lv = Live()
    favs = [f for f in lib.favs() if keep(f)] if "youtube" in which else []
    lv.channels = len(favs)
    if favs:
        yt.bootstrap()
        with ThreadPoolExecutor(PARALLEL) as pool:
            got = list(pool.map(lambda f: _try(_youtube_live, yt, f), favs))
        for f, r in zip(favs, got):
            if isinstance(r, YouTubeError):
                log.warn(f"{f.name}: its live streams can't be read "
                         f"({r})")
                lv.failed.append(f.name)
                continue
            lv.found["youtube"] += r[:LIVE_PER_CHANNEL]
            if len(r) > LIVE_PER_CHANNEL:
                lv.more[f.id] = len(r) - LIVE_PER_CHANNEL
    for key in sites.LIVE_SITES:
        favs = [f for f in lib.favs(site=key) if keep(f)] if key in which \
            else []
        if not favs:
            continue
        lv.channels += len(favs)
        try:
            status = sites.get(key).status([f.id for f in favs])
        except sites.SiteError as e:
            log.warn(f"{sites.NAMES[key]}: who is live can't be read ({e})")
            lv.failed.append(sites.NAMES[key])
            continue
        on = [stream for _, stream in status if stream]
        # the most watched first, as on its Home
        on.sort(key=lambda it: -_count(it["views"]))
        lv.found[key] = on
    return lv


def _try(fn, *args):
    from vts.youtube import YouTubeError
    try:
        return fn(*args)
    except YouTubeError as e:
        return e


def _count(views):
    digits = "".join(c for c in str(views or "").split(" ")[0]
                     if c.isdigit())
    return int(digits) if digits else 0


# --- favourites going live: told once a stream -----------------------------

LIVE_NOTIFIED = "live-notified.json"


def tell_live(lib, lv, which, notifier, actions=True):
    """
    a notification for each stream of the favourites (those notified) of
    the sites @which that went live since the last check; how many were
    sent. What was told is kept in the data folder, and forgotten once the
    stream ends, so the next one is told again.
    """
    import json
    import os
    import time

    from vts import platform
    d = platform.data_dir()
    path = os.path.join(d, LIVE_NOTIFIED) if d else None
    told = {}
    if path:
        try:
            told = json.loads(platform.read_file(path, 1 << 20))
            if not isinstance(told, dict):
                told = {}
        except (OSError, ValueError):
            told = {}
    on = {it["id"]: it for key in which for it in lv.found.get(key, ())}
    sent = 0
    for ident, it in on.items():
        if ident in told:
            continue
        fav = lib.fav(it["channel_id"] or "")
        if not fav or not fav.notify:
            continue
        told[ident] = int(time.time())
        if sent >= MAX_NOTES:
            continue
        notify.send(notifier, f"{fav.name} is live", it["title"] or ident,
                    ident if actions else None)
        sent += 1
    # streams over (of the sites asked): forgotten
    asked = set(which)
    told = {i: t for i, t in told.items()
            if i in on or sites.site_of(i) not in asked}
    if path:
        try:
            platform.mkdirs(d)
            platform.write_atomic(path, json.dumps(told).encode())
        except OSError:
            pass
    return sent
