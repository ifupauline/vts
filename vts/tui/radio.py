# SPDX-License-Identifier: Apache-2.0
"""
The Radio's screens: its Home (what plays, the places to browse, the
favourite stations, those played lately), a list of countries, of a
country's cities and regions, of genres, of stations, and its search.
"""

import curses

from vts import sites
from vts.library import LibError
from vts.tui import draw as D
from vts.tui.screens import Screen

HOME_RECENT = 15


def site():
    return sites.get("radio")


def now_playing(app):
    """(station, what it plays now, where it is) of the radio playing, or
    None"""
    cur = app.player.current() if app.player else None
    if cur is None or not sites.is_radio(cur["id"]):
        return None
    return cur


def draw_now(app, y):
    """the station playing, what it plays, where: three lines from @y; the
    next line"""
    cur = now_playing(app)
    if cur is None:
        return y
    D.text(y, 1, "Now playing", app.cols - 2,
           D.pair(D.C_ACCENT) | curses.A_BOLD)
    D.text(y + 1, 2, "♪ " + (cur["now"] or "(the station says nothing of "
                             "what plays)"), app.cols - 4, curses.A_BOLD)
    D.text(y + 2, 2, " · ".join(x for x in (
        cur["title"], cur["channel"], cur["quality"]) if x), app.cols - 4,
        D.pair(D.C_DIM))
    return y + 4


class RadioHome(Screen):
    """what plays, where to look, the favourite stations, those played
    lately"""
    hints = ("Enter play  Q quality  d record  f favourite  - remove  "
             "/ search  r refresh  ? help")

    def __init__(self):
        super().__init__("Home")
        self.site = "radio"

    def load(self, app):
        from vts.sites.radio import node
        self.items = [
            node("countries", "Countries", views="their cities (Radio "
                 "Garden) and regions (Radio Browser)"),
            node("genres", "Genres", views="jazz, rock, news, classical..."),
        ]
        self.labels = {0: "Browse"}
        try:
            favs = app.lib.favs("radio")
            recent = app.lib.hist_list(HOME_RECENT, "radio")
        except LibError as e:
            app.failed(e)
            favs, recent = [], []
        if favs:
            from vts.rules import Item
            self.labels[len(self.items)] = "Favourite stations"
            self.items += [Item("channel", id=f.id, title=f.name,
                                channel=f.handle) for f in favs]
        kept = {it["id"] for it in self.items}
        rec = [w.item for w in recent if w.item["id"] not in kept]
        if rec:
            self.labels[len(self.items)] = "Played lately"
            for it in rec:
                it.kind = "channel"
            self.items += rec
        self.done = True

    def reload(self, app):
        self.load(app)

    def key(self, app, key):
        it = self.selected()
        if key in ("-", "DELETE") and it is not None and \
                sites.is_radio(it["id"]):
            # out of the favourites, or of what was played
            try:
                if any(f.id == it["id"] for f in app.lib.favs("radio")):
                    app.lib.fav_remove(it["id"])
                    app.say(f"{it['title']} is no longer a favourite")
                else:
                    app.lib.hist_remove(it["id"])
                    app.say(f"{it['title']} forgotten")
            except LibError as e:
                app.failed(e)
            self.load(app)
            return True
        return False

    def header(self, app, y):
        return draw_now(app, y)


class RadioList(Screen):
    """stations, countries, cities, regions or genres, from @load (a
    function giving [(label or None, items)]), and @more (offset -> Page)
    for the next stations"""
    hints = ("Enter open/play  Q quality  d record  f favourite  "
             "/ search  ? help")

    def __init__(self, title, load, more=None, intro=None):
        super().__init__(title)
        self.site = "radio"
        self._load = load
        self._more = more
        self.intro = intro
        self.done = more is None

    def reload(self, app):
        app.busy("Asking the radio directories...")
        try:
            parts = self._load()
        except sites.SiteError as e:
            app.failed(e)
            return False
        self.items, self.labels = [], {}
        for label, items in parts:
            if not items:
                continue
            if label:
                self.labels[len(self.items)] = label
            self.items += items
        self.done = self._more is None or not self.items
        return True

    def more(self, app):
        if self._more is None:
            return False
        try:
            p = self._more(len(self.items))
        except sites.SiteError as e:
            app.failed(e)
            return False
        seen = {it["id"] for it in self.items}
        new = [it for it in p.items if it["id"] not in seen]
        self.items += new
        return bool(new)

    def header(self, app, y):
        y = draw_now(app, y)
        if self.intro:
            D.text(y, 1, self.intro, app.cols - 2, D.pair(D.C_DIM))
            y += 2
        if not self.items:
            D.text(y + 1, 2, "Nothing here.", app.cols - 4, curses.A_BOLD)
            return y + 3
        return y


class GenreList(RadioList):
    """Radio Browser's genres, A to Z; o: the biggest first, and back"""
    hints = "Enter open  o A to Z / biggest first  / search  ? help"
    by_size = False

    def __init__(self, r):
        super().__init__("Genres", lambda: [(None, self.ordered(r.genres()))])
        self.set_intro()

    def ordered(self, items):
        if self.by_size:
            return sorted(items, key=lambda it: -(it["count"] or 0))
        return items

    def set_intro(self):
        self.intro = "Radio Browser's genres, " + (
            "the biggest first (o: A to Z)." if self.by_size else
            "A to Z (o: the biggest first).")

    def key(self, app, key):
        if key != "o":
            return False
        self.by_size = not self.by_size
        self.set_intro()
        if self.by_size:
            self.items = self.ordered(self.items)
        else:
            from vts.sites.radio import _plain
            self.items.sort(key=lambda it: (_plain(it["title"]),
                                            it["title"]))
        self.sel = self.top = 0
        return True


def open_node(app, it):
    """Enter on a country, a city, a region, a genre, or a place of Home"""
    r = site()
    kind = it["node"]
    if kind == "countries":
        s = RadioList("Countries", lambda: [(None, r.countries())],
                      intro="Every country with stations, by name: Enter "
                      "shows its cities and regions.")
    elif kind == "country":
        def load():
            cities, regions, top = r.country(it["cc"], it["title"])
            return [("Most listened", top[:20]), ("Cities", cities),
                    ("Regions", regions)]
        s = RadioList(it["title"], load)
    elif kind == "city":
        s = RadioList(it["title"], lambda: [(None, r.city(it["code"]).items)],
                      intro=f"The stations of {it['title']}"
                      + (f", {it['country']}" if it["country"] else "")
                      + ", as on Radio Garden.")
    elif kind == "region":
        s = RadioList(it["title"],
                      lambda: [(None, r.region(it["cc"], it["title"]).items)],
                      more=lambda n: r.region(it["cc"], it["title"], n))
    elif kind == "genres":
        s = GenreList(r)
    elif kind == "genre":
        s = RadioList(it["title"],
                      lambda: [(None, r.genre(it["code"]).items)],
                      more=lambda n: r.genre(it["code"], n))
    else:
        return
    if s.reload(app):
        app.push(s)


def search(app, query):
    """/ on the Radio: stations, countries and cities named so, in the
    three directories"""
    r = site()

    def load():
        stations, places = r.find(query)
        return [("Countries and cities", places), ("Stations", stations)]
    s = RadioList(f"Find: {query}", load)
    if s.reload(app):
        app.push(s)


def home(app):
    s = RadioHome()
    s.load(app)
    return s


