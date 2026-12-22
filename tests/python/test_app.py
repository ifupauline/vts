# SPDX-License-Identifier: Apache-2.0
"""
What the app does beyond the old checks: the Settings screen, the
recent searches, the playback keys, what was watched, the Downloads,
the buttons of notifications. On a pseudo terminal, read with pyte.
"""

import json
import os
import stat
import sys
import time

import pytest
from conftest import FAKE_MPV, ROOT, TESTS, WINDOWS

pytestmark = pytest.mark.skipif(WINDOWS, reason="needs a pseudo terminal")


@pytest.fixture
def app(tmp_path, env):
    pytest.importorskip("pyte")
    sys.path.insert(0, TESTS)
    import test_cli
    prog = tmp_path / "vts"
    prog.write_text(f"#!/bin/sh\nPYTHONPATH={ROOT} exec {sys.executable} "
                    "-m vts \"$@\"\n")
    prog.chmod(prog.stat().st_mode | stat.S_IXUSR)
    conf = tmp_path / "vts.conf"
    conf.write_text(f"player = {FAKE_MPV}\ndownloader = {FAKE_MPV}\n"
                    "thumbnails = no\nupdates = no\n")
    log = tmp_path / "fake.log"
    e = dict(env, FAKE_PLAN="[[30, 600]]", FAKE_WAIT="1", FAKE_LOG=str(log))
    started = []

    def start(cols=100, rows=30, prog=str(prog), **more):
        t = test_cli.Tui(prog, ["-c", str(conf)], dict(e, **more), cols,
                         rows)
        started.append(t)
        assert t.pump("Home", 10), t.text()
        return t
    start.conf = conf
    start.log = log
    yield start
    for t in started:
        t.close()


def commands(log):
    if not log.exists():
        return []
    with open(log) as f:
        return [e["command"] for e in map(json.loads, f) if "command" in e]


def down_to(t, about):
    """down the Settings to the one explained so"""
    for _ in range(60):
        if about in t.text():
            return
        os.write(t.fd, b"j")
        t.pump(None, 0.1)
    assert t.wait(lambda: about in t.text()), t.text()


def test_settings_screen(app):
    t = app()
    assert t.keys("4", "Saved in"), t.text()
    assert "› Settings" in t.line(0)
    # in sections: General first, then each site's
    assert t.wait(lambda: "player = " in t.text() and
                  "The program that plays videos" in t.text()), t.text()
    assert t.wait(lambda: any(t.line(y).strip() == "General"
                              for y in range(30))), t.text()
    # a list emptied: "nothing", not back to its default
    down_to(t, "looks for the new past broadcasts")
    assert t.keys("\r", "nothing for none"), t.text()
    for _ in range(len("twitch,soop")):
        t.keys("\x7f", None, 0.2)
    assert t.keys("nothing\r", "new_replays = nothing"), t.text()
    assert "(twitch,soop)" not in t.text(), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "new_replays =\n" in f.read()
    # quality: from a menu, written in the file
    down_to(t, "The highest quality videos play in")
    assert t.wait(lambda: any(t.line(y).strip() == "YouTube"
                              for y in range(30))), t.text()
    t.keys("\r", "best")
    assert t.keys("gj\r", "quality = 2160"), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "quality = 2160\n" in f.read()
    # back to the default with d
    t.keys("d", "quality = 1080 (the default)")
    with open(app.conf, encoding="utf-8") as f:
        assert "quality" not in f.read()
    # a Twitch setting, kept under its name
    down_to(t, "The quality Twitch's live streams play in")
    t.keys("\r", "1080")
    assert t.keys("jj\r", "twitch.quality = 720"), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "twitch.quality = 720\n" in f.read()
    # the check, as vts doctor does it
    t.keys("Gk\r", "Check")
    assert t.wait(lambda: "ok  search" in t.text(), 15), t.text()


def test_sites(app):
    t = app()
    assert " vts  YouTube  Twitch  SOOP  SoundCloud  YT Music  Radio  › Home" in \
        t.line(0), t.line(0)
    bar = t.screen.buffer[0]
    youtube_bg = bar[7].bg
    # YouTube stands out (reversed), the others don't
    assert bar[7].reverse and not bar[16].reverse, t.line(0)
    # where it was is kept: Library on YouTube
    t.keys("3", "Library")
    assert t.keys("b", "No Twitch favourites yet."), t.text()
    assert "› Home" in t.line(0)
    # Twitch's colours
    bar = t.screen.buffer[0]
    twitch_bg = bar[0].bg
    assert bar[16].reverse and twitch_bg != youtube_bg, (bar[0], youtube_bg)
    assert t.keys("b", "No SOOP favourites yet."), t.text()
    soop_bg = t.screen.buffer[0][0].bg
    assert soop_bg not in (youtube_bg, twitch_bg)
    # SoundCloud, in orange, YouTube Music, then YouTube again
    assert t.keys("b", "No SoundCloud artists yet."), t.text()
    sc_bg = t.screen.buffer[0][0].bg
    assert sc_bg not in (youtube_bg, twitch_bg, soop_bg)
    assert t.keys("b", "No YouTube Music artists yet."), t.text()
    ytm_bg = t.screen.buffer[0][0].bg
    assert ytm_bg not in (youtube_bg, twitch_bg, soop_bg, sc_bg)
    # the Radio, in green
    assert t.keys("b", "Countries"), t.text()
    assert t.screen.buffer[0][0].bg not in (youtube_bg, twitch_bg, soop_bg,
                                            sc_bg, ytm_bg)
    t.keys("b", None, 0.3)
    assert t.wait(lambda: "SOOP  SoundCloud  YT Music  Radio  › Library"
                  in t.line(0)), \
        t.line(0)
    assert t.screen.buffer[0][0].bg == youtube_bg


def test_alt_digits(app):
    # Alt+1, 2, 3: a site straight away (terminals send Esc then the digit)
    t = app()
    t.keys("3", "Library")
    assert t.keys("\x1b3", "No SOOP favourites yet."), t.text()
    assert t.keys("\x1b2", "No Twitch favourites yet."), t.text()
    t.keys("\x1b1", None, 0.3)
    assert t.wait(lambda: "SOOP  SoundCloud  YT Music  Radio  › Library"
                  in t.line(0)), \
        t.line(0)
    # Esc alone still goes back
    t.keys("2", "Favourites")
    t.keys("/", "Search")
    t.keys("\x1b", None, 0.3)
    # (in the search box, 3 would be typed)
    assert t.keys("3", "› Library"), t.text()
    assert t.keys("\x1b3", "No SOOP favourites yet."), t.text()


def test_site_favourites(app):
    # 2 on Twitch and SOOP: their favourite channels, as on YouTube
    t = app()
    t.keys("b", "No Twitch favourites yet.")
    t.keys("2", None, 0.2)
    assert t.wait(lambda: "› Favourites" in t.line(0) and "N adds" in
                  t.text()), t.text()
    # N adds one by its name, or by a link
    t.keys("N", "Add the Twitch channel")
    assert t.keys("esl_sc2\r", "ESL_SC2 is a favourite"), t.text()
    t.keys("N", "Add the Twitch channel")
    assert t.keys("https://www.twitch.tv/comebacktv\r",
                  "ComeBackTV is a favourite"), t.text()
    assert t.wait(lambda: "ComeBackTV" in t.text() and "ESL_SC2" in
                  t.text() and "Favourites" in t.line(1)), t.text()
    # the same again: said
    t.keys("N", "Add the Twitch channel")
    assert t.keys("esl_sc2\r", "ESL_SC2 is already a favourite"), t.text()
    # a group (on ComeBackTV, the first): it goes under it, last
    t.keys("g", "Group")
    t.keys("StarCraft\r", None, 0.3)
    assert t.wait(lambda: "StarCraft" in t.text() and
                  t.text().index("ESL_SC2") < t.text().index("ComeBackTV")), \
        t.text()
    # Enter: the channel's page
    t.keys("G\r", None, 0.5)
    assert t.wait(lambda: "comebacktv · 27,541 followers" in t.text()), \
        t.text()
    # - removes (after asking)
    t.keys("2", "› Favourites")
    t.keys("G-", "Remove")
    t.keys("j\r", None, 0.5)
    assert t.wait(lambda: "ComeBackTV" not in t.text()), t.text()
    assert "ESL_SC2" in t.text()
    # SOOP: a name that isn't exact shows what it finds
    t.keys("\x1b3", "No SOOP favourites yet.")
    t.keys("2", None, 0.2)
    assert t.wait(lambda: "› Favourites" in t.line(0) and "N adds" in
                  t.text()), t.text()
    t.keys("N", "Add the SOOP channel")
    assert t.keys("김정우\r", "f keeps one of these"), t.text()
    assert t.wait(lambda: "effort김정우" in t.line(1)), t.text()
    t.keys("2", None, 0.2)
    assert t.wait(lambda: "› Favourites" in t.line(0) and "N adds" in
                  t.text()), t.text()
    # by its id
    t.keys("N", "Add the SOOP channel")
    assert t.keys("momo130\r", "is a favourite"), t.text()
    assert t.wait(lambda: "effort김정우" in t.text() and "momo130" in
                  t.text()), t.text()


def test_dislikes(app):
    # asked while the page shows, when the setting says so
    t = app()
    t.keys("/")
    t.keys("https://www.youtube.com/watch?v=dQw4w9WgXcQ\r", None, 0.5)
    assert t.wait(lambda: "Never Gonna" in t.text()), t.text()
    t.pump(None, 1.5)
    assert "dislikes" not in t.text()
    t.keys("q", None, 0.5)
    with open(app.conf, "a") as f:
        f.write("dislikes = yes\n")
    t = app()
    t.keys("/")
    t.keys("https://www.youtube.com/watch?v=dQw4w9WgXcQ\r", None, 0.5)
    assert t.wait(lambda: " likes · 412K dislikes" in t.text()), t.text()


def test_categories(app):
    t = app()
    t.keys("b", "No Twitch favourites yet.")
    # / finds categories (the most watched first) and channels
    t.keys("/", "Find a Twitch channel")
    assert t.keys("starcraft\r", "Find: starcraft"), t.text()
    assert t.wait(lambda: "Categories" in t.text() and "Channels" in
                  t.text()), t.text()
    # f keeps StarCraft (the 2nd) on Home, in the settings
    t.keys("j", None, 0.2)
    assert t.keys("f", "StarCraft is on Twitch's Home"), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "twitch.categories = 11989 StarCraft\n" in f.read()
    t.keys("1", None, 0.3)
    assert t.wait(lambda: "Categories" in t.text() and "StarCraft" in
                  t.text()), t.text()
    # its most watched streams under the favourites (category_streams)
    assert t.wait(lambda: "Top in StarCraft" in t.text(), 10), t.text()
    text = t.text()
    assert text.index("Top in StarCraft") < text.index("Categories")
    for _ in range(12):
        if "▌StarCraft" in t.text():
            break
        t.keys("j", None, 0.1)
    # Enter: its live streams, more as the list goes down
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "live now, the most watched first · on Home" in
                  t.text() and "dewalttv" in t.text()), t.text()
    t.keys("G", None, 0.5)
    assert t.wait(lambda: "plokch" in t.text().lower()), t.text()
    # Twitch's languages
    t.keys("q", None, 0.5)
    with open(app.conf, "a") as f:
        f.write("twitch.languages = en\n")
    t = app()
    t.keys("b", None, 0.3)
    assert t.wait(lambda: "Categories" in t.text()), t.text()
    for _ in range(12):
        if "▌StarCraft" in t.text():
            break
        t.keys("j", None, 0.1)
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "· in en ·" in t.text() and "Jumperer" in
                  t.text() and "dewalttv" not in t.text()), t.text()
    # - on Home takes it off (after asking)
    t.keys("1", None, 0.3)
    assert t.wait(lambda: "› Home" in t.line(0)), t.text()
    for _ in range(12):
        if "▌StarCraft" in t.text():
            break
        t.keys("j", None, 0.1)
    t.keys("-", "Take StarCraft off")
    t.keys("j\r", None, 0.5)
    assert t.wait(lambda: "StarCraft" not in t.text()), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "twitch.categories" not in f.read()
    # SOOP: the same, F on the list keeps it
    t.keys("b", "No SOOP favourites yet.")
    t.keys("/", "Find a SOOP channel")
    assert t.keys("스타\r", "Find: 스타"), t.text()
    assert t.wait(lambda: "스타크래프트" in t.text()), t.text()
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "F keeps it on Home" in t.text()), t.text()
    assert t.keys("F", "is on SOOP's Home"), t.text()
    with open(app.conf, encoding="utf-8") as f:
        assert "soop.categories = 00040001 스타크래프트\n" in f.read()


def test_start_site(app):
    with open(app.conf, "a") as f:
        f.write("start_site = last\n")
    t = app()
    t.keys("bb", "No SOOP favourites yet.")
    t.keys("q", None, 0.5)
    t = app()
    assert t.wait(lambda: "No SOOP favourites yet." in t.text()), t.text()
    with open(app.conf, "a") as f:
        f.write("start_site = twitch\n")
    t = app()
    assert t.wait(lambda: "No Twitch favourites yet." in t.text()), t.text()


def streamlink_runs(log):
    if not log.exists():
        return []
    with open(log) as f:
        return [e["streamlink"] for e in map(json.loads, f)
                if "streamlink" in e]


def test_twitch(app, tmp_path):
    t = app()
    t.keys("b", "No Twitch favourites yet.")
    # finding a channel by its name: the one named so first, live
    t.keys("/", "Find a Twitch channel")
    assert t.keys("esl_sc2\r", "Find: esl_sc2"), t.text()
    assert t.wait(lambda: t.line(1).startswith("▌ LIVE  ESL_SC2") and
                  "StarCraft II" in t.line(2) and "watching" in t.line(2)), \
        t.text()
    assert t.keys("f", "ESL_SC2 is a favourite, on Twitch's Home"), t.text()
    # a link opens its channel, from any site
    t.keys("b", "No SOOP favourites yet.")
    t.keys("/")
    t.keys("https://www.twitch.tv/comebacktv\r", None, 0.5)
    assert t.wait(lambda: "comebacktv · 27,541 followers" in t.text()), \
        t.text()
    assert "Twitch" in t.line(0) and "ComeBackTV" in t.line(0), t.line(0)
    t.keys("f", "ComeBackTV is a favourite")
    # Home: live ones first, the others greyed
    t.keys("1", "Live now")
    assert t.wait(lambda: "Offline" in t.text() and "619 watching" in
                  t.text() and "· offline, last live " in t.text()), \
        t.text()
    lines = t.text().split("\n")
    live = next(i for i, ln in enumerate(lines) if "Live now" in ln)
    off = next(i for i, ln in enumerate(lines) if ln.strip() == "Offline")
    # how many watch: on the right of its title
    assert "LIVE" in lines[live + 1] and "619 watching" in lines[live + 1]
    assert "ESL_SC2" in lines[off + 1] and "offline" in lines[off + 2]
    assert t.screen.buffer[off + 1][3].fg != t.screen.buffer[live + 1][9].fg \
        or not t.screen.buffer[off + 1][3].bold
    # p plays it through Streamlink, in twitch.quality (best)
    t.keys("p", "Playing live, best")
    assert t.wait(lambda: streamlink_runs(app.log)), t.text()
    run = streamlink_runs(app.log)[-1]
    assert run[-2:] == ["https://www.twitch.tv/comebacktv", "best"], run
    # what plays: its line at the bottom
    assert t.wait(lambda: "LIVE 0:" in t.screen.display[-2]), \
        t.screen.display[-2]
    t.keys("x", "Stopped")
    # Q: another quality
    t.keys("Q", "Play in which quality?")
    t.keys("jj\r", "Playing live, 720p")
    assert t.wait(lambda: streamlink_runs(app.log)[-1][-1].startswith(
        "720p60,720p,720p30,480p60")), streamlink_runs(app.log)[-1]
    t.keys("x", "Stopped")
    # d records it
    t.keys("d", "Record in which quality?")
    t.keys("\r", "Recording")
    assert t.wait(lambda: "● rec" in t.line(0)), t.line(0)
    assert t.wait(lambda: "--output" in streamlink_runs(app.log)[-1])
    assert streamlink_runs(app.log)[-1][-2] == \
        "https://www.twitch.tv/comebacktv"
    # X stops it, from any screen, after asking; what it recorded stays
    t.keys("3", "Library")
    assert t.keys("X", "Stop the recording of [FR] Kung Fu Cup"), t.text()
    assert t.keys("j\r", "✓ Recorded: [FR] Kung Fu Cup"), t.text()
    assert t.wait(lambda: "● rec" not in t.line(0)), t.line(0)
    rec = list(tmp_path.rglob("*ComeBackTV*.ts"))
    assert rec and rec[0].stat().st_size > 0, rec
    t.keys("X", "Nothing is downloading or recording")
    # two: which one, or all of them; a click on the top bar too
    t.keys("1", None, 0.3)
    for _ in range(2):
        t.keys("d", "Record in which quality?")
        t.keys("\r", "Recording")
    assert t.wait(lambda: "● rec" in t.line(0) and "+1" in t.line(0)), \
        t.line(0)
    # while they go on, X is first in the keys at the bottom
    assert t.wait(lambda: t.screen.display[-1].startswith(
        " X  stop recording  "), 8), t.screen.display[-1]
    os.write(t.fd, b"\x1b[<0;96;1M\x1b[<0;96;1m")
    assert t.pump("Stop which one?"), t.text()
    assert t.wait(lambda: "All of them" in t.text()), t.text()
    t.keys("G\r", None, 0.3)
    assert t.wait(lambda: "● rec" not in t.line(0), 10), t.line(0)
    # - removes a favourite (after asking)
    t.keys("G-", "Remove ESL_SC2 from favourites?")
    assert t.keys("j\r", "Removed ESL_SC2"), t.text()
    assert t.wait(lambda: "Offline" not in t.text()), t.text()


def test_live_now(app, env, monkeypatch):
    # L: who of the favourites is live, on every site, by site
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("UCSJ4gkVC6NrvII8umztf0Ow", "Lofi Girl", "@LofiGirl")
        lib.fav_add("twitch:esl_sc2", "ESL_SC2", "esl_sc2")
        lib.fav_add("twitch:comebacktv", "ComeBackTV", "comebacktv")
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
    t = app()
    t.keys("L", None, 0.3)
    assert t.wait(lambda: "Your favourites live now, on YouTube, Twitch, "
                  "SOOP" in t.text() and "effort김정우" in t.text()), t.text()
    text = t.text()
    lines = text.split("\n")
    heads = [ln.strip() for ln in lines if ln.strip() in
             ("YouTube", "Twitch", "SOOP")]
    assert heads == ["YouTube", "Twitch", "SOOP"], text
    assert "ComeBackTV" in text and "ESL_SC2" not in text
    assert text.index("Lofi Girl") < text.index("ComeBackTV") < \
        text.index("effort김정우")
    # Enter plays, here YouTube's too
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    t.keys("x", "Stopped")
    # only some sites: the setting
    t.keys("4", "Settings")
    down_to(t, "The sites L (Live now)")
    t.keys("\r", "live_sites")
    t.keys("\x15twitch\r", None, 0.3)
    t.keys("L", None, 0.3)
    assert t.wait(lambda: "live now, on Twitch" in t.text() and
                  "ComeBackTV" in t.text()), t.text()
    assert "Lofi Girl" not in t.text() and "effort" not in t.text()


def test_soop_new_replays(app, env, monkeypatch):
    # SOOP's Home: the new past broadcasts of the favourites, with their
    # length (new_replays), under who is live
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("soop:momo130", "effort김정우", "momo130")
    t = app()
    t.keys("\x1b3", None, 0.3)
    assert t.wait(lambda: "New past broadcasts" in t.text() and
                  any("7:26:55" in ln and "프로리그" in ln
                      for ln in t.text().splitlines()), 10), t.text()
    text = t.text()
    assert text.index("Live now") < text.index("New past broadcasts")


def test_twitch_new_replays(app, env, monkeypatch):
    # Twitch's Home too (new_replays = twitch,soop by default): the new
    # past broadcasts of the favourites, not one still being recorded
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    with Library() as lib:
        lib.fav_add("twitch:esl_sc2", "ESL_SC2", "esl_sc2")
    t = app()
    t.keys("\x1b2", None, 0.3)
    assert t.wait(lambda: "New past broadcasts" in t.text() and
                  any("47:59:57" in ln and "Serral vs. Nice" in ln
                      for ln in t.text().splitlines()), 10), t.text()
    assert "ByuN vs. Dark" not in t.text()
    text = t.text()
    assert text.index("Live now") < text.index("New past broadcasts")


def test_soop(app):
    t = app()
    t.keys("bb", "No SOOP favourites yet.")
    t.keys("/", "Find a SOOP channel")
    assert t.keys("김정우\r", "Find: 김정우"), t.text()
    assert t.wait(lambda: "effort김정우" in t.line(1)), t.text()
    # its page: the live stream, then its past broadcasts
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "momo130 · 121,652 fans" in t.text() and
                  "Past broadcasts (824)" in t.text(), 10), t.text()
    assert "Live now" in t.text() and "LIVE" in t.text()
    assert t.keys("f", "effort김정우 is a favourite, on SOOP's Home")
    # down to the end: the next page comes
    assert t.text().count(" views · ") == 3, t.text()
    t.keys("G", None, 0.5)
    assert t.wait(lambda: t.text().count(" views · ") == 6), t.text()
    # a past broadcast plays with yt-dlp, from SOOP's page, in
    # soop.vod_quality (best)
    t.keys("gjj\r", "Playing")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert run[-1].startswith("https://vod.sooplive.com/player/"), run
    assert "--ytdl-format=bestvideo+bestaudio/best" in run, run
    t.keys("x", "Stopped")
    # stopped in the middle: on SOOP's Home
    t.keys("1", "Continue watching")
    assert t.wait(lambda: "stopped at 0:30" in t.text()), t.text()
    # a stream that needs an account says so
    t.keys("/")
    t.keys("https://play.sooplive.co.kr/lockedbj\r", "Locked")
    assert t.wait(lambda: "19+" in t.text()), t.text()
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "needs a SOOP account" in t.text()), t.text()


def test_site_channel_tabs(app):
    with open(app.conf, "a") as f:
        f.write("twitch.vod_quality = 480\n")
    t = app()
    t.keys("b", "No Twitch favourites yet.")
    t.keys("/", "Find a Twitch channel")
    assert t.keys("esl_sc2\r", "Find: esl_sc2"), t.text()
    t.keys("\r", None, 0.3)
    # its live stream, then its past broadcasts; Tab: highlights, clips
    assert t.wait(lambda: "Past broadcasts  Highlights  Clips" in t.text()
                  and "Past broadcasts (" in t.text()), t.text()
    t.keys("\t", None, 0.3)
    assert t.wait(lambda: "Highlights (" in t.text()), t.text()
    t.keys("\t", None, 0.3)
    assert t.wait(lambda: "views · " in t.text() and "0:" in t.text()), \
        t.text()
    # / looks in the tab's titles (Twitch searches nothing)
    t.keys("[[", None, 0.3)
    t.keys("/", "Search its videos' titles")
    t.keys("rerun\r", None, 0.3)
    assert t.wait(lambda: "Found for rerun" in t.text()), t.text()
    # R: the live stream from its start, the broadcast Twitch records
    t.keys("g", None, 0.2)
    t.keys("R", "Playing from its start")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert "--demuxer-lavf-o-append=live_start_index=0" in run, run
    assert run[-1] == "https://www.twitch.tv/videos/2941041005", run
    t.keys("x", "Stopped")
    # a past broadcast: in twitch.vod_quality, not the live streams'
    t.keys("j\r", "Playing")
    assert t.wait(lambda: len(mpv_runs(app.log)) == 2), t.text()
    run = mpv_runs(app.log)[-1]
    assert any(a.startswith("https://www.twitch.tv/videos/")
               for a in run), run
    assert "--ytdl-format=bestvideo[height<=?480]+bestaudio/" \
        "best[height<=?480]/best" in run, run
    t.keys("x", "Stopped")
    # SOOP: past broadcasts, highlights, Catch, all, posts
    t.keys("\x1b3", "No SOOP favourites yet.")
    t.keys("/", "Find a SOOP channel")
    assert t.keys("김정우\r", "Find: 김정우"), t.text()
    # its videos with the words in their title, after the channels
    assert t.wait(lambda: "Videos" in t.text()), t.text()
    t.keys("g\r", None, 0.3)
    assert t.wait(lambda: "Past broadcasts  Highlights  Catch  All videos  "
                  "Posts" in t.text() and "Past broadcasts (824)" in
                  t.text(), 10), t.text()
    t.keys("\t", None, 0.3)
    assert t.wait(lambda: "No highlights." in t.text()), t.text()
    t.keys("\t", None, 0.3)
    assert t.wait(lambda: "Catch (47)" in t.text() and "catch" in t.text()), \
        t.text()
    t.keys("\t\t", None, 0.5)
    assert t.wait(lambda: "Posts (579)" in t.text() and "likes" in
                  t.text()), t.text()
    # / : its videos with these words in their title
    t.keys("/", "Search the channel's videos")
    t.keys("김지성\r", None, 0.3)
    assert t.wait(lambda: "Found for 김지성" in t.text() and "김지성" in
                  t.text()), t.text()


def test_empty_tabs(app):
    """a channel's tab with nothing in it says so"""
    t = app()
    t.keys("\x1b4", "No SoundCloud artists yet.")
    t.keys("/", "Find a SoundCloud artist")
    assert t.keys("flume\r", "Find: flume"), t.text()
    assert t.wait(lambda: "Flume Lyric" in t.text()), t.text()
    for _ in range(5):
        if "▌Flume Lyric" in t.text().replace("▌ ", "▌"):
            break
        t.keys("j", None, 0.2)
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "Nothing here." in t.text(), 10), t.text()
    t.keys("\t", None, 0.5)
    assert t.wait(lambda: "Nothing here." in t.text() and "Popular" in
                  t.text(), 10), t.text()


def test_soundcloud(app):
    t = app()
    # Alt+4: SoundCloud, in orange, its Home empty
    t.keys("\x1b4", "No SoundCloud artists yet.")
    assert "SoundCloud" in t.line(0), t.line(0)
    # / finds artists, tracks, playlists and albums
    t.keys("/", "Find a SoundCloud artist")
    assert t.keys("flume\r", "Find: flume"), t.text()
    assert t.wait(lambda: "Artists" in t.text() and "Tracks" in t.text()
                  and "followers" in t.text()), t.text()
    # its page: its tabs, its tracks; f keeps it
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "Tracks  Popular  Albums  Playlists  Reposts  "
                  "Likes" in t.text() and "Tracks" in t.text(), 10), t.text()
    assert "Not live" not in t.text()
    assert t.keys("f", "Flume is a favourite"), t.text()
    # a track of a label: protected, said, not played
    t.keys("j", None, 0.2)
    t.keys("p", "protected"), t.text()
    assert not mpv_runs(app.log)
    # Popular: p plays one, the sound only, through yt-dlp
    t.keys("\t", None, 0.5)
    assert t.wait(lambda: "Popular (" in t.text() or "Never Be Like You"
                  in t.text()), t.text()
    t.keys("gp", "Playing")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert any(a.startswith("https://api.soundcloud.com/tracks/")
               for a in run), run
    t.keys("x", "Stopped")
    # Q: its one quality in a menu, as on the other sites
    n = len(mpv_runs(app.log))
    t.keys("Q", "As SoundCloud has it (the only one listed)")
    t.keys("\x1b", None, 0.3)
    assert len(mpv_runs(app.log)) == n
    t.keys("Q", "As SoundCloud has it")
    t.keys("\r", "Playing")
    assert t.wait(lambda: len(mpv_runs(app.log)) > n), t.text()
    t.keys("V", "Go on in which quality?")
    t.keys("\r", "Already playing in it")
    t.keys("x", "Stopped")
    # Albums: Enter opens one, all its tracks
    t.keys("\t", None, 0.5)
    assert t.wait(lambda: "Albums (" in t.text() or "DUMB" in t.text()), \
        t.text()
    t.keys("g", None, 0.2)
    for _ in range(5):
        if "▌DUMB" in t.text().replace(" ", "") or "▌ DUMB" in t.text():
            break
        t.keys("j", None, 0.2)
    t.keys("\r", None, 0.5)
    assert t.wait(lambda: "album · Flume · 10 tracks" in t.text(), 10), \
        t.text()
    # its tracks: protected, so said and not played, nor downloaded
    t.keys("\r", "only SoundCloud's own player")
    t.keys("d", "only SoundCloud's own player")
    # d on a track of Popular: the sound, as SoundCloud has it or not
    t.keys("\x7f", None, 0.5)
    t.keys("[g", None, 0.5)
    t.keys("d", "As SoundCloud has it")
    t.keys("\x1b", None, 0.3)
    # Home: the newest tracks of the artists kept, with their length
    t.keys("1", None, 0.5)
    assert t.wait(lambda: "New from your artists" in t.text(), 10), t.text()
    import re
    # (one artist's: its name not said each time; the length on the right)
    assert any(re.search(r"\S\s+\d+:\d\d$", ln.rstrip())
               for ln in t.text().splitlines()[2:]), t.text()


def test_ytmusic(app):
    t = app()
    # Alt+5: YouTube Music, its Home empty
    t.keys("\x1b5", "No YouTube Music artists yet.")
    assert "YT Music" in t.line(0), t.line(0)
    # / finds artists, songs, albums and playlists
    t.keys("/", "Find a YouTube Music artist")
    assert t.keys("daft punk\r", "Find: daft punk"), t.text()
    assert t.wait(lambda: "Artists" in t.text() and "Songs" in t.text()
                  and "monthly audience" in t.text()), t.text()
    # its page: its tabs, its songs; f keeps it
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "Songs  Albums  Singles & EPs  Videos  Playlists"
                  in t.text() and "Get Lucky" in t.text(), 10), t.text()
    assert t.keys("f", "Daft Punk is a favourite"), t.text()
    # p plays a song: the sound only, from music.youtube.com
    t.keys("p", "Playing")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert "https://music.youtube.com/watch?v=5NV6Rdv1a3I" in run, run
    assert any("--no-video" in a or "bestaudio" in a for a in run), run
    # with mpv's window all the same (sound_window)
    assert "--force-window=immediate" in run, run
    # and the song's picture in it, kept in the cache
    covers = [x for x in run if x.startswith("--cover-art-files-append=")]
    assert len(covers) == 1 and os.path.getsize(covers[0].split("=", 1)[1])
    t.keys("x", "Stopped")
    # Y: its lyrics, a line an entry, where they come from
    t.keys("Y", None, 0.3)
    assert t.wait(lambda: "Second line, a little longer" in t.text() and
                  "Source: LyricFind" in t.text()), t.text()
    t.keys("q", None, 0.3)
    t.keys("jY", "has no lyrics for Instant Crush")
    t.keys("k", None, 0.2)
    # Albums: Enter opens one, all its songs
    t.keys("\t", None, 0.5)
    assert t.wait(lambda: "Random Access Memories" in t.text() and
                  "Discovery" in t.text()), t.text()
    t.keys("\r", None, 0.5)
    assert t.wait(lambda: "Album · Daft Punk · 3 songs · 2013" in t.text(),
                  10), t.text()
    # D: the whole album, as its playlist, in the sound or the video
    t.keys("D", "Download all of Random Access Memories")
    assert t.wait(lambda: "Sound only, MP3" in t.text() and "The video" in
                  t.text()), t.text()
    t.keys("\x1b", None, 0.3)
    # d on a song: the same menu
    t.keys("d", "Sound only, as YouTube has it")
    assert t.wait(lambda: "The video, as the quality setting says" in
                  t.text()), t.text()
    t.keys("\x1b", None, 0.3)
    # Home: the songs of the newest releases of the artists kept
    t.keys("1", None, 0.5)
    assert t.wait(lambda: "New from your artists" in t.text() and
                  "Get Lucky (Radio Edit)" in t.text(), 10), t.text()
    # left out of the top bar: the sites setting
    t.keys("4", "Settings")
    down_to(t, "The sites in the top bar")
    t.keys("\r", "sites")
    t.keys("\x15youtube,ytmusic\r", None, 0.3)
    assert t.wait(lambda: "sites = youtube,ytmusic" in t.text()), t.text()
    assert "Twitch" not in t.line(0) and "YT Music" in t.line(0), t.line(0)
    t.keys("\x1b2", "is left out")


def test_radio(app, tmp_path):
    t = app(cols=120, FAKE_METADATA=json.dumps({"icy-title": "Band - Song",
                                                "icy-name": "Test FM"}))
    # Alt+6: the Radio, its places to browse
    t.keys("\x1b6", "Countries")
    # (SomaFM's channels are found with /)
    assert t.wait(lambda: "Genres" in t.text()), t.text()
    assert "SomaFM" not in t.text(), t.text()
    # the genres, A to Z; o puts the biggest first
    t.keys("j\r", "A to Z (o: the biggest first)")
    assert t.wait(lambda: "▌70s" in t.text()), t.text()
    t.keys("o", "the biggest first (o: A to Z)")
    assert t.wait(lambda: "▌pop" in t.text() and "5,331 stations" in
                  t.text()), t.text()
    t.keys("\x1b", "Countries")
    # / finds stations, countries and cities
    t.keys("/", "Find a radio station")
    assert t.keys("franc\r", "Find: franc"), t.text()
    assert t.wait(lambda: "Countries and cities" in t.text() and
                  "3,056 stations" in t.text()), t.text()
    # a country: its most listened stations, its cities, its regions
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "Most listened" in t.text() and "RTL" in t.text(),
                  10), t.text()
    for _ in range(20):
        os.write(t.fd, b"j")
        t.pump(None, 0.05)
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "The stations of Paris, France" in t.text(), 10), \
        t.text()
    # Enter plays one: the address Radio Garden gives, asked now
    t.keys("\r", "Playing")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert "--ytdl=no" in run, run
    assert any(a.endswith("/radio/rg/ara/content/listen/fLPK38cR/"
                          "channel.mp3") for a in run), run
    assert any(a.startswith("--title=") and "Paris, France" in a
               for a in run), run
    # what it plays, in the top bar and above the list
    assert t.wait(lambda: "♪ Band - Song" in t.screen.display[-2], 10), \
        t.screen.display[-2]
    assert t.wait(lambda: "Now playing" in t.text()), t.text()
    # f: a favourite station
    t.keys("f", "is a favourite")
    # Q: its qualities (Radio Garden has one)
    t.pump(None, 0.5)
    if not t.keys("Q", "Play in which quality?", 15):
        # (a slow runner: once more)
        t.keys("Q", "Play in which quality?", 15)
    assert t.wait(lambda: "(the only one listed)" in t.text()), t.text()
    t.keys("\x1b", None, 0.3)
    # d: recorded, as broadcast (no quality is known: nothing else)
    t.keys("d", "as")
    assert t.wait(lambda: "As broadcast (as Radio Garden has it)" in t.text()
                  and "MP3," not in t.text()), t.text()
    t.keys("\r", "One file a song")
    t.keys("j\r", "Recording")
    t.keys("x", "Stopped")
    # Home: the favourite, and what was played
    t.keys("1", None, 0.5)
    assert t.wait(lambda: "Favourite stations" in t.text() and
                  "103 Radio" in t.text(), 10), t.text()
    # 2: the favourite stations, where they are; N adds one by its link
    t.keys("2", None, 0.3)
    assert t.wait(lambda: "103 Radio" in t.text() and "Paris, France" in
                  t.text()), t.text()
    t.keys("N", "Add the station")
    t.keys("https://radio.garden/listen/fip/YNeGA5ua\r",
           "FIP Radio is a favourite")
    assert t.wait(lambda: "FIP Radio" in t.text()), t.text()
    t.keys("j", None, 0.2)
    assert t.wait(lambda: any("▌" in t.line(y) and "FIP Radio" in t.line(y)
                              for y in range(30))), t.text()
    assert t.keys("-", "Remove FIP Radio"), t.text()
    assert t.keys("j\r", "Removed FIP Radio"), t.text()
    t.keys("1", None, 0.5)
    assert t.wait(lambda: "Favourite stations" in t.text()), t.text()
    # - : no longer a favourite, still played lately; - again forgets it
    t.keys("jjj", None, 0.3)
    t.keys("-", "is no longer a favourite")
    assert t.wait(lambda: "Played lately" in t.text() and "103 Radio" in
                  t.text()), t.text()
    t.keys("-", "forgotten")
    assert t.wait(lambda: "103 Radio" not in t.text()), t.text()
    # its colours: green, as in 256 colours
    assert t.screen.buffer[0][0].bg == "005f00", t.screen.buffer[0][0]
    # the recording: a file a song, in the downloads' folder
    got = {}

    def recorded():
        got.update({p.name: p for p in (tmp_path / "home").rglob("*.mp3")})
        return "003 Artist Three - Third.mp3" in got
    assert t.wait(recorded, 10), sorted(got)
    assert sorted(got) == ["001 Artist One - First Song.mp3",
                           "002 Artist Two - Second.mp3",
                           "003 Artist Three - Third.mp3"]
    assert got["001 Artist One - First Song.mp3"].parent.name.startswith(
        "103 Radio ")


def mpv_runs(log):
    if not log.exists():
        return []
    with open(log) as f:
        return [e["argv"] for e in map(json.loads, f) if "argv" in e]


def test_search_filters(app, youtube):
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Search: linus torvalds")
    # F: each filter with what it is set to
    t.keys("F", "Filter")
    assert t.wait(lambda: "Type: Any" in t.text() and "Prioritize: "
                  "Relevance" in t.text() and "Features: none" in t.text()), \
        t.text()
    # a feature on: ✓, sent as the website does
    t.keys("jjjj\r", "Enter turns one on or off")
    t.keys("\r", None, 0.5)
    assert t.wait(lambda: "Filters: live" in t.text()), t.text()
    assert youtube.last_request().get("params") == "EgJAAQ==", \
        youtube.last_request()
    t.keys("F", "Filter")
    assert t.wait(lambda: "Features: Live" in t.text()), t.text()
    t.keys("jjjj\r", "Enter turns one on or off")
    assert t.wait(lambda: "✓ Live" in t.text()), t.text()
    # and off again
    t.keys("\r", None, 0.5)
    assert t.wait(lambda: "Filters:" not in t.text()), t.text()
    assert "params" not in youtube.last_request()
    # Prioritize: popularity
    t.keys("F", "Filter")
    t.keys("jjj\r", "Prioritize")
    assert t.wait(lambda: "✓ Relevance" in t.text() and "Popularity" in
                  t.text()), t.text()
    t.keys("j\r", None, 0.5)
    assert t.wait(lambda: "Filters: by popularity" in t.text()), t.text()
    assert youtube.last_request().get("params") == "CAM="


def test_recent_searches(app):
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Search: linus torvalds")
    t.keys("1", "Home")
    t.pump(None, 0.3)
    t.keys("/", "Esc or Backspace")
    # nothing typed yet: the recent ones
    assert t.wait(lambda: "↺ linus torvalds" in t.text()), t.text()
    assert t.keys("\t\r", "Search: linus torvalds"), t.text()


def test_channel_posts(app, env):
    # Tab goes through a channel's tabs, posts and podcasts included
    t = app()
    t.keys("/")
    assert t.keys("@kurzgesagt\r", "Kurzgesagt", 10), t.text()
    assert t.wait(lambda: "Videos  Shorts  Live  Playlists  Podcasts  Posts"
                  in t.text()), t.text()
    # videos: title and details, the next video right under them
    def packed():
        lines = t.text().splitlines()
        first = [n for n, ln in enumerate(lines) if ln.startswith("▌")]
        return first and all(ln.strip() for ln in
                              lines[first[0] + 1:first[0] + 4])
    assert t.wait(packed), t.text()
    t.keys("[", None, 0.3)
    # posts: their text in full, likes and comments over it
    assert t.wait(lambda: "likes · " in t.text() and " comments" in
                  t.text()), t.text()
    t.keys("[", None, 0.3)
    assert t.wait(lambda: "This channel has no podcasts." in t.text()), \
        t.text()
    # the tabs Tab goes through: a setting
    t.keys("4", "Saved in")
    for _ in range(60):
        if "channel_tabs = " in t.text() and "▌channel_tabs" in t.text():
            break
        os.write(t.fd, b"j")
        t.pump(None, 0.1)
    assert t.wait(lambda: "posts (what it writes" in t.text()), t.text()
    t.keys("\r", "channel_tabs (a space")
    t.keys("\x15videos,posts\r", None, 0.5)
    assert t.wait(lambda: "channel_tabs = videos,posts" in t.text()), \
        t.text()
    t.keys("1/", None, 0.3)
    assert t.keys("@kurzgesagt\r", "Kurzgesagt", 10), t.text()
    assert t.wait(lambda: "Videos  Posts" in t.text() and "Shorts" not in
                  t.line(4)), t.text()


def test_search_links(app):
    # a @handle or a link opens what it names, not a search for its words
    t = app()
    t.keys("/")
    assert t.keys("@kurzgesagt\r", "Kurzgesagt", 10), t.text()
    assert "Search:" not in t.line(0), t.line(0)
    # (on a channel, / searches in it: from Home)
    t.keys("1", "Home")
    t.keys("/")
    t.keys("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42\r", None, 0.5)
    assert t.wait(lambda: "Never Gonna" in t.text()), t.text()
    t.keys("1", "Home")
    t.keys("/")
    t.keys("@nobodyhere\r", None, 0.5)
    assert t.wait(lambda: "no channel @nobodyhere" in t.text()), t.text()
    # words still search
    t.keys("/")
    assert t.keys("linus torvalds\r", "Search: linus torvalds"), t.text()


def test_search_as_handle(app):
    # nothing found for the words: the channel whose handle they are
    t = app()
    t.keys("/")
    assert t.keys("kurzgesagt\r", "Search: kurzgesagt"), t.text()
    assert t.wait(lambda: "@kurzgesagt" in t.text()), t.text()
    t.keys("1", "Home")
    t.keys("/")
    t.keys("nothing at all\r", "Search: nothing at all")
    assert t.wait(lambda: "Nothing found for nothing at all." in t.text()), \
        t.text()


def test_wide_letters_by_hand(app, tmp_path):
    # as on Windows: curses draws blanks, vts writes the letters into them
    prog = tmp_path / "vts-wide"
    prog.write_text(f"#!/bin/sh\nPYTHONPATH={ROOT} exec {sys.executable} -c "
                    "'import sys; import vts.tui.draw as D; "
                    "D.WIDE_BY_HAND = True; from vts.main import main; "
                    "sys.exit(main())' \"$@\"\n")
    prog.chmod(prog.stat().st_mode | stat.S_IXUSR)
    t = app(prog=str(prog))
    t.keys("/", "Search")
    t.keys("스타 채널 abc", None, 0.5)
    assert t.wait(lambda: t.line(29).startswith(
        "Search: 스타 채널 abc")), repr(t.line(29))
    # gone with the prompt, not left behind
    t.keys("\x1b", None, 0.5)
    assert t.wait(lambda: "스타" not in t.text()), t.text()


def test_live_badge(app):
    # live streams: a white on red LIVE before the title
    t = app()
    t.keys("/")
    t.keys("lofi radio\r", "Search: lofi radio")
    assert t.wait(lambda: "watching" in t.text()), t.text()
    rows = [y for y in range(30) if t.line(y).startswith(("▌ LIVE ",
                                                           "  LIVE "))]
    assert rows, t.text()
    cell = t.screen.buffer[rows[0]][2]
    assert (cell.data, cell.fg, cell.bg) == ("L", "white", "red"), cell
    # said once: not again in the second line
    assert not t.line(rows[0] + 1).lstrip().startswith("LIVE"), t.text()


def test_playback_keys(app):
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Building the PERFECT")
    assert t.keys("p", "0:30 / 10:00", 10), t.line(0)
    for k in ".,90m ":
        t.keys(k, timeout=0.3)
    t.keys("j", timeout=0.3)
    assert t.keys("A", "Added to what plays"), t.text()
    t.pump(None, 0.5)
    got = commands(app.log)
    for cmd in (["seek", "10", "relative"], ["seek", "-10", "relative"],
                ["add", "volume", "-5"], ["add", "volume", "5"],
                ["cycle", "mute"], ["cycle", "pause"]):
        assert cmd in got, got
    assert any(c[0] == "loadfile" and c[2] == "append" for c in got), got
    t.keys("x", "Stopped")
    # what was watched: marked in the lists, a bar of how far
    t.keys("g", None, 0.3)
    assert t.wait(lambda: "\u2501" in t.line(2) and
                  t.line(2).rstrip().endswith(" 0:30")), t.line(2)


def formats(log):
    """what each run of mpv was asked for: format and order"""
    with open(log) as f:
        return [" ".join(a for a in e["argv"]
                         if a.startswith(("--ytdl-format=",
                                          "--ytdl-raw-options-append=format")))
                for e in map(json.loads, f) if "argv" in e]


def test_sound_quality(app):
    # a plays the sound in the quality of the settings
    with open(app.conf, "a") as f:
        f.write("sound_quality = medium\n")
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Building the PERFECT")
    assert t.keys("a", "Sound only, medium quality"), t.text()
    t.keys("x", "Stopped")
    # Q: the sound only, then which sound quality
    t.keys("Q", "Play in which quality?")
    t.keys("G\r", "Sound quality?")
    # it starts on the setting (medium)
    assert t.keys("j\r", "Sound only, low quality"), t.text()
    t.keys("x", "Stopped")
    assert formats(app.log)[-2:] == [
        "--ytdl-format=bestaudio/best "
        "--ytdl-raw-options-append=format-sort=abr~128",
        "--ytdl-format=bestaudio/best "
        "--ytdl-raw-options-append=format-sort=abr~64"], formats(app.log)
    # Esc in the second menu plays nothing
    n = len(formats(app.log))
    t.keys("Q", "Play in which quality?")
    t.keys("G\r", "Sound quality?")
    t.keys("\x1b", None, 0.5)
    assert len(formats(app.log)) == n


def test_favourites_add_and_export(app, env):
    t = app()
    t.keys("2", "Favourites")
    t.keys("N", "Add the channel")
    assert t.keys("@kurzgesagt\r", "is a favourite"), t.text()
    assert t.wait(lambda: "Kurzgesagt" in t.text()), t.text()
    # into the Downloads folder by default
    t.keys("e", "Export to")
    assert t.keys("\r", "Favourites written to"), t.text()
    path = os.path.join(env["HOME"], "Downloads", "vts-favourites.opml")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "<opml" in text and "UCsXVk37bltHxD1rDPwtNM8Q" in text
    # as CSV when the name says so (Ctrl-U clears the line)
    csv = os.path.join(env["HOME"], "favs.csv")
    t.keys("e", "Export to")
    t.keys("\x15" + csv + "\r", None, 0.3)
    assert t.wait(lambda: os.path.exists(csv)), t.text()
    with open(csv, encoding="utf-8") as f:
        assert f.read().startswith("Channel Id,Channel Url,Channel Title\n")


def test_update_now(app, env):
    import urllib.request
    from vts import rules
    builtin = json.loads(rules.builtin_text())
    rev = builtin["revision"]
    urllib.request.urlopen(urllib.request.Request(
        env["VTS_BASE_URL"] + "/rules.json", method="POST",
        data=json.dumps(dict(builtin, revision=rev + 1)).encode()),
        timeout=10).read()
    t = app()
    t.keys("4", "Saved in")
    t.keys("G", "Update now")
    assert t.keys("\r", f"YouTube's pages: revision {rev + 1}", 20), t.text()
    assert "Updated yt-dlp to stable@2026.11.11" in t.text(), t.text()


def test_said_after_updating_itself(app, env):
    # what the helper did after the last quit: said at the next start, once
    data = os.path.join(env["LOCALAPPDATA"], "vts") if WINDOWS else \
        os.path.join(env["XDG_DATA_HOME"], "vts")
    os.makedirs(data, exist_ok=True)
    with open(os.path.join(data, "self-update.json"), "w") as f:
        json.dump({"sha": "abcdef0123456789abcdef0123456789abcdef01",
                   "vts": "ok", "streamlink": "ok"}, f)
    t = app()
    assert t.wait(lambda: "vts was updated (abcdef0)" in t.text()), t.text()
    assert not os.path.exists(os.path.join(data, "self-update.json"))


def test_downloads_screen(app):
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Building the PERFECT")
    t.keys("d", "Download")
    t.keys("\r", "Downloading")
    assert t.pump("✓ Downloaded:", 15), t.text()
    t.keys("3", "Library")
    assert t.pump("what you watched"), t.text()
    assert "Downloads" in t.text()
    t.keys("Gk\r", "Downloaded")
    assert t.pump("x.mkv"), t.text()
    t.keys("-", "Remove it from the list?")
    t.keys("j\r", None, 0.5)
    assert t.wait(lambda: "x.mkv" not in t.text()), t.text()


def test_download_all(app):
    # D on a playlist: all of it, in a folder of its own, what was
    # downloaded before skipped
    t = app()
    t.keys("/")
    t.keys("https://www.youtube.com/playlist?list="
           "PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs\r", None, 0.5)
    assert t.wait(lambda: "› The Existential Crisis" in t.line(0)), t.text()
    t.keys("D", "Download all of")
    t.keys("\r", "Downloading all of")
    # the top bar: which video of how many
    assert t.wait(lambda: "3/3 " in t.line(0) or "1/3 " in t.line(0), 10), \
        t.line(0)
    assert t.pump("(1 of 3 couldn't be: Private video)", 15), t.text()
    with open(app.log) as f:
        dl = [json.loads(ln)["argv"] for ln in f if '"argv"' in ln and
              "--yes-playlist" in ln][0]
    assert dl[-1] == ("https://www.youtube.com/playlist?list="
                      "PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs"), dl
    assert "--ignore-errors" in dl and "--download-archive" not in dl
    out = dl[dl.index("-o") + 1]
    assert os.path.basename(os.path.dirname(out)) != "Downloads", out


def test_download_my_playlist(app, env, monkeypatch):
    # D on a playlist of yours: all its videos, whatever their site, in a
    # folder named after it; live streams left out
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from vts.library import Library
    from vts.rules import Item
    with Library() as lib:
        lib.list_create("Road trip")
        for ident, title in (("dQw4w9WgXcQ", "Never Gonna"),
                             ("twitch:vod:2941041005", "A rerun"),
                             ("soop:live:momo130", "Live now")):
            lib.list_add("Road trip", Item("video", id=ident, title=title))
    t = app()
    t.keys("3", "Library")
    for _ in range(20):
        if "\u258cRoad trip" in t.text():
            break
        t.keys("j", None, 0.1)
    t.keys("\r", "Never Gonna")
    t.keys("D", "Download all of Road trip (2)")
    t.keys("\r", "Downloading all of Road trip (2")
    assert t.pump("\u2713 Downloaded Road trip", 20), t.text()
    runs = [r for r in mpv_runs(app.log) if "--progress-template" in r]
    assert [r[-1] for r in runs] == [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.twitch.tv/videos/2941041005"], runs
    out = runs[0][runs[0].index("-o") + 1]
    assert os.path.basename(os.path.dirname(out)) == "Road trip", out


def test_download_channel_tab(app):
    # D on a SOOP channel: all the past broadcasts of the tab, its pages
    # read to the end first
    t = app()
    t.keys("bb", "No SOOP favourites yet.")
    t.keys("/", "Find a SOOP channel")
    assert t.keys("\uae40\uc815\uc6b0\r", "Find: "), t.text()
    assert t.wait(lambda: "effort" in t.line(1)), t.text()
    t.keys("\r", None, 0.3)
    assert t.wait(lambda: "Past broadcasts (824)" in t.text(), 10), t.text()
    t.keys("D", "Download all of effort")
    assert "Past broadcasts (6)" in t.text(), t.text()
    t.keys("\r", "Downloading all of")
    assert t.wait(lambda: "6 " in t.line(0) or "/6" in t.line(0), 10), \
        t.line(0)
    t.keys("X", None, 0.3)


def test_several_players(app):
    # O plays a video beside what plays; W lists them: Enter chooses the
    # one the keys act on, x stops one; 4 at most
    t = app()
    t.keys("/")
    t.keys("linus torvalds\r", "Building the PERFECT")
    t.keys("p", "Playing")
    assert t.wait(lambda: len(mpv_runs(app.log)) == 1), t.text()
    t.keys("jO", "Playing beside")
    assert t.wait(lambda: len(mpv_runs(app.log)) == 2), t.text()
    assert t.wait(lambda: "(+1)" in t.screen.display[-2]), \
        t.screen.display[-2]
    t.keys("W", "What plays")
    assert t.wait(lambda: t.text().count("playing ") == 2), t.text()
    first = t.line(1)
    assert "the keys act on it" in t.text(), t.text()
    # the other one chosen
    t.keys("j\r", "The keys act on")
    assert t.wait(lambda: t.line(1) != first), t.text()
    # x on the screen stops the selected one
    t.keys("x", "Stopped:")
    assert t.wait(lambda: t.text().count("playing ") == 1), t.text()
    assert t.wait(lambda: "(+" not in t.screen.display[-2]), \
        t.screen.display[-2]
    # up to 4
    t.keys("\x1b", None, 0.3)
    for k in ("O", "jO", "jO"):
        t.keys(k, None, 0.5)
    assert t.wait(lambda: "(+3)" in t.screen.display[-2]), \
        t.screen.display[-2]
    t.keys("jO", "4 play at once already")
    # x: the chosen one stops, the keys go to another
    t.keys("x", "Stopped: the keys act on")
    assert t.wait(lambda: "(+2)" in t.screen.display[-2]), \
        t.screen.display[-2]
    t.keys("q", None, 0.3)


def test_notification_buttons(tmp_path, vts, env):
    """the Watch later button of a notification: the video kept"""
    notifier = tmp_path / "notify-send"
    notifier.write_text("#!/bin/sh\n"
                        "[ \"$1\" = --version ] && { echo notify-send "
                        "0.8.3; exit 0; }\n"
                        f"echo \"$@\" >> {tmp_path}/notes\n"
                        "case \"$*\" in *--wait*) echo later;; esac\n")
    notifier.chmod(0o755)
    r = vts("notified", str(notifier), "mfv0V1SxbNA", "Linus Tech Tips",
            "Building")
    assert r.code == 0, r
    assert "--action=later=Watch later" in (tmp_path / "notes").read_text()
    assert vts("later").out.startswith("video\tmfv0V1SxbNA\tBuilding the "
                                       "PERFECT")
    # from vts check: the notification with its buttons, in the background
    from vts import notify
    os.environ["PATH"] = str(tmp_path) + os.pathsep + os.environ["PATH"]
    try:
        assert notify._has_actions(str(notifier))
    finally:
        os.environ["PATH"] = os.environ["PATH"].split(os.pathsep, 1)[1]
    time.sleep(0)
