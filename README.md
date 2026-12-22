# VTS, the Video Terminal Shell

YouTube, Twitch, SOOP, SoundCloud, YouTube Music and the world's radio
stations in your terminal, **with no ads, and everything downloadable in
the format you want**: videos up to 4K, the sound as MP3, M4A, Opus or
FLAC, whole playlists, channels, albums and past broadcasts, with one
key; radios recorded live, a file a song. No account, no
recommendations. For Linux and Windows.

![Search results, with the selected video and its thumbnail on the right](doc/screenshots/search.svg)

Run `vts` for the full screen app, or give it a command for scripts and
quick looks. Videos and streams play in [mpv](https://mpv.io) while you
keep browsing.

## Why vts

- **No ads.** YouTube videos play without ads, and Twitch streams too
  (through Streamlink, which comes with vts): no pre-rolls, no
  mid-rolls, no "commercial break in progress". No ad blocker needed.
- **Download anything, in any format.** `d` on a video, a track, a song
  or a past broadcast, then pick: the video in the quality you want, or
  only the sound as MP3, M4A, Opus or FLAC. `D` takes a whole YouTube
  playlist or channel, a SoundCloud artist or album, a YouTube Music
  album, a Twitch or SOOP channel's tab, or one of your own playlists, in
  one go (skipping what you already have). Twitch and SOOP
  past broadcasts and clips download too, and `d` on a live stream
  records it to a file while it runs. The same keys on all the sites.
- **No algorithm.** No recommendations, no trending, no autoplay into
  what someone else chose for you, no endless feed built to keep you
  watching. You see what you searched for and what your favourite
  channels posted, newest first. That's it.
- **A calm screen.** Plain text in your terminal, a few quiet colours.
  No animations, no flashing emotes, no chat flying by, no previews that
  start playing by themselves: easy on the eyes, and on people sensitive
  to flashing images.
- **No account, nothing collected.** You never sign in anywhere. Your
  favourites, history, Watch later and playlists stay on your computer,
  and vts sends no telemetry.
- **Six sites, one place.** One list of favourites, one history, and one
  `L` screen that shows who is live right now on YouTube, Twitch and
  SOOP. `b` goes from one site to the next, Alt+1 to Alt+6 straight to
  one.
- **The world's radios.** Some 50,000 stations by country, city, genre
  or name, as on Radio Garden, with SomaFM's channels: pick the stream's
  quality, see what plays (the song, the show) and where the station is,
  record it live, in one file or a file a song, never in a higher
  bitrate than it broadcasts. Where a station streams from is asked each
  time it plays, so one that moves still plays.
- **Told, not hooked.** A desktop notification for each new video,
  track or past broadcast of your favourites, and (if you want) when one
  goes live, even with vts closed. Nothing else.
- **No sponsor reads, if you like.** With the `sponsorblock` setting,
  the parts of YouTube videos that people marked on SponsorBlock
  (sponsors, "like and subscribe"...) are skipped, and left out of
  downloads.
- **Light and fast.** A terminal and mpv: it runs fine on an old laptop,
  everything is a key away, and the mouse works too.
- **Keeps itself up to date.** When a site changes its pages, vts picks
  up the fix by itself within a day; vts, yt-dlp and Streamlink update
  themselves too.
- **Yours to change.** Open source (Apache-2.0). Missing a feature? Fork
  the repository and add it.

## What each site has

| | YouTube | Twitch | SOOP | SoundCloud | YouTube Music | Radio |
| --- | --- | --- | --- | --- | --- | --- |
| Search | videos, Shorts, channels, playlists, live; the website's filters; suggestions | channels, categories | channels, categories, past broadcasts by title | artists, tracks, playlists, albums | songs, albums, singles, artists, playlists | stations, countries, cities |
| Your Home | new videos of your favourites | who is live, the rest greyed | who is live, new past broadcasts, those to finish | new tracks of your artists, with their length | new releases of your artists | what plays, favourite stations, those played lately |
| Watch or listen | any quality to 4K, subtitles, speed, chapters, sound only, SponsorBlock | live without ads, low latency, from its start; past broadcasts, highlights, clips | live, past broadcasts (다시보기), highlights, Catch | the sound, with the track's picture | songs with their cover, music videos, lyrics | the quality you pick, what plays now, another quality if it fails |
| Browse | a channel's Videos, Shorts, Live, Playlists, Podcasts, Posts; search in it | a channel's past broadcasts, highlights, uploads, clips | a channel's past broadcasts, highlights, Catch, all videos, posts and notices | an artist's tracks, popular, albums, playlists, reposts, likes | an artist's songs, albums, singles & EPs, videos, playlists | countries, their cities and regions, genres A to Z |
| Download | videos, sound, whole playlists and channels | past broadcasts, clips; record live | past broadcasts; record live | tracks, whole albums and artists | songs, whole albums and playlists | record live, a file a song |
| Notifications | new videos; going live | going live | going live; new past broadcasts | new tracks | new releases | |
| Also | comments (top or newest), dislikes (Return YouTube Dislike), Google Takeout import | categories by language | categories | | | from Radio Browser, Radio Garden and SomaFM |

Resumed where you stopped, everywhere. Every site's favourites export and
import (OPML or CSV).

## And also

- **Thumbnails in the terminal,** as pictures where the terminal can show
  them (kitty, Ghostty, WezTerm, foot, Konsole, iTerm2, Windows
  Terminal), in coloured blocks elsewhere.
- **mpv does the playing:** a queue that plays on, the video inside the
  terminal if you want, seek, volume, chapters and quality from vts' keys
  while it plays. Its window shows for the sound only too, with the
  song's picture (or not: the `sound_window` setting).
- **Settings explained, changed in the app.** Every setting says what it
  does and which values it takes, and changes on the Settings screen
  (`4`), with "Check now" and "Update now" there too: no file to edit by
  hand. Sites you don't use can be left out of the top bar.
  `vts config --help` explains them on the command line.
- **Your library, on your computer.** History, Watch later and your own
  playlists, never sent anywhere.

Some things need a Google account and stay out of reach: liking,
commenting, subscribing on YouTube's side, YouTube's own recommendations,
age-restricted and members-only videos.

## Using it

| | |
| --- | --- |
| ![Home: the new videos of your favourite channels](doc/screenshots/home.svg) | ![A video page: description, chapters and what comes next](doc/screenshots/video.svg) |
| ![Search suggestions as you type](doc/screenshots/suggestions.svg) | ![Settings: each one explained, changed in place](doc/screenshots/settings.svg) |
| ![Twitch: your favourite channels, the live ones first](doc/screenshots/twitch.svg) | ![SOOP: a channel, live now, and its past broadcasts](doc/screenshots/soop.svg) |
| ![SoundCloud: an artist, its tabs, its most played tracks](doc/screenshots/soundcloud.svg) | ![YouTube Music: an artist, its songs, albums and singles](doc/screenshots/ytmusic.svg) |
| ![Live now: your favourites live on YouTube, Twitch and SOOP](doc/screenshots/live.svg) | ![The Radio: what plays, the places to browse, your stations](doc/screenshots/radio.svg) |

In the app, `?` shows the keys. The main ones:

| Key                 | What                                              |
| ------------------- | ------------------------------------------------- |
| `1` `2` `3` `4`     | Home, Favourites, Library, Settings               |
| `b`                 | the next site: YouTube, Twitch, SOOP, SoundCloud, YouTube Music, Radio |
| Alt+`1` to `6`      | YouTube, Twitch, SOOP, SoundCloud, YouTube Music, Radio |
| `L`                 | Live now: your favourites live on YouTube, Twitch and SOOP |
| `/`                 | search (recent searches, suggestions as you type, `F` for filters; Esc cancels); a link or an @handle opens what it names, a handle without its @ is found too |
| Enter, Backspace    | open, back                                        |
| `p` `P` `a`         | play, play all from here, sound only              |
| `Q`                 | play in a quality you choose (144p to 4K, or the sound only: high, medium or low; always a menu, even when a site has one quality) |
| `u`                 | choose the subtitles (also while it plays)        |
| `d`                 | download the video in a quality, or the sound (high, medium or low quality); on a Twitch or SOOP live stream or a radio station, record it until you stop it |
| `R`                 | a Twitch live stream from its start |
| `Y`                 | the lyrics of a YouTube Music song (or of the one playing) |
| `w` `+` `A`         | Watch later, add to a playlist, add to what plays |
| `O` `W`             | play beside what plays (up to 4), what plays: choose, pause, stop each |
| `c` `f` `y`         | the channel, favourite it, copy the link          |
| `C` `t` `D`         | on a video: comments, chapters, whole description |
| `D`                 | on a playlist (yours too) or a channel: download all of it (the channel's tab, on every site) |
| Space `<` `>` `x`   | while playing: pause, previous, next, stop        |
| `,` `.` `9` `0` `m` | while playing: back, forward 10 s, volume, mute   |
| `T` `V`             | while playing: a chapter, go on in another quality |
| `-`                 | remove from a list, the history, the favourites (`C` in the history clears it all) |
| `X`                 | stop a download or a recording at once, from any screen (or click on it in the top bar); shown with the keys at the bottom while one goes on |
| `r`                 | refresh (on a Home, also new videos, tracks, past broadcasts, who is live) |
| `N` `i` `e`         | on Favourites (each site has its own): add a channel (@handle, name or link), import, export |
| `q`                 | back, and quit from a section                     |

The mouse works too: click to select, double-click to open, the wheel to
scroll.

Everything in the app also has a command:

```console
$ vts search -t video -d week -s views linux kernel
$ vts search -f live,4k lofi radio
$ vts search --json --pages 3 linus torvalds
$ vts info https://youtu.be/dQw4w9WgXcQ
$ vts comments --newest --replies dQw4w9WgXcQ
$ vts channel -t shorts @kurzgesagt
$ vts channel --search "black hole" @kurzgesagt
$ vts playlist PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs
$ vts fav add -g Science @kurzgesagt
$ vts fav import subscriptions.csv   # from Google Takeout
$ vts play dQw4w9WgXcQ                # resumes where you stopped
$ vts play -a -s 1.5 PLFs4vir_WsTxontcYm5ctqp89cNBJKNrs
$ vts download -q 720 -d ~/Videos dQw4w9WgXcQ
$ vts download --audio-format mp3 -d ~/Music dQw4w9WgXcQ
$ vts download --audio-format mp3 --sound-quality medium dQw4w9WgXcQ
$ vts subtitles dQw4w9WgXcQ           # then: vts play --subs de-DE ...
$ vts check                           # what's new and who is live, by site
$ vts check --install                 # new videos notified every 30 minutes
$ vts doctor                          # does everything work?
```

New videos come from each favourite's public feed: no account, no API
key. Favourites, history, Watch later and your playlists stay in
`~/.local/share/vts/vts.db` (on Windows, `%LOCALAPPDATA%\vts`). Results
come in the language and country of your system, or those set in the
settings (`vts config --help` lists them).

[The guide](doc/GUIDE.md) goes through all of it, [the manual
page](doc/vts.1) is the reference (`man -l doc/vts.1`), and `vts doctor`
says what to fix when something doesn't work:

```console
$ vts doctor
vts 1.0.0
  ok  settings     /home/me/.config/vts/config
  ok  library      /home/me/.local/share/vts/vts.db: 12 favourite channels, 3 playlists
  ok  player       mpv v0.38.0
  ok  yt-dlp       2026.11.10
  ok  deno         deno 2.5.6
  ok  ffmpeg       /usr/bin/ffmpeg
  ok  notifier     /usr/bin/notify-send
  ok  timer        new videos checked by /home/me/.config/systemd/user/vts-check.timer
  ok  rules        revision 2026112501, built in; updates on, checked 3 h ago
  ok  search       20 results, web client 2.20261111.01.00
  ok  video page   20 videos up next, comments
  ok  feeds        15 videos from Kurzgesagt – In a Nutshell
  ok  suggestions  10
  ok  thumbnails   kitty, for this terminal
Everything works.
```

## Keeping up to date

Nothing to do by hand: vts keeps itself and what it uses up to date.

- YouTube changes its pages often. Where vts finds each piece of
  information is described in a data file, and once a day the app (or
  `vts check`) fetches the latest one from this repository, checks it,
  and keeps it only if it is complete and newer. The other sites'
  descriptions (`twitch.json`, `soop.json`, `soundcloud.json`,
  `ytmusic.json`, `radio.json`) are kept up to date the same way.
- Once a day the app asks GitHub whether there is a newer vts. If there
  is, it is installed after you quit the app, in the background, and
  the next start says so ("vts was updated").
- Once a week, Streamlink is updated after you quit, and yt-dlp is told
  to update itself when you installed it yourself rather than through
  your system's packages.

`vts update` (or "Update now" in the app's Settings) does it all now;
`updates = no` in the settings or `--offline` turns it off. Only a vts
installed from GitHub with pipx updates itself, not one run from its
source.

## Install

### Windows 10 or 11

One line in PowerShell installs everything vts needs (mpv, yt-dlp,
deno, ffmpeg, Python), then vts itself, and checks it all with `vts
doctor`:

```powershell
irm https://raw.githubusercontent.com/ifupauline/vts/main/install.ps1 | iex
```

Then open a new window and type `vts`. vts then updates itself (see
[Keeping up to date](#keeping-up-to-date)); the same line installs it
again if something went wrong. Windows Terminal is best: opened from one of its tabs, vts shows
the thumbnails as pictures (in a window started otherwise, as coloured
blocks, or as pictures with `thumbnails` set to `sixel` in the app's
Settings).

Or with [Scoop](https://scoop.sh), which brings mpv, yt-dlp, deno,
ffmpeg and Python too:

```powershell
scoop bucket add extras
scoop bucket add versions
scoop install https://raw.githubusercontent.com/ifupauline/vts/main/packaging/scoop/vts.json
```

Installed so, `scoop update vts` updates it (vts doesn't update itself).

### Linux

vts is a Python program (3.10 or later), installed with
[pipx](https://pipx.pypa.io). It uses [mpv](https://mpv.io) to play,
[yt-dlp](https://github.com/yt-dlp/yt-dlp) to get the videos (its own
release: distribution packages are often too old for YouTube, and vts
keeps this one up to date), [deno](https://deno.com), which yt-dlp needs
for YouTube, [ffmpeg](https://ffmpeg.org) for the best qualities and
MP3s, and `notify-send` for notifications. On Debian or Ubuntu:

```sh
sudo apt install pipx mpv ffmpeg libnotify-bin
curl -fsSL https://deno.land/install.sh | sh
curl -L https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp -o ~/.local/bin/yt-dlp
chmod +x ~/.local/bin/yt-dlp
pipx install git+https://github.com/ifupauline/vts
```

Then type `vts`. vts then updates itself (see
[Keeping up to date](#keeping-up-to-date)); `pipx reinstall vts` installs
it again if something went wrong.

On Arch Linux, `packaging/aur/PKGBUILD` builds a package of the latest
vts, with everything it needs from Arch's own packages:

```sh
git clone https://github.com/ifupauline/vts
cd vts/packaging/aur && makepkg -si
```

Run `makepkg -si` there again (after a `git pull`) to update it.

### Then

`vts doctor` says whether everything is there and what to fix.
[Uninstall](#uninstall) says how to remove it all.

[doc/DEVELOPERS.md](doc/DEVELOPERS.md) has the rest, and
[SECURITY.md](SECURITY.md) how vts handles what comes from the network.

## Where vts keeps its files

vts keeps everything in your own folders, readable by you only, and
sends nothing anywhere: no account, no telemetry.

### Windows

| What | Where |
| --- | --- |
| Settings (a text file) | `%APPDATA%\vts\config` |
| Library: favourites, history, Watch later, playlists, recent searches, the list of downloads (SQLite) | `%LOCALAPPDATA%\vts\vts.db` (with `vts.db-wal` and `vts.db-shm`) |
| The site you were on, for `start_site = last` | `%LOCALAPPDATA%\vts\last-site` |
| vts updating itself: the newer version to install when you quit (`vts-pending`), the one installed (`vts-commit`), what happened, said at the next start (`self-update.json`) | `%LOCALAPPDATA%\vts` |
| Cache, safe to delete: thumbnails (`thumbs`), the latest rules (`rules.json`) and descriptions of Twitch, SOOP, SoundCloud, YouTube Music and the radio directories (`twitch.json`, `soop.json`, `soundcloud.json`, `ytmusic.json`, `radio.json`), Radio Garden's cities (`radio-places.json`), SoundCloud's key (`soundcloud-key`), YouTube's web client version (`client`), when updates last ran (`checked-*`), yt-dlp's version (`yt-dlp-version`), the app's log (`vts.log`), mpv's (`mpv.log`) and Streamlink's (`streamlink.log`) | `%LOCALAPPDATA%\vts\cache` |
| Downloads, and recordings of live streams and radios | your Downloads folder, or the `downloads` setting |
| The program | `%USERPROFILE%\.local\bin\vts.exe`, and its Python environment in pipx's folder (`py -m pipx environment` says where), Streamlink (for Twitch's and SOOP's live streams) inside it |
| Check of new videos, only after `vts check --install` | a task named `vts-check` in Task Scheduler |

The install script also adds `%USERPROFILE%\.local\bin` to your PATH
(so that `vts` works in any window), and installs with winget the
programs that are missing: mpv (in `C:\Program Files\MPV Player`),
yt-dlp, deno and ffmpeg (in winget's own folders), Python and pipx.
Nothing else: no service, nothing at startup.

### Linux

| What | Where |
| --- | --- |
| Settings (a text file) | `~/.config/vts/config` |
| Library (SQLite) | `~/.local/share/vts/vts.db` (with `vts.db-wal` and `vts.db-shm`) |
| The site you were on, for `start_site = last` | `~/.local/share/vts/last-site` |
| vts updating itself (the same files as on Windows) | `~/.local/share/vts` |
| Cache, safe to delete (the same files as on Windows) | `~/.cache/vts` |
| mpv's connection while a video plays, removed after | `$XDG_RUNTIME_DIR/vts` |
| Downloads, and recordings of live streams and radios | `~/Downloads`, or the `downloads` setting |
| The program | `~/.local/bin/vts`, and its Python environment in pipx's folder (`pipx environment` says where), Streamlink inside it |
| Check of new videos, only after `vts check --install` | `~/.config/systemd/user/vts-check.service` and `vts-check.timer` |

The `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME` and
`XDG_DOWNLOAD_DIR` variables move them, and `vts -c FILE` reads the
settings from another file. `vts doctor` shows where the settings and
the library are.

## Uninstall

### Windows

In PowerShell, remove vts (the first line stops the check of new videos
in the background, if you turned it on):

```powershell
vts check --uninstall
py -m pipx uninstall vts
```

To delete your settings, favourites, history and playlists too (your
downloaded videos stay where they are):

```powershell
Remove-Item -Recurse -Force "$env:APPDATA\vts", "$env:LOCALAPPDATA\vts"
```

The install also added these programs; remove those you don't use for
anything else:

```powershell
winget uninstall shinchiro.mpv
winget uninstall yt-dlp.yt-dlp
winget uninstall yt-dlp.FFmpeg
winget uninstall DenoLand.Deno
py -m pip uninstall pipx
```

(ffmpeg is `Gyan.FFmpeg` if the install put that one; Python goes from
Settings, Apps, if you want.)

Installed with Scoop: `vts check --uninstall`, then `scoop uninstall
vts`.

### Linux

```sh
vts check --uninstall
pipx uninstall vts          # or, on Arch: sudo pacman -R vts-git
rm -r ~/.config/vts ~/.local/share/vts ~/.cache/vts   # your data, if you want
```

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).

YouTube is a trademark of Google LLC. vts is an independent project, not
affiliated with or endorsed by Google or YouTube.
