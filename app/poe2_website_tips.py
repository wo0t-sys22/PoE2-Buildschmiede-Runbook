"""Short tips the Buildschmiede team publishes on buildschmiede.de, e.g. a free Mystery Box from GGG.

The HUD shows them in the line that also offers updates, without a new Runbook (Fabi, 25.12.2026). The package
buildschmiede.tips.v1 holds plain text and at most one link per tip. Links only lead to HOSTS, so whoever gets hold of
the website cannot send players elsewhere. A website without tips, offline or older, stays silent.
"""

from __future__ import annotations

from http.client import HTTPException
import json
import logging
from pathlib import Path
import re
from threading import Lock, Thread
import time

from poe2_files import replace_file
from poe2_website_content import ContentError, NotModified, _envelope, _localized, _unique, fetch, utc_time

SCHEMA = "buildschmiede.tips.v1"
TIP_ID = re.compile(r"tip-[0-9]{1,12}")
HOSTS = ("buildschmiede.de", "pathofexile.com", "pathofexile2.com", "youtube.com", "youtu.be", "twitch.tv",
         "store.steampowered.com")
# Letters only up to the first "/", "?" or "#". A browser ends the host at a backslash as well, urlsplit does not: a link
# to another page passed for one of YouTube.
LINK = re.compile(r"https://([A-Za-z0-9.-]+)(?:[/?#][\x21-\x7e]*)?")
MOST = 5
TEXT = 200
KEPT = 50       # closed tips the preferences remember


def tip_url(value, field):
    link = LINK.fullmatch(value) if isinstance(value, str) and len(value) <= 500 else None
    host = link[1].lower() if link else ""
    if not any(host == name or host.endswith("." + name) for name in HOSTS):
        raise ContentError(f"{field}: Dieser Link ist für Tipps nicht erlaubt.")


def validate_tips(data):
    _envelope(data, SCHEMA)
    tips = data.get("tips")
    if not isinstance(tips, list) or len(tips) > MOST:
        raise ContentError(f"tips: Höchstens {MOST} Tipps erwartet.")
    for index, tip in enumerate(tips):
        field = f"tips[{index}]"
        if not isinstance(tip, dict) or not TIP_ID.fullmatch(str(tip.get("id", ""))):
            raise ContentError(f"{field}.id: ID wie tip-12 erwartet.")
        _localized(tip.get("text"), f"{field}.text", TEXT, needs=("de", "en"))
        if not all(text.isprintable() for text in tip["text"].values() if text):
            raise ContentError(f"{field}.text: Nur eine Zeile Text ohne Steuerzeichen.")
        if tip.get("url") is not None:
            tip_url(tip["url"], f"{field}.url")
        start, end = utc_time(tip.get("from")), utc_time(tip.get("until"))
        if start is None or end is None or start >= end:
            raise ContentError(f"{field}: Beginn und Ende fehlen oder passen nicht.")
    _unique([tip["id"] for tip in tips], "tips")
    return data


class WebsiteTips:
    """The tips of the last valid download, kept in the user data folder."""

    def __init__(self, directory: Path):
        self.path = directory / "website" / "tips.json"
        self.lock = Lock()
        self.data = None
        try:
            self.data = validate_tips(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            logging.warning("Tipps der Website im Cache ungültig, werden ignoriert: %s", error)

    def refresh(self, base=None):
        with self.lock:
            kept = self.data
        try:
            data = validate_tips(fetch("tips", base, revision=kept["source"]["revision"] if kept else None))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
            replace_file(temporary, self.path)
        except NotModified:
            return
        except (OSError, HTTPException, ContentError) as error:
            logging.info("Tipps der Website nicht aktualisiert (%s).", error)
            return
        with self.lock:
            self.data = data

    def refresh_in_background(self):
        thread = Thread(target=self.refresh, name="website-tips", daemon=True)
        thread.start()
        return thread

    def current(self, closed=(), now=None):
        """The first tip of today the player has not closed, else None."""
        now = time.time() if now is None else now
        with self.lock:
            tips = (self.data or {}).get("tips", ())
        return next((tip for tip in tips if tip["id"] not in closed
                     and utc_time(tip["from"]) <= now < utc_time(tip["until"])), None)


def tip_text(tip, language):
    """German also for "hybrid": a tip is a sentence, not a game term."""
    text = tip["text"]
    return text["en"] if language == "en" else language == "hybrid" and text.get("hybrid") or text["de"]
