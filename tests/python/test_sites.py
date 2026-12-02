# SPDX-License-Identifier: Apache-2.0
"""Twitch and SOOP, against the recorded answers of the fake server"""
import datetime
import json
import os

import pytest

from vts import sites
from vts.sites import twitch as tw


@pytest.fixture
def twitch(youtube, monkeypatch):
    monkeypatch.setenv("VTS_TWITCH_URL", youtube.url + "/gql")
    return tw.Twitch()


def test_twitch_find(twitch):
    found = twitch.find("esl_sc2")
    # the one named so first, then the others like it, once each
    assert found[0]["id"] == "twitch:esl_sc2"
    assert len({it["id"] for it in found}) == len(found) > 3
    first = found[0]
    assert first.kind == "channel" and first["title"] == "ESL_SC2"
    assert first["handle"] == "esl_sc2"
    assert first["subscribers"].endswith(" followers")
    assert "live" in first.f and first["game"] == "StarCraft II"
    assert first["stream_title"] and first["views"].endswith(" watching")
    assert all(it["id"].startswith("twitch:") for it in found)


def test_twitch_channel_and_status(twitch):
    c, live = twitch.channel("twitch:comebacktv")
    assert c["title"] == "ComeBackTV" and c["subscribers"] == \
        "27,541 followers"
    assert live.kind == "video" and live["id"] == "twitch:live:comebacktv"
    assert live["channel_id"] == "twitch:comebacktv" and "live" in live.f
    assert live["published"].startswith("on for ")
    got = twitch.status(["twitch:comebacktv", "twitch:esl_sc2"])
    assert [(c["id"], s is not None) for c, s in got] == [
        ("twitch:comebacktv", True), ("twitch:esl_sc2", False)]
    assert list(twitch.live(["twitch:comebacktv", "twitch:esl_sc2"])) == \
        ["twitch:comebacktv"]
    with pytest.raises(sites.SiteError):
        twitch.channel("twitch:nosuchone")


def test_twitch_batches(twitch, monkeypatch):
    asked = []

    def ask(query, variables):
        asked.append(len(variables["logins"]))
        return {"users": [None]}
    monkeypatch.setattr(twitch, "_ask", ask)
    twitch.users([f"user{i}" for i in range(250)] + ["user0", "Not OK"])
    assert asked == [100, 100, 50]


def test_twitch_errors(twitch, monkeypatch):
    from vts import http

    def answer(body, status=200):
        r = http.Response()
        r.status = status
        r.body = body
        return lambda req: r
    for body, status in ((b'{"errors": [{"message": "bad query"}]}', 200),
                         (b"<html>", 200), (b"{}", 503)):
        monkeypatch.setattr(http, "fetch", answer(body, status))
        with pytest.raises(sites.SiteError):
            twitch.find("x")


@pytest.mark.parametrize("text, ident", [
    ("https://www.twitch.tv/esl_sc2", "twitch:esl_sc2"),
    ("twitch.tv/ESL_SC2/videos", "twitch:esl_sc2"),
    ("https://m.twitch.tv/comebacktv?x=1", "twitch:comebacktv"),
    ("https://www.twitch.tv/directory/category/starcraft-ii", None),
    ("https://www.youtube.com/@esl", None),
    ("esl_sc2", None),
    ("https://evil.example/twitch.tv/x", None),
])
def test_twitch_links(twitch, text, ident):
    assert twitch.link(text) == ident


def test_on_for():
    now = datetime.datetime(2026, 11, 25, 12, 0, tzinfo=datetime.timezone.utc)
    assert tw.on_for("2026-11-25T11:15:00Z", now) == "on for 45 min"
    assert tw.on_for("2026-11-24T04:06:40Z", now) == "on for 31 h 53"
    assert tw.on_for("2026-11-26T00:00:00Z", now) is None
    assert tw.on_for("yesterday", now) is None


def test_twitch_items_cleaned():
    u = {"login": "abc", "displayName": "A\x1b[31mB", "stream": {
        "title": "t\x07", "viewersCount": "x", "type": "live",
        "previewImageURL": "http://insecure/x.jpg"}}
    c = tw.channel_item(u)
    live = tw.live_item(u)
    assert "\x1b" not in c["title"]
    assert "\x07" not in live["title"] and live["thumbnail"] is None
    assert tw.channel_item({"login": "Bad Login"}) is None
    assert tw.live_item({"login": "abc", "stream": None}) is None


def test_description():
    d = tw.load_description()
    assert d["url"].startswith("https://") and d["revision"] > 2026000000
    assert set(d["queries"]) >= {"users", "search"}
    # as on Twitch: plain queries with variables
    for q in d["queries"].values():
        assert q.startswith("query(") and "$" in q
    json.dumps(d)


def test_page_urls():
    assert sites.page_url("twitch:esl_sc2") == "https://www.twitch.tv/esl_sc2"
    assert sites.page_url("twitch:live:esl_sc2") == \
        "https://www.twitch.tv/esl_sc2"
    assert sites.page_url("soop:brainzerg7") == \
        "https://www.sooplive.co.kr/station/brainzerg7"
    assert sites.page_url("soop:vod:123") == \
        "https://vod.sooplive.com/player/123"


# --- SOOP ----------------------------------------------------------------

@pytest.fixture
def soop(youtube, monkeypatch):
    from vts.sites import soop as sp
    monkeypatch.setenv("VTS_SOOP_URL", youtube.url)
    return sp.Soop()


def test_soop_find(soop):
    found = soop.find("김정우")
    assert [it["id"] for it in found][:1] == ["soop:momo130"]
    first = found[0]
    assert first.kind == "channel" and first["title"] == "effort김정우"
    assert first["handle"] == "momo130" and first["subscribers"].endswith(
        " fans")
    assert first["thumbnail"].startswith("https://")
    # its id typed finds it too, first (and the search isn't needed)
    assert soop.find("@momo130")[0]["id"] == "soop:momo130"


def test_soop_channel_and_status(soop):
    c, live = soop.channel("soop:momo130")
    assert c["title"] == "effort김정우" and "live" in c.f
    assert live["id"] == "soop:live:momo130" and "live" in live.f
    assert live["views"].endswith(" watching")
    assert live["published"].startswith("on for ")
    assert live["locked"] is None
    got = soop.status(["soop:momo130", "soop:brainzerg7", "soop:nosuchbj"])
    assert [(c["id"], s is not None) for c, s in got] == [
        ("soop:momo130", True), ("soop:brainzerg7", False)]
    # what needs an account says so
    _, locked = soop.channel("soop:lockedbj")
    assert locked["locked"] == "19+"
    with pytest.raises(sites.SiteError):
        soop.channel("soop:nosuchbj")


def test_soop_past(soop):
    p = soop.past("soop:momo130")
    assert len(p.items) == 3 and p.continuation == 2 and p.estimated > 100
    v = p.items[0]
    assert v.kind == "video" and v["id"].startswith("soop:vod:")
    assert sites.valid_video_id(v["id"]) and not sites.is_live(v["id"])
    assert v["channel_id"] == "soop:momo130" and v["channel"] == \
        "effort김정우"
    assert v["duration"].count(":") >= 1 and v["views"].endswith(" views")
    assert v["published"].endswith(" ago")
    assert v["thumbnail"].startswith("https://videoimg.sooplive.com/")
    p2 = soop.past("soop:momo130", 2)
    assert p2.continuation is None and p2.items[0]["id"] != v["id"]


def test_soop_needs_a_browser(soop, monkeypatch):
    # SOOP closes the door to what doesn't say it is a browser
    soop.d = dict(soop.d, user_agent="vts")
    with pytest.raises(sites.SiteError):
        soop.channel("soop:momo130")


@pytest.mark.parametrize("text, ident", [
    ("https://www.sooplive.co.kr/station/momo130", "soop:momo130"),
    ("play.sooplive.co.kr/brainzerg7/298855055", "soop:brainzerg7"),
    ("https://ch.sooplive.co.kr/MOMO130", "soop:momo130"),
    ("https://vod.sooplive.com/player/213439935", "soop:vod:213439935"),
    ("https://vod.sooplive.co.kr/player/213439935/catch", "soop:vod:213439935"),
    ("https://bj.afreecatv.com/momo130", "soop:momo130"),
    ("https://www.sooplive.co.kr/directory/category", None),
    ("https://evil.example/station/momo130", None),
    ("https://www.twitch.tv/esl_sc2", None),
])
def test_soop_links(soop, text, ident):
    assert soop.link(text) == ident


def test_soop_on_for():
    from vts.sites import soop as sp
    assert sp.on_for("2026-11-25 18:38:44", "2026-11-25 22:06:00") == \
        "on for 3 h 27"
    assert sp.on_for("2026-11-25 18:38:44", "2026-11-25 18:50:44") == \
        "on for 12 min"
    assert sp.on_for("later", "2026-11-25 18:50:44") is None


def test_soop_description():
    from vts.sites import soop as sp
    d = sp.load_description()
    assert d["user_agent"].startswith("Mozilla/") and d["revision"] > 2026e6
    for k in ("search", "station", "past", "live_thumbnail"):
        assert d[k].startswith("https://")


def test_twitch_categories(twitch):
    cats = twitch.categories("starcraft")
    # the most watched first; one "StarCraft" is empty
    assert [c["id"] for c in cats[:2]] == ["twitch:cat:490422",
                                            "twitch:cat:11989"]
    assert cats[1]["title"] == "StarCraft" and cats[1].kind == "category"
    assert cats[1]["views"].endswith(" watching")
    assert all(sites.valid_category_id(c["id"]) for c in cats)
    p = twitch.category("twitch:cat:11989")
    assert len(p.items) == 3 and p.continuation
    first = p.items[0]
    assert first["id"] == "twitch:live:dewalttv" and "live" in first.f
    assert first["game"] == "StarCraft" and first["channel_id"] == \
        "twitch:dewalttv"
    more = twitch.category("twitch:cat:11989", p.continuation)
    assert [it["id"] for it in more.items] == ["twitch:live:iopg",
                                               "twitch:live:plokch"]
    assert more.continuation is None
    en = twitch.category("twitch:cat:11989", languages=["en"])
    assert [it["channel"] for it in en.items][:1] == ["Jumperer"]
    with pytest.raises(sites.SiteError):
        twitch.category("twitch:cat:nope")


def test_soop_categories(soop):
    cats = soop.categories("스타")
    assert cats[0]["id"] == "soop:cat:00040001" and cats[0]["title"] == \
        "스타크래프트"
    p = soop.category(cats[0]["id"])
    assert [it["id"] for it in p.items][:1] == ["soop:live:brainzerg7"]
    assert p.items[0]["views"].endswith(" watching") and \
        p.items[0]["published"].startswith("on for ")
    assert p.continuation == "2"
    more = soop.category(cats[0]["id"], p.continuation)
    assert len(more.items) == 4 and more.continuation is None
    assert not {it["id"] for it in p.items} & {it["id"] for it in more.items}


def test_category_ids():
    assert sites.valid_category_id("soop:cat:00040001")
    for bad in ("youtube:cat:1", "twitch:cat:", "twitch:cat:12a",
                "twitch:11989", "soop:vod:1", None):
        assert not sites.valid_category_id(bad)


def test_twitch_videos(twitch):
    p = twitch.videos("twitch:esl_sc2", "past")
    assert len(p.items) == 5 and p.continuation is None
    v = p.items[0]
    assert v["id"].startswith("twitch:vod:") and sites.valid_video_id(v["id"])
    assert v["duration"] and v["views"].endswith(" views") and \
        v["published"].endswith(" ago") and v["channel"] == "ESL_SC2"
    assert isinstance(p.estimated, int) and p.estimated >= 5
    assert len(twitch.videos("twitch:esl_sc2", "highlights").items) == 3
    clips = twitch.videos("twitch:esl_sc2", "clips").items
    assert len(clips) == 4 and clips[0]["id"].startswith("twitch:clip:")
    assert sites.page_url(clips[0]["id"]).startswith("https://clips.twitch")
    assert sites.page_url("twitch:vod:2941041005") == \
        "https://www.twitch.tv/videos/2941041005"
    # the broadcast recorded while it goes on: R plays it from its start
    assert twitch.recording("twitch:live:esl_sc2") == "twitch:vod:2941041005"
    with pytest.raises(sites.SiteError):
        twitch.videos("twitch:esl_sc2", "posts")


def test_soop_videos_and_posts(soop):
    assert [k for k in soop.KINDS] == ["past", "highlights", "catch", "all"]
    assert soop.videos("soop:momo130", "highlights").items == []
    catch = soop.videos("soop:momo130", "catch").items
    assert len(catch) == 3 and catch[0]["game"] == "catch" and \
        catch[0]["channel_id"] == "soop:momo130"
    every = soop.videos("soop:momo130", "all")
    assert len(every.items) == 5 and every.continuation == "2" and \
        every.estimated > 5
    posts = soop.posts("soop:momo130")
    assert len(posts.items) == 4 and all(p.kind == "post" for p in posts.items)
    assert all("<br" not in (p["text"] or "") for p in posts.items)
    assert posts.estimated > 4
    # by their title: all of SOOP, or one channel (its name added)
    found = soop.search_videos("김정우")
    assert len(found.items) == 5 and found.continuation
    mine = soop.search_videos("김지성", "soop:momo130")
    assert mine.items and all(it["channel_id"] == "soop:momo130"
                              for it in mine.items)


# --- SoundCloud ------------------------------------------------------------

@pytest.fixture
def soundcloud(youtube, monkeypatch, tmp_path):
    from vts.sites import soundcloud as sc
    monkeypatch.setenv("VTS_SOUNDCLOUD_URL", youtube.url)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return sc.SoundCloud()


def test_soundcloud_find_and_channel(soundcloud):
    found = soundcloud.find("flume")
    assert found[0]["id"] == "soundcloud:2976616" and found[0].kind == \
        "channel" and found[0]["handle"] == "flume"
    assert found[0]["subscribers"].endswith(" followers")
    c, live = soundcloud.channel("soundcloud:2976616")
    assert c["title"] == "Flume" and live is None
    assert c["videos"].endswith(" tracks")
    tracks = soundcloud.search_videos("flume").items
    assert len(tracks) == 4 and tracks[0]["id"].startswith(
        "soundcloud:track:") and tracks[0]["duration"]
    sets = soundcloud.search_sets("flume")
    assert sets and all(s.kind == "playlist" for s in sets)


def test_soundcloud_key(soundcloud):
    from vts import platform
    key = "TestKeyTestKeyTestKeyTestKey0123"  # fake_server.SOUNDCLOUD_KEY
    # the key of SoundCloud's page, kept for the next time
    soundcloud.find("flume")
    assert soundcloud.client_id == key
    with open(os.path.join(platform.cache_dir(), "soundcloud-key")) as f:
        assert f.read().split()[0] == key
    # one SoundCloud no longer takes (401): its page read again
    soundcloud.client_id = "Stale" * 6 + "ab"
    assert soundcloud.find("flume")
    assert soundcloud.client_id == key


def test_soundcloud_tabs(soundcloud):
    p = soundcloud.videos("soundcloud:2976616", "tracks")
    assert len(p.items) == 4 and p.continuation
    # label music: encrypted only, said so
    assert any(str(it["locked"]).startswith("protected") for it in p.items)
    more = soundcloud.videos("soundcloud:2976616", "tracks", p.continuation)
    assert len(more.items) == 2 and more.continuation is None
    assert all(it.kind == "playlist" and it["game"] == "album"
               for it in soundcloud.videos("soundcloud:2976616",
                                           "albums").items)
    likes = soundcloud.videos("soundcloud:2976616", "likes").items
    assert likes and {it.kind for it in likes} <= {"video", "playlist"}
    for k in ("popular", "playlists", "reposts"):
        assert soundcloud.videos("soundcloud:2976616", k).items, k
    with pytest.raises(sites.SiteError):
        soundcloud.videos("soundcloud:2976616", "posts")
    newest = soundcloud.newest("soundcloud:2976616")
    assert len(newest) == 3 and all(it["date"] for it in newest)


def test_soundcloud_playlist_and_links(soundcloud):
    info, p = soundcloud.playlist("soundcloud:set:2042574897")
    # the album's 10 tracks: 5 given whole, 5 asked by their number
    assert info["title"] == "DUMB" and len(p.items) == 10
    assert all(it["title"] and it["duration"] for it in p.items)
    assert soundcloud.link("https://soundcloud.com/flume") == \
        "soundcloud:2976616"
    assert soundcloud.link("https://m.soundcloud.com/flume/sets/"
                           "dumb-499556491") == "soundcloud:set:2042574897"
    assert soundcloud.link("https://example.com/flume") is None
    assert sites.page_url("soundcloud:track:5") == \
        "https://api.soundcloud.com/tracks/5"
    assert sites.web_url("soundcloud:track:5").startswith(
        "https://w.soundcloud.com/player/?url=https%3A%2F%2Fapi")
    assert sites.valid_playlist_id("soundcloud:set:1") and not \
        sites.valid_playlist_id("soundcloud:set:x")


# --- YouTube Music ---------------------------------------------------------
# Its answers: real ones (artists, playlists, videos, an artist's page);
# songs and albums made in its format, as the workspace's YouTube Music has
# no music catalog (tests/fixtures/youtube/ytmusic-*.json)

DAFT_PUNK = "ytmusic:UCRr1xG_2WIDs18a6cIiCxeA"


@pytest.fixture
def ytmusic(youtube, monkeypatch):
    from vts.sites import ytmusic as ym
    monkeypatch.setenv("VTS_YTMUSIC_URL", youtube.url)
    return ym.YTMusic()


def test_ytmusic_search(ytmusic, youtube):
    found = ytmusic.find("daft punk")
    assert found[0]["id"] == DAFT_PUNK and found[0]["title"] == "Daft Punk"
    assert found[0]["subscribers"].endswith("monthly audience")
    # what was asked: WEB_REMIX, as music.youtube.com
    req = json.loads(youtube.get("/last-request"))
    assert req["context"]["client"]["clientName"] == "WEB_REMIX"
    songs = ytmusic.search_videos("daft punk").items
    assert [it["id"] for it in songs][:1] == ["ytmusic:track:5NV6Rdv1a3I"]
    s = songs[0]
    assert s["channel"] == "Daft Punk" and s["channel_id"] == DAFT_PUNK
    assert s["album"] == "Random Access Memories" and \
        s["album_id"] == "ytmusic:set:MPREb_AbCdEfGhIjK"
    assert s["duration"] == "6:09" and s["music"] == "song"
    sets = ytmusic.search_sets("daft punk")
    assert sets[0]["id"] == "ytmusic:set:MPREb_AbCdEfGhIjK" and \
        sets[0]["game"] == "Album" and sets[0]["published"] == "2013"
    assert sets[1]["game"] == "Single"
    # then playlists, with who made them
    pl = [it for it in sets if it["game"] == "Playlist"]
    assert pl and pl[0]["channel"] and pl[0]["id"].startswith(
        "ytmusic:set:PL")


def test_ytmusic_no_songs_then_videos(ytmusic, youtube, monkeypatch):
    # where YouTube Music has no songs: its music videos
    monkeypatch.setitem(ytmusic.d["search"], "songs", "nothing-here")
    got = ytmusic.search_videos("daft punk").items
    assert got and all(it.kind == "video" for it in got)
    assert got[0]["music"] == "video" and got[0]["views"]


def test_ytmusic_artist(ytmusic):
    c, live = ytmusic.channel(DAFT_PUNK)
    assert c["title"] == "Daft Punk" and live is None
    assert c["description"].startswith("Daft Punk were a French")
    songs = ytmusic.videos(DAFT_PUNK, "songs")
    assert len(songs.items) == 3 and songs.continuation
    albums = ytmusic.videos(DAFT_PUNK, "albums").items
    assert [it["title"] for it in albums] == ["Random Access Memories",
                                              "Discovery"]
    singles = ytmusic.videos(DAFT_PUNK, "singles").items
    assert singles[0]["game"] == "Single"
    videos = ytmusic.videos(DAFT_PUNK, "videos")
    assert len(videos.items) >= 5 and videos.continuation
    # all of them: the page YouTube Music has of them
    more = ytmusic.videos(DAFT_PUNK, "videos", videos.continuation)
    assert len(more.items) > len(videos.items) and all(
        it.kind == "video" for it in more.items)
    assert ytmusic.videos(DAFT_PUNK, "playlists").items
    with pytest.raises(sites.SiteError):
        ytmusic.videos(DAFT_PUNK, "likes")
    with pytest.raises(sites.SiteError):
        ytmusic.channel("ytmusic:nope")


def test_ytmusic_albums_and_newest(ytmusic):
    info, p = ytmusic.playlist("ytmusic:set:MPREb_AbCdEfGhIjK")
    assert info["title"] == "Random Access Memories" and \
        info["game"] == "Album" and info["channel"] == "Daft Punk"
    assert info["list"] == "OLAK5uy_mRamRandomAccessMemoriesTest01"
    assert info["videos"] == "3 songs" and info["published"] == "2013"
    assert [it["duration"] for it in p.items] == ["6:09", "5:37", "5:53"]
    assert all(it["channel_id"] == DAFT_PUNK and it["album"] ==
               "Random Access Memories" for it in p.items)
    # a long playlist, more as it goes down
    info, p = ytmusic.playlist(
        "ytmusic:set:PL5A-FXHBxgj3Gfluaje-MuhXC5iBsZF5w")
    assert info["game"] == "Playlist" and info["videos"].endswith(
        " tracks") and info["list"] == "PL5A-FXHBxgj3Gfluaje-MuhXC5iBsZF5w"
    assert len(p.items) >= 20 and p.continuation
    # the newest releases' songs: the single (2023), then the album
    newest = ytmusic.newest(DAFT_PUNK)
    assert [it["id"] for it in newest] == [
        "ytmusic:track:h5EofwRzit0", "ytmusic:track:5NV6Rdv1a3I",
        "ytmusic:track:IluRBvnYMoY", "ytmusic:track:LL-gyhZVvx0"]
    assert newest[0]["date"].startswith("2023") and all(
        it["channel_id"] == DAFT_PUNK for it in newest)


@pytest.mark.parametrize("text, ident", [
    ("https://music.youtube.com/watch?v=5NV6Rdv1a3I&list=RDAMVM",
     "ytmusic:track:5NV6Rdv1a3I"),
    ("https://music.youtube.com/channel/UCRr1xG_2WIDs18a6cIiCxeA",
     DAFT_PUNK),
    ("https://music.youtube.com/playlist?list=OLAK5uy_mRamRandomAccess",
     "ytmusic:set:OLAK5uy_mRamRandomAccess"),
    ("https://music.youtube.com/browse/MPREb_AbCdEfGhIjK",
     "ytmusic:set:MPREb_AbCdEfGhIjK"),
    ("https://www.youtube.com/watch?v=5NV6Rdv1a3I", None),
    ("https://music.youtube.com/watch?v=bad", None),
])
def test_ytmusic_links(ytmusic, text, ident):
    assert ytmusic.link(text) == ident


def test_ytmusic_ids():
    assert sites.site_of("ytmusic:track:5NV6Rdv1a3I") == "ytmusic"
    assert sites.valid_video_id("ytmusic:track:5NV6Rdv1a3I")
    assert not sites.valid_video_id("ytmusic:track:5NV6")
    assert sites.valid_channel_id(DAFT_PUNK)
    assert not sites.valid_channel_id("ytmusic:daftpunk")
    assert sites.valid_playlist_id("ytmusic:set:MPREb_AbCdEfGhIjK")
    assert not sites.valid_playlist_id("ytmusic:set:a b")
    assert sites.page_url("ytmusic:track:5NV6Rdv1a3I") == \
        "https://music.youtube.com/watch?v=5NV6Rdv1a3I"
    assert sites.page_url("ytmusic:set:OLAK5uy_x") == \
        "https://music.youtube.com/playlist?list=OLAK5uy_x"


def test_ytmusic_description(tmp_path):
    from vts.sites import ytmusic as ym
    d = ym.load_description()
    assert d["client"]["clientName"] == "WEB_REMIX"
    for bad in (dict(d, search={}), dict(d, api="http://x"),
                dict(d, shelves={"songs": []})):
        path = tmp_path / "ytmusic.json"
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            ym.load_description(str(path))


def test_ytmusic_lyrics(ytmusic):
    text, source = ytmusic.lyrics("ytmusic:track:5NV6Rdv1a3I")
    assert text.split("\n") == ["First line of the test song",
                                "Second line, a little longer", "",
                                "A last line after a blank one"]
    assert source == "Source: LyricFind"
    # none for this one, nor for a song YouTube Music doesn't know
    assert ytmusic.lyrics("ytmusic:track:IluRBvnYMoY") is None
    assert ytmusic.lyrics("ytmusic:track:LL-gyhZVvx0") is None
    with pytest.raises(sites.SiteError):
        ytmusic.lyrics("soundcloud:track:5")
