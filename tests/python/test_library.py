# SPDX-License-Identifier: Apache-2.0
"""The library, playback's bits and the thumbnails' geometry."""

import json
import os
import sqlite3
import time

import pytest

from vts import http, player, thumbs
from vts.library import EXISTS, NOT_FOUND, REFUSED, WATCH_LATER, LibError
from vts.library import Library
from vts.rules import Item

CHAN = "UCsXVk37bltHxD1rDPwtNM8Q"
CHAN2 = "UCXuqSBlHAE6Xw-yeJA0Tunw"


@pytest.fixture
def lib(tmp_path):
    with Library(str(tmp_path / "vts.db")) as lb:
        yield lb


def video(ident, **f):
    return Item("video", id=ident, **f)


def test_favourites(lib):
    lib.fav_add(CHAN, "Kurzgesagt", "@kurzgesagt", "Science")
    lib.fav_add(CHAN2, "Linus Tech Tips")
    with pytest.raises(LibError) as e:
        lib.fav_add(CHAN, "again")
    assert e.value.kind == EXISTS
    with pytest.raises(LibError):
        lib.fav_add("not a channel", "x")
    # by group, then name
    assert [f.name for f in lib.favs()] == ["Linus Tech Tips", "Kurzgesagt"]
    lib.fav_set(CHAN, "notify", "no")
    lib.fav_set(CHAN, "shorts", "off")
    lib.fav_set(CHAN, "group", "")
    f = lib.fav(CHAN)
    assert (f.notify, f.shorts, f.group, f.handle) == (False, False, "",
                                                        "@kurzgesagt")
    with pytest.raises(LibError):
        lib.fav_set(CHAN, "colour", "red")
    lib.fav_remove(CHAN)
    with pytest.raises(LibError) as e:
        lib.fav_remove(CHAN)
    assert e.value.kind == NOT_FOUND


def test_import_export(lib):
    n = lib.fav_import(
        b"\xef\xbb\xbfChannel Id,Channel Url,Channel Title\n"
        b"UCsXVk37bltHxD1rDPwtNM8Q,http://www.youtube.com/channel/x,"
        b'"Kurzgesagt, \x1b[31mIn a Nutshell"\n'
        b"not-a-channel,http://x,Nobody\n"
        b"UCXuqSBlHAE6Xw-yeJA0Tunw,http://x,\n")
    assert n == 2
    assert {f.name for f in lib.favs()} == {"Kurzgesagt, [31mIn a Nutshell",
                                            CHAN2}
    assert lib.fav_import(b"Channel Id,Channel Url,Channel Title\n" +
                          f"{CHAN},x,again\n".encode()) == 0
    opml = lib.fav_export()
    assert opml.startswith("<?xml") and f"channel_id={CHAN}" in opml
    assert "&" not in opml.replace("&amp;", "").replace("&quot;", "") \
        .replace("&lt;", "").replace("&gt;", "")
    csv = lib.fav_export(opml=False)
    assert '"Kurzgesagt, [31mIn a Nutshell"' in csv
    assert csv.startswith("Channel Id,Channel Url,Channel Title\n")
    # and back
    with Library(lib.file + "2") as other:
        assert other.fav_import(opml.encode()) == 2
        assert other.fav_import(csv.encode()) == 0
    for bad in (b"hello", b"<opml><!DOCTYPE x []>", b"a\0b"):
        with pytest.raises(LibError):
            lib.fav_import(bad)


def test_seen(lib):
    lib.fav_add(CHAN, "Kurzgesagt")
    assert not lib.seen_any(CHAN)
    it = video("aaaaaaaaaaa", channel_id=CHAN, title="A",
               date="2026-11-01T00:00:00+00:00")
    assert lib.seen_add(it) is True
    assert lib.seen_add(it) is False
    assert lib.seen_any(CHAN)
    short = Item("short", id="bbbbbbbbbbb", channel_id=CHAN, title="B",
                 date="2026-11-02T00:00:00+00:00")
    lib.seen_add(short)
    assert [i["id"] for i in lib.seen_recent()] == ["bbbbbbbbbbb",
                                                    "aaaaaaaaaaa"]
    lib.fav_set(CHAN, "shorts", "no")
    assert [i["id"] for i in lib.seen_recent()] == ["aaaaaaaaaaa"]


def test_seen_lengths(lib, tmp_path):
    # a track's length is kept for Home (a short one, or a two-hour set),
    # and noted for those seen before vts kept it
    lib.fav_add("soundcloud:1", "Artist")
    it = Item("video", id="soundcloud:track:5", channel_id="soundcloud:1",
              title="Set", date="2026-11-01T00:00:00+00:00")
    assert lib.seen_add(it)
    assert lib.seen_recent(0, "soundcloud").items[0]["duration"] is None
    it.f["duration"] = "1:58:02"
    assert not lib.seen_add(it)
    assert lib.seen_recent(0, "soundcloud").items[0]["duration"] == "1:58:02"
    # a library without the column (an older vts's) gets it, as is
    import sqlite3
    from vts import library
    path = str(tmp_path / "older.db")
    db = sqlite3.connect(path)
    for sql in (library.SCHEMA_1, library.SCHEMA_2):
        for stmt in sql.split(";\n"):
            if stmt.strip():
                db.execute(stmt)
    db.execute(f"PRAGMA user_version = {library.VERSION}")
    db.commit()
    db.close()
    with Library(path) as lb:
        lb.fav_add("soundcloud:1", "Artist")
        assert lb.seen_add(it)
        assert lb.seen_recent(0, "soundcloud").items[0]["duration"] == \
            "1:58:02"


def test_history(lib):
    it = video("aaaaaaaaaaa", title="A", channel="C", duration="10:00")
    lib.hist_record(it, 30, 600)
    assert lib.hist_resume("aaaaaaaaaaa") == 30
    lib.hist_record(video("bbbbbbbbbbb"), 10, 0)
    # most recent first
    assert [w.item["id"] for w in lib.hist_list()] == ["bbbbbbbbbbb",
                                                       "aaaaaaaaaaa"]
    # at 90 %: watched, the next time from the start
    lib.hist_record(video("aaaaaaaaaaa"), 550, 600)
    w = lib.hist_list()[0]
    assert w.item["id"] == "aaaaaaaaaaa" and w.watched
    assert w.item["title"] == "A"  # kept from before
    assert lib.hist_resume("aaaaaaaaaaa") == 0
    marks = lib.hist_marks(["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"])
    assert marks == {"aaaaaaaaaaa": (550, 600, True),
                     "bbbbbbbbbbb": (10, 0, False)}
    lib.hist_remove("bbbbbbbbbbb")
    with pytest.raises(LibError):
        lib.hist_remove("bbbbbbbbbbb")
    lib.hist_clear()
    assert lib.hist_list() == []


def test_lists(lib):
    assert [pl.name for pl in lib.lists()] == [WATCH_LATER]
    lib.list_create("Music")
    lib.list_create("art")
    with pytest.raises(LibError) as e:
        lib.list_create("Music")
    assert e.value.kind == EXISTS
    with pytest.raises(LibError):
        lib.list_create("bad\nname")
    # Watch later first, then by name
    assert [pl.name for pl in lib.lists()] == [WATCH_LATER, "art", "Music"]
    lib.list_add("Music", video("aaaaaaaaaaa", title="A"))
    lib.list_add("Music", video("bbbbbbbbbbb", title="B"))
    with pytest.raises(LibError) as e:
        lib.list_add("Music", video("aaaaaaaaaaa"))
    assert e.value.kind == EXISTS
    assert [i["id"] for i in lib.list_items("Music")] == ["aaaaaaaaaaa",
                                                          "bbbbbbbbbbb"]
    assert lib.list_has("Music", "aaaaaaaaaaa")
    lib.list_remove("Music", "aaaaaaaaaaa")
    lib.list_rename("Music", "Songs")
    assert [i["id"] for i in lib.list_items("Songs")] == ["bbbbbbbbbbb"]
    for f in (lambda: lib.list_delete(WATCH_LATER),
              lambda: lib.list_rename(WATCH_LATER, "x")):
        with pytest.raises(LibError) as e:
            f()
        assert e.value.kind == REFUSED
    lib.list_delete("Songs")
    with pytest.raises(LibError):
        lib.list_items("Songs")


def test_searches(lib):
    for q in ("linux kernel", "lofi radio", "linus torvalds", "linux kernel"):
        lib.search_add(q)
    assert lib.searches() == ["linux kernel", "linus torvalds", "lofi radio"]
    assert lib.searches("lin") == ["linux kernel", "linus torvalds"]
    assert lib.searches("100%") == []
    lib.search_remove("lofi radio")
    assert "lofi radio" not in lib.searches()
    for i in range(60):
        lib.search_add(f"q{i}")
    assert len(lib.searches(limit=100)) == 50


def test_downloads(lib, tmp_path):
    lib.download_add(video("aaaaaaaaaaa", title="A"), str(tmp_path / "a.mkv"),
                     False)
    lib.download_add(video("bbbbbbbbbbb", title="B"), str(tmp_path / "b.mp3"),
                     True)
    d = lib.downloads()
    assert [x.item["title"] for x in d] == ["B", "A"]
    assert d[0].audio and not d[1].audio
    lib.download_remove(d[0].id)
    assert len(lib.downloads()) == 1


def test_upgrade(tmp_path):
    """a library of the first layout (made by the C vts) is brought on"""
    from vts import library
    path = str(tmp_path / "old.db")
    db = sqlite3.connect(path)
    for stmt in library.SCHEMA_1.split(";\n"):
        if stmt.strip():
            db.execute(stmt)
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()
    with Library(path) as lb:
        lb.search_add("x")
        assert lb.searches() == ["x"]
        assert [pl.name for pl in lb.lists()] == [WATCH_LATER]
    db = sqlite3.connect(path)
    db.execute(f"PRAGMA user_version = {library.VERSION + 1}")
    db.commit()
    db.close()
    with pytest.raises(LibError, match="newer vts"):
        Library(path)


def test_private(tmp_path):
    if os.name == "nt":
        pytest.skip("no modes on Windows")
    path = tmp_path / "vts.db"
    Library(str(path)).close()
    assert path.stat().st_mode & 0o077 == 0


# --- playback ---------------------------------------------------------------

def test_formats():
    assert player.ytdl_format(720) == ("bestvideo[height<=?720]+bestaudio/"
                                       "best[height<=?720]/best")
    assert player.ytdl_format(0) == "bestaudio/best"
    assert player.ytdl_format(-1) == "bestvideo+bestaudio/best"
    assert player.ytdl_sort(0, "high") is None
    assert player.ytdl_sort(0, "medium") == "abr~128"
    assert player.ytdl_sort(0, "low") == "abr~64"
    # the sound quality is for the sound only
    assert player.ytdl_sort(720, "low") == "res,proto,vcodec:vp9"
    assert player.play_name(0, "low") == "Sound only, low quality"
    assert player.play_name(720, "low") == "720p (HD)"
    assert player.quality_name(2160) == "2160p (4K)"
    with pytest.raises(ValueError):
        player.video_url("-o x")


def test_download_args():
    a = player.download_args("yt-dlp", "/d", [video("aaaaaaaaaaa")], 0, "mp3",
                             True)
    assert a[-2:] == ["--", "https://www.youtube.com/watch?v=aaaaaaaaaaa"]
    assert "--extract-audio" in a and "--audio-format" in a
    assert "--progress-template" in a
    with pytest.raises(ValueError):
        player.download_args("yt-dlp", "/d", [video("aaaaaaaaaaa")], 0, "exe")
    with pytest.raises(ValueError):
        player.download_args("yt-dlp", "/d", [video("aaaaaaaaaaa")], 0,
                             sound="loud")


@pytest.mark.parametrize("fmt, sound, sort, rate", [
    ("mp3", "high", None, "0"),
    ("mp3", "medium", "abr~128", "128K"),
    ("opus", "low", "abr~64", "64K"),
    ("flac", "low", "abr~64", "0"),
    (None, "medium", "abr~128", None),
])
def test_download_sound_quality(fmt, sound, sort, rate):
    a = player.download_args("yt-dlp", "/d", [video("aaaaaaaaaaa")], 0, fmt,
                             sound=sound)
    assert a[a.index("-f") + 1] == "bestaudio/best"
    if sort is None:
        assert "-S" not in a
    else:
        assert a[a.index("-S") + 1] == sort
    if rate is None:
        assert "--audio-quality" not in a
    else:
        assert a[a.index("--audio-quality") + 1] == rate


def test_progress():
    p = player.Progress()
    assert p.line("[download] Destination: /d/x.f137.mp4")
    assert p.file == "/d/x.f137.mp4" and p.files == 1
    assert p.line("vts-progress 500 1000 NA 2000000.5 3")
    assert (p.done, p.total, p.speed, p.eta, p.percent()) == (500, 1000,
                                                              2000000.5, 3,
                                                              50)
    assert p.line("vts-progress 500 NA 4000 NA NA")
    assert (p.total, p.speed, p.eta) == (4000, 0, -1)
    assert p.line('[Merger] Merging formats into "/d/x.mkv"')
    assert p.finishing and p.file == "/d/x.mkv"
    assert p.line("ERROR: \r[youtube] x: Video \x1b[31munavailable")
    assert p.error == "[youtube] x: Video [31munavailable"
    assert not p.line("[youtube] Extracting URL")


def test_why_nothing(tmp_path):
    f = tmp_path / "mpv.log"
    f.write_text("[   0.010][v][cplayer] options\n"
                 "[   0.400][e][ytdl_hook] ERROR: [youtube] x: see "
                 "https://github.com/yt-dlp/yt-dlp/wiki/FAQ for more\n"
                 "[   0.420][e][cplayer] Failed to recognize file format.\n")
    assert player.why_nothing(str(f)) == (
        "mpv played nothing: ERROR: [youtube] x: see https://github.com/"
        "… for more")
    f.write_text("[   0.420][e][cplayer] Failed to recognize file format.\n")
    assert player.why_nothing(str(f)).endswith("Failed to recognize file "
                                               "format.")
    assert "vts doctor" in player.why_nothing(str(tmp_path / "none"))


# --- thumbnails ---------------------------------------------------------------

def test_thumb_id():
    assert thumbs.thumb_id(video("aaaaaaaaaaa")) == "aaaaaaaaaaa"
    pl = Item("playlist", id="PLx", thumbnail="https://i.ytimg.com/vi/"
              "bbbbbbbbbbb/hqdefault.jpg")
    assert thumbs.thumb_id(pl) == "bbbbbbbbbbb"
    pl.f["thumbnail"] = "https://evil/vi/bbbbbbbbbbb/x.jpg"
    assert thumbs.thumb_id(pl) is None
    assert thumbs.thumb_id(Item("channel", id=CHAN)) is None


def test_fit():
    # a 16:9 picture in cells twice as high as wide
    assert thumbs.fit(320, 180, 38, 30, 10, 20) == (38, 11)
    assert thumbs.fit(320, 180, 38, 5, 10, 20) == (18, 5)


def test_render():
    pytest.importorskip("PIL")
    from PIL import Image
    img = Image.new("RGB", (32, 18), (200, 10, 10))
    text = thumbs.blocks_pillow(img, 8, 2, "full")
    assert text.count("\n") == 1 and "▀" in text
    assert "38;2;200;10;10" in text
    assert thumbs.kitty(img, 4, 2, 10, 20).startswith("\x1b_Ga=T,f=100")
    six = thumbs.sixel(img, 2, 1, 10, 20)
    assert six.startswith("\x1bPq") and six.endswith("\x1b\\")
    assert thumbs.iterm2(b"\xff\xd8xx", 4, 2).startswith("\x1b]1337;File=")


def _pictures(tmp_path, monkeypatch, answers):
    """a Thumbs whose downloads get @answers: url -> list of (status,
    body), the last one repeated; the urls asked, in order"""
    pytest.importorskip("PIL")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("VTS_IMAGE_URL", raising=False)
    monkeypatch.setattr(thumbs, "cell_size", lambda: (10, 20))
    # CI's Windows console: no terminal to draw in, but drawn all the same
    monkeypatch.setattr(thumbs, "_windows_vt", lambda: True)
    asked = []

    def fetch(req):
        # as http.fetch: its retries of what may pass, at once
        for _ in range(req.retries + 1):
            asked.append(req.url)
            left = answers[req.url]
            status, body = left.pop(0) if len(left) > 1 else left[0]
            if status not in (429, 500, 502, 503, 504):
                break
        r = http.Response()
        r.status, r.body = status, body
        return r
    monkeypatch.setattr(http, "fetch", fetch)
    return thumbs.Thumbs("blocks"), asked


class _Clock:
    """thumbs' clock, moved by the test"""
    def __init__(self):
        import time
        self.now = 1000.0
        self.time = time.time

    def monotonic(self):
        return self.now


def _picture(t, ident, url):
    """what get gives once the download is over"""
    import time
    got = t.get(ident, 8, 4, url)
    end = time.monotonic() + 10
    while got is None and time.monotonic() < end:
        time.sleep(0.02)
        t.poll()
        got = t.get(ident, 8, 4, url)
    return got


def _encoded(fmt, size, noise=False):
    import io
    from PIL import Image
    img = Image.effect_noise(size, 100).convert("RGB") if noise \
        else Image.new("RGB", size, (10, 200, 10))
    out = io.BytesIO()
    img.save(out, fmt)
    return out.getvalue()


def test_quarter_blocks():
    """4 pixels a character: a picture split down its middle keeps its
    two halves inside each character, which half blocks can't"""
    pytest.importorskip("PIL")
    from PIL import Image
    img = Image.new("RGB", (4, 4), (0, 0, 0))
    for y in range(4):
        img.putpixel((0, y), (255, 255, 255))
        img.putpixel((2, y), (255, 255, 255))
    text = thumbs.blocks_quarters(img, 2, 2, "full")
    lines = text.split("\n")
    assert len(lines) == 2
    for line in lines:
        # light on the left of each character, dark on its right
        assert line.count("\u258c") == 2, repr(line)
    # all of one colour: one character, front and back alike
    flat = thumbs.blocks_quarters(Image.new("RGB", (4, 4), (9, 99, 199)),
                                  2, 2, "full")
    assert "\u2580" in flat and "38;2;" in flat
    # half blocks: as before
    half = thumbs.blocks_pillow(img, 2, 2, "full")
    assert "\u258c" not in half and "\u2580" in half


def test_octants():
    """8 pixels a character: each of the 256 patterns its own character,
    the octants of Unicode 16 and the blocks that were there before"""
    pytest.importorskip("PIL")
    from PIL import Image
    o = thumbs.OCTANTS
    assert len(o) == 256 and len(set(o)) == 256
    assert o[0b100] == "\U0001cd00"  # BLOCK OCTANT-3, the first
    assert o[0b11111110] == "\U0001cde5"  # BLOCK OCTANT-2345678, the last
    assert o[0b1] == "\U0001cea8"  # LEFT HALF UPPER ONE QUARTER BLOCK
    assert o[0b10100000] == "\u2597"  # QUADRANT LOWER RIGHT
    assert o[0b01010101] == "\u258c"  # LEFT HALF BLOCK
    assert o[0b00010100] == "\U0001fbe6"  # MIDDLE LEFT ONE QUARTER BLOCK
    # one light pixel at the top left of a dark character
    img = Image.new("RGB", (2, 4), (0, 0, 0))
    img.putpixel((0, 0), (255, 255, 255))
    text = thumbs.blocks_octants(img, 1, 1, "full")
    assert "\U0001cea8" in text and "38;2;255;255;255;48;2;0;0;0" in text


@pytest.mark.parametrize("env, shown", [
    ({"VTE_VERSION": "8200"}, True), ({"VTE_VERSION": "7600"}, False),
    ({"WT_SESSION": "x"}, True), ({"TERM": "xterm-ghostty"}, True),
    ({"KONSOLE_VERSION": "250400"}, False), ({}, False)])
def test_octants_shown(monkeypatch, env, shown):
    """where blocks are octants: Windows Terminal, VTE 0.80 on..."""
    for k in ("VTE_VERSION", "WT_SESSION", "TERM", "TERM_PROGRAM",
              "KONSOLE_VERSION"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(thumbs.platform, "WINDOWS", False)
    assert thumbs.octants_shown() == shown


def test_thumbs_other_pictures(tmp_path, monkeypatch):
    """WebP, GIF, big and heavy pictures are drawn, not refused"""
    pytest.importorskip("PIL")
    pics = {"webp": _encoded("WEBP", (3000, 1688)),
            "gif": _encoded("GIF", (320, 180)),
            "png": _encoded("PNG", (1200, 700), noise=True)}
    assert len(pics["png"]) > 512 * 1024
    url = "https://static-cdn.jtvnw.net/{}"
    t, _ = _pictures(tmp_path, monkeypatch, {
        url.format(k): [(200, v)] for k, v in pics.items()})
    for k in pics:
        got = _picture(t, f"twitch:{k}", url.format(k))
        assert got and "\x1b[" in got.text, k
    # what isn't a picture still isn't drawn
    t, _ = _pictures(tmp_path, monkeypatch, {
        url.format("x"): [(200, b"<html>nope</html>")]})
    assert _picture(t, "twitch:x", url.format("x")) is False


def test_thumbs_try_again(tmp_path, monkeypatch):
    """a picture that failed in a way that may pass is asked again later;
    one that isn't there, never"""
    url = "https://static-cdn.jtvnw.net/{}"
    ok = _encoded("JPEG", (320, 180))
    busy = [(503, b"")] * (thumbs.RETRIES + 1)
    t, asked = _pictures(tmp_path, monkeypatch, {
        url.format("busy"): busy + [(200, ok)],
        url.format("gone"): [(404, b"")],
        url.format("down"): [(503, b"")]})
    clock = _Clock()
    monkeypatch.setattr(thumbs, "time", clock)
    assert _picture(t, "twitch:busy", url.format("busy")) is False
    # not before its time
    assert _picture(t, "twitch:busy", url.format("busy")) is False
    clock.now += thumbs.TRY_AGAIN
    assert _picture(t, "twitch:busy", url.format("busy"))
    assert _picture(t, "twitch:gone", url.format("gone")) is False
    assert _picture(t, "twitch:gone", url.format("gone")) is False
    assert asked.count(url.format("gone")) == 1
    # down for good: given up after MAX_TRIES
    for _ in range(thumbs.MAX_TRIES + 2):
        assert _picture(t, "twitch:down", url.format("down")) is False
        clock.now += thumbs.TRY_AGAIN * thumbs.MAX_TRIES
    assert asked.count(url.format("down")) == \
        thumbs.MAX_TRIES * (thumbs.RETRIES + 1)


@pytest.mark.skipif(os.name == "nt", reason="runs the fake "
                    "yt-dlp, a script")
def test_batch(tmp_path, monkeypatch):
    """videos of several sites, one yt-dlp each into the list's folder,
    nothing remembered from before; live streams aren't files"""
    from conftest import FAKE_MPV
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_DL_STEPS", "1")
    items = [Item("video", id="dQw4w9WgXcQ", title="one"),
             Item("video", id="twitch:vod:2941041005", title="two"),
             Item("video", id="soop:vod:150123456", title="three"),
             Item("video", id="twitch:live:esl_sc2", title="on now")]
    assert [player.downloadable(it) for it in items] == \
        [True, True, True, False]
    whole = player.Whole(None, "My list")
    b = player.Batch(FAKE_MPV, str(tmp_path), items[0], items[:3], 720,
                     whole=whole)
    seen = set()
    while b.running():
        seen.add(b.progress.item)
        time.sleep(0.05)
    assert b.ok() and b.progress.items == 3 and b.progress.failed == 0
    assert {1, 2, 3} & seen and b.file() == str(tmp_path / "My list")
    runs = [json.loads(ln)["argv"] for ln in log.read_text().splitlines()
            if '"argv"' in ln]
    assert [r[-1] for r in runs] == [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.twitch.tv/videos/2941041005",
        "https://vod.sooplive.com/player/150123456"], runs
    for r in runs:
        assert "--download-archive" not in r
        assert "--no-continue" in r and "--force-overwrites" in r
        assert r[r.index("-o") + 1].startswith(str(tmp_path / "My list"))
        assert "--no-playlist" in r


@pytest.mark.skipif(os.name == "nt", reason="runs the fake "
                    "yt-dlp, a script")
def test_batch_failures(tmp_path, monkeypatch):
    """one that fails doesn't stop the others; all failed: a failure; X
    stops what goes on and the rest"""
    from conftest import FAKE_MPV
    fail = tmp_path / "fail"
    fail.write_text("")
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("FAKE_DL_FAIL_FILE", str(fail))
    items = [Item("video", id=i, title=i) for i in
             ("dQw4w9WgXcQ", "mfv0V1SxbNA")]
    b = player.Batch(FAKE_MPV, str(tmp_path), items[0], items, 720)
    assert b.wait(20)
    assert not b.ok() and b.progress.failed == 2 and b.status == 1
    fail.unlink()
    monkeypatch.setenv("FAKE_DL_STEPS", "20")
    b = player.Batch(FAKE_MPV, str(tmp_path), items[0], items, 720)
    time.sleep(0.5)
    b.cancel()
    assert b.wait(10) and b.cancelled and not b.ok()
    runs = [ln for ln in (tmp_path / "log").read_text().splitlines()
            if '"argv"' in ln]
    assert len(runs) == 3  # 2 failed, then 1 begun and stopped


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # a child of the fake that ended but wasn't waited for: gone too
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(") ")[1][0] != "Z"
    except OSError:
        return True


@pytest.mark.skipif(os.name == "nt", reason="runs the fake "
                    "yt-dlp, a script")
@pytest.mark.parametrize("batch", [False, True])
def test_stop_at_once(tmp_path, monkeypatch, batch):
    """X: yt-dlp and what it started stopped at once, what it left of
    the video deleted, other files kept"""
    from conftest import FAKE_MPV
    helper = tmp_path / "helper"
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("FAKE_DL_HELPER", str(helper))
    monkeypatch.setenv("FAKE_DL_STEPS", "100")
    keep = tmp_path / "Another one [mfv0V1SxbNA].mkv"
    keep.write_bytes(b"whole")
    it = Item("video", id="dQw4w9WgXcQ", title="x")
    if batch:
        dl = player.Batch(FAKE_MPV, str(tmp_path), it, [it, it], 720)
    else:
        dl = player.Download(FAKE_MPV, str(tmp_path), it, 720)
    end = time.monotonic() + 10
    while not (helper.exists() and helper.read_text()) or \
            not dl.progress.pieces:
        dl.poll()
        assert time.monotonic() < end
        time.sleep(0.05)
    half = [tmp_path / ("x [dQw4w9WgXcQ].f303.webm" + e)
            for e in (".part", ".part-Frag3", ".ytdl")]
    assert all(f.exists() for f in half)
    pid = int(helper.read_text())
    started = time.monotonic()
    dl.cancel()
    assert dl.wait(3) and not dl.ok()
    while _alive(pid) or any(f.exists() for f in half):
        assert time.monotonic() - started < 3, (pid, half)
        time.sleep(0.05)
    assert keep.read_bytes() == b"whole"
    runs = [ln for ln in (tmp_path / "log").read_text().splitlines()
            if '"argv"' in ln]
    assert len(runs) == 1  # the batch's second never began


def test_leftovers(tmp_path):
    """what is deleted of a video stopped: its half files, a stream
    downloaded whole but not joined; when stopped joining, all of it
    unless the joining was over"""
    v = str(tmp_path / "t [id].f303.webm")
    a = str(tmp_path / "t [id].f251.webm")
    m = str(tmp_path / "t [id].mkv")
    assert set(player.leftovers([v, a], False)) >= {
        v, v + ".part", v + ".ytdl", a + ".part"}
    one = str(tmp_path / "t [id].mp4")  # one stream: whole once there
    assert one not in player.leftovers([one], False)
    open(v, "w").close()
    assert m in player.leftovers([v, a, m], True)
    os.remove(v)
    assert m not in player.leftovers([v, a, m], True)


def test_windows_places(tmp_path, monkeypatch):
    """mpv found where its Windows installer puts it, off the PATH"""
    from vts import platform
    d = tmp_path / "MPV Player"
    d.mkdir()
    (d / "mpv.exe").write_bytes(b"")
    monkeypatch.setattr(platform, "WINDOWS", True)
    monkeypatch.setattr(platform.shutil, "which", lambda name: None)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert platform.find_program("mpv") == str(d / "mpv.exe")
    assert platform.find_program("yt-dlp") is None


@pytest.mark.parametrize("ident, channel, video", [
    ("UCsXVk37bltHxD1rDPwtNM8Q", True, False),
    ("dQw4w9WgXcQ", False, True),
    ("twitch:esl_sc2", True, False),
    ("twitch:live:esl_sc2", False, True),
    ("soop:brainzerg7", True, False),
    ("soop:live:brainzerg7", False, True),
    ("soop:vod:213143129", False, True),
    ("twitch:Upper", False, False),
    ("twitch:vod:123", False, True),
    ("twitch:clip:Abc-x_1", False, True),
    ("twitch:vod:12a", False, False),
    ("soop:vod:12a", False, False),
    ("soop:x", False, False),
    ("youtube:dQw4w9WgXcQ", False, False),
    ("twitch:", False, False),
])
def test_site_ids(ident, channel, video):
    from vts import sites
    assert sites.valid_channel_id(ident) == channel
    assert sites.valid_video_id(ident) == video


def test_favourites_per_site(lib):
    from vts import sites
    lib.fav_add("UCsXVk37bltHxD1rDPwtNM8Q", "Kurzgesagt")
    lib.fav_add("twitch:esl_sc2", "ESL_SC2")
    lib.fav_add("soop:brainzerg7", "김윤환")
    # YouTube's by default: the check and the exports see only them
    assert [f.id for f in lib.favs()] == ["UCsXVk37bltHxD1rDPwtNM8Q"]
    assert [f.id for f in lib.favs("twitch")] == ["twitch:esl_sc2"]
    assert [f.id for f in lib.favs("soop")] == ["soop:brainzerg7"]
    assert len(lib.favs(None)) == 3
    assert "twitch" not in lib.fav_export() and \
        "soop" not in lib.fav_export(opml=False)
    assert sites.site_of(lib.favs("soop")[0].id) == "soop"
    # past broadcasts and live streams go in the history and lists too
    lib.hist_record(video("soop:vod:213143129", title="캄몬스타즈",
                          channel="김윤환", channel_id="soop:brainzerg7"),
                    120, 3600)
    assert lib.hist_resume("soop:vod:213143129") == 120
    lib.list_add("Watch later", video("soop:vod:213143129", title="x"))
    with pytest.raises(LibError):
        lib.fav_add("twitch:Not Valid", "x")


def test_site_settings():
    from vts import config
    c = config.Config()
    assert (c.start_site, c.twitch_quality, c.twitch_vod_quality,
            c.soop_quality, c.soop_vod_quality) == ("youtube", "best",
                                                    "best", "best", "best")
    c.set("twitch.quality", "720")
    c.set("twitch.vod_quality", "audio")
    assert c.twitch_vod_quality == "audio" and c.twitch_quality == "720"
    c.set("soop.vod_quality", "audio")
    c.set("start_site", "last")
    assert c.get("twitch.quality") == "720" and c.twitch_quality == "720"
    assert c.get("soop.vod_quality") == "audio"
    for key, bad in (("twitch.quality", "540"), ("soop.quality", "160"),
                     ("start_site", "dailymotion")):
        with pytest.raises(config.BadValue):
            c.set(key, bad)
    assert [s.section for s in config.SETTINGS if s.key.startswith(
        ("twitch.", "soop."))] == ["Twitch"] * 7 + ["SOOP"] * 4
    assert {s.section for s in config.SETTINGS} == set(config.SECTIONS)
