#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Checks vts against the real YouTube, Twitch and SOOP, to find out when one
of them changes something vts reads. The other tests use recorded answers
and keep passing when the sites move on; this one doesn't. It needs the
internet.

usage: live_test.py VTS

Each check runs a vts command (for Twitch and SOOP, which have no
commands, vts' own code from this folder) and looks at the shape of what
comes back (not at its content, which changes every day): how many
results, which fields they have; and whether Streamlink and yt-dlp can
play what vts finds. Exit status: 0 when everything is read, 1 when
something isn't (YouTube changed: see what failed, then fix the rules or
the code and record new fixtures), 3 when YouTube refuses this network
for a while (its automated traffic check), which says nothing either
way.

Run by `make live-test` and by the daily live check.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

VIDEO = "dQw4w9WgXcQ"          # stays, has chapters off, comments on
CHANNEL = "@kurzgesagt"
CHANNEL_ID = "UCsXVk37bltHxD1rDPwtNM8Q"
PLAYLIST = "PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs"
BLOCKED = "refusing requests from this network"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CHANNEL_RE = re.compile(r"UC[A-Za-z0-9_-]{22}")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
failures = []
blocked = []


def run(vts, env, *args):
    """vts @args as JSON; None when blocked (after a few tries)"""
    for attempt in range(3):
        p = subprocess.run([vts, *args], capture_output=True, text=True,
                           timeout=60, env=env)
        if BLOCKED not in p.stderr:
            break
        time.sleep(20 * (attempt + 1))
    else:
        blocked.append(" ".join(args))
        return None
    if p.returncode != 0:
        raise AssertionError(f"exit status {p.returncode}: "
                             f"{p.stderr.strip()[:300]}")
    if "--json" not in args:
        return p.stdout
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise AssertionError(f"not JSON: {p.stdout[:200]!r}")


def has(item, *fields):
    missing = [f for f in fields if not item.get(f)]
    if missing:
        raise AssertionError(f"{item.get('kind')} {item.get('id')}: "
                             f"no {', '.join(missing)}")


def at_least(items, n, what):
    if len(items) < n:
        raise AssertionError(f"{len(items)} {what}, expected {n} or more")


def videos(items):
    return [i for i in items if i.get("kind") == "video"]


def check_search(vts, env):
    page = run(vts, env, "search", "--json", "linux")
    if page is None:
        return
    at_least(page, 10, "results")
    vids = videos(page)
    at_least(vids, 5, "videos")
    for v in vids:
        has(v, "id", "title", "channel", "channel_id", "views")
        assert VIDEO_ID.fullmatch(v["id"]), v["id"]
        assert CHANNEL_RE.fullmatch(v["channel_id"]), v["channel_id"]
    assert any(v.get("duration") for v in vids), "no durations"
    two = run(vts, env, "search", "--json", "--pages", "2", "linux")
    if two is not None:
        at_least(two, len(page) + 5, "results on two pages")


def check_filters(vts, env):
    page = run(vts, env, "search", "--json", "-t", "channel", "kurzgesagt")
    if page is None:
        return
    chans = [i for i in page if i.get("kind") == "channel"]
    at_least(chans, 1, "channels")
    has(chans[0], "id", "title", "subscribers")
    assert chans[0]["id"] == CHANNEL_ID, chans[0]["id"]
    page = run(vts, env, "search", "--json", "-t", "playlist", "kurzgesagt")
    if page is None:
        return
    lists = [i for i in page if i.get("kind") == "playlist"]
    at_least(lists, 3, "playlists")
    has(lists[0], "id", "title", "videos")
    page = run(vts, env, "search", "--json", "-d", "week", "-s",
               "popularity", "news")
    if page is not None:
        at_least(videos(page), 5, "videos of the week")
    # the results follow the filters (YouTube drops some now and then)
    page = run(vts, env, "search", "--json", "-t", "video", "-d", "today",
               "news")
    if page is not None:
        old = [v.get("published") for v in videos(page)
               if not re.search(r"(second|minute|hour)s? ago",
                                v.get("published") or "")]
        if len(old) > 2:
            raise AssertionError(f"--date today: {old[:3]}")
    page = run(vts, env, "search", "--json", "-t", "video", "-l", "long",
               "news")
    if page is not None:
        short = [v["duration"] for v in videos(page) if v.get("duration")
                 and v["duration"].count(":") == 1 and
                 int(v["duration"].split(":")[0]) < 20]
        if short:
            raise AssertionError(f"--duration long: {short[:3]}")
    page = run(vts, env, "search", "--json", "-f", "live", "news")
    if page is not None:
        on = videos(page)
        at_least(on, 3, "live streams")
        if sum(1 for v in on if v.get("live")) < len(on) - 1:
            raise AssertionError("--feature live: not live")


def check_video(vts, env):
    v = run(vts, env, "info", "--json", VIDEO)
    if v is None:
        return
    has(v, "id", "title", "channel", "channel_id", "views", "likes",
        "description", "date", "subscribers")
    assert "Rick Astley" in v["title"], v["title"]
    at_least(v.get("related", []), 5, "videos up next")
    for r in v["related"]:
        has(r, "id", "title")
    assert v.get("comments"), "no comments"


def check_chapters(vts, env):
    # a long video with chapters: the first of Linus Tech Tips' search
    page = run(vts, env, "search", "--json", "linus tech tips build guide")
    if page is None:
        return
    for item in videos(page)[:8]:
        v = run(vts, env, "info", "--json", item["id"])
        if v and v.get("chapters"):
            has(v["chapters"][0], "title")
            return
    raise AssertionError("no chapters in 8 videos")


def check_comments(vts, env):
    top = run(vts, env, "comments", "--json", VIDEO)
    if top is None:
        return
    at_least(top, 10, "comments")
    for c in top:
        has(c, "id", "channel")
    # a comment can be a picture alone: YouTube sends no text for it
    at_least([c for c in top if c.get("text")], len(top) - 2,
             "comments with their text")
    new = run(vts, env, "comments", "--json", "--newest", VIDEO)
    if new is not None:
        at_least(new, 10, "newest comments")
    rep = run(vts, env, "comments", "--json", "--replies", VIDEO)
    if rep is not None:
        with_replies = [c for c in rep if c.get("replies_list")]
        at_least(with_replies, 1, "comments with replies")
        has(with_replies[0]["replies_list"][0], "channel", "text")


def check_channel(vts, env):
    # (its Live tab is gone since 2026-12: check_youtube_live has one)
    for tab, n in (("videos", 20), ("shorts", 20), ("playlists", 5)):
        c = run(vts, env, "channel", "--json", "-t", tab, CHANNEL)
        if c is None:
            return
        has(c, "id", "title", "handle", "subscribers")
        assert c["id"] == CHANNEL_ID, c["id"]
        at_least(c.get("items", []), n, f"items in the {tab} tab")
        has(c["items"][0], "id", "title")
    c = run(vts, env, "channel", "--json", "--search", "black hole",
            CHANNEL)
    if c is not None:
        at_least(c.get("items", []), 3, "results inside the channel")


def check_youtube_live(vts, env):
    """a channel always live: its live streams marked so (vts check)"""
    c = run(vts, env, "channel", "--json", "-t", "live", "@LofiGirl")
    if c is None:
        return
    live = [i for i in c["items"] if i.get("live")]
    at_least(live, 1, "live streams of Lofi Girl")
    has(live[0], "id", "title", "views")


def check_posts_podcasts(vts, env):
    """a channel's Posts and Podcasts tabs"""
    c = run(vts, env, "channel", "--json", "-t", "posts", "@LinusTechTips")
    if c is None:
        return
    at_least(c["items"], 3, "posts")
    for p in c["items"]:
        has(p, "id", "title", "published", "channel_id")
    c = run(vts, env, "channel", "--json", "-t", "podcasts", "@lexfridman")
    if c is None:
        return
    at_least(c["items"], 1, "podcasts")
    has(c["items"][0], "id", "title", "videos")


def check_playlist(vts, env):
    p = run(vts, env, "playlist", "--json", PLAYLIST)
    if p is None:
        return
    has(p, "id", "title", "channel", "videos")
    at_least(p.get("items", []), 50, "videos in the playlist")
    for v in p["items"]:
        has(v, "id", "title")


def check_feed(vts, env):
    f = run(vts, env, "feed", "--json", CHANNEL)
    if f is None:
        return
    at_least(f, 10, "feed entries")
    for v in f:
        has(v, "id", "title", "date")
    f = run(vts, env, "feed", "--json", "--no-shorts", CHANNEL)
    if f is not None:
        at_least(f, 5, "feed entries without Shorts")
        assert all(v["kind"] == "video" for v in f), "Shorts left in"


def check_suggest(vts, env):
    out = run(vts, env, "suggest", "linus tor")
    if out is not None:
        at_least(out.splitlines(), 3, "suggestions")


def check_doctor(vts, env):
    """search, video page, feeds, suggestions and thumbnails all ok"""
    p = subprocess.run([vts, "doctor"], capture_output=True, text=True,
                       timeout=120, env=env)
    if BLOCKED in p.stdout:
        blocked.append("doctor")
    for what in ("search", "video page", "feeds", "suggestions",
                 "thumbnails"):
        line = next((l for l in p.stdout.splitlines()
                     if l[6:].startswith(what)), "")
        if BLOCKED in line:
            continue
        if not line.startswith("  ok  ") and \
                not (what == "thumbnails" and line.startswith("  --  ")):
            raise AssertionError(f"doctor: {line.strip() or what}")


# --- Twitch and SOOP ---------------------------------------------------------

# big channels: some of them are live at any hour
TWITCH_LOGINS = ("esl_sc2 kaicenat xqc zackrawrr shroud tarik summit1g ibai "
                 "caedrel jynxzi hasanabi lirik gaules kamet0 squeezie "
                 "ninja").split()
SOOP_CHANNEL = "momo130"
SOOP_QUERIES = ("스타", "롤", "발로란트")


def site(key):
    sys.path.insert(0, ROOT)
    for name in ("VTS_TWITCH_URL", "VTS_SOOP_URL", "VTS_SOUNDCLOUD_URL",
                 "VTS_YTMUSIC_URL", "VTS_RADIO_URL"):
        os.environ.pop(name, None)
    from vts import sites
    return sites, sites.get(key)


def streams(env, url):
    """the qualities Streamlink finds for the live stream at @url"""
    p = subprocess.run([sys.executable, "-m", "streamlink", "--json", url],
                       capture_output=True, text=True, timeout=90, env=env)
    try:
        got = json.loads(p.stdout)
    except ValueError:
        raise AssertionError(f"streamlink {url}: {p.stderr.strip()[:200]}")
    if got.get("error") or not got.get("streams"):
        raise AssertionError(f"streamlink {url}: {got.get('error')}")
    return got["streams"]


def check_twitch(vts, env):
    sites, tw = site("twitch")
    found = tw.find("esl_sc2")
    at_least(found, 1, "channels found")
    if found[0]["id"] != "twitch:esl_sc2":
        raise AssertionError(f"find esl_sc2: {found[0]['id']} first")
    has(found[0], "id", "title", "handle", "subscribers", "thumbnail")
    st = tw.status(["twitch:" + name for name in TWITCH_LOGINS])
    at_least(st, len(TWITCH_LOGINS) - 2, "channels with a status")
    on = [(c, live) for c, live in st if live]
    at_least(on, 1, "live channels")
    c, live = on[0]
    has(live, "id", "title", "channel", "channel_id", "views", "thumbnail")
    got = streams(env, tw.stream_url(live))
    if "best" not in got:
        raise AssertionError(f"Streamlink: no best in {sorted(got)}")
    # categories: StarCraft found, its live streams listed
    cats = tw.categories("starcraft")
    at_least(cats, 2, "categories")
    has(cats[0], "id", "title", "views")
    p = tw.category(cats[0]["id"])
    at_least(p.items, 1, f"live streams in {cats[0]['title']}")
    has(p.items[0], "id", "title", "channel", "views", "game")


def check_soop(vts, env):
    sites, so = site("soop")
    c, live = so.channel("soop:" + SOOP_CHANNEL)
    has(c, "id", "title", "subscribers", "thumbnail")
    past = so.past(c["id"])
    at_least(past.items, 5, "past broadcasts")
    for v in past.items:
        has(v, "id", "title", "duration", "views", "published", "thumbnail")
    if not past.continuation:
        raise AssertionError("past broadcasts: no next page")
    more = so.past(c["id"], past.continuation)
    at_least(more.items, 1, "past broadcasts on the next page")
    # yt-dlp plays them
    url = sites.page_url(past.items[0]["id"])
    p = subprocess.run(["yt-dlp", "-J", "--no-warnings", url],
                       capture_output=True, text=True, timeout=120, env=env)
    if p.returncode != 0:
        raise AssertionError(f"yt-dlp {url}: {p.stderr.strip()[:200]}")
    if not json.loads(p.stdout).get("formats") and \
            not json.loads(p.stdout).get("entries"):
        raise AssertionError(f"yt-dlp {url}: no formats")
    # someone live, found by searching
    found = []
    for q in SOOP_QUERIES:
        found += so.find(q)
    at_least(found, 10, "channels found")
    st = so.status([f["id"] for f in found if f.kind == "channel"][:40])
    on = [(c, live) for c, live in st if live and not live["locked"]]
    at_least(on, 1, "live channels")
    has(on[0][1], "id", "title", "channel", "views", "thumbnail")
    streams(env, sites.live_url(on[0][1]["id"]))
    # categories: 스타크래프트, its live streams, two pages
    cats = so.categories("스타")
    at_least(cats, 1, "categories")
    p = so.category(cats[0]["id"])
    at_least(p.items, 5, f"live streams in {cats[0]['title']}")
    has(p.items[0], "id", "title", "channel", "views", "published")
    if p.continuation:
        at_least(so.category(cats[0]["id"], p.continuation).items, 1,
                 "live streams on the next page")


def check_soundcloud(vts, env):
    """the real SoundCloud: its key, an artist, its tabs, an album, search"""
    sites, sc = site("soundcloud")
    found = sc.find("flume")
    at_least(found, 1, "artists")
    if found[0]["id"] != "soundcloud:2976616":
        raise AssertionError(f"find flume: {found[0]['id']} first")
    has(found[0], "id", "title", "handle", "subscribers", "thumbnail")
    for kind in ("tracks", "popular", "albums", "reposts"):
        p = sc.videos("soundcloud:2976616", kind)
        at_least(p.items, 2, f"Flume's {kind}")
        has(p.items[0], "id", "title", "channel")
    tracks = sc.videos("soundcloud:2976616", "popular").items
    has(tracks[0], "duration", "views", "published")
    albums = sc.videos("soundcloud:2976616", "albums").items
    info, p = sc.playlist(albums[0]["id"])
    if not p.items or any(not it["title"] for it in p.items):
        raise AssertionError(f"album {info['title']}: its tracks")
    at_least(sc.search_videos("lofi").items, 5, "tracks found")
    at_least(sc.search_sets("lofi"), 3, "playlists found")
    if sc.link("https://soundcloud.com/flume") != "soundcloud:2976616":
        raise AssertionError("link: flume")
    # most tracks stream plainly (label music doesn't)
    plain = [it for it in sc.search_videos("lofi").items
             if not it["locked"]]
    at_least(plain, 10, "tracks that play")


def check_ytmusic(vts, env):
    """the real YouTube Music: an artist, its tabs, a playlist, search
    (where music.youtube.com can't be reached, through www.youtube.com:
    the same answers, as some networks get them, without songs)"""
    sites, ym = site("ytmusic")
    try:
        found = ym.find("daft punk")
    except sites.SiteError as e:
        print(f"  music.youtube.com: {e}; through www.youtube.com")
        from vts.sites.ytmusic import YTMusic
        d = dict(ym.d, api="https://www.youtube.com/youtubei/v1")
        d.pop("origin", None)
        ym = YTMusic(d)
        found = ym.find("daft punk")
    at_least(found, 3, "artists")
    dp = "ytmusic:UCRr1xG_2WIDs18a6cIiCxeA"
    if found[0]["id"] != dp:
        raise AssertionError(f"find daft punk: {found[0]['id']} first")
    c, _ = ym.channel(dp)
    has(c, "title", "description")
    tabs = {k: ym.videos(dp, k) for k in ("songs", "albums", "singles",
                                          "videos", "playlists")}
    at_least(tabs["videos"].items, 5, "Daft Punk's videos")
    has(tabs["videos"].items[0], "id", "title", "channel", "views")
    more = ym.videos(dp, "videos", tabs["videos"].continuation)
    at_least(more.items, 20, "all of Daft Punk's videos")
    if tabs["songs"].items:
        # where songs are licensed: albums too, and their songs
        has(tabs["songs"].items[0], "id", "title", "channel")
        at_least(tabs["albums"].items, 2, "Daft Punk's albums")
        info, p = ym.playlist(tabs["albums"].items[0]["id"])
        at_least(p.items, 3, f"the songs of {info['title']}")
        has(info, "title", "channel", "list")
        has(p.items[0], "id", "title", "duration")
    else:
        print("  no songs nor albums on this network")
    sets = ym.search_sets("daft punk")
    at_least(sets, 5, "albums and playlists found")
    info, p = ym.playlist(next(it["id"] for it in sets
                               if it["game"] == "Playlist"))
    at_least(p.items, 5, f"the songs of {info['title']}")
    has(p.items[0], "id", "title", "duration")
    at_least(ym.search_videos("daft punk get lucky").items, 10,
             "songs (or videos) found")
    got = ym.lyrics("ytmusic:track:FGBhQbmPwH8")  # One More Time
    if not got or len(got[0].splitlines()) < 10:
        raise AssertionError("no lyrics for One More Time")


def check_radio(vts, env):
    """the real radio directories: countries, a country's cities and
    regions, genres, SomaFM, search, a station's qualities and the
    address of its stream, and a few seconds recorded with its titles"""
    sites, r = site("radio")
    from vts import player
    countries = r.countries()
    at_least(countries, 150, "countries")
    fr = next(c for c in countries if c["cc"] == "FR")
    cities, regions, top = r.country("FR", fr["title"])
    at_least(cities, 50, "French cities (Radio Garden)")
    at_least(regions, 5, "French regions (Radio Browser)")
    at_least(top, 50, "French stations")
    has(top[0], "id", "title", "channel", "views")
    paris = next(c for c in cities if c["title"] == "Paris")
    at_least(r.city(paris["code"]).items, 100, "stations of Paris")
    genres = [g["title"] for g in r.genres()]
    at_least(genres, 100, "genres")
    for where in ("usa", "germany", "radio"):
        if where in genres:
            raise AssertionError(f"genres: {where} is one")
    at_least(r.genre("jazz").items, 50, "jazz stations")
    soma = r.soma()
    at_least(soma, 30, "SomaFM's channels")
    gs = next(it for it in soma if it["id"] == "radio:soma.groovesalad")
    at_least(gs["variants"], 3, "Groove Salad's qualities")
    stations, places = r.find("fip")
    at_least(stations, 5, "stations named fip")
    if not any(it["id"].startswith("radio:rg.") for it in stations):
        raise AssertionError("find fip: nothing from Radio Garden")
    fip = r.station(stations[0]["id"])
    at_least(r.streams(fip["variants"][0]), 1, "FIP's address")
    # SomaFM's stream, recorded a few seconds, with its titles
    urls = r.streams(gs["variants"][-1])
    work = tempfile.mkdtemp(prefix="vts-radio-")
    rec = player.RadioRecording(work, gs, urls, variant=gs["variants"][-1])
    time.sleep(8)
    rec.cancel()
    rec.wait(20)
    if not rec.ok() or not rec.now:
        raise AssertionError(f"recording Groove Salad: {rec.progress.error}"
                             f" ({rec.progress.done} bytes, title "
                             f"{rec.now!r})")


CHECKS = [check_search, check_filters, check_video, check_chapters,
          check_comments, check_channel, check_youtube_live,
          check_posts_podcasts, check_playlist,
          check_feed, check_suggest, check_doctor, check_twitch, check_soop,
          check_soundcloud, check_ytmusic, check_radio]


def main():
    if len(sys.argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    vts = sys.argv[1]
    home = tempfile.mkdtemp(prefix="vts-live-")
    env = dict(os.environ, HOME=home, LANG="en_US.UTF-8", LC_ALL="",
               XDG_CONFIG_HOME=os.path.join(home, "config"),
               XDG_DATA_HOME=os.path.join(home, "data"),
               XDG_CACHE_HOME=os.path.join(home, "cache"),
               TERM="xterm-256color")
    for name in ("VTS_BASE_URL", "VTS_IMAGE_URL", "VTS_RULES_URL"):
        env.pop(name, None)
    for check in CHECKS:
        before = len(blocked)
        try:
            check(vts, env)
            status = "ok" if len(blocked) == before else "BLOCKED"
        except Exception as e:  # SiteError, timeouts, what changed
            failures.append((check.__name__, str(e)))
            status = "FAIL"
        print(f"{check.__name__:30} {status}", flush=True)
    for name, why in failures:
        print(f"{name}: {why}")
    if blocked:
        print(f"YouTube refused this network for: {', '.join(blocked)}")
    if failures:
        return 1
    return 3 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
