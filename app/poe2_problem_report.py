"""„Problem melden“: a description and cleaned logs for Fabi's private feedback inbox (Fabi, 20.12.2026).

Players report problems in the Twitch or Discord chat, where Fabi cannot see their logs. The report sends what the
player writes, with the end of the error log, the last price checks, the allowed settings and the version and system
lines, to the website's companion feedback route. The website keeps the report private and answers with a short code
such as BS-7K3F; the player gives Fabi that code in the chat.

Everything that leaves the computer passes `Scrubber` first: user names in paths, character and account names the
Runbook knows (its profiles and Client.txt), chat and whisper lines, IP and e-mail addresses, tokens, cookies and
keys, above all POESESSID. Settings go out only by an allowlist. All parts together stay under about 200 KB.

An older website without attachments still takes the text: it answers without a code (or refuses the size), and the
report goes again as text only, the code in its last line. Offline, or after a refusal, the same cleaned content goes
to a ZIP on the desktop. No Tk here: poe2_problem_report_ui.py shows the dialog.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import sys
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request
import zipfile

from poe2_overlay_version import APP_NAME, BUILD, BUILD_LABEL, DISPLAY_LABEL, INSTALLED_BUILD, PACKAGE_CHANNEL, VERSION
from poe2_website_connection import website_opener


REPORT_URL = "https://buildschmiede.de/wp-json/buildschmiede/v1/companion-feedback"
MIN_CHARS, MAX_CHARS = 10, 2000
# All attachments together, in UTF-8 bytes of their text; the request adds only its JSON around it.
BUDGET = 200 * 1024
# The small parts first, each up to its cap; the error log takes what they leave.
CAPS = {"system": 4 * 1024, "settings": 16 * 1024, "prices": 40 * 1024}
# Read this much of the error logs: cleaning shortens lines, cutting then keeps the newest within the budget.
ERROR_TAIL = 320 * 1024
PRICE_LINES = 20
PRICE_TAIL = 256 * 1024
# Client.txt is never sent; its end only tells which names to remove.
CLIENT_TAIL = 1024 * 1024
MAX_NAMES = 2000
TIMEOUT = 20
MAX_RESPONSE = 64 * 1024
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O, 1/I/L: read aloud and typed from a stream
CODE_PATTERN = re.compile(r"BS-[2-9A-HJ-NP-Z]{4}")
ERROR_LOG_NAME = "overlay_fehler.txt"
LANGUAGES = ("de", "hybrid", "en")


@dataclass(frozen=True)
class Part:
    key: str
    name: str  # its file name in the report and in the ZIP
    labels: tuple  # German, hybrid, English


PARTS = (
    Part("errors", "fehlerprotokoll.txt", ("Fehlerprotokoll", "Fehlerprotokoll", "Error log")),
    Part("prices", "preis-checks.jsonl", ("Letzte Preis-Checks", "Letzte Price Checks", "Recent price checks")),
    Part("settings", "einstellungen.json", ("Einstellungen", "Einstellungen", "Settings")),
    Part("system", "system.txt", ("Version und System", "Version und System", "Version and system")),
)
PART_KEYS = tuple(part.key for part in PARTS)
PART_BY_KEY = {part.key: part for part in PARTS}


def label(part_or_labels, language):
    labels = part_or_labels.labels if isinstance(part_or_labels, Part) else part_or_labels
    return labels[LANGUAGES.index(language) if language in LANGUAGES else 0]


# Cleaning -------------------------------------------------------------------------------------------------------

USER, HOME, NAME, ACCOUNT, EMAIL, IP, SECRET, TOKEN, CHAT, WHISPER, PC, STEAM = (
    "‹USER›", "‹HOME›", "‹NAME›", "‹ACCOUNT›", "‹EMAIL›", "‹IP›", "‹SECRET›", "‹TOKEN›", "‹CHAT›", "‹WHISPER›", "‹PC›",
    "‹STEAM-ID›")
# Placeholders read as such in every language and survive the website's tag stripping (no angle brackets).

_SEP = r"(?:\\\\|\\|/|%5[cC]|%2[fF])"
_HEADERS = re.compile(r"(?im)\b(set-cookie|cookie|proxy-authorization|authorization|x-api-key)"
                      r"([\"']?\s*[:=]\s*)[^\r\n]*")
_POESESSID = re.compile(r"(?i)POESESSID(?:[\"']?\s*(?:[:=]|%3d)\s*[\"']?|\s+(?=[0-9a-f]{4,}))[^\s;,\"'&)\]}]*")
_SECRET_KEYS = (r"access[_-]?token|refresh[_-]?token|id[_-]?token|auth[_-]?token|oauth[_-]?token|csrf[_-]?token|"
                r"x[_-]?csrf[_-]?token|token|api[_-]?key|apikey|client[_-]?secret|secret|password|passwort|passwd|pwd|"
                r"session[_-]?id|sessionid|sessid|sid|auth|cf_clearance|__cf_bm|__cfduid|_ga|_gid")
_SECRET_VALUES = re.compile(r"(?i)(?<![\w-])(" + _SECRET_KEYS + r")([\"']?\s*[:=]\s*[\"']?)"
                            r"(?!self\.|None\b|True\b|False\b|null\b|\s|[\"'(\[{])([^\s\"'&;,()\[\]{}<>]+)")
_BEARER = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_OAUTH = re.compile(r"(?i)\boauth:[a-z0-9]{8,}")
_URL_LOGIN = re.compile(r"(?i)\b([a-z][a-z0-9+.-]{1,15}://)[^/\s:@]+:[^/\s@]+@")
_HEX = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-fA-F]*[a-fA-F])(?=[0-9a-fA-F]*[0-9])[0-9a-fA-F]{16,}(?![0-9A-Za-z])")
_MIXED = re.compile(r"(?<![\w\-./\\%])(?=[\w\-]*[A-Z])(?=[\w\-]*[a-z])(?=[\w\-]*\d)[A-Za-z0-9_\-]{32,}(?![\w\-])")
# Base64 with a "+" or "=" padding; a run with slashes alone is more often a path than a key.
_BASE64 = re.compile(r"(?<![\w+/])(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[A-Z])(?=[A-Za-z0-9+/]*[a-z])"
                     r"(?:(?=[A-Za-z0-9/]*\+)[A-Za-z0-9+/]{40,}={0,2}|[A-Za-z0-9+/]{40,}={1,2})(?![\w+/=])")
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?![\w-])")
_IPV4 = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\.?\d)")
_IPV6 = re.compile(r"(?<![\w:.])(?=[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:)[0-9A-Fa-f:]{2,39}(?:%\w+)?(?![\w:])")
# A path below a user folder: C:\Users\<name>, /Users/<name>, file URIs, JSON-escaped and URL-encoded.
_WINDOWS_USER = re.compile(r"(?i)((?:\b[a-z]:)?" + _SEP + r"+(?:users|documents and settings|benutzer)" + _SEP + r"+)"
                           r"([^\\/\r\n\"<>|:*?%]{1,64}?)(?=" + _SEP + r")")  # O'Neil too
_WINDOWS_USER_END = re.compile(r"(?i)((?:\b[a-z]:)?" + _SEP + r"+(?:users|documents and settings|benutzer)" + _SEP +
                               r"+)([^\s\\/\"'<>|:*?%,;)\]}]+)")
_LINUX_HOME = re.compile(r"((?<![\w.])/(?:var/)?home/)([^/\s\"'<>|:,;)\]}]+)")
_STEAM_USERDATA = re.compile(r"(?i)(userdata" + _SEP + r")(\d{4,})")
_STEAM_ID = re.compile(r"(?<!\d)7656119\d{10}(?!\d)")
_PROFILE_URL = re.compile(r"(?i)(pathofexile\.com/(?:account/view-profile|account/view-stash)/)([^/\s?#\"']+)")
_NINJA_URL = re.compile(r"(?i)(poe\.ninja/(?:[\w-]+/)*?(?:character|char|profile)/)([^/\s?#\"']+)(/[^/\s?#\"']+)?")
_ACCOUNT_KEYS = re.compile(r"(?i)\b(account(?:[_-]?name)?|character(?:[_-]?name)?|char(?:[_-]?name)?)"
                           r"([\"']?\s*[:=]\s*[\"']?)(?!self\.|None\b|null\b|\s|[\"'(\[{])([^\s\"'&;,()\[\]{}<>]+)")
_ACCOUNT_TAG = re.compile(r"(?<![\w#‹])[^\s#:@<>\"'\\/,;()\[\]{}‹›]{2,30}#\d{4}(?!\d)")
# Lines of Client.txt: after "[INFO Client 1234] " a whisper (@), a channel (# global, % party, & guild, $ trade)
# or local chat ("Name: text"); system lines start with ":" or "[".
_CLIENT_LINE = re.compile(r"(\[(?:INFO|DEBUG|WARN|WARNING|ERROR|CRIT|TRACE) Client \d+\]\s*)([^\r\n]*)")
_LOCAL_CHAT = re.compile(r"(?:<[^>\r\n]{0,40}>\s*)?[^\s:<\[][^\s:]{1,40}:\s")
_WHISPER = re.compile(r"(?<![\w.+-])@(?:От кого|Кому|[^\s@:<>]{1,14})[ \t]+(?:<[^>\r\n]{0,40}>[ \t]*)?[^\s:]{2,40}:"
                      r"[^\r\n]*")
_CHANNEL_LINE = re.compile(r"(?m)^([ \t]*)[#%&$](?:<[^>\r\n]{0,40}>\s*)?[^\s:#<]{2,40}:\s[^\r\n]*")
_PLAYER_EVENT = re.compile(r"(?i)(:\s+)([^\s:()‹›]{2,40})(?=\s+(?:\([^)\r\n]{1,30}\)\s+(?:is now level|hat Stufe)\b|"
                           r"has (?:joined|left) the area|hat das Gebiet (?:betreten|verlassen)|"
                           r"has been slain|wurde getötet|has died))")
_TRACEBACK_CODE = re.compile(r"^\s+\S")


def _valid_ipv4(groups):
    return all(int(part) <= 255 for part in groups)


class Scrubber:
    """Removes or replaces what could name a person or open an account. Names are the character and account names
    the Runbook knows; users, homes and hosts belong to this computer."""

    def __init__(self, *, names=(), accounts=(), users=(), homes=(), hosts=()):
        self.names = self._pattern(names, 3)
        self.accounts = self._pattern(accounts, 3)
        self.users = self._pattern(users, 3)
        self.hosts = self._pattern(hosts, 3)
        self.homes = sorted({str(home).rstrip("\\/") for home in homes if len(str(home).rstrip("\\/")) > 3},
                            key=len, reverse=True)

    @staticmethod
    def _pattern(words, shortest):
        words = sorted({word.strip() for word in words if isinstance(word, str) and len(word.strip()) >= shortest},
                       key=len, reverse=True)[:MAX_NAMES]
        if not words:
            return None
        # Not inside a word, and never inside a placeholder (a user called "user" must not hit ‹USER›).
        return re.compile(r"(?i)(?<![\w‹])(?:" + "|".join(map(re.escape, words)) + r")(?![\w›])")

    def scrub(self, text):
        if not text:
            return ""
        text = text.replace("\x00", "")
        text = self._secrets(text)
        text = _EMAIL.sub(EMAIL, text)
        text = self._chat(text)
        text = _PLAYER_EVENT.sub(lambda match: match[1] + NAME, text)
        text = self._addresses(text)
        text = self._paths(text)
        text = _PROFILE_URL.sub(lambda match: match[1] + ACCOUNT, text)
        text = _NINJA_URL.sub(lambda match: match[1] + ACCOUNT + ("/" + NAME if match[3] else ""), text)
        text = _ACCOUNT_KEYS.sub(lambda match: match[1] + match[2] + (
            ACCOUNT if match[1].lower().startswith("account") else NAME), text)
        for pattern, placeholder in ((self.accounts, ACCOUNT), (self.names, NAME), (self.users, USER),
                                     (self.hosts, PC)):
            if pattern is not None:
                text = pattern.sub(placeholder, text)
        text = _ACCOUNT_TAG.sub(ACCOUNT, text)
        return text

    @staticmethod
    def _secrets(text):
        text = _HEADERS.sub(lambda match: match[1] + match[2] + SECRET, text)
        text = _POESESSID.sub("POESESSID=" + SECRET, text)
        text = _URL_LOGIN.sub(lambda match: match[1] + SECRET + "@", text)
        text = _BEARER.sub(lambda match: match[1] + " " + SECRET, text)
        text = _JWT.sub(TOKEN, text)
        text = _OAUTH.sub("oauth:" + SECRET, text)
        text = _SECRET_VALUES.sub(lambda match: match[1] + match[2] + SECRET, text)
        text = _HEX.sub(TOKEN, text)
        text = _MIXED.sub(TOKEN, text)
        return _BASE64.sub(TOKEN, text)

    @staticmethod
    def _chat(text):
        def client_line(match):
            message = match[2]
            if not message or message[0] in ":[":
                return match[0]
            if message[0] == "@":
                return match[1] + WHISPER
            if message[0] in "#%&$" or _LOCAL_CHAT.match(message):
                return match[1] + CHAT
            return match[0]

        text = _CLIENT_LINE.sub(client_line, text)
        text = _WHISPER.sub(WHISPER, text)
        return _CHANNEL_LINE.sub(lambda match: match[1] + CHAT, text)

    @staticmethod
    def _addresses(text):
        def ipv4(match):
            groups = match.groups()
            if not _valid_ipv4(groups):
                return match[0]
            numbers = [int(part) for part in groups]
            before = text[max(0, match.start() - 9):match.start()].lower()
            # Loopback and 0.x stay (the local server), so do version numbers such as 1.0.0.1 or "v.2.0.0.1".
            if numbers[0] in (0, 127) or max(numbers) <= 9 or re.search(r"(?:v\.?|version\s*|build\s*)$", before):
                return match[0]
            return IP

        def ipv6(match):
            candidate = match[0].split("%", 1)[0]
            try:
                address = ipaddress.IPv6Address(candidate)
            except ValueError:
                return match[0]
            return match[0] if address.is_loopback or address.is_unspecified else IP

        text = _IPV4.sub(ipv4, text)
        return _IPV6.sub(ipv6, text)

    def _paths(self, text):
        def user(match):
            name = match[2]
            if name.strip().lower() in ("public", "default", "all users", "default user") or name.startswith("‹"):
                return match[0]
            return match[1] + USER

        text = _WINDOWS_USER.sub(user, text)
        text = _WINDOWS_USER_END.sub(user, text)
        text = _LINUX_HOME.sub(lambda match: match[0] if match[2].startswith("‹") else match[1] + USER, text)
        for home in self.homes:
            # A home outside C:\Users (a moved profile): the whole folder, with either separator.
            variants = {home, home.replace("\\", "/"), home.replace("\\", "\\\\"), home.replace("/", "\\")}
            for variant in sorted(variants, key=len, reverse=True):
                text = re.sub(r"(?i)" + re.escape(variant) + r"(?![^\\/\s\"'])", HOME, text)
        text = _STEAM_USERDATA.sub(lambda match: match[1] + STEAM, text)
        return _STEAM_ID.sub(STEAM, text)


# Names the Runbook knows ----------------------------------------------------------------------------------------

_CLIENT_NAMES = (
    re.compile(r": (\w{3,30}) \([^)\r\n]{1,30}\) (?:is now level|hat Stufe)"),
    re.compile(r": (\w{3,30}) (?:has (?:joined|left) the area|hat das Gebiet (?:betreten|verlassen))"),
    re.compile(r"\] @(?:От кого|Кому|[^\s@:<>]{1,14}) (?:<[^>\r\n]{0,40}> ?)?(\w{3,30}):"),
    re.compile(r"\] [#%&$](?:<[^>\r\n]{0,40}> ?)?(\w{3,30}):"),
)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tail_bytes(path, limit):
    """The last `limit` bytes of a file as text from its first whole line; "" where it cannot be read."""
    try:
        with Path(path).open("rb") as stream:
            size = stream.seek(0, 2)
            start = max(0, size - limit)
            stream.seek(start)
            data = stream.read(limit)
    except OSError:
        return ""
    if start:
        # Never begin inside a line: half a line could hold half a secret no pattern recognises.
        cut = data.find(b"\n")
        data = data[cut + 1:] if cut >= 0 else b""
    return data.decode("utf-8", errors="replace")


def known_names(directory, client_log=None):
    """Character names from the Runbook's profiles and from the end of Client.txt."""
    names = set()
    state = read_json(Path(directory) / "poe2_race_state.json")
    meta = state.get("meta") if isinstance(state, dict) else None
    if isinstance(meta, dict) and isinstance(meta.get("character"), str):
        names.add(meta["character"].strip())
    checklists = read_json(Path(directory) / "poe2_checklists.json")
    profiles = checklists.get("profiles") if isinstance(checklists, dict) else None
    if isinstance(profiles, dict):
        names.update(name.strip() for name in profiles if isinstance(name, str))
    if client_log:
        text = tail_bytes(client_log, CLIENT_TAIL)
        for pattern in _CLIENT_NAMES:
            names.update(pattern.findall(text))
    return {name for name in names if 3 <= len(name) <= 40}


def local_identity(environ=None):
    """User names, home folders and host names of this computer."""
    environ = os.environ if environ is None else environ
    home = Path.home()
    users = {environ.get(key, "") for key in ("USERNAME", "USER", "LOGNAME")} | {home.name}
    homes = {str(home), environ.get("USERPROFILE", ""), environ.get("HOME", "")}
    try:
        host = socket.gethostname()
    except OSError:
        host = ""
    hosts = {environ.get("COMPUTERNAME", ""), environ.get("HOSTNAME", ""), host, host.split(".", 1)[0]}
    return {"users": {user for user in users if user}, "homes": {path for path in homes if path},
            "hosts": {name for name in hosts if name and name.lower() not in ("localhost", "localhost.localdomain")}}


def scrubber_for(directory, client_log=None, environ=None):
    return Scrubber(names=known_names(directory, client_log), **local_identity(environ))


# Gathering ------------------------------------------------------------------------------------------------------

# Settings go out only by name; a new setting stays home until it is added here.
HUD_SETTINGS = (
    "language", "theme", "beginner_theme", "experience_level", "card_background", "beginner_card_background",
    "card_accents", "color_intensity", "font_style", "text_size",
    "transparency", "hud_background", "menu_background", "hud_layout", "top_bar_edge", "vertical_page_height",
    "linux_transparent",
    "second_monitor_mode", "red_green_aid", "show_welcome_on_start", "welcome_setup_completed",
    "show_tutorial_on_start", "tutorial_seen_build", "news_seen_version", "timer", "speedrun_compact", "collapse_in_hubs", "hide_in_hubs",
    "mouse_passthrough_when_locked", "checklist_enabled", "checklist_fold_completed",
    "checklist_hide_completed", "hidden_hud_quick", "hidden_hud_tabs", "shown_hud_tabs", "beginner_extras",
    "hidden_sections",
    "hidden_search_bars", "shown_vertical_search_bars", "hud_quick_visible", "hud_icon_labels", "campaign_focus_mode",
    "campaign_live_tracker", "hideout_start", "map_tip_frequency", "term_tooltips", "website_content", "price_check_only",
    "trade_site", "reforge_emotions", "campaign_book", "campaign_context_tips", "campaign_height_limit", "late_act_guides",
    "focus_detail_mode", "focus_detail_checklist", "legacy_detail_mode", "level_visible", "auto_boss",
    "endgame_map_visibility", "hotkeys", "own_book_key", "hotkeys_follow_game",
    "overlays_follow_game", "second_character", "map_tier",
    "item_trade_league", "item_trade_season", "item_check_view", "item_check_price_style",
    "item_check_first", "item_check_empty_affixes",
    "item_check_more_filters", "item_check_key_default", "item_check_key_alt", "item_check_intro_seen",
    "item_check_close_on_leave", "item_check_heights", "item_check_exact_searches", "item_check_all_mods",
    "item_check_mods_folded", "item_check_place", "currency_check_place", "item_check_width",
    "currency_check_width", "columns_check_width", "trade_panel_width", "stream_trade_site", "item_check_ssf",
    "experience_unlock",
    "runeshape_names",
)
WINDOW_SETTINGS = (
    "x", "y", "width", "height", "scale", "detailed_zoom_initialized", "second_monitor_x", "second_monitor_y",
    "second_monitor_width", "second_monitor_height", "top_bar_width", "top_bar_height", "top_bar_x", "top_bar_y",
    "bottom_bar_x", "bottom_bar_bottom",
)
GUIDE_SETTINGS = ("mode", "build")
SETTING_FILES = (
    ("hud", "poe2_hud_preferences.json", HUD_SETTINGS),
    ("window", "poe2_overlay_window.json", WINDOW_SETTINGS),
    ("guide", "poe2_guide_settings.json", GUIDE_SETTINGS),
)
_OMITTED = "‹…›"


def _plain(value, depth=0):
    """A setting's value if it is small and plain: numbers, switches, short words, short lists and maps of them."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= 80 else value[:80] + "…"
    if depth == 0 and isinstance(value, list) and len(value) <= 40:
        return [_plain(item, 1) for item in value]
    if depth == 0 and isinstance(value, dict) and len(value) <= 40:
        return {str(key)[:40]: _plain(item, 1) for key, item in value.items()}
    return _OMITTED


def allowed_settings(directory):
    """The allowed settings of each settings file; nothing else of them."""
    result = {}
    for section, name, allowed in SETTING_FILES:
        values = read_json(Path(directory) / name)
        if isinstance(values, dict):
            result[section] = {key: _plain(values[key]) for key in allowed if key in values}
    location = read_json(Path(directory) / "poe2_location_settings.json")
    if isinstance(location, dict):
        # Whether a path was entered by hand, not the path.
        result["location"] = {"enabled": bool(location.get("enabled", True)),
                              "manual_client_log": bool(str(location.get("client_log_path", "")).strip())}
    return result


def package_kind():
    if PACKAGE_CHANNEL:
        return PACKAGE_CHANNEL
    if getattr(sys, "frozen", False):
        return "setup"
    return "installed" if INSTALLED_BUILD else "portable"


def system_lines(extra=()):
    """Version and system, without the computer's or the user's name."""
    lines = [f"{APP_NAME} {DISPLAY_LABEL} · Build {BUILD} · {package_kind()}"]
    if sys.platform == "win32":
        lines.append(f"System: Windows {platform.release()} ({platform.version()}, {platform.machine()})")
    elif sys.platform.startswith("linux"):
        try:
            distribution = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
        except OSError:
            distribution = "Linux"
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "?")
        session = os.environ.get("XDG_SESSION_TYPE") or ("wayland" if os.environ.get("WAYLAND_DISPLAY") else "x11")
        lines.append(f"System: {distribution}, Kernel {platform.release()}, {desktop}, {session}")
    else:
        lines.append(f"System: {platform.system()} {platform.release()}")
    lines.append(f"Python {platform.python_version()} ({platform.architecture()[0]})")
    lines.extend(f"{key}: {value}" for key, value in extra)
    return "\n".join(lines) + "\n"


def error_log_text(directory, limit=ERROR_TAIL):
    """The end of the error log; after a fresh rotation the end of the previous one comes first."""
    current = tail_bytes(Path(directory) / ERROR_LOG_NAME, limit)
    if len(current.encode("utf-8")) >= limit // 2:
        return current
    alt = Path(directory) / ERROR_LOG_NAME.replace(".txt", ".alt.txt")
    older = tail_bytes(alt, limit - len(current.encode("utf-8")))
    return f"{older}\n── {ERROR_LOG_NAME} ──\n{current}" if older else current


def price_checks_text(directory, lines=PRICE_LINES):
    text = tail_bytes(Path(directory) / "preis-checks.jsonl", PRICE_TAIL)
    return "\n".join([line for line in text.splitlines() if line.strip()][-lines:]) + "\n" if text.strip() else ""


def gather(directory, extra=()):
    """Every part as it stands on disk, not yet cleaned."""
    settings = allowed_settings(directory)
    return {
        "errors": error_log_text(directory),
        "prices": price_checks_text(directory),
        "settings": json.dumps(settings, ensure_ascii=False, indent=1, sort_keys=True) + "\n" if settings else "",
        "system": system_lines(extra),
    }


# The report -----------------------------------------------------------------------------------------------------

def size_of(text):
    return len(text.encode("utf-8"))


TRIM_MARK = "[… ältere Zeilen gekürzt / older lines cut …]\n"


def keep_tail(text, limit):
    """The newest whole lines of text within `limit` bytes, a mark in front where older ones went."""
    if size_of(text) <= limit:
        return text
    room = limit - size_of(TRIM_MARK)
    if room <= 0:
        return ""
    kept, used = [], 0
    for line in reversed(text.splitlines(keepends=True)):
        size = size_of(line)
        if used + size > room:
            if not kept:
                # One line longer than the room: its end.
                data = line.encode("utf-8")[-room:]
                kept.append(data.decode("utf-8", errors="ignore"))
            break
        kept.append(line)
        used += size
    return TRIM_MARK + "".join(reversed(kept))


def fit_budget(parts, budget=BUDGET):
    """Cleaned parts within the budget: system, settings and prices up to their caps, the error log the rest."""
    fitted, remaining = {}, budget
    for key in ("system", "settings", "prices"):
        if parts.get(key):
            fitted[key] = keep_tail(parts[key], min(CAPS[key], remaining))
            remaining -= size_of(fitted[key])
    if parts.get("errors"):
        fitted["errors"] = keep_tail(parts["errors"], max(0, remaining))
    return {key: fitted[key] for key in PART_KEYS if fitted.get(key)}


def new_code():
    return "BS-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))


def description_problem(text):
    """"short", "long" or None for a description as typed."""
    length = len(text.strip())
    return "short" if length < MIN_CHARS else "long" if length > MAX_CHARS else None


def message_with_code(description, code):
    """The description with the code as its last line, within the website's 2,000 characters. An older website
    keeps the code only there; a newer one takes it off again."""
    suffix = f"\n\nCode: {code}"
    if len(description) + len(suffix) > MAX_CHARS:
        description = description[:MAX_CHARS - len(suffix) - 1].rstrip() + "…"
    return description + suffix


@dataclass
class Attachment:
    key: str
    name: str
    text: str

    @property
    def size(self):
        return size_of(self.text)


@dataclass
class Report:
    description: str  # cleaned
    language: str
    code: str
    attachments: list = field(default_factory=list)

    @property
    def message(self):
        return message_with_code(self.description, self.code)

    def payload(self, with_attachments=True):
        payload = {"category": "technical", "message": self.message, "version": VERSION,
                   "language": self.language if self.language in LANGUAGES else "de", "code": self.code}
        if with_attachments and self.attachments:
            payload["attachments"] = {"format": 1, "files": [{"name": item.name, "text": item.text}
                                                             for item in self.attachments]}
        return payload

    def body(self, with_attachments=True):
        return json.dumps(self.payload(with_attachments), ensure_ascii=False).encode("utf-8")

    @property
    def attachment_size(self):
        return sum(item.size for item in self.attachments)


def build_report(description, language, raw_parts, chosen, scrubber, *, code=None, budget=BUDGET):
    """The report as it would leave: cleaned description and the chosen parts, cleaned and cut to the budget."""
    cleaned = {key: scrubber.scrub(raw_parts.get(key, "")) for key in PART_KEYS if key in chosen}
    fitted = fit_budget(cleaned, budget)
    attachments = [Attachment(key, PART_BY_KEY[key].name, text) for key, text in fitted.items()]
    text = scrubber.scrub(description.strip())
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS - 1].rstrip() + "…"
    return Report(text, language, code or new_code(), attachments)


def prepare(directory, description, language, chosen, *, client_log=None, extra=(), code=None, environ=None):
    """Gather, clean and fit a report from the Runbook's data folder."""
    scrubber = scrubber_for(directory, client_log, environ)
    return build_report(description, language, gather(directory, extra), chosen, scrubber, code=code)


# Preview, ZIP and sizes -----------------------------------------------------------------------------------------

def format_size(size, language="de"):
    if size < 1024:
        # Something is never "0.0 KB".
        text = f"{max(size / 1024, .1 if size > 0 else 0):.1f} KB"
    else:
        text = f"{round(size / 1024)} KB"
    return text if language == "en" else text.replace(".", ",")


def preview_text(report, language="de", with_attachments=True):
    """Exactly what the request carries, readable: its fields, the message and every attachment in full."""
    english = language == "en"
    size = len(report.body(with_attachments))
    attached = report.attachment_size if with_attachments else 0
    lines = [
        ("Attachments" if english else "Anhänge") + f" {format_size(attached, language)} "
        + ("(at most" if english else "(höchstens") + f" {format_size(BUDGET, language)}) · "
        + ("request" if english else "Anfrage") + f" {format_size(size, language)}",
        f"category: technical · version: {VERSION} · language: {report.payload()['language']} · code: {report.code}",
        "",
        "━━ " + ("Message" if english else "Nachricht") + " ━━",
        report.message,
    ]
    if with_attachments:
        for item in report.attachments:
            lines += ["", f"━━ {item.name} · {format_size(item.size, language)} ━━", item.text.rstrip("\n")]
    return "\n".join(lines) + "\n"


def description_file(report):
    return (f"{APP_NAME} {DISPLAY_LABEL} · Build {BUILD}\nSprache: {report.language}\nCode: {report.code}\n\n"
            f"{report.description}\n")


def save_zip(report, folder):
    """The cleaned report as Buildschmiede-Problem-<code>.zip in folder; returns its path."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"Buildschmiede-Problem-{report.code}"
    target = folder / f"{stem}.zip"
    number = 2
    while target.exists():
        target = folder / f"{stem}-{number}.zip"
        number += 1
    temporary = target.with_name(target.name + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("beschreibung.txt", description_file(report))
            for item in report.attachments:
                archive.writestr(item.name, item.text)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


# Sending --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SendResult:
    # "sent": with everything; "text_only": saved without attachments (reason: "old_website", "too_large",
    # "refused"); "rate_limited"; "offline"; "failed" (reason: the website's error code or the HTTP status).
    state: str
    code: str
    reason: str = ""
    requests: int = 1


class _NoRedirect(HTTPRedirectHandler):
    # A redirect would turn the POST into an empty GET; better to fail and offer the file.
    def redirect_request(self, *args, **kwargs):
        return None


def _post(opener, url, body, timeout):
    request = Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
        "User-Agent": f"Buildschmiede-Runbook/{BUILD_LABEL}"})
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        status, raw = error.code, error.read(MAX_RESPONSE) if error.fp else b""
        error.close()
    else:
        with response:
            status, raw = response.status, response.read(MAX_RESPONSE)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        data = None
    return status, data if isinstance(data, dict) else None


def _saved(status, data):
    return status in (200, 201) and data is not None and data.get("saved") is True


def _server_code(data):
    code = data.get("code") if data else None
    return code if isinstance(code, str) and CODE_PATTERN.fullmatch(code) else None


def _error_code(status, data):
    code = data.get("code") if data else None
    return code if isinstance(code, str) and code and not CODE_PATTERN.fullmatch(code) else f"HTTP {status}"


# Answers after which the text alone may still go: too large for an older website, attachments refused, or a
# filter in front of the website that did not like the logs.
_RETRY_TEXT = {403, 406, 413, 415, 501}


def send_report(report, *, url=REPORT_URL, opener=None, timeout=TIMEOUT):
    """Send the report; with attachments first, the text alone where the website cannot take them."""
    opener = opener or website_opener(_NoRedirect())
    with_files = bool(report.attachments)
    requests = 1
    try:
        status, data = _post(opener, url, report.body(with_files), timeout)
        if _saved(status, data):
            code = _server_code(data)
            if code:
                stored = data.get("attachments")
                if with_files and stored is not None and not stored:
                    return SendResult("text_only", code, "refused", requests)
                return SendResult("sent", code, "", requests)
            # An older website: it saved the message with the code in its last line and left the logs out.
            return SendResult("text_only" if with_files else "sent", report.code, "old_website", requests)
        if status == 429:
            return SendResult("rate_limited", report.code, "rate_limit", requests)
        refused = status == 400 and "attachment" in _error_code(status, data)
        if not with_files or not (status in _RETRY_TEXT or refused):
            return SendResult("failed", report.code, _error_code(status, data), requests)
        reason = "too_large" if status == 413 else "refused"
        requests += 1
        status, data = _post(opener, url, report.body(False), timeout)
        if _saved(status, data):
            return SendResult("text_only", _server_code(data) or report.code, reason, requests)
        if status == 429:
            return SendResult("rate_limited", report.code, "rate_limit", requests)
        return SendResult("failed", report.code, _error_code(status, data), requests)
    except (URLError, OSError, TimeoutError, HTTPException, ValueError):
        return SendResult("offline", report.code, "offline", requests)
