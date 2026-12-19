# SPDX-License-Identifier: Apache-2.0
"""Add-ons: sealed in a file, opened by a master key then a passphrase,
one more site until vts quits; nothing of them kept (tests/fixtures/addon:
a made-up one)."""

import json
import os

import pytest
from conftest import FIXTURES, WINDOWS
from test_app import app, down_to, mpv_runs  # noqa: F401

from vts import addons

MASTER = "test-master-key-of-the-tests"
PHRASE = "jazz lyon 1987"


@pytest.fixture
def sealed(tmp_path, monkeypatch):
    """the made-up add-on's file, and a data folder of the test's own"""
    payload = addons._folder_payload(os.path.join(FIXTURES, "addon"))
    path = tmp_path / "addons.bin"
    path.write_bytes(addons.pack(payload, MASTER, n=1 << 10))
    monkeypatch.setenv("VTS_ADDONS", str(path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return path


def test_opened_by_its_keys(sealed):
    assert addons.open_with("") is None
    assert addons.open_with("not it") is None
    opened, by_phrase = addons.open_with(MASTER)
    assert not by_phrase and not opened.has_passphrase
    assert opened.payload["name"] == "Example"
    # a passphrase: kept sealed in the data folder, not as it is
    opened.set_passphrase(PHRASE)
    local = addons.local_path()
    text = open(local).read()
    assert PHRASE not in text and "Example" not in text
    opened2, by_phrase = addons.open_with(f"  {PHRASE} ")
    assert by_phrase and opened2.data_key == opened.data_key
    # its settings, sealed too
    opened2.settings["folder"] = "/somewhere/secret"
    opened2.save_settings()
    assert "somewhere" not in open(local).read()
    assert addons.open_with(PHRASE)[0].settings == {
        "folder": "/somewhere/secret"}
    # the master key still opens it, with the same settings
    assert addons.open_with(MASTER)[0].settings["folder"] == \
        "/somewhere/secret"
    # another passphrase: the old one no longer opens it
    opened2.set_passphrase("another one")
    assert addons.open_with(PHRASE) is None
    assert addons.open_with("another one")[1]


def test_sealed_file(sealed):
    raw = sealed.read_bytes()
    # nothing of what it holds can be read
    for word in (b"Example", b"example", b"invalid", b"setup", b"video"):
        assert word not in raw
    d = json.loads(raw)
    # changed by a byte: refused
    data = bytearray(addons._unb64(d["data"]))
    data[40] ^= 1
    d["data"] = addons._b64(bytes(data))
    sealed.write_text(json.dumps(d))
    assert addons.open_with(MASTER) is None
    sealed.write_text("not json")
    assert addons.open_with(MASTER) is None
    os.unlink(sealed)
    assert addons.open_with(MASTER) is None


def test_repack_keeps_the_passphrase(sealed):
    opened, _ = addons.open_with(MASTER)
    opened.set_passphrase(PHRASE)
    payload = dict(opened.payload, name="Example 2")
    sealed.write_bytes(addons.repack(sealed.read_bytes(), payload, MASTER))
    assert addons.open_with(PHRASE)[0].payload["name"] == "Example 2"
    with pytest.raises(addons.AddonError):
        addons.repack(sealed.read_bytes(), payload, "wrong")


def test_load(sealed):
    opened, _ = addons.open_with(MASTER)
    a = opened.load()
    assert a.key == "example" and a.name == "Example"
    opened.payload["code"] = {}
    with pytest.raises(addons.AddonError):
        opened.load()


def test_pack_command(sealed, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("VTS_ADDON_KEY", MASTER)
    out = tmp_path / "out"
    assert addons.main(["unpack", str(out)]) == 0
    assert json.loads((out / "addon.json").read_text())["name"] == "Example"
    assert "def setup" in (out / "main.py").read_text()
    (out / "addon.json").write_text('{"key": "example", "name": "Changed",'
                                    ' "short": "C"}')
    assert addons.main(["pack", str(out)]) == 0
    assert addons.open_with(MASTER)[0].payload["name"] == "Changed"
    monkeypatch.setenv("VTS_ADDON_KEY", "wrong")
    assert addons.main(["pack", str(out)]) == 1
    assert addons.main(["unpack", str(out)]) == 1
    assert addons.main([]) == 2
    monkeypatch.setenv("VTS_ADDON_KEY", "a new one")
    assert addons.main(["new", str(out)]) == 0
    assert addons.open_with("a new one")[0].payload["name"] == "Changed"


@pytest.mark.skipif(WINDOWS, reason="a pseudo terminal")
def test_in_the_app(app, tmp_path):  # noqa: F811
    path = tmp_path / "addons.bin"
    path.write_bytes(addons.pack(addons._folder_payload(
        os.path.join(FIXTURES, "addon")), MASTER, n=1 << 10))
    t = app(VTS_ADDONS=str(path))
    # only the Radio's search opens it: the master key, then a passphrase
    t.keys("\x1b6", "Countries")
    t.keys("/", "Find a radio station")
    t.keys(MASTER + "\r", "A new passphrase")
    t.keys(PHRASE, None, 0.3)
    assert "•" * len(PHRASE) in t.text() and PHRASE not in t.text()
    t.keys("\r", "The same once more")
    t.keys(PHRASE + "\r", "Example video 1")
    assert "Example" in t.line(0), t.line(0)
    # what plays of it: mpv's window says "vts", its log is no one's
    t.keys("p", "Playing")
    assert t.wait(lambda: mpv_runs(app.log)), t.text()
    run = mpv_runs(app.log)[-1]
    assert "--title=vts" in run and "--force-media-title=vts" in run
    assert "--ytdl-format=b" in run
    assert not any("mpv.log" in a for a in run), run
    # nothing kept
    t.keys("w", "Nothing is kept here")
    # its own search
    t.keys("/", "Search")
    t.keys("abc\r", "Found: abc")
    # its settings, only while it is open
    t.keys("4", "Settings")
    down_to(t, "Flag: False")
    t.keys("\r", "Flag: True")
    t.keys("1", None, 0.3)
    # Esc twice: closed, what plays of it stops, YouTube's Home
    t.keys("\x1b\x1b", None, 0.5)
    assert t.wait(lambda: "Example" not in t.line(0) and "› Home" in
                  t.line(0)), t.text()
    assert "YouTube" in t.line(0) and "▶" not in t.line(0)
    t.keys("4", "Settings")
    down_to(t, "Update now")
    t.pump(None, 0.5)
    assert "Flag:" not in t.text()
    t.keys("1", None, 0.3)
    # Alt+7 does nothing while it is closed
    t.keys("\x1b7", None, 0.3)
    assert "Example" not in t.line(0)
    # the passphrase opens it again, its settings kept (sealed)
    t.keys("\x1b6", "Countries")
    t.keys("/", "Find a radio station")
    t.keys(PHRASE + "\r", "Example video 1")
    t.keys("4", "Settings")
    down_to(t, "Flag: True")
    t.keys("1", None, 0.3)
    t.keys("q", None, 0.5)
    t.pump(None, 2)
    # nothing of it anywhere: not in the history, the log, the last site
    data = tmp_path / "home" / ".local" / "share" / "vts"
    cache = tmp_path / "home" / ".cache" / "vts"
    for d in (data, cache):
        for f in d.rglob("*") if d.exists() else ():
            if f.is_file():
                body = f.read_bytes()
                assert b"Example" not in body and b"example.invalid" \
                    not in body, f
    assert (data / "addon-key.json").exists()


def test_kept_here_and_downloads(app, tmp_path):  # noqa: F811
    # + keeps a video in a temporary playlist (in memory), 3 shows it, D
    # downloads it, or all of a page; nothing of it noted anywhere
    path = tmp_path / "addons.bin"
    path.write_bytes(addons.pack(addons._folder_payload(
        os.path.join(FIXTURES, "addon")), MASTER, n=1 << 10))
    t = app(VTS_ADDONS=str(path))
    t.keys("\x1b6", "Countries")
    t.keys("/", "Find a radio station")
    t.keys(MASTER + "\r", "A new passphrase")
    t.keys(PHRASE + "\r", "The same once more")
    t.keys(PHRASE + "\r", "Example video 1")
    t.keys("+", "In the temporary playlist (1)")
    t.keys("+", "Already in the temporary playlist")
    t.keys("j+", "In the temporary playlist (2)")
    t.keys("3", "Temporary playlist")
    assert t.wait(lambda: "Example video 2" in t.text()), t.text()
    t.keys("D", "Download all of Temporary playlist (2)")
    t.keys("\r", "Downloading all of Temporary playlist (2")
    assert t.pump("Downloaded, in", 20), t.text()
    runs = [r for r in mpv_runs(app.log) if "--progress-template" in r]
    assert [r[-1] for r in runs] == ["https://example.invalid/watch/1",
                                     "https://example.invalid/watch/2"]
    for r in runs:
        assert r[r.index("-f") + 1] == "b" and \
            "--download-archive" not in r, r
    # a page: all its videos
    t.keys("1", "Example video 1")
    t.keys("D", "Download all of Home (2)")
    t.keys("\r", "Downloading all of Home (2")
    assert t.pump("Downloaded, in", 20), t.text()
    # closed: the temporary playlist is gone
    t.keys("\x1b\x1b", None, 0.5)
    assert t.wait(lambda: "Example" not in t.line(0)), t.text()
    t.keys("\x1b6", "Countries")
    t.keys("/", "Find a radio station")
    t.keys(PHRASE + "\r", "Example video 1")
    t.keys("3", "Nothing yet: + on a video")
    t.keys("q", None, 0.5)
    t.pump(None, 2)
    data = tmp_path / "home" / ".local" / "share" / "vts"
    for f in data.rglob("*") if data.exists() else ():
        if f.is_file():
            assert b"example.invalid" not in f.read_bytes(), f
    assert not (data / "downloaded.txt").exists()


def test_bundled_file(monkeypatch):
    # the one that comes with vts: sealed, as the code reads it
    monkeypatch.delenv("VTS_ADDONS", raising=False)
    with open(addons.bundled_path(), "rb") as f:
        d = json.loads(f.read())
    assert d["format"] == addons.FORMAT and d["n"] >= 1 << 14
    assert len(addons._unb64(d["salt"])) == 16
    assert addons.open_with("not its key") is None
