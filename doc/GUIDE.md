# Using vts

vts is YouTube in a terminal, without a Google account: search, watch,
browse channels, playlists and comments, keep favourite channels and be
told about their new videos. This guide goes through it in the order
you are likely to need it. [The manual page](vts.1) has the reference
(`man -l doc/vts.1`). It works the same on Linux and on Windows; where
they differ, it is said.

## Before you start

vts plays videos with [mpv](https://mpv.io) and gets them through
[yt-dlp](https://github.com/yt-dlp/yt-dlp), which needs
[deno](https://deno.com) to read YouTube's player and
[ffmpeg](https://ffmpeg.org) for the best qualities; on Linux,
notifications go through `notify-send`. [The README](../README.md#install)
says how to install them and vts, on Linux and on Windows. On Windows,
one line in PowerShell does all of it:

```powershell
irm https://raw.githubusercontent.com/ifupauline/vts/main/install.ps1 | iex
```

For yt-dlp, prefer its own release over the distribution's package,
which is often too old for YouTube: download the `yt-dlp` program from
its releases page into `~/.local/bin` and make it executable. vts then
keeps it up to date (see [Keeping up to date](#keeping-up-to-date)).

The app says what is missing when it starts. To check everything:

```console
$ vts doctor
```

Each line says `ok`, `--` (not set up, which is fine), `!!` (works, but
look at it) or `XX` (doesn't work), and what to do about it.

## The app

Run `vts` alone. The screen has a top bar (the sites, where you are,
what downloads), the list, a line of what plays while something does,
and a line of keys at the bottom. `?` shows all the
keys, named the same on every site (`r` is always refresh: the page
again, and on a Home what is new); `q` goes back, and quits from one of
the four sections:

- `1` **Home**: the videos you were watching and stopped in the middle
  of, then the latest videos of your favourite channels. `r` (refresh)
  looks for new ones.
- `2` **Favourites**: your channels. `N` adds one by its @handle or link,
  `n` turns its notifications on or off, `S` whether its Shorts count,
  `g` puts it in a group, `i` imports a subscriptions file and `e`
  exports them (OPML, or CSV when the name ends in `.csv`). On Twitch,
  SOOP, SoundCloud and YouTube Music, `2` is their favourite channels the
  same way: `N`
  adds one by its name or link, `n` turns its notifications on or off,
  `g` groups it, `-` removes it, `i` and `e` import and export them (as
  CSV), Enter opens its page.
- `3` **Library**: Watch later, your own playlists, your downloads and
  the history.
- `4` **Settings**: each setting with what it does and the values it
  takes, in sections (General, then one for each site: YouTube,
  Twitch, SOOP, SoundCloud, YouTube Music, Radio); Enter changes the
  selected one (from a menu, or typed), `d` puts it back to its default,
  and it is saved in the settings file at once. At the bottom, the checks in the background (on or off),
  "Check now", which tries everything as `vts doctor` does, and "Update
  now", which does what `vts update` does. Nothing needs a file edited
  by hand.

`L` (from anywhere) is **Live now**: who of your favourites is live,
on YouTube, Twitch and SOOP together, a heading for each site. Enter or
`p` plays a stream, `c` opens its channel, `r` (refresh) asks again.
The
`live_sites` setting says which sites it asks (YouTube is the slowest:
one question for each favourite channel).

![Live now: your favourites live on YouTube, Twitch and SOOP](screenshots/live.svg)

The top bar names six sites: YouTube, Twitch, SOOP, SoundCloud,
YouTube Music ("YT Music") and Radio. `b` goes to the next one, in its
own colours (YouTube red, Twitch purple, SOOP blue, SoundCloud orange,
YouTube Music light red, Radio green), and Alt+1 to Alt+6 straight to
one, back where you left it;
the `start_site` setting says which one vts opens on, and the `sites`
setting leaves out of the bar (and of `b`) those you don't use.

**Twitch** is for its live streams. Its Home is your Twitch favourites:
those live now first (with their title, game, viewers on the right and
how long they have been on), then the past broadcasts you stopped in
the middle ("Continue watching") and the new past broadcasts of your
favourites ("New past broadcasts", those not watched to the end, as on
SOOP: see the `new_replays` setting), then the others, greyed, with
when they were last live; it asks again each time you come back to it,
and with `r`. `/` finds a channel by its name (or opens
a link to it, `https://www.twitch.tv/...`, typed on any site); Enter
shows a channel, `f` keeps it, `-` (or `f` again) lets it go.

A Twitch channel's page has its live stream, then **tabs** (Tab or
`[`/`]`): its past broadcasts, highlights and clips (the most watched
first), the 100 newest of each (`twitch.tabs` chooses the tabs, uploads
included). They play and download like YouTube's videos, in the
quality of `twitch.vod_quality`, resumed where you stopped; `/` keeps the ones whose title has these words. **`R` on a
live stream plays it from its start**, through the broadcast Twitch
records while it goes on (when the channel keeps its broadcasts);
`twitch.rewind = yes` makes `p` do that.

`/` also finds **categories** (games: `starcraft`), listed before the
channels, the most watched first. Enter on one lists everyone live in
it, the most watched first, more as you go down; `f` on a category (or
`F` on its list) keeps it at the bottom of the site's Home, `-` there
lets it go; its three most watched streams show under your favourites
("Top in StarCraft"; `category_streams` says how many, 0 for none).
They are kept in the `twitch.categories` setting, and
`twitch.languages = en,ko` keeps a category's list to streams in these
languages. SOOP's categories work the same way (`/ 스타`, kept in
`soop.categories`).

![Twitch's Home: favourites live now, then the others](screenshots/twitch.svg)

**SOOP** (sooplive.co.kr) works the same way, with the past broadcasts
(다시보기) of each channel: its Home is your SOOP favourites, those live
first, then the past broadcasts you stopped in the middle ("Continue
watching"), then the new past broadcasts of your favourites (those not
watched to the end; `r` (refresh) looks again, and `vts check` too: see the
`new_replays` setting), then the others. `/` finds a channel by its name or its id
(`momo130`), or opens a SOOP link; it also finds SOOP's videos with these
words in their title. A channel's page has its live stream if it is on,
then tabs (Tab or `[`/`]`, chosen by `soop.tabs`): its past broadcasts,
highlights, Catch, all its videos (uploads and clips too, each marked)
and its posts (방송국 게시판, read only), newest first, more as you go
down; `/` there finds the channel's videos by their title. Enter or `p`
plays one in the quality of `soop.vod_quality`, from where you stopped; `Q` picks another quality, `w` keeps it for later,
`d` downloads it. Without an account, vts can't play what SOOP keeps for
accounts: broadcasts for 19 and over, with a password, or for
subscribers only (they say so).

![A SOOP channel: its live stream, then its past broadcasts](screenshots/soop.svg)

**SoundCloud** (the fourth site, in orange: `b` or Alt+4) has no live
streams, so its Home is like YouTube's: the tracks you stopped in the
middle ("Continue listening"), then the newest tracks of your favourite
artists, newest first (`r`, refresh, looks for new ones). `/` finds
artists,
tracks, and playlists and albums, by their name, or opens a SoundCloud
link. An artist's page has tabs (`soundcloud.tabs`): its tracks, the most
played ones (Popular), albums, playlists, reposts and likes; Enter on a
playlist or an album shows all its tracks. Enter or `p` plays a track
(the sound only), resumed where you stopped; `P` plays the tab or the
album from there on; `d` downloads a track (as SoundCloud has it, or as
MP3, M4A, Opus or FLAC) and `D` a whole album, playlist or all of an
artist's tracks. `f` keeps an artist; `2` lists them, `n` there turns
their notifications on or off. Music that labels put on SoundCloud is
often streamed encrypted, for SoundCloud's own player only: vts marks
those tracks "protected" and can't play them. SoundCloud Go+ tracks play
as the 30 s preview SoundCloud gives without an account.

![A SoundCloud artist: its tabs, its most played tracks](screenshots/soundcloud.svg)

**YouTube Music** (the fifth site: `b` or Alt+5) works like SoundCloud.
Its Home is what you stopped in the middle, then the songs of your
favourite artists' newest releases (their latest albums and singles; `r`
(refresh) looks again). `/` finds artists, songs, albums and singles, and
playlists, or opens a music.youtube.com link. An artist's page has tabs
(`ytmusic.tabs`): its songs, albums, singles and EPs, music videos and
playlists; scrolling down a tab brings all of them where YouTube Music
has a page of them. Enter on an album or a playlist shows all its songs,
Enter on a song plays the album from there. Songs play as sound only;
music videos too, unless `ytmusic.video = yes`, and `Q` gives a video's
quality menu. `d` downloads a song (the sound, in the format you choose,
or the video) and `D` a whole album or playlist. Where YouTube Music has
no songs (it shows them only where they are licensed), its search falls
back to music videos. `Y` on a song (or while one plays) shows its
lyrics, when YouTube Music has them.

While a song or a track plays, mpv's window shows its picture (the
album's cover, the track's artwork); `sound_window = no` plays the sound
alone, without a window.

![A YouTube Music artist: its songs, albums and singles](screenshots/ytmusic.svg)

**Radio** (the sixth site: `b` or Alt+6) plays radio stations of the
whole world, from three free directories, with no account: Radio
Browser (some 50,000 stations, by country, region, genre or name),
Radio Garden (some 40,000, by city, as on its globe) and SomaFM (its own
channels, from San Francisco). Its Home shows what plays, then
**Browse**:

- **Countries**: each country with its number of stations; Enter shows
  its most listened stations, its cities (Radio Garden's) and its
  regions (Radio Browser's).
- **Genres**: jazz, rock, news, classical... from A to Z, with their
  number of stations (`o` puts the biggest first, and back); the tags
  that only say where a station is, or nothing, are left out.

Then your **favourite stations** (`f` on one), and those **played
lately** (`-` takes one away from either). `/` finds stations by name in
the three directories, SomaFM's channels first (by name, genre or
description; "soma" lists them all), and countries and cities by their
name; a radio.garden or somafm.com link opens its station.

Enter or `p` plays a station in the quality of the `radio.quality`
setting (the best one not above it); `Q` gives the station's qualities
(codec and bitrate: SomaFM's channels have up to four, and the stations
Radio Browser lists once for each quality are put together). If a stream
doesn't play, the next address and the next quality are tried by
themselves. What the station says it plays (the song and artist, the
show) is in the line of what plays, in mpv's window title, and above the Radio's
lists ("Now playing"), with the station's city, country and quality.

vts keeps only a station's id, never the address of its stream: that is
asked each time it plays (Radio Browser checks every station each day,
and Radio Garden's address sends to wherever the station streams
today), so a station that moves keeps playing.

`d` records a station live into your downloads folder until you stop it
(`X`, from any screen): first which of its streams, then
how, as broadcast (not re-encoded) or in MP3 or Opus at a bitrate below
the stream's (never above it: that would only make a bigger file), and
in one file or **a file a song**, cut where the station says a new
title ("001 Artist - Title.mp3"..., in a folder named after the station
and the time; `radio.split` makes it the default).

![The Radio: what plays, the places to browse, your stations](screenshots/radio.svg)

Live streams play through Streamlink,
which comes with vts and leaves Twitch's ads out: `p` in the quality of
the `twitch.quality` or `soop.quality` setting, `Q` in one you choose
(or the sound only), `V` changes it while it plays, and `d` records it
into your downloads folder until you stop it (`X`, from any screen) or
the stream ends.

`/` searches, from anywhere: your recent searches come first (Delete
forgets one), then as you type, suggestions come as on the website
(Tab or the arrows pick one); Enter searches, Esc (or Backspace when
nothing is typed) cancels. A link (of a video, a channel or a
playlist) or a channel's @handle opens what it names instead of
searching for its words; and when YouTube finds nothing for a word, vts
tries it as a channel's handle (`maetube0130`). The results open over where you were,
so Backspace goes back there. On the results, `F` sets the filters
YouTube offers, each shown with what it is set to: type, upload date,
duration, Prioritize (relevance or popularity) and features (live, 4K,
subtitles...; Enter turns each one on or off, ✓ marks the ones on).
YouTube dropped sorting by date or by rating and the last hour in 2025:
the upload date filter (today, this week) keeps the newest instead. In
every list, a live stream has a white on red LIVE
before its title, and one still to come a SOON.

![Search, with YouTube's suggestions while typing](screenshots/suggestions.svg)

Move with the arrows or `j`/`k` (`g`/`G` for the top and bottom), open
with Enter, go back with Backspace. Lists load more as you reach their
end. The mouse works too. Each video takes two lines: its title, with
its length on the right; then who, how many views and when (the channel
left out when the whole list is one channel's), with how far you got on
the right: "✓ watched", or a bar and the time you stopped at.
`compact = yes` puts each video on one line instead: the title, then its
length and when, in columns (where you stopped in the place of when),
twice as many on the screen.

On any video in a list:

| Key | |
| --- | --- |
| `p` | play it |
| `P` | play it and everything after it in the list |
| `a` | play the sound only (in the quality of the `sound_quality` setting) |
| `Q` | play it in a quality you choose: best, 4K (2160p) down to 144p, or the sound only, then high, medium or low |
| `u` | play it with the subtitles you choose, from those it has |
| `w` | add to Watch later |
| `A` | add to what plays, after the rest |
| `O` | play it beside what plays, in another player (up to four at once) |
| `+` | add to one of your playlists (or a new one) |
| `d` | download it: the video in a quality you choose, or the sound only (as YouTube has it, or as MP3, M4A, Opus or FLAC), then high, medium or low |
| `c` | go to its channel |
| `f` | make its channel a favourite |
| `y` | copy its link (in terminals that allow it) |

A **video page** shows the description (`D` for all of it), the number
of chapters (`t` to pick one and play from there), comments (`C`; `o`
switches between top and newest, and `comments = newest` puts the
newest first from the start; Enter opens the replies) and the videos up
next. With `dislikes = yes`, it also shows how many disliked the video:
YouTube hides that number, so it comes from Return YouTube Dislike, a
public service that estimates it (it then learns which videos you open,
nothing else).

With `sponsorblock = yes`, the parts of a video that people marked on
SponsorBlock are skipped while it plays ("Skipped the sponsor (30 s)"
at the bottom and in mpv's window), and cut out of what you download.
`sponsorblock_categories` says which parts: sponsors, self-promotion and
reminders to subscribe by default; intros, end cards, previews, the
talk in music videos and filler too, if you want. SponsorBlock only
learns the first four characters of a hash of each video played, never
which one.

A **channel** has its tabs (Videos, Shorts, Live, Playlists, Podcasts,
Posts: Tab or `[`/`]` to switch) and `/` searches inside it. Posts are
what the channel writes for its viewers, shown in full, with a line for
what they hold (a picture, a poll, a video: Enter opens it).
`channel_tabs = videos,live,posts` keeps only the tabs you want, in
their order. A channel without one of them (no podcasts) says so.

`D` downloads **all of a playlist**, or all of a channel's Videos,
Shorts or Live tab (on its Playlists or Podcasts tab, the one chosen),
in the quality you pick from the menu: one job that goes through them,
the top bar showing which video of how many. Each goes into a folder of
its own named after it (`downloads_folders = no` puts them with the
others). Videos that can't be had (private ones) are skipped and
counted in the message at the end. vts remembers nothing of a download:
`D` on the same playlist again downloads all of it again, replacing the
files already there.

`D` works the same way on **your own playlists** and Watch later (in
the Library, `3`): all their videos, whatever their site, one after the
other, in a folder named after the playlist; live streams on now and
radio stations are left out (`d` records those). And on a **Twitch or
SOOP channel**, `D` downloads all the videos of the tab you are on
(past broadcasts, highlights, clips...), its pages read to the end
first; on a YouTube Music artist, all the songs or videos of the tab
(an album or a playlist chosen there: all of it). More than 50 videos:
vts asks first.

While a video plays, mpv has its own window and you keep browsing: a
line above the keys shows what plays, paused or not, a bar of how far it
is, the time, the volume (or "muted") and how many play beside it. Space pauses, `,` and `.` go back and
forward 10 seconds, `9` and `0` turn the volume down and up, `m` mutes,
`<` and `>` go to the previous and next video of the queue, `T` goes to
one of its chapters, `x` stops, and `V` goes on in another quality from
where it is (a live stream from now).

Several can play at once: `O` on a video (a live stream, a song, a
station) plays it in a player of its own beside what already plays, up
to four. The keys above act on one of them, the last one started; the
line of what plays shows it, with how many play beside it (`(+1)`). `W` lists them
all: Enter makes the keys act on the selected one, Space pauses it, `x`
stops it. When the one the keys act on ends or is stopped, they go to
another. The quality of the
settings (`quality`, 1080p unless you change it) is the one `p` uses and
the one the menus start on; when a video has nothing that high, the
best it has plays.

Subtitles: `u` lists those the video has, written for it or made by
YouTube (in the language spoken, and translated into yours), and while
a video plays, `u` changes them (or turns them off) and it goes on from
where it was. `subtitles = fr,en` in the settings picks them by
default.

Downloads go into your Downloads folder (or the one set with
`downloads = ~/Videos/YouTube` in the settings) and go on in the
background:
the top bar shows how far the first one is (with how many more), and a
message says when it is done, or why it failed. While one goes on, the
keys at the bottom show `X stop download`: `X`, from any screen (or a
click on the top bar's download), stops one: it asks first, or which
one when there are several ("All of them" too), then stops it at once,
yt-dlp and ffmpeg with it. What it left of the video it was on is
deleted, and nothing is remembered: downloading it again starts from
nothing, and a file already there is downloaded again over it. Videos
of a playlist finished before you stopped stay in the folder. A
recording keeps what it recorded, in its file. Quitting while one goes on asks first,
since it would stop it. **Downloads**, in the Library,
lists those under way (`-` stops one, after asking) and those done: Enter plays the
file, `o` says where it is, `-` takes it off the list (the file stays).
MP3, M4A, Opus and FLAC need ffmpeg (`sudo apt install ffmpeg`), as
does joining the picture and the sound of the higher qualities. Where you stop goes into the
history and the next time starts there.

### Thumbnails

In a terminal 100 columns wide or more, the selected result is shown on
the right with its thumbnail, its channel, length, views and age, how
far you got (a bar), the start of its description, and the keys that
work on it, drawn like the line of keys at the bottom (each key in a
small box). kitty, Ghostty, WezTerm, foot, Konsole,
iTerm2 and Windows Terminal show real pictures; other terminals get
coloured blocks: eight pixels a character in Windows Terminal, GNOME
Terminal and the other terminals built on VTE (Xfce Terminal, Tilix,
Terminator; VTE 0.80 or later), four elsewhere (drawn by
[chafa](https://hpjansson.org/chafa/) when it is installed). If the pictures don't show right (inside tmux, for
example), set the kind in the settings: `thumbnails = blocks`, or `no`
for none. `octants` (8 pixels a character) needs a font of 2024 or
later, such as Cascadia; if the blocks show as boxes or gaps, choose
`quarters` (4) or `half-blocks` (2).

## Favourite channels and new videos

Make a channel a favourite with `f` in the app (or `N` on the
Favourites screen, with its @handle or link), or:

```console
$ vts fav add @kurzgesagt
$ vts fav add -g Science https://www.youtube.com/@veritasium
```

Bring your YouTube subscriptions: in [Google Takeout](https://takeout.google.com)
export "YouTube and YouTube Music", subscriptions only, then

```console
$ vts fav import subscriptions.csv
```

(or `i` on the Favourites screen). OPML files from feed readers work too,
and `vts fav export` (or `e` on the Favourites screen) writes one.
Twitch's, SOOP's, SoundCloud's and YouTube Music's favourites export and
import as CSV:
`vts fav export --site twitch > twitch.csv` (or `--site all` for every
site, `--csv` for YouTube's as CSV), `vts fav import twitch.csv`, or `e`
and `i` on that site's Favourites screen.

For each favourite you can choose whether its new videos are notified
and whether its Shorts count: `n` and `S` on the Favourites screen, or
`vts fav set @kurzgesagt notify=no shorts=no`. `g` puts it in a group.

New videos come from each channel's public feed, the same one feed
readers use: no account, no key. To be told about them while vts isn't
open:

```console
$ vts check --install
```

checks every 30 minutes (`vts check --install 15` for every 15) with a
systemd timer of your user (on Windows, a scheduled task), and sends a
desktop notification for each new video, with two buttons where the
desktop has them: **Play** and **Watch later**. The first check of a
new favourite only notes what is already there. `vts check --uninstall`
stops it; Settings (`4`) turns it on and off too.

Run by hand, `vts check` notifies nothing: it prints what's new, a
heading for each site (YouTube, Twitch, SOOP, SoundCloud, YouTube
Music), and under it "New videos" (or tracks, songs, past broadcasts)
and "Live now", then a line with how many in all. `--notify` notifies
all the same; `notifications = no` stops the timer's notifications too.

Your favourite SoundCloud and YouTube Music artists are checked the same
way: each new track (on YouTube Music, a song of one of the artist's two
newest releases) is printed and notified like a new video (a track not
seen before; the first check notes what is there). So are the new past
broadcasts of your SOOP and Twitch favourites (`new_replays =
twitch,soop`, the default; `soop` for SOOP's only, nothing for none),
one question to the site for each favourite.

Run by hand, `vts check` then says which of your favourites are live
now, on YouTube, Twitch and SOOP (a YouTube channel live on many streams
at once shows its first three); `L` in the app shows the same. The
`live_sites` setting says which sites it asks. The timer doesn't ask who
is live, and neither does `vts check --no-live`.

To be **notified when a favourite goes live**, set `live_notify` (in
Settings, General) to the sites you want, `twitch,soop` for instance:
each run of the timer then asks who is live and sends one notification
for each stream that started since (once a stream, again for the next
one), with **Play** and **Open on Twitch** buttons. `n` on the
Favourites screen leaves a channel out, as for its new videos. Keep the
timer's minutes low (`vts check --install 5`) to hear of it sooner.

## Your library

Everything stays on your computer, in `~/.local/share/vts/vts.db` (on
Windows, `%LOCALAPPDATA%\vts\vts.db`): nothing is sent anywhere. Watch later and your playlists are in the
Library (`3`): `N` makes a new playlist, `R` renames it, `-` deletes it.
In a playlist or the history, `-` (or Delete) removes the selected video
and `C` clears the history.

From the command line: `vts later`, `vts list`, `vts history`.

## From the command line

Every screen of the app has a command that prints the same thing, for
scripts and quick looks:

```console
$ vts search -t video -d week -s views linux kernel
$ vts info dQw4w9WgXcQ
$ vts comments --newest dQw4w9WgXcQ
$ vts channel -t playlists @kurzgesagt
$ vts play -q 720 --subs fr,en dQw4w9WgXcQ
$ vts download -a -d ~/Music PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs
$ vts download --audio-format mp3 dQw4w9WgXcQ
$ vts download --audio-format mp3 --sound-quality low dQw4w9WgXcQ
$ vts play --sound-quality medium dQw4w9WgXcQ
$ vts subtitles dQw4w9WgXcQ
$ vts play --subs de-DE dQw4w9WgXcQ
```

On a terminal each result takes two lines; piped into another program,
it is one line of tab-separated fields; `--json` gives JSON.

## Settings

In the app, Settings (`4`) shows them, explained, and changes them. On
the command line, `vts config` shows them and where they come from,
`vts config --help` says what each one does and the values it takes,
and `vts config set quality 720` changes one. `vts config --init` writes
a settings file with every setting explained, to edit by hand. A setting
that can be left empty takes `nothing` (or `none`) for that, in the app
too: `vts config set new_replays nothing`. The file
is `~/.config/vts/config` (on Windows, `%APPDATA%\vts\config`):

```ini
# results in French, from France
language = fr
region = FR
# 720p at most, French then English subtitles
quality = 720
subtitles = fr,en
thumbnails = auto
# downloads here rather than in ~/Downloads
downloads = ~/Videos/YouTube
notifications = yes
updates = yes
```

| Setting | Values | Default |
| --- | --- | --- |
| `language` | fr, en-GB, pt-BR... | from `LANG` |
| `region` | FR, US... or empty | YouTube's guess |
| `quality` | best, 2160, 1440, 1080, 720, 480, 360, 240, 144, audio | 1080 |
| `sound_window` | yes, no: mpv's window shows when only the sound plays | yes |
| `steady_sound` | yes, no: the sound device keeps playing (silence) through seeks and pauses, so Bluetooth headphones don't start again late | yes |
| `audio_delay` | seconds, -2 to 2: the sound this much later (or earlier) than the picture; Ctrl and + or - in mpv's window try other values | 0 |
| `precise_seeking` | yes, no: every seek to the exact point, picture and sound together (no: to the nearest keyframe, and YouTube's sound can run ahead) | yes |
| `hardware_decoding` | yes, no: the graphics card decodes the videos, live streams too (mpv's `hwdec=auto-safe`) | yes |
| `video_codec` | vp9, h264, av1, any: the kind of YouTube video played and downloaded, when there's a choice (AV1 needs a recent graphics card: elsewhere big videos stutter, the picture behind the sound) | vp9 |
| `sound_quality` | high, medium (about 128 kbit/s), low (about 64 kbit/s): the sound only, played or downloaded | high |
| `subtitles` | languages for mpv, or empty | none |
| `player` | the program that plays | mpv |
| `downloader` | the program that downloads | yt-dlp |
| `notifier` | the program that notifies (Linux) | notify-send; on Windows, its own notifications |
| `downloads` | the folder for downloads, `~/Videos/YouTube` or `/media/disk/videos` | your Downloads folder |
| `notifications` | yes, no: the timer's notifications of what `vts check` finds new (videos, tracks, songs, past broadcasts, who goes live) | yes |
| `compact` | yes, no: lists of videos one line each | no |
| `thumbnails` | auto, blocks, octants, quarters, half-blocks, sixel, kitty, iterm2, no | auto |
| `comments` | top, newest: the order comments come in | top |
| `dislikes` | yes, no: dislikes on the video page (Return YouTube Dislike) | no |
| `sponsorblock` | yes, no: skip what SponsorBlock marked, cut it out of downloads | no |
| `sponsorblock_categories` | some of sponsor, selfpromo, interaction, intro, outro, preview, music_offtopic, filler | sponsor,selfpromo,interaction |
| `channel_tabs` | a channel's tabs to show, with commas | videos,shorts,live,playlists,podcasts,posts |
| `downloads_folders` | yes, no: `D` puts a playlist in a folder of its own | yes |
| `updates` | yes, no | yes |
| `live_sites` | some of youtube, twitch, soop: the sites `L` and `vts check` ask who is live | youtube,twitch,soop |
| `live_notify` | some of youtube, twitch, soop, or nothing: a notification when a favourite goes live | nothing |
| `category_streams` | 0 to 10: the most watched streams of each kept category on Twitch's and SOOP's Home | 3 |
| `new_replays` | some of twitch, soop, or nothing: `vts check` looks for the favourites' new past broadcasts | twitch,soop |
| `sites` | the sites in the top bar, that `b` goes through | youtube,twitch,soop,soundcloud,ytmusic,radio |
| `start_site` | youtube, twitch, soop, soundcloud, ytmusic, radio, last (the one you quit on) | youtube |
| `twitch.quality` | best, 1080, 720, 480, 360, 160, audio: live streams (from their start too, `R`) | best |
| `twitch.vod_quality` | the same: past broadcasts, highlights, uploads, clips | best |
| `twitch.low_latency` | yes, no: a few seconds closer to live | no |
| `twitch.categories` | the categories on Twitch's Home (`f` on one keeps it) | none |
| `twitch.tabs` | a channel's tabs: past, highlights, uploads, clips | past,highlights,clips |
| `twitch.rewind` | yes, no: `p` plays a live stream from its start | no |
| `soop.tabs` | a channel's tabs: past, highlights, catch, all, posts | all five |
| `soundcloud.tabs` | an artist's tabs: tracks, popular, albums, playlists, reposts, likes | all six |
| `ytmusic.tabs` | an artist's tabs: songs, albums, singles, videos, playlists | all five |
| `ytmusic.video` | yes, no: music videos play with their picture | no |
| `radio.quality` | best, 320, 256, 192, 128, 96, 64, 32: the highest bitrate (kbit/s) a station plays in | best |
| `radio.split` | yes, no: `d` on a station records a file a song by default | no |
| `twitch.languages` | languages of a category's streams: `en,ko`, or nothing for all | all |
| `soop.categories` | the categories on SOOP's Home | none |
| `soop.quality` | best, 1080, 720, 540, 360, audio: live streams | best |
| `soop.vod_quality` | the same: past broadcasts | best |

## Keeping up to date

YouTube changes its pages often, and a program that reads them has to
follow. vts does it on its own, and keeps itself up to date too:

- once a day, the app and `vts check` fetch the latest description of
  where things are in YouTube's answers from vts' repository. It is
  kept only if it is complete and newer than the one in use. The same
  for the other sites' (`twitch.json`, `soop.json`, `soundcloud.json`,
  `ytmusic.json`, `radio.json`: where the radio directories are);
- once a day, the app asks GitHub for the latest vts. A newer one is
  installed after you quit, in the background (Windows can't replace a
  running program), by pip in vts' own environment; the next start
  says "vts was updated", or why it couldn't;
- once a week, Streamlink is updated after you quit, and yt-dlp is told
  to update itself, if you installed it yourself (vts leaves the
  system's packages to the system).

`vts update` does it all now (`--rules`, `--yt-dlp` or `--vts` for one
of them). `updates = no` in the settings, or `--offline` on the command
line, turns it off. Only a vts installed from GitHub with pipx (as the
install line does) updates itself; one run from its source, or
installed to be edited, is left alone.

## When something goes wrong

Start with `vts doctor`, then:

- **"YouTube is refusing requests from this network for a while"**:
  YouTube's automated traffic check, on some networks (VPNs, shared
  addresses). It passes on its own; try again later.
- **A video doesn't play**: vts says why ("mpv played nothing: ..."),
  from mpv's log, kept in `~/.cache/vts/mpv.log`. Most often yt-dlp is
  missing or too old for YouTube's latest change (distribution packages
  often are): `vts update --yt-dlp`, or install yt-dlp's own release.
  vts has mpv use the yt-dlp it finds in your `PATH` (setting
  `downloader`), not another one mpv might pick.
- **Results are missing or empty**: YouTube changed something.
  `vts update --rules`; if that isn't enough, a newer vts is needed.
- **No notifications**: `vts doctor` says whether `notify-send` is
  there and whether the timer is set up; `vts check` run by hand prints
  what it finds.
- **"yt-dlp needs deno"**: recent yt-dlp versions read YouTube's player
  with a JavaScript runtime; install [deno](https://deno.com).
- **On Windows, mpv isn't found**: give its place,
  `vts config set player "C:\Program Files\MPV Player\mpv.exe"`.
- **More detail**: `vts -v` says what happens. The app writes its
  messages to `~/.cache/vts/vts.log` (on Windows,
  `%LOCALAPPDATA%\vts\cache\vts.log`).

## What vts can't do

Without an account some things are out of reach: liking, commenting,
subscribing on YouTube's side (favourites are vts' own), YouTube's
personal recommendations, age-restricted and members-only videos.
