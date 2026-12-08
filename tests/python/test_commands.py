# SPDX-License-Identifier: Apache-2.0
"""
The commands against the fake YouTube, on every system (Linux and
Windows alike): what they print, how they exit.
"""

import json
import os

import pytest

from conftest import FAKE_MPV, cache_dir, config_dir

from vts import __version__


def test_version_help(vts):
    for opt in ("-V", "--version"):
        r = vts(opt)
        assert (r.code, r.out, r.err) == (0, f"vts {__version__}\n", "")
    r = vts("--help")
    assert r.code == 0 and r.out.startswith("Usage: vts ")
    for args in (["--nope"], ["-x"], ["nosuchcommand"], ["--version=1"],
                 ["-c"]):
        r = vts(*args)
        assert r.code == 2 and r.out == "" and "vts --help" in r.err, r


def test_config(vts, env):
    r = vts("config", extra={"LANG": "fr_FR.UTF-8"})
    assert r.code == 0, r
    assert "(not found, defaults used)" in r.out
    assert "language = fr\nregion = FR\nquality = 1080\n" in r.out
    # explained: every setting, its values and its default
    r = vts("config", "--help")
    assert r.code == 0 and "thumbnails" in r.out and "Default:" in r.out
    assert "kitty" in r.out and "Values:" in r.out
    # changed from the command line, in the file
    r = vts("config", "set", "quality", "720")
    assert r.code == 0 and r.out == "quality = 720\n", r
    r = vts("config", "set", "quality", "999")
    assert r.code == 2 and "expected best" in r.err
    r = vts("config", "set", "colour", "red")
    assert r.code == 2 and "no setting colour" in r.err
    r = vts("config")
    assert "quality = 720\n" in r.out
    path = os.path.join(config_dir(env), "config")
    with open(path, encoding="utf-8") as f:
        assert f.read() == "quality = 720\n"
    # --init: there is one already
    r = vts("config", "--init")
    assert r.code == 1 and "already exists" in r.err
    os.unlink(path)
    r = vts("config", "--init")
    assert r.code == 0, r
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "# values: best, 2160" in text and "\nquality = 1080\n" in text
    assert vts("config").code == 0
    assert vts("config", "extra").code == 2


def test_search(vts, youtube):
    r = vts("search", "linus", "torvalds")
    assert r.code == 0, r
    lines = r.out.splitlines()
    assert lines[0].split("\t") == [
        "video", "mfv0V1SxbNA",
        "Building the PERFECT Linux PC with Linus Torvalds",
        "Linus Tech Tips", "53:44", "9,590,258 views", "11 months ago"]
    assert all(len(line.split("\t")) == 7 for line in lines)
    r = vts("search", "-s", "views", "--type=video", "-d", "week", "-l",
            "long", "-f", "4k", "--feature", "subtitles", "linus torvalds")
    assert youtube.last_request()["params"] == "CAMSCggDEAEYAigBcAE="
    r = vts("search", "--json", "-t", "channel", "kurzgesagt")
    items = json.loads(r.out)
    assert items[0]["handle"] == "@kurzgesagt"
    r = vts("search", "-p", "2", "linus torvalds")
    assert len(r.out.splitlines()) >= len(lines) + 10
    for args in (["search"], ["search", "-t", "song", "x"],
                 ["search", "-p", "0", "x"], ["suggest"]):
        assert vts(*args).code == 2
    r = vts("search", "refused")
    assert r.code == 1 and "invalid argument" in r.err
    r = vts("search", "x", extra={"VTS_BASE_URL": "http://127.0.0.1:1"})
    assert r.code == 1 and "can't reach YouTube" in r.err


def test_suggest(vts):
    r = vts("suggest", "linus tor")
    assert r.code == 0 and "linus torvalds interview" in r.out.splitlines()
    assert "\x1b" not in r.out


def test_video_page(vts):
    r = vts("info", "https://youtu.be/mfv0V1SxbNA?t=4")
    assert r.code == 0, r
    lines = r.out.splitlines()
    assert lines[0] == "Building the PERFECT Linux PC with Linus Torvalds"
    assert "      2:42  Autobiography" in lines
    v = json.loads(vts("info", "--json", "dQw4w9WgXcQ").out)
    assert v["id"] == "dQw4w9WgXcQ" and v["comments"] is True
    assert vts("info", "notavideo").code == 2
    # dislikes: only when the setting asks for them
    assert "dislikes" not in vts("info", "dQw4w9WgXcQ").out
    assert vts("config", "set", "dislikes", "yes").code == 0
    lines = vts("info", "dQw4w9WgXcQ").out.splitlines()
    assert lines[2].endswith(" likes · 412K dislikes"), lines[2]
    assert json.loads(vts("info", "-j", "dQw4w9WgXcQ").out)["dislikes"] == \
        412345
    # the service doesn't know it: nothing said
    assert "dislikes" not in vts("info", "mfv0V1SxbNA").out


def test_comments(vts):
    r = vts("comments", "mfv0V1SxbNA")
    lines = r.out.splitlines()
    assert r.code == 0 and lines[0].endswith(" Comments")
    assert lines[2].startswith("pinned · @LinusTechTips · creator")
    c = json.loads(vts("comments", "-j", "-r", "mfv0V1SxbNA").out)
    assert len(c) == 20 and c[0]["pinned"] is True
    assert c[0]["replies_list"][0]["kind"] == "comment"
    # the comments setting: newest first by default, --top for the others
    top = r.out
    newest = vts("comments", "--newest", "mfv0V1SxbNA").out
    assert newest != top
    assert vts("config", "set", "comments", "newest").code == 0
    assert vts("comments", "mfv0V1SxbNA").out == newest
    assert vts("comments", "--top", "mfv0V1SxbNA").out == top
    assert vts("config", "set", "comments", "oldest").code != 0


def test_channel_posts_and_podcasts(vts):
    # posts: their text, likes, comments; a picture or a video in them
    r = vts("channel", "-t", "posts", "-j", "@kurzgesagt")
    posts = json.loads(r.out)["items"]
    assert r.code == 0 and len(posts) == 9, r
    assert all(p["kind"] == "post" and p["id"].startswith("Ugkx") and
               p["title"] and p["published"] for p in posts)
    assert any(p.get("text") for p in posts)
    assert all(p.get("channel_id") == "UCsXVk37bltHxD1rDPwtNM8Q"
               for p in posts)
    r = vts("channel", "-t", "posts", "@kurzgesagt")
    assert r.out.startswith("post\tUgkx"), r
    # kurzgesagt has no podcasts: YouTube shows its Home, vts nothing
    r = vts("channel", "-t", "podcasts", "@kurzgesagt")
    assert r.code == 0 and r.out == "" and "has no podcasts tab" in r.err, r
    r = vts("channel", "-t", "search", "@kurzgesagt")
    assert r.code == 2 and "podcasts or posts" in r.err, r


def test_channel_playlist_feed(vts):
    r = vts("channel", "@kurzgesagt")
    assert r.code == 0 and r.out.startswith("video\t"), r
    r = vts("channel", "-t", "playlists", "UCsXVk37bltHxD1rDPwtNM8Q")
    assert r.out.startswith("playlist\tPL")
    r = vts("channel", "@nobody")
    assert r.code == 1 and "no channel @nobody" in r.err
    r = vts("playlist", "https://www.youtube.com/watch?v=4_aOIA-vyBo"
            "&list=PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs")
    assert r.code == 0 and len(r.out.splitlines()) == 77
    r = vts("feed", "--no-shorts", "UCsXVk37bltHxD1rDPwtNM8Q")
    assert r.code == 0 and len(r.out.splitlines()) == 15


def test_library(vts, tmp_path):
    r = vts("fav", "add", "-g", "Science", "@kurzgesagt")
    assert r.code == 0 and r.out == "added Kurzgesagt – In a Nutshell\n"
    r = vts("fav")
    assert r.out.startswith("UCsXVk37bltHxD1rDPwtNM8Q\tKurzgesagt")
    r = vts("fav", "set", "@kurzgesagt", "notify=no", "shorts=no")
    assert r.code == 0
    f = json.loads(vts("fav", "--json").out)[0]
    assert (f["notify"], f["shorts"], f["group"]) == (False, False,
                                                      "Science")
    csv = tmp_path / "subs.csv"
    csv.write_text("Channel Id,Channel Url,Channel Title\n"
                   "UCXuqSBlHAE6Xw-yeJA0Tunw,http://x,Linus Tech Tips\n")
    r = vts("fav", "import", str(csv))
    assert r.out == "1 channel added\n"
    assert "<opml" in vts("fav", "export").out
    assert vts("fav", "remove", "@kurzgesagt").code == 0
    # Watch later and the playlists
    r = vts("later", "add", "mfv0V1SxbNA")
    assert r.code == 0, r
    r = vts("later")
    assert r.out.startswith("video\tmfv0V1SxbNA\tBuilding the PERFECT")
    assert vts("list", "create", "Music").code == 0
    assert vts("list").out == "Watch later\t1\nMusic\t0\n"
    assert vts("list", "delete", "Watch later").code == 1
    assert vts("history").out == ""


def test_check(vts, youtube, env):
    vts("fav", "add", "@kurzgesagt")
    r = vts("check", "-n")
    assert r.code == 0 and "first time" in r.err, r
    youtube.get("/set-feed?id=UCsXVk37bltHxD1rDPwtNM8Q"
                "&file=feed-UCsXVk37bltHxD1rDPwtNM8Q-new.xml")
    try:
        r = vts("check", "-n", "--json")
        got = [(i["kind"], i["id"]) for i in json.loads(r.out)]
        assert got == [("video", "NEWvideo001"), ("short", "NEWshort001")]
    finally:
        youtube.get("/set-feed?id=UCsXVk37bltHxD1rDPwtNM8Q"
                    "&file=feed-UCsXVk37bltHxD1rDPwtNM8Q.xml")


def test_check_live(vts, env, monkeypatch):
    # favourites on the three sites: some live (Lofi Girl twice, and more
    # it doesn't show; ComeBackTV; effort김정우), some not
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("UCSJ4gkVC6NrvII8umztf0Ow", "Lofi Girl", "@LofiGirl")
        lib.fav_add("UCsXVk37bltHxD1rDPwtNM8Q", "Kurzgesagt", "@kurzgesagt")
        lib.fav_add("twitch:esl_sc2", "ESL_SC2", "esl_sc2")
        lib.fav_add("twitch:comebacktv", "ComeBackTV", "comebacktv")
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
    r = vts("check", "-n")
    assert r.code == 0, r
    lines = [ln.split("\t") for ln in r.out.splitlines()]
    live = [ln[:2] + ln[3:5] for ln in lines if ln[4] == "LIVE"]
    assert live == [
        ["video", "4t4AQ15yj1M", "Lofi Girl", "LIVE"],
        ["video", "0sfDth4lMLc", "Lofi Girl", "LIVE"],
        ["video", "twitch:live:comebacktv", "ComeBackTV", "LIVE"],
        ["video", "soop:live:momo130", "effort김정우", "LIVE"]], r.out
    # not for a timer, nor as JSON, nor when asked not to
    assert vts("check", "-n", "-q").out == ""
    r = vts("check", "-n", "--no-live")
    assert "LIVE" not in r.out, r


def test_search_dropped_filters(vts):
    # what YouTube no longer offers: said, with what instead
    r = vts("search", "-s", "date", "x")
    assert r.code == 2 and "YouTube no longer offers it" in r.err and \
        "--date today" in r.err, r
    r = vts("search", "-d", "hour", "x")
    assert r.code == 2 and "the last hour is gone" in r.err, r
    r = vts("search", "-s", "nope", "x")
    assert r.code == 2 and "expected relevance, popularity" in r.err, r


def test_check_ytmusic(vts, env, monkeypatch):
    # a favourite YouTube Music artist: the songs of its newest releases
    # noted the first time, then one not seen before is new
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("ytmusic:UCRr1xG_2WIDs18a6cIiCxeA", "Daft Punk", None)
    r = vts("check", "-n", "--no-live")
    assert r.code == 0 and r.out == "" and "for the first time" in r.err, r
    with Library() as lib:
        newest = lib.seen_recent(0, "ytmusic").items
        assert len(newest) == 4 and newest[0]["id"] == \
            "ytmusic:track:h5EofwRzit0"
        lib._run("DELETE FROM seen WHERE video_id = ?", (newest[0]["id"],))
    r = vts("check", "-n", "--no-live")
    assert r.code == 0, r
    lines = [ln.split("\t") for ln in r.out.splitlines()]
    assert [ln[:2] for ln in lines] == [["video", newest[0]["id"]]], r.out
    # its CSV, as any site's
    r = vts("fav", "export", "--site", "ytmusic")
    assert "ytmusic:UCRr1xG_2WIDs18a6cIiCxeA,https://music.youtube.com/" \
        "channel/UCRr1xG_2WIDs18a6cIiCxeA,Daft Punk" in r.out, r


@pytest.mark.skipif(os.name == "nt", reason="a pty")
def test_check_by_hand(vts, env, monkeypatch, tmp_path):
    # by hand: printed by site and kind, under headings, and never
    # notified; the timer (-q) notifies
    import pty
    import select
    import subprocess
    import sys
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
        lib.fav_add("twitch:comebacktv", "ComeBackTV", "comebacktv")
    notifier = tmp_path / "notify-send"
    log = tmp_path / "notes.log"
    notifier.write_text(f"#!/bin/sh\necho \"$@\" >> {log}\n")
    notifier.chmod(0o755)
    assert vts("config", "set", "notifier", str(notifier)).code == 0
    assert vts("check", "--no-live").code == 0  # noted, the first time
    with Library() as lib:
        newest = lib.seen_recent(0, "soop").items[0]
        lib._run("DELETE FROM seen WHERE video_id = ?", (newest["id"],))
    # on a terminal (a pty), with its width
    main, sub = pty.openpty()
    e = dict(os.environ, COLUMNS="90", LINES="40")
    p = subprocess.Popen([sys.executable, "-m", "vts", "check"],
                         stdin=sub, stdout=sub, stderr=subprocess.DEVNULL,
                         env=e)
    os.close(sub)
    got = b""
    while True:
        r, _, _ = select.select([main], [], [], 30)
        if not r:
            break
        try:
            chunk = os.read(main, 65536)
        except OSError:
            break
        if not chunk:
            break
        got += chunk
    p.wait(30)
    os.close(main)
    text = got.decode().replace("\r\n", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    assert "\u2500\u2500 SOOP " in text and "\u2500\u2500 Twitch " in text, text
    assert text.index("\u2500\u2500 Twitch ") < text.index("\u2500\u2500 SOOP ")
    assert "  New past broadcasts (1)" in lines, text
    assert "  Live now (1)" in lines, text
    assert "    " + newest["title"][:20] in text
    assert lines[-2] == "In all: 1 new, 2 live now.", lines[-3:]
    # never notified by hand
    assert not log.exists()


def test_check_replays(vts, env, monkeypatch, tmp_path):
    # new_replays (soop by default): the past broadcasts of a favourite
    # noted the first time, then one not seen before is new, notified
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
    r = vts("check", "-n", "--no-live")
    assert r.code == 0 and r.out == "" and "for the first time" in r.err, r
    with Library() as lib:
        seen = lib.seen_recent(0, "soop").items
        assert len(seen) == 3 and seen[0]["id"].startswith("soop:vod:")
        assert all(it["duration"] and it["date"] for it in seen)
        # newest first
        assert [it["date"] for it in seen] == sorted(
            (it["date"] for it in seen), reverse=True)
        lib._run("DELETE FROM seen WHERE video_id = ?", (seen[0]["id"],))
    r = vts("check", "-n", "--no-live")
    lines = [ln.split("\t") for ln in r.out.splitlines()]
    assert [ln[:2] for ln in lines] == [["video", seen[0]["id"]]], r.out
    # turned off: not asked
    conf = tmp_path / "off.conf"
    conf.write_text("new_replays =\n")
    with Library() as lib:
        lib._run("DELETE FROM seen WHERE video_id = ?", (seen[0]["id"],))
    r = vts("-c", str(conf), "check", "-n", "--no-live")
    assert r.code == 0 and r.out == "", r


@pytest.mark.skipif(os.name == "nt", reason="the fake mpv's socket")
def test_sponsorblock(vts, env, tmp_path, youtube):
    # sponsorblock: the sponsor of dQw4w9WgXcQ (20 s to 50 s) skipped
    # while it plays, once; the intro isn't asked for; downloads leave it
    # out
    import json
    log = tmp_path / "mpv.log"
    conf = tmp_path / "sb.conf"
    conf.write_text(f"player = {FAKE_MPV}\ndownloader = {FAKE_MPV}\n"
                    "sponsorblock = yes\n")
    e = dict(FAKE_LOG=str(log), FAKE_PLAN="[[100, 212]]")
    r = vts("-c", str(conf), "play", "-n", "dQw4w9WgXcQ", extra=e)
    assert r.code == 0, r
    entries = [json.loads(x) for x in log.read_text().splitlines()]
    seeks = [x["command"] for x in entries if "command" in x and
             x["command"][0] == "seek"]
    assert seeks == [["seek", "50.00", "absolute"]], entries
    assert "Skipped the sponsor (30 s)" in r.err, r
    asked = json.loads(youtube.get("/sponsor-asked"))
    # only the hash's prefix, and the kinds asked for
    assert asked and all(a.startswith("/api/skipSegments/5f6b?") and
                         "dQw4w9WgXcQ" not in a for a in asked), asked
    assert "intro" not in asked[-1] and "sponsor" in asked[-1]
    r = vts("-c", str(conf), "download", "-d", str(tmp_path),
            "dQw4w9WgXcQ", extra=e)
    argv = [x["argv"] for x in map(json.loads, log.read_text().splitlines())
            if "argv" in x][-1]
    i = argv.index("--sponsorblock-remove")
    assert argv[i + 1] == "sponsor,selfpromo,interaction", argv
    # off (the default): nothing asked, nothing skipped
    before = len(json.loads(youtube.get("/sponsor-asked")))
    conf.write_text(f"player = {FAKE_MPV}\ndownloader = {FAKE_MPV}\n")
    log.unlink()
    vts("-c", str(conf), "play", "-n", "dQw4w9WgXcQ", extra=e)
    assert len(json.loads(youtube.get("/sponsor-asked"))) == before
    assert '"seek"' not in log.read_text()


def test_check_soundcloud(vts, env, monkeypatch):
    # a favourite artist: its newest tracks noted the first time, then a
    # track not seen before is new (printed, notified)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("soundcloud:2976616", "Flume", "flume")
    r = vts("check", "-n", "--no-live")
    assert r.code == 0 and r.out == "" and "for the first time" in r.err, r
    with Library() as lib:
        newest = lib.seen_recent(0, "soundcloud").items
        assert len(newest) == 3 and lib.seen_recent(0).items == []
        lib._run("DELETE FROM seen WHERE video_id = ?", (newest[0]["id"],))
    r = vts("check", "-n", "--no-live")
    assert r.code == 0, r
    lines = [ln.split("\t") for ln in r.out.splitlines()]
    assert [ln[:2] for ln in lines] == [["video", newest[0]["id"]]], r.out
    assert lines[0][3] == "Flume"
    # played from the command line, as notifications' Play button does
    r = vts("play", "--help")
    assert r.code == 0


def test_fav_export_import_sites(vts, env, monkeypatch, tmp_path):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("twitch:esl_sc2", "ESL_SC2", "esl_sc2")
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
        lib.fav_add("soundcloud:2976616", "Flume", "flume")
    r = vts("fav", "export", "--site", "twitch")
    assert r.code == 0 and r.out == (
        "Channel Id,Channel Url,Channel Title\n"
        "twitch:esl_sc2,https://www.twitch.tv/esl_sc2,ESL_SC2\n"), r
    every = vts("fav", "export", "--csv", "--site", "all")
    assert every.code == 0 and every.out.count("\n") == 4, every
    assert "soundcloud:2976616,https://w.soundcloud.com/player/" in every.out
    assert vts("fav", "export", "--site", "nope").code == 2
    # read back elsewhere: the same favourites
    path = tmp_path / "all.csv"
    path.write_text(every.out, encoding="utf-8")
    with Library() as lib:
        for f in lib.favs(None):
            lib.fav_remove(f.id)
    r = vts("fav", "import", str(path))
    assert r.code == 0 and r.out == "3 channels added\n", r
    with Library() as lib:
        assert sorted(f.id for f in lib.favs(None)) == [
            "soop:momo130", "soundcloud:2976616", "twitch:esl_sc2"]
        assert lib.fav("soop:momo130").name == "effort김정우"


@pytest.mark.skipif(os.name == "nt", reason="a notifier of shell")
def test_live_notifications(vts, env, monkeypatch, tmp_path):
    # live_notify: a notification when a favourite goes live, once a stream
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    told = tmp_path / "told.txt"
    notifier = tmp_path / "notify-send"
    notifier.write_text("#!/bin/sh\n[ \"$1\" = --version ] && exit 0\n"
                        f"printf '%s|' \"$@\" >> {told}\n"
                        f"echo >> {told}\n")
    notifier.chmod(0o755)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("twitch:comebacktv", "ComeBackTV", "comebacktv")
        lib.fav_add("twitch:esl_sc2", "ESL_SC2", "esl_sc2")
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
        lib.fav_set("soop:momo130", "notify", "no")
    assert vts("config", "set", "notifier", str(notifier)).code == 0
    # off by default: nothing told
    assert vts("check", "-q").code == 0
    assert not told.exists()
    assert vts("config", "set", "live_notify", "twitch,soop").code == 0
    assert vts("check", "-q").code == 0
    lines = told.read_text().splitlines()
    # ComeBackTV is live; ESL_SC2 isn't; effort김정우 is, but not notified
    assert len(lines) == 1 and "|ComeBackTV is live|" in lines[0], \
        lines
    # the same stream: told once
    assert vts("check", "-q").code == 0
    assert len(told.read_text().splitlines()) == 1
    # over (forgotten), then on again: told again
    from vts import platform
    path = os.path.join(platform.data_dir(), "live-notified.json")
    with open(path, "w") as f:
        f.write("{}")
    assert vts("check", "-q").code == 0
    assert len(told.read_text().splitlines()) == 2


def test_search_as_handle(vts):
    # YouTube finds nothing for these words: they are a channel's handle
    r = vts("search", "kurzgesagt")
    assert r.code == 0 and r.out.startswith(
        "channel\tUCsXVk37bltHxD1rDPwtNM8Q\t"), r
    assert "@kurzgesagt" in r.out, r
    r = vts("search", "nothing at all")
    assert r.code == 0 and r.out == "", r


def test_update_rules(vts, env, youtube):
    import urllib.request
    from vts import rules
    builtin = json.loads(rules.builtin_text())
    rev = builtin["revision"]
    req = urllib.request.Request(youtube.url + "/rules.json", data=json.dumps(
        dict(builtin, revision=rev + 1)).encode(), method="POST")
    urllib.request.urlopen(req, timeout=10).read()
    r = vts("update", "--rules")
    assert r.code == 0 and r.out == (
        f"rules: revision {rev + 1} (was {rev})\ntwitch.json: up to date\n"
        "soop.json: up to date\nsoundcloud.json: up to date\n"
        "ytmusic.json: up to date\nradio.json: up to date\n"), r
    assert os.path.exists(os.path.join(cache_dir(env), "rules.json"))
    assert vts("--offline", "update").code == 1


def test_doctor(vts):
    r = vts("doctor", extra={"PATH": ""})
    assert r.out.startswith(f"vts {__version__}\n")
    assert "XX  player" in r.out and "ok  search" in r.out
    assert r.code == 1
