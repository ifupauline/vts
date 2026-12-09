# SPDX-License-Identifier: Apache-2.0
"""The Radio: its three directories (recorded answers of Radio Browser,
Radio Garden and SomaFM, tests/fixtures/youtube/radio-*), and its
recordings, of the fake server's station (/icy/station.mp3: three songs,
their titles as Icecast says them)."""

import json
import os
import shutil

import pytest

from vts import player, sites
from vts.sites import radio as R

FIP = "radio:rb.7b6aca3d-dfa3-47dd-9f57-820b04c3f339"
FIP_192 = "radio:rb.70ea44d2-ae95-4911-91ec-a2655b979950"
FIP_RG = "radio:rg.YNeGA5ua"
PARIS = "B7DS4V1m"


@pytest.fixture
def radio(youtube, monkeypatch, tmp_path):
    monkeypatch.setenv("VTS_RADIO_URL", youtube.url)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return R.Radio(R.load_description())


def test_countries(radio):
    got = radio.countries()
    names = [it["title"] for it in got]
    assert names == sorted(names, key=str.lower)
    fr = got[names.index("France")]
    assert fr.kind == "category" and fr["node"] == "country" and \
        fr["cc"] == "FR" and fr["views"] == "3,056 stations"
    # Radio Browser's long names made short; none without a code or station
    assert "United States" in names and \
        "The United States Of America" not in names
    assert "Nowhere" not in names and "Empty" not in names


def test_country(radio):
    cities, regions, top = radio.country("FR", "France")
    # its cities on Radio Garden, the biggest first
    assert [c["title"] for c in cities[:3]] == ["Paris", "Lyon", "Lille"]
    assert cities[0]["code"] == PARIS and cities[0]["views"] == \
        "697 stations" and all(c["country"] == "France" for c in cities)
    # its regions on Radio Browser, not the country itself
    assert regions[0]["title"] == "Paris" and regions[0]["cc"] == "FR"
    assert "France" not in [r["title"] for r in regions]
    # its most listened stations
    assert top[0]["title"] == "RTL" and top[0]["channel"] == "France"
    assert all(sites.is_radio(it["id"]) for it in top)


def test_country_without_cities(radio, youtube, monkeypatch):
    # Radio Garden not there: the regions and stations still
    monkeypatch.setattr(radio, "places", lambda: (_ for _ in ()).throw(
        sites.SiteError("Radio Garden: down")))
    cities, regions, top = radio.country("FR", "France")
    assert cities == [] and regions and top


def test_city_and_region(radio):
    paris = radio.city(PARIS).items
    assert len(paris) > 10
    assert paris[0]["id"].startswith("radio:rg.") and \
        paris[0]["channel"] == "Paris, France"
    assert paris[0]["where"] == "Radio Garden"
    with pytest.raises(sites.SiteError):
        radio.city("bad id/..")
    region = radio.region("FR", "Paris").items
    assert region[0]["title"] == "RTL 2" and region[0]["views"] == \
        "MP3 128 kbit/s"


def test_places_kept_a_day(radio, youtube, tmp_path):
    assert radio.cities("Japan")[0]["title"] == "Tokyo"
    path = next((tmp_path).rglob("radio-places.json"))
    kept = json.loads(path.read_text())
    assert {"id": PARIS, "title": "Paris", "country": "France",
            "size": 697} in kept
    # another vts: from the cache, not asked again
    other = R.Radio(R.load_description())
    path.write_text(json.dumps([{"id": "abcd1234", "title": "Kept",
                                 "country": "France", "size": 3}]))
    assert [c["title"] for c in other.cities("France")] == ["Kept"]


def test_genres(radio):
    got = radio.genres()
    names = [g["title"] for g in got]
    # A to Z, their number of stations to put the biggest first
    assert names == sorted(names, key=R._plain) and len(names) > 20
    pop = got[names.index("pop")]
    assert pop["code"] == "pop" and pop["views"] == "5,331 stations" and \
        pop["count"] == 5331
    biggest = sorted(got, key=lambda g: -g["count"])
    assert [g["title"] for g in biggest[:4]] == ["pop", "rock", "news",
                                                 "talk"]
    # not the tags that only say where, or nothing
    for where in ("usa", "united states", "south-america", "western-europe",
                  "germany", "méxico", "mexico", "spain", "radio", "fm",
                  "de", "br", "local"):
        assert where not in names, where
    jazz = radio.genre("jazz").items
    assert jazz[0]["title"] == "Classic Vinyl HD" and \
        jazz[0]["channel"] == "New York, United States"


def test_soma(radio):
    got = radio.soma()
    assert len(got) == 51
    gs = next(it for it in got if it["id"] == "radio:soma.groovesalad")
    assert gs["title"] == "Groove Salad" and gs["channel"] == \
        "San Francisco, United States" and gs["where"] == "SomaFM"
    # its qualities, the best first; 130 in a playlist's name is 128 AAC
    labels = [v["label"] for v in gs["variants"]]
    assert labels[0] == "MP3 256 kbit/s" and "AAC 128 kbit/s" in labels
    assert gs["views"] == f"MP3 256 kbit/s (and {len(labels) - 1} more)"
    assert all(v["playlist"].startswith("https://") for v in gs["variants"])


def test_find(radio):
    stations, places = radio.find("fip")
    # one FIP with its qualities, its sister stations, Radio Garden's
    assert stations[0]["id"] == FIP and stations[0]["title"] == "FIP"
    assert stations[0]["views"].endswith(" more)")
    assert FIP_RG in [it["id"] for it in stations]
    assert places == []
    stations, places = radio.find("lyon")
    assert [(p["title"], p["code"], p["node"]) for p in places] == [
        ("Lyon", "KXcDeFyY", "city")]
    assert stations
    # SomaFM's channels: by name, genre or description, first; all of
    # them by "soma"
    stations, _ = radio.find("groove salad")
    assert stations[0]["id"] == "radio:soma.groovesalad"
    stations, _ = radio.find("SomaFM")
    assert len(stations) == 51 and all(it["where"] == "SomaFM"
                                       for it in stations)
    assert len(radio.find("soma")[0]) == 51
    stations, _ = radio.find("ambient")
    assert stations[0]["where"] == "SomaFM" and \
        "radio:soma.groovesalad" in [it["id"] for it in stations]
    # a country by its name
    stations, places = radio.find("franc")
    assert places[0]["node"] == "country" and places[0]["title"] == \
        "France"


def test_station(radio):
    fip = radio.station(FIP)
    assert fip["title"] == "FIP" and fip["channel"] == "France"
    ids = [v["id"] for v in fip["variants"]]
    # all its qualities, the best first
    assert ids[0] == FIP_192 and FIP in ids and len(ids) >= 3
    assert fip["variants"][0]["label"] == "AAC 192 kbit/s"
    rg = radio.station(FIP_RG)
    assert rg["title"] == "FIP Radio" and rg["channel"] == "Paris, France"
    soma = radio.station("radio:soma.groovesalad")
    assert soma["title"] == "Groove Salad"
    assert radio.channel(FIP_RG)[1] is None
    for bad in ("radio:soma.nothing", "radio:rb.00000000-0000-0000-0000-"
                "000000000000", "youtube:abc"):
        with pytest.raises(sites.SiteError):
            radio.station(bad)


def test_streams(radio, youtube):
    # Radio Browser: the address it checked today, asked when it plays
    assert radio.streams({"id": FIP_192}) == ["http://radio-metadata.fr:8000/fip"]
    # Radio Garden: its address, which sends to the station's
    assert radio.streams({"id": FIP_RG}) == [
        youtube.url + "/radio/rg/ara/content/listen/YNeGA5ua/channel.mp3"]
    # SomaFM: the servers of its playlist
    gs = radio.station("radio:soma.groovesalad")
    got = radio.streams(gs["variants"][0])
    assert got[0] == "https://ice6.somafm.com/groovesalad-256-mp3" and \
        len(got) == 4
    with pytest.raises(sites.SiteError):
        radio.streams({"id": "radio:soma.groovesalad", "playlist": "x"})


def test_failover(youtube, monkeypatch):
    # Radio Browser's servers, one after the other
    monkeypatch.delenv("VTS_RADIO_URL", raising=False)
    d = R.load_description()
    r = R.Radio(d)
    asked = []

    def get(url, **kw):
        asked.append(url.split("/")[2])
        if url.startswith("https://de1."):
            raise sites.SiteError("Radio Browser: down")
        return [{"name": "Testland", "iso_3166_1": "TL", "stationcount": 1}]
    monkeypatch.setattr(r, "_get", get)
    assert [c["title"] for c in r.countries()] == ["Testland"]
    assert asked == ["de1.api.radio-browser.info",
                     "de2.api.radio-browser.info"]
    asked.clear()
    r.countries()
    assert asked == ["de2.api.radio-browser.info"]


def test_qualities_merged():
    def st(uuid, name, rate, home="https://www.radiofrance.fr/fip"):
        return R.rb_item({"stationuuid": uuid, "name": name,
                          "bitrate": rate, "codec": "AAC",
                          "homepage": home, "country": "France"})
    a = st("11111111-1111-1111-1111-111111111111", "FIP (128k)", 128)
    b = st("22222222-2222-2222-2222-222222222222", "FIP HiFi", 192000)
    c = st("33333333-3333-3333-3333-333333333333", "FIP", 64,
           home="https://another.example")
    got = R.group([a, b, c])
    assert len(got) == 2 and got[0]["title"] == "FIP"
    assert [v["kbps"] for v in got[0]["variants"]] == [192, 128]
    assert got[0]["views"] == "AAC 192 kbit/s (and 1 more)"
    assert R.base_name("Radio X - 320 kbps MP3") == "Radio X"
    assert R.base_name("128k") == "128k"
    assert R.kbps("bad") == 0 and R.kbps(128000) == 128
    assert R.quality_label("", 0) == "quality unknown"
    assert R.codec_name("aacp") == "AAC+" and R.codec_name("UNKNOWN") == ""
    assert R.parse_playlist("#EXTM3U\nhttp://a/x\nhttp://a/x\nhttps://b") \
        == ["http://a/x", "https://b"]


@pytest.mark.parametrize("text, ident", [
    ("https://radio.garden/listen/fip/YNeGA5ua", FIP_RG),
    ("https://radio.garden/visit/paris/B7DS4V1m", None),
    ("https://somafm.com/groovesalad/", "radio:soma.groovesalad"),
    ("https://somafm.com/", None),
    ("https://example.com/listen/fip/YNeGA5ua", None),
])
def test_links(radio, text, ident):
    assert radio.link(text) == ident


def test_ids():
    assert sites.site_of(FIP) == "radio" and sites.is_radio(FIP)
    for ident in (FIP, FIP_RG, "radio:soma.groovesalad"):
        assert sites.valid_video_id(ident) and sites.valid_channel_id(ident)
    for bad in ("radio:rb.nope", "radio:xx.abc", "radio:rg.a b",
                "radio:soma.", "radio:node.x"):
        assert not sites.valid_video_id(bad), bad
    assert not sites.is_radio("youtube:abc")
    assert R.where_of(FIP_RG) == ("rg", "YNeGA5ua")


def test_description(tmp_path):
    d = R.load_description()
    assert d["radio_browser"]["servers"] and d["countries"]
    for bad in (dict(d, radio_browser={"servers": []}),
                dict(d, radio_browser={"servers": ["a/b"]}),
                dict(d, radio_garden={"api": "http://x"}),
                dict(d, somafm={}), [1]):
        path = tmp_path / "radio.json"
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            R.load_description(str(path))


# --- recordings --------------------------------------------------------------

STATION = R.rb_item({"stationuuid": "44444444-4444-4444-4444-444444444444",
                     "name": "Test FM", "bitrate": 128, "codec": "MP3",
                     "country": "France", "state": "Paris"})


def record(youtube, folder, **kw):
    rec = player.RadioRecording(str(folder), STATION,
                                [youtube.url + "/icy/station.mp3"], **kw)
    assert rec.wait(60)
    return rec


def test_record_choices():
    v = {"label": "MP3 192 kbit/s", "kbps": 192}
    got = player.radio_record_choices(v)
    assert got[0] == ("As broadcast (MP3 192 kbit/s), not re-encoded",
                      "copy", None)
    # never above what the station sends
    assert [k for _, how, k in got if how == "mp3"] == [160, 128, 96, 64]
    assert [k for _, how, k in got if how == "opus"] == [160, 128, 96, 64,
                                                         48]
    assert len(player.radio_record_choices({"label": "HLS", "kbps": 0})) \
        == 1
    assert player.icy_title(b"StreamTitle='Band - Song';StreamUrl='';\0\0") \
        == "Band - Song"
    assert player.icy_title("StreamTitle='Café';".encode("latin-1")) == \
        "Café"
    assert player.icy_title(b"nothing") is None


def test_record_one_file_a_song(youtube, tmp_path):
    rec = record(youtube, tmp_path, split=True)
    assert rec.ok() and rec.status == 0 and rec.now == "Artist Three - Third"
    folder = rec.file()
    assert os.path.dirname(folder) == str(tmp_path) and \
        os.path.basename(folder).startswith("Test FM ")
    files = sorted(os.listdir(folder))
    assert files == ["001 Artist One - First Song.mp3",
                     "002 Artist Two - Second.mp3",
                     "003 Artist Three - Third.mp3"]
    # each song's sound, without the titles in between
    sizes = [os.path.getsize(os.path.join(folder, f)) for f in files]
    assert sizes == [12000, 12000, 8000]
    assert rec.progress.files == 3 and rec.progress.done == 32000


def test_record_one_file(youtube, tmp_path):
    rec = record(youtube, tmp_path)
    assert rec.ok() and rec.file().endswith(".mp3")
    assert os.path.dirname(rec.file()) == str(tmp_path)
    assert os.path.getsize(rec.file()) == 32000
    # another one: next to it, not over it
    again = record(youtube, tmp_path)
    assert again.file() != rec.file() and os.path.exists(again.file())


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_record_reencoded(youtube, tmp_path):
    rec = record(youtube, tmp_path, how="mp3", kbps=64)
    assert rec.ok() and rec.file().endswith(".mp3")
    assert os.path.getsize(rec.file()) > 0


def test_record_fails(tmp_path):
    rec = player.RadioRecording(str(tmp_path), STATION,
                                ["http://127.0.0.1:9/nothing"])
    assert rec.wait(30)
    assert not rec.ok() and rec.status == 1 and rec.progress.error
