"""An add-on for the tests: a made-up site with two videos, a search and
a setting."""

from vts import config, sites
from vts.rules import Item
from vts.tui.screens import Screen

META = ADDON.payload  # noqa: F821
KEY = META["key"]


class Site(sites.Site):
    key = KEY
    name = META["name"]

    def valid(self, ident, kind):
        site, what, name = sites.split(ident)
        return site == KEY and what == kind and name.isalnum()


def video(n):
    return Item("video", id=f"{KEY}:video:v{n}", title=f"Example video {n}",
                duration="1:00", channel="Someone",
                url=f"https://example.invalid/watch/{n}", private=True,
                format="b")


class List(Screen):
    hints = "Enter play  Esc Esc close"

    def __init__(self, title, items):
        super().__init__(title)
        self.items = items
        self.done = True

    def key(self, app, key):
        it = self.selected()
        if key in ("ENTER", "p") and it is not None:
            app.play([it], config.QUALITY_BEST)
            return True
        if key == "d" and it is not None:
            from vts import player
            from vts.tui.app import DownloadJob
            folder = app.downloads_folder()
            dl = player.Download(app.cfg.downloader, folder, it,
                                 config.QUALITY_BEST)
            app.downloads.append(DownloadJob(dl, it, folder, "Best"))
            app.say("Downloading")
            return True
        if key in ("w", "f", "+"):
            app.say("Nothing is kept here")
            return True
        return False


class Addon:
    key = KEY
    name = META["name"]
    short = META["short"]
    picture_hosts = ()

    def __init__(self):
        self.site = Site()
        self.theme = {256: (208, 215, 236), 8: ("YELLOW", "YELLOW", "BLACK")}

    def home(self, app):
        return List("Home", [video(1), video(2)])

    def search(self, app, q):
        app.push(List(f"Found: {q}", [video(3)]))

    def settings(self, app):
        def flip(app):
            ADDON.settings["flag"] = not ADDON.settings.get("flag")  # noqa
            ADDON.save_settings()  # noqa: F821

        def phrase(app):
            app.choose_passphrase(ADDON, again=True)  # noqa: F821

        out = []
        for title, does in ((f"Flag: {bool(ADDON.settings.get('flag'))}",  # noqa
                             flip), ("Change the passphrase", phrase)):
            it = Item("action", id=f"{KEY}:set:{len(out)}", title=title,
                      details="")
            it.data = does
            out.append(it)
        return out

    def lock(self, app):
        app.say("")


def setup(opened):
    return Addon()
