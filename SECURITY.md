# Security

## Reporting a problem

Please report security problems privately, through GitHub's "Report a
vulnerability" (Security tab of the repository), rather than in a public
issue. Say what an attacker can do and how to reproduce it; a fix is
worked on as soon as the report is understood.

## What vts protects against

vts shows text written by strangers (titles, descriptions, comments,
channel names) and hands identifiers to other programs. The design
assumes everything coming from the network is hostile:

- **Terminal escape sequences.** Every string from YouTube or from a
  feed goes through `text.clean()` before it reaches the terminal:
  control characters (C0 and C1, ESC included) and bidirectional
  overrides are removed, invalid UTF-8 becomes U+FFFD. A title can't
  move the cursor, change the window title, write to the clipboard or
  send keys back. Thumbnails are drawn by vts itself from decoded
  pixels (or by chafa from the cached picture), never by passing data
  from the network through.
- **Arguments to other programs.** mpv, yt-dlp, Streamlink, ffmpeg,
  chafa, notify-send, systemctl, and on Windows PowerShell (for
  notifications), schtasks and taskkill (to stop a download with the
  programs it started) are started directly (a list of arguments,
  never through a shell).
  Video, channel and playlist identifiers are checked against their
  exact format before use, and the addresses given to mpv and yt-dlp are
  built by vts from them, so an answer can't slip in an option or
  another site. Text in desktop notifications has its markup escaped.
- **Network.** HTTPS only to YouTube, i.ytimg.com, GitHub, Twitch's,
  SOOP's and SoundCloud's public APIs and pictures (SoundCloud's key is
  read from its mobile page and kept in the cache), YouTube Music's
  (music.youtube.com, as its website asks it), only with
  `sponsorblock = yes` sponsor.ajay.app (the first 4 characters of the
  SHA-256 of each video played, never the id itself) and, only with
  `dislikes = yes`,
  returnyoutubedislikeapi.com (the id of each video opened); on the
  Radio, the directories' public APIs (radio-browser.info's servers,
  radio.garden, api.somafm.com) and the stations' own servers, which
  may stream over plain `http`: what plays and what is recorded comes
  from the station, and only its sound is kept, through mpv, or
  written to a file as it arrives or through ffmpeg (an `https`
  request is never redirected to `http`); answers are size-limited, and
  timeouts and retries are bounded. YouTube's thumbnail addresses are
  made from video identifiers; the other sites' pictures (and the covers
  mpv shows for songs, kept in the cache) are taken from their answers
  only when they are https addresses on those sites' own picture hosts.
- **Parsing.** JSON and XML (expat, with document types refused, so no
  entity expansion) are read with size limits, and results are not
  looked for deeper than a limit; identifiers and links in them are
  validated before they are kept. Thumbnails (JPEG, PNG, WebP, GIF,
  AVIF, recognised by their first bytes) are decoded by Pillow with
  their file size (4 MB), sides (8192 pixels) and pixel count limited.
- **Files.** The library and what vts keeps in its cache are created
  readable by you only (0600, folders 0700, on Linux), and written
  atomically.
  Imported files (Takeout CSV, OPML) are treated like network data.

## Updates

The rules that describe YouTube's answers are fetched once a day over
HTTPS from this repository. They are data, never code: a file that
doesn't load, lacks something the program reads or isn't newer is not
used, and the rules built into the program remain the fallback. Turning
updates off (`updates = no`, `--offline`) keeps vts on its built-in
rules. yt-dlp is only told to update itself (`yt-dlp --update`, its own
update mechanism) when it is a file you can replace, not one installed
by the system.

The other sites' descriptions (`twitch.json`, `soop.json`,
`soundcloud.json`, `ytmusic.json`, `radio.json`: their API addresses,
queries and where things sit in the answers) are data too, fetched and
checked the same way.

vts updates itself: once a day it asks GitHub's API for the latest commit
of this repository's `main` branch, and after the app quits a helper has
pip install that commit (from `git+https://github.com/ifupauline/vts`,
or GitHub's archive when git is missing) into vts' own environment, and
upgrades Streamlink weekly. That is code from this repository run with
your rights, as when you installed vts; only a copy pip installed from
this repository updates itself, and `updates = no` or `--offline` turns
it off.

## What vts doesn't protect against

- mpv, yt-dlp, Streamlink and ffmpeg process the streams; their own
  security matters as much as vts'. Keep them up to date (vts updates
  yt-dlp and Streamlink on its own, see above).
- Someone who can write to your files (the settings, the library, the
  cache) can change what vts does, like for any program.
- Each site (YouTube, Twitch, SOOP, SoundCloud, the radio directories
  and stations) sees your IP address and what you watch or listen to,
  as it would in a browser without an account. vts sends no cookie but
  YouTube's consent answer, and no telemetry.
