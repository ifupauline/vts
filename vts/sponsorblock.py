# SPDX-License-Identifier: Apache-2.0
"""
SponsorBlock (sponsor.ajay.app), when the sponsorblock setting asks for
it: the parts of a YouTube video that people marked as sponsors,
self-promotion, reminders to subscribe..., skipped while it plays, and
cut out of downloads (by yt-dlp).

Only the first four characters of the video's id hashed (SHA-256) leave
vts: SponsorBlock answers for every video whose hash starts so, and vts
keeps the one it plays. Nothing else is sent, no account.
"""

import hashlib
import json
import os
import urllib.parse

from vts import http
from vts.rules import valid_video_id

API = "https://sponsor.ajay.app"
ANSWER_MAX = 1024 * 1024
TIMEOUT = 5.0

# what SponsorBlock calls each kind of part, and what people call it
CATEGORIES = {
    "sponsor": "sponsor",
    "selfpromo": "self-promotion",
    "interaction": "reminder to subscribe",
    "intro": "intro",
    "outro": "end cards",
    "preview": "preview",
    "music_offtopic": "non-music part",
    "filler": "filler",
}


def categories(cfg):
    """the kinds of parts to skip the settings ask for, () when off"""
    if not getattr(cfg, "sponsorblock", False):
        return ()
    return tuple(c for c in cfg.sponsorblock_categories.split(",")
                 if c in CATEGORIES)


def _base():
    test = os.environ.get("VTS_SPONSORBLOCK_URL", "")
    return test if test.startswith(("http://", "https://")) else API


def segments(video, cats):
    """[(start, end, category)] of the YouTube video @video to skip, in
    order; [] when there are none or SponsorBlock didn't answer"""
    if not cats or not valid_video_id(video):
        return []
    prefix = hashlib.sha256(video.encode()).hexdigest()[:4]
    q = urllib.parse.urlencode({
        "categories": json.dumps(list(cats)),
        "actionTypes": json.dumps(["skip"])})
    r = http.fetch(http.Request(
        f"{_base()}/api/skipSegments/{prefix}?{q}", max_size=ANSWER_MAX,
        timeout=TIMEOUT))
    if r.error or r.status != 200:
        return []
    try:
        answer = json.loads(r.body)
    except ValueError:
        return []
    out = []
    for v in answer if isinstance(answer, list) else ():
        if not isinstance(v, dict) or v.get("videoID") != video:
            continue
        for s in v.get("segments") or ():
            if not isinstance(s, dict) or s.get("category") not in cats or \
                    s.get("actionType", "skip") != "skip":
                continue
            seg = s.get("segment")
            if isinstance(seg, list) and len(seg) == 2 and all(
                    isinstance(x, (int, float)) and not isinstance(x, bool)
                    for x in seg) and 0 <= seg[0] < seg[1]:
                out.append((float(seg[0]), float(seg[1]), s["category"]))
    return sorted(out)
