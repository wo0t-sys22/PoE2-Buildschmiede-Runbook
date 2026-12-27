"""Text recognition of the Runeshape book on Linux: the game's picture in, its lines of dark writing on paper out.

Windows reads the picture with its own OCR engine (windows_panel_ocr). Linux has none, Tesseract does the reading: the
AppImage brings it along, elsewhere the system's is used. Tesseract is made for scanned pages, not for a game: over the
whole picture it took a second and found half of the book's rows (25.12.2026), icons and the scene got mixed into them.
So the lines are found here first (find_lines) and only they go to Tesseract, stacked on a white page (page_of_lines).

The standard library alone works on millions of pixels here: a row of the picture becomes one large number with a bit
per pixel, so shifts, "and" and "or" take a whole row at once. A 4K picture takes about 20 ms.
"""

from __future__ import annotations

from csv import DictReader, QUOTE_NONE
from io import StringIO
import os
from pathlib import Path
import platform
import re
from shutil import which
import subprocess
from threading import Lock

from plattform import NoTextRecognition

# The folder with the AppImage's own Tesseract (tesseract, lib, tessdata), set by its AppRun.
BUNDLED = "BUILDSCHMIEDE_RUNBOOK_TESSERACT"
# How to install it where the system lacks it, by the distribution's ID or ID_LIKE in os-release.
INSTALL = {
    "arch": "sudo pacman -S tesseract tesseract-data-eng tesseract-data-deu",
    "debian": "sudo apt install tesseract-ocr tesseract-ocr-deu",
    "fedora": "sudo dnf install tesseract tesseract-langpack-deu",
    "suse": "sudo zypper install tesseract-ocr tesseract-ocr-traineddata-german",
}
FAMILIES = {"ubuntu": "debian", "rhel": "fedora", "opensuse": "suse"}
# The game's client is German or English; both at once read either, 0.2 s for a book.
LANGUAGES = ("eng", "deu")
# One reading takes a few tenths of a second, on a slow PC with the game running a few seconds (seconds).
TIMEOUT = 15
# The game draws its panels at the left edge, about 0.55 of its height wide: only this much of the picture is read.
PANEL_SHARE = .75

# Green values this close together in every row are no picture of the game.
BLANK = 12

# All sizes below in pixels of a game 1080 high; the game scales its panels with its height.
BASE_HEIGHT = 1080
# Green values up to which a pixel counts as writing, and from which on as paper. Too high, and the rows' torn edges
# grow together with the writing; too low, and its thin strokes fall apart. Which is right depends on the game's
# brightness: each is tried, the one that finds most rows of a book counts (book_score), the first where none is better.
INKS, PAPER = (48, 38, 60, 75), 105
# A game set to a dark picture: its paper is no lighter than PAPER any more. The picture this much brighter counts where
# more of a book's rows are found on it (at 60 % brightness 426 of 450 rows instead of 192, 1080p to 4K, 25.12.2026).
BRIGHTER = 1.8
# One more is no sign of a dark picture: brighter paper often lets the book's title in, and reads worse.
MORE_ROWS = 2
# Writing lies at most this far from paper: the dark scene beside the book is no writing.
NEAR = 3
# Dark pixels in a straight run longer than a letter are edges: the rows' borders, the pictures' frames, the scroll bar.
EDGE_HIGH, EDGE_WIDE = 26, 26
# Letters this close belong to one line; the parts of a line found so stand at most LINE_GAP apart (its words 9, the
# pictures left of it from 10 on, most of them higher than LINE_HIGH).
JOIN, LINE_GAP = 4, 6
LINE_HIGH, LINE_WIDE, WORD_WIDE = (9, 23), 40, 8
# A page of lines: the space around a line's writing, between two lines and at the page's edge.
PAD, SPACE, MARGIN = 5, 14, 20
MOST_LINES = 60
# A book's rows end at the same right edge, within this much.
FLUSH = 3
# Of a line's box this much is paper and writing (Fabi's books: over half paper, a tenth to a quarter writing).
PAPER_SHARE, INK_SHARE = .4, .04
# Green values stretched to black and white: the paper's grain and stains go.
STRETCH = (30, 110)
# Tesseract's certainty of a word (0-100): the book's words 71 to 97, a torn edge read as letters 20 to 50.
SURE = 60
# A row's count (its first word, "3x") read with less certainty may be another digit: a 1 came as "4x" at 72, an 8 as
# "5x" at 76, never one at 80 or more (25.12.2026, 9,400 lines from 720p to 4K, dark to bright). "1x" itself counts at
# any certainty: Arch's language data reads it at 25 to 60, and of some 7,000 one was wrong. An unsure count becomes
# "?x", which poe2_runeshape shows as not read.
SURE_COUNT = 80
# Longer words than this at a line's end are part of its name however unsure: without its "Greater" a rune is another.
SCRAP = 4
_COUNT = re.compile(r"\W*[0-9ilo|]{1,3}[x×]", re.I)
UNSURE_COUNT = "?x"
# A lower picture is doubled: Tesseract wants letters about 20 px high.
DOUBLE_BELOW = 1800

_INK_BITS = {ink: bytes(49 if value < ink else 48 for value in range(256)) for ink in INKS}
_PAPER_BITS = bytes(49 if value >= PAPER else 48 for value in range(256))
_BRIGHTER = bytes(min(255, round(value * BRIGHTER)) for value in range(256))
_STRETCHED = bytes(max(0, min(255, round((value - STRETCH[0]) * 255 / (STRETCH[1] - STRETCH[0]))))
                   for value in range(256))


def has_picture(pixels, width):
    """Whether BGRX pixels show anything: a game in exclusive fullscreen hands out one colour, mostly black."""
    height = len(pixels) // (width * 4)
    for y in range(0, height, max(1, height // 48)):
        row = pixels[y * width * 4 + 1:(y + 1) * width * 4:4]
        if max(row) - min(row) > BLANK:
            return True
    return False


def panel_gray(width, height, pixels):
    """(left, width, rows' bytes) of the part of a BGRX picture the game's left panel stands in, one byte a pixel: the
    green value. A game with black bars at its sides (a very wide screen) starts right of the left one."""
    green = pixels[1::4]
    rows = [green[y * width:(y + 1) * width] for y in range(0, height, max(1, height // 24))]
    left = min(width - len(row.lstrip(b"\0")) for row in rows)
    share = round(height * PANEL_SHARE)
    # A dark scene is black at the edge too, but not across half a panel.
    left = left if share // 8 <= left < width - share else 0
    cut = min(width - left, share)
    return left, cut, b"".join(green[y * width + left:y * width + left + cut] for y in range(height))


def _grown(bits, steps, full):
    for _ in range(steps):
        bits |= bits << 1 | bits >> 1
    return bits & full


def _long_runs(bits, length):
    """The set bits that stand in a run of at least `length`."""
    start, have = bits, 1
    while have < length:
        step = min(have, length - have)
        start &= start >> step
        have += step
    grown, have = start, 1
    while have < length:
        step = min(have, length - have)
        grown |= grown << step
        have += step
    return grown


def _tall_runs(rows, length):
    """Per row the bits that stand in a column of at least `length` set bits."""
    starts, have = list(rows), 1
    while have < length:
        step = min(have, length - have)
        starts = [bits & (starts[y + step] if y + step < len(starts) else 0) for y, bits in enumerate(starts)]
        have += step
    grown, have = starts, 1
    while have < length:
        step = min(have, length - have)
        grown = [bits | (grown[y - step] if y >= step else 0) for y, bits in enumerate(grown)]
        have += step
    return grown


def _runs(bits, width):
    """[(first, after the last)] of the runs of set bits, the highest bit column 0."""
    text = f"{bits:0{width}b}"
    found, start = [], text.find("1")
    while start >= 0:
        end = text.find("0", start)
        end = width if end < 0 else end
        found.append((start, end))
        start = text.find("1", end)
    return found


def _patches(rows, width):
    """[left, top, right, bottom] of each patch of touching bits."""
    parent, boxes, above = [], [], []

    def root(index):
        while parent[index] != index:
            parent[index] = index = parent[parent[index]]
        return index

    for y, bits in enumerate(rows):
        here = []
        for start, end in _runs(bits, width) if bits else ():
            own = None
            for first, last, index in above:
                if first < end and start < last:
                    index = root(index)
                    if own is None:
                        own = index
                    elif index != own:
                        parent[index] = own
                        box, other = boxes[own], boxes[index]
                        box[:] = (min(box[0], other[0]), min(box[1], other[1]),
                                  max(box[2], other[2]), max(box[3], other[3]))
            if own is None:
                own = len(parent)
                parent.append(own)
                boxes.append([start, y, end, y + 1])
            else:
                box = boxes[own]
                box[:] = min(box[0], start), box[1], max(box[2], end), y + 1
            here.append((start, end, own))
        above = here
    return [boxes[index] for index in range(len(parent)) if parent[index] == index]


def find_lines(width, height, gray, game_height=None):
    """((left, top, right, bottom), ...) in pixels of the lines of dark writing on paper, top to bottom."""
    scale = (game_height or height) / BASE_HEIGHT
    step = max(1, round(scale)) if scale >= 1.7 else 1
    unit = scale / step
    across = len(range(0, width, step))
    near = max(1, round(NEAR * unit))
    rows = [gray[y * width:(y + 1) * width:step] for y in range(0, height, step)]
    paper = [_grown(int(row.translate(_PAPER_BITS), 2), near, (1 << across) - 1) for row in rows]
    around = []
    for y in range(len(paper)):
        bits = 0
        for other in paper[max(0, y - near):y + near + 1]:
            bits |= other
        around.append(bits)
    found = []
    for ink in INKS:
        dark = [int(row.translate(_INK_BITS[ink]), 2) for row in rows]
        found.append([line for line in _lines_of(dark, around, across, unit, step)
                      if _on_paper(width, gray, line, ink)])
    return tuple(_single(max(found, key=lambda lines: book_score(lines, scale))))[:MOST_LINES]


def _single(lines):
    """The lines top to bottom without a second box over part of the same writing (a torn edge right below it): of two
    that overlap the one as high as the others stays."""
    usual = sorted(line[3] - line[1] for line in lines)[len(lines) // 2] if lines else 0
    kept = []
    for line in sorted(lines, key=lambda line: abs(line[3] - line[1] - usual)):
        if not any(line[0] < other[2] and other[0] < line[2]
                   and min(line[3], other[3]) - max(line[1], other[1]) > .2 * usual for other in kept):
            kept.append(line)
    return sorted(kept, key=lambda line: line[1])


def book_score(lines, scale=1.0):
    """(how many of the lines end at the same right edge as a book's rows do, how wide they are together)."""
    best = 0, 0
    for right in {line[2] for line in lines}:
        flush = [line for line in lines if abs(line[2] - right) <= FLUSH * scale]
        best = max(best, (len(flush), sum(line[2] - line[0] for line in flush)))
    return best


def _lines_of(dark, around, across, unit, step):
    """The boxes of the lines in rows of dark bits; around: the bits near paper."""
    def size(value):
        return max(1, round(value * unit))

    full = (1 << across) - 1
    edges, join = _tall_runs(dark, size(EDGE_HIGH)), size(JOIN)
    writing = [bits & ~(edges[y] | _long_runs(bits, size(EDGE_WIDE))) & around[y] if bits else 0
               for y, bits in enumerate(dark)]
    joined = []
    for y, bits in enumerate(writing):
        bits |= writing[y - 1] if y else 0
        bits |= writing[y + 1] if y + 1 < len(writing) else 0
        joined.append(_grown(bits, join, full) if bits else 0)
    parts = sorted((box for box in _patches(joined, across)
                    if LINE_HIGH[0] * unit <= box[3] - box[1] <= LINE_HIGH[1] * unit
                    and box[2] - box[0] >= WORD_WIDE * unit), key=lambda box: box[0])
    lines = []
    for box in parts:
        for line in lines:
            shared = min(line[3], box[3]) - max(line[1], box[1])
            if shared >= .6 * min(line[3] - line[1], box[3] - box[1]) and box[0] - line[2] <= LINE_GAP * unit:
                line[:] = line[0], min(line[1], box[1]), max(line[2], box[2]), max(line[3], box[3])
                break
        else:
            lines.append(list(box))
    # The box of the writing itself, without what joined it (`join` left and right, one row above and below).
    return [((line[0] + join) * step, (line[1] + 1) * step, (line[2] - join) * step, (line[3] - 1) * step)
            for line in lines if line[2] - line[0] >= LINE_WIDE * unit]


def _on_paper(width, gray, line, ink):
    """Whether the box is mostly paper with some writing on it: no light writing on black, no picture."""
    left, top, right, bottom = line
    box = b"".join(gray[y * width + left:y * width + right] for y in range(top, bottom))
    return (box.translate(_PAPER_BITS).count(b"1") >= PAPER_SHARE * len(box)
            and box.translate(_INK_BITS[ink]).count(b"1") >= INK_SHARE * len(box))


def page_of_lines(width, height, gray, lines, game_height=None):
    """(width, height, gray rows, [(top on the page, line)]) of a white page with the `lines` one below the other."""
    scale = (game_height or height) / BASE_HEIGHT
    pad, space, margin = (max(1, round(value * scale)) for value in (PAD, SPACE, MARGIN))
    across = max(right - left for left, _, right, _ in lines) + 2 * (pad + margin)
    blank, edge = b"\xff" * across, b"\xff" * margin
    rows, tops = [blank] * space, []
    for left, top, right, bottom in lines:
        tops.append(len(rows))
        start, end = max(0, left - pad), min(width, right + pad)
        for y in range(top - pad, bottom + pad):
            row = gray[y * width + start:y * width + end].translate(_STRETCHED) if 0 <= y < height else b""
            rows.append((edge + row).ljust(across, b"\xff"))
        rows += [blank] * space
    return across, len(rows), b"".join(rows), tops


def _mean(first, second):
    """The mean of two pictures, pixel by pixel."""
    size = len(first)
    one, other = int.from_bytes(first, "little"), int.from_bytes(second, "little")
    half = ((one ^ other) & int.from_bytes(b"\xfe" * size, "little")) >> 1
    return ((one & other) + half).to_bytes(size, "little")


def doubled(width, height, gray):
    """The picture twice as wide and high, the pixels between two the mean of both."""
    wide = bytearray(2 * len(gray))
    wide[0::2] = gray
    wide[1::2] = _mean(gray, gray[1:] + gray[-1:])
    wide, across = bytes(wide), 2 * width
    between = _mean(wide, wide[across:] + wide[-across:])
    return across, 2 * height, b"".join(part[y * across:(y + 1) * across] for y in range(height)
                                        for part in (wide, between))


def words_by_line(table, tops, zoom=1):
    """The text of each line of the page from Tesseract's table (TSV): {index: text}, without the scraps it was unsure of
    at either end: a torn edge of the row beside the writing reads "|" or "ze". The row's count at its start never goes
    without a trace: one it was unsure of stands as UNSURE_COUNT."""
    found = {}
    for row in DictReader(StringIO(table), delimiter="\t", quoting=QUOTE_NONE):
        if row.get("level") != "5" or not (word := (row.get("text") or "").strip()):
            continue
        left, middle = int(row["left"]), (int(row["top"]) + int(row["height"]) / 2) / zoom
        index = max((index for index, top in enumerate(tops) if top <= middle), default=None)
        if index is not None:
            found.setdefault(index, []).append((left, word, float(row["conf"])))
    return {index: text for index, words in found.items() if (text := line_text(sorted(words)))}


def line_text(words):
    """The text of a line's words [(left, word, certainty)], "" without one it was sure of (words_by_line)."""
    words = [word for word in words if any(letter.isalnum() for letter in word[1])]
    if all(certainty < SURE for _, _, certainty in words):
        return ""
    held = [place for place, (_, word, certainty) in enumerate(words) if certainty >= SURE or len(word) > SCRAP]
    dropped, kept = words[:held[0]], [word for _, word, _ in words[held[0]:held[-1] + 1]]
    if _COUNT.fullmatch(kept[0]):
        if words[held[0]][2] < SURE_COUNT and kept[0] != "1x":
            kept[0] = UNSURE_COUNT
    elif dropped:
        # What stood in front of the name is its count, "1x" or one that was not read.
        kept.insert(0, "1x" if dropped[-1][1] == "1x" else UNSURE_COUNT)
    return " ".join(kept)


class LinuxPanelOCR:
    """Tesseract as a program of its own per reading: nothing stays in memory between two presses of the key."""

    def __init__(self, environ=None, find=which, run=subprocess.run):
        self.environ, self.find, self.run = os.environ if environ is None else environ, find, run
        self.lock = Lock()
        self.known = None  # (program, options with its languages), looked for until found with both

    def program(self):
        """(program, options) of the Tesseract to use, or None: the AppImage's own, else the system's with the
        languages it has. Installed while the Runbook runs, the next press finds it, a language pack too."""
        with self.lock:
            if self.known is not None:
                return self.known
            found = self._look()
            if found is not None and self._complete(found):
                self.known = found
            return found

    @staticmethod
    def _complete(known):
        return all(language in known[1][-1].split("+") for language in LANGUAGES)

    def _look(self):
        folder = self.environ.get(BUNDLED)
        if folder and (program := Path(folder) / "tesseract").is_file():
            return str(program), ("--tessdata-dir", str(Path(folder) / "tessdata"), "-l", "+".join(LANGUAGES))
        program = self.find("tesseract")
        if not program:
            return None
        try:
            listed = self.run([program, "--list-langs"], stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return None
        there = listed.stdout.decode("utf-8", "replace").split()
        languages = [language for language in LANGUAGES if language in there]
        return (program, ("-l", "+".join(languages))) if languages else None

    def install_hint(self, distribution=None):
        """The command that installs Tesseract with both languages, "" where they are there. For a distribution not
        known here the names of what is needed."""
        known = self.program()
        if known is not None and self._complete(known):
            return ""
        if distribution is None:
            try:
                release = platform.freedesktop_os_release()
            except OSError:
                release = {}
            distribution = f"{release.get('ID', '')} {release.get('ID_LIKE', '')}"
        for name in distribution.split():
            if command := INSTALL.get(FAMILIES.get(name, name)):
                return command
        return "tesseract + eng, deu"

    def read_lines(self, width, height, pixels):
        """((text, left, top, width, height), ...) in pixels of the lines of writing on paper in the left panel of a
        BGRX picture of the game. NoTextRecognition without Tesseract, OSError where it fails or takes too long."""
        known = self.program()
        if known is None:
            raise NoTextRecognition("Tesseract is not installed")
        shift, across, gray = panel_gray(width, height, pixels)
        lines, brighter = find_lines(across, height, gray), gray.translate(_BRIGHTER)
        more, scale = find_lines(across, height, brighter), height / BASE_HEIGHT
        if book_score(more, scale)[0] >= book_score(lines, scale)[0] + MORE_ROWS:
            lines, gray = more, brighter
        if not lines:
            return ()
        page_width, page_height, page, tops = page_of_lines(across, height, gray, lines)
        zoom = 1
        if height < DOUBLE_BELOW:
            page_width, page_height, page = doubled(page_width, page_height, page)
            zoom = 2
        texts = words_by_line(self._recognise(known, page_width, page_height, page), tops, zoom)
        return tuple((texts[index], left + shift, top, right - left, bottom - top)
                     for index, (left, top, right, bottom) in enumerate(lines) if index in texts)

    def _recognise(self, known, width, height, gray):
        program, options = known
        # psm 6: one block of lines. One thread: more only take the game's, the reading gets no faster.
        command = [program, "stdin", "stdout", *options, "--psm", "6", "--dpi", "150",
                   "-c", "tessedit_create_tsv=1"]
        environment = {**self.environ, "OMP_THREAD_LIMIT": "1"}
        if "--tessdata-dir" in options:
            # The AppImage's libraries, for this program alone.
            environment["LD_LIBRARY_PATH"] = str(Path(program).parent / "lib")
        try:
            done = self.run(command, input=b"P5\n%d %d\n255\n" % (width, height) + gray, capture_output=True,
                            timeout=TIMEOUT, check=True, env=environment)
        except subprocess.TimeoutExpired as error:
            raise OSError(f"Tesseract took longer than {TIMEOUT} s") from error
        except subprocess.CalledProcessError as error:
            reason = (error.stderr or b"").decode("utf-8", "replace").strip()[-300:]
            raise OSError(f"Tesseract failed ({error.returncode}): {reason}") from error
        return done.stdout.decode("utf-8", "replace")
