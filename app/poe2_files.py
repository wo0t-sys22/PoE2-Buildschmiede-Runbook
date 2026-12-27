"""Reading and replacing files while Windows briefly locks them."""

from pathlib import Path
import time


# Virus scanners and the search indexer briefly hold freshly written files open.
# Windows then refuses the replace with "access denied"; a short retry usually succeeds.
REPLACE_RETRY_DELAYS = (0.02, 0.05, 0.1, 0.2, 0.4)


def replace_file(source, target):
    """Move ``source`` over ``target`` atomically, retrying while Windows reports a lock."""
    source = Path(source)
    for delay in REPLACE_RETRY_DELAYS:
        try:
            source.replace(target)
            return
        except PermissionError:
            time.sleep(delay)
    source.replace(target)


def read_file(path):
    """The bytes of ``path``, retrying while Windows reports a lock."""
    path = Path(path)
    for delay in REPLACE_RETRY_DELAYS:
        try:
            return path.read_bytes()
        except PermissionError:
            time.sleep(delay)
    return path.read_bytes()
