"""Links out of the options: the Buildschmiede feedback form in the active language, and Ko-fi."""

from urllib.parse import urlencode

from poe2_overlay_version import VERSION

SUPPORT_URL = "https://ko-fi.com/terence_"  # the website's own link (SUPPORT_URL in site-v21.php)


def feedback_url(language):
    query = urlencode({"sprache": language, "quelle": "companion", "version": VERSION})
    return f"https://buildschmiede.de/feedback/?{query}"
