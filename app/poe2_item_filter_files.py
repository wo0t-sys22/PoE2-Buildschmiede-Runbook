"""Local filters the Runbook changes in place, and the originals it keeps of them (Fabi, 26.12.2026: "er speichert
meine Änderungen auch nicht obwohl es ein lokaler Filter ist").

A local filter gets the player's rules and colours in its own file: the same name, so the game only has to reload. What
stood there before is kept for good in the Runbook's data (`FilterFiles`, one folder per filter), apart from the few
backups of poe2_item_filter_rules.write_filter:

    original-<hash>.filter      the filter without anything of the Runbook, byte for byte
    geschrieben-<hash>.filter   what the Runbook last made of it
    stand-<hash>.json           which line of that file came from which line of the original
    von-hand-<hash>.filter      a copy of the Runbook's someone changed by hand, before it was written anew

What the Runbook adds stands between two marks (BEGIN, END), each naming the original it belongs to. So a file at hand
says what it is, and `FilterFiles.original` finds the filter below it:

- without the marks it is a filter of the player's, new or exported again: it is the original itself;
- as the Runbook wrote it: the original kept;
- changed by hand since: the same changes, whatever the Runbook did to each block is undone (`merge`);
- the kept original is gone: what stands outside the marks, unless colours were changed there as well. Those cannot be
  told from the player's, so nothing is written (`OriginalMissing`).

The rules always go over the original, never over a file that has them, so nothing goes in twice.
"""

from __future__ import annotations

from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time

from poe2_item_filter import SECTION, FilterDocument, decode_filter, parse_filter
from poe2_item_filter_styles import ADDED, FRAME, FRAME_TYPE

FOLDER = "itemfilter-original"
KEPT = 10  # originals kept per filter: the first one and the newest
BEGIN = "# >>> Buildschmiede Runbook"
END = "# <<< Buildschmiede Runbook"
MARK = re.compile(re.escape(BEGIN.encode()) + rb"[^\r\n]*\[original=([0-9a-f]{64}) farben=(\w*)\]")
HEAD = re.compile(r"([#\s]*)(?:Show|Hide|Minimal)(?=\s|#|$)")  # the first line of a block, switched off or not
OWN_TAG = "$type->runbook->"
FRAME_TAG = f"$type->{FRAME_TYPE}"  # the blocks the colours add
OWN = -2  # origin of a line between the marks; ADDED and FRAME are the colours' own, any other is a line of the original
LOCK_WAIT, LOCK_AGE = 3, 10  # seconds to wait for another writer, and after which its lock counts as left behind


class OriginalMissing(OSError):
    """The original of a filter with the Runbook's colours in it is gone: nothing may be written over it."""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def begin_line(sha, palette, words=""):
    return f"{BEGIN}{': ' + words if words else ''} [original={sha} farben={palette}]"


def is_changed(raw):
    """Whether a file has something of the Runbook's in place."""
    return BEGIN.encode() in raw or OWN_TAG.encode() in raw


@dataclass
class Original:
    """A filter without the Runbook's part: its bytes, and whether they cannot be told for sure ("missing")."""
    raw: bytes
    path: Path | None = None
    trouble: str = ""

    @cached_property
    def sha(self):
        return digest(self.raw)

    @cached_property
    def document(self) -> FilterDocument:
        return parse_filter(decode_filter(self.raw), self.path)


# ---------------------------------------------------------------------------------------------- taking the part out


def _regions(lines):
    """[(first line, one past the last)] of what stands between the marks; None when a mark lacks its other half."""
    found, start = [], None
    for index, line in enumerate(lines):
        if line.startswith(BEGIN):
            if start is not None:
                return None
            start = index
        elif line.startswith(END):
            if start is None:
                return None
            found.append((start, index + 1))
            start = None
    return None if start is not None else found


def _paragraphs(lines):
    found = [[]]
    for line in lines:
        if line.strip():
            found[-1].append(line)
        elif found[-1]:
            found.append([])
    return [part for part in found if part]


def _written_by_hand(part, own):
    """What of the lines between two marks is the player's: every paragraph the Runbook did not write there. own: the
    paragraphs it wrote, None when nobody knows them any more."""
    kept = []
    for lines in _paragraphs(line for line in part if not line.startswith((BEGIN, END))):
        if own is not None and lines in own:
            continue
        rule = next((line for line in lines if re.match(r"#?(Show|Hide|Minimal)\b", line)), "")
        if not rule or own is None and OWN_TAG in rule:
            continue
        # A rule of the Runbook's he changed there is his now.
        kept += [line.replace(OWN_TAG, "$type->eigene->") for line in lines] + [""]
    return kept


def _loose(lines):
    """Lines of the Runbook's without their marks: the marks left over, its headings and its tagged rules."""
    document, gone = parse_filter("\n".join(lines) + "\n"), set()
    for block in document.blocks:
        if OWN_TAG in block.comment:
            blank = block.end < len(lines) and not lines[block.end].strip()
            gone.update(range(block.start, block.end + blank))
    for index, line in enumerate(lines):
        if line.startswith((BEGIN, END)):
            gone.add(index)
        elif re.match(r"# \[\[\d+\]\] Buildschmiede Runbook", line):
            gone.update(near for near in (index - 1, index, index + 1)
                        if 0 <= near < len(lines) and (near == index or lines[near].startswith("#==")))
    return [line for index, line in enumerate(lines) if index not in gone]


def take_out(lines, written=None):
    """The lines of a file without what the Runbook put between its marks; what the player wrote there stays, in its
    place. written: the lines the Runbook wrote, None when they are not known."""
    regions = _regions(lines)
    if regions is None:
        return _loose(lines)
    own = None
    if written is not None:
        own = [part for start, end in _regions(written) or () for part in _paragraphs(
            line for line in written[start:end] if not line.startswith((BEGIN, END)))]
    found, at = [], 0
    for start, end in regions:
        found += lines[at:start] + _written_by_hand(lines[start:end], own)
        at = end
    found += lines[at:]
    return _loose(found) if any(OWN_TAG in line for line in found) else found


def _core(line):
    """A line without its indent and without the "#" that switches it off."""
    return line.lstrip("# \t")


def _blocks(lines):
    """[(first line, one past the last)] of the blocks, switched-off ones too, however their "#" is written."""
    found, start = [], None
    for index, line in enumerate([*lines, ""]):
        head = HEAD.match(line)
        if start is not None and (head or not line.strip() or line.startswith("#===") or SECTION.match(line)):
            found.append((start, index))
            start = None
        if head:
            start = index
    return found


def _frames_out(lines, own):
    """The lines without the blocks the colours added (own: their paragraphs); one the player changed is his now."""
    own = [[_core(line) for line in part] for part in own]
    found, index = [], 0
    while index < len(lines):
        if FRAME_TAG not in lines[index]:
            found.append(lines[index])
            index += 1
            continue
        end = next((at for at in range(index, len(lines)) if not lines[at].strip()), len(lines))
        if [_core(line) for line in lines[index:end]] not in own:
            found += [line.replace(FRAME_TAG, "$type->eigene->frame") for line in lines[index:end + 1]]
        index = end + 1
    return found


def _taken_out(original, rest, blocks):
    """The lines of the original the colours took out: {number of the block: their indexes} and, for whole blocks,
    [(number of the block they stood before, their indexes)]."""
    block_of = {origin: number for number, (start, end) in enumerate(blocks)
                for _, origin in rest[start:end] if origin >= 0}
    left = {origin for _, origin in rest}
    first = [min((origin for _, origin in rest[start:end] if origin >= 0), default=0) for start, end in blocks]
    lost, apart = {}, []
    for index, line in enumerate(original):
        if index in left:
            continue
        if index - 1 in block_of and line.strip() and not HEAD.match(line):
            block_of[index] = block_of[index - 1]
            lost.setdefault(block_of[index], []).append(index)
        elif apart and apart[-1][1][-1] == index - 1:
            apart[-1][1].append(index)
        else:
            apart.append((bisect_right(first, index), [index]))
    return lost, apart


def _partners(ours, theirs):
    """For each of their blocks (as cores of its lines) the number of the one of ours it was: the same lines, else the
    same name behind Show or Hide, else most lines alike; None for a new one. Copied, it finds the same one again."""
    same, named, seen = {}, {}, {}
    for number, block in enumerate(ours):
        same.setdefault(tuple(block), []).append(number)
        if name := block[0].partition(" ")[2]:
            named.setdefault(name, []).append(number)
    found = []
    for block in theirs:
        numbers, key = same.get(tuple(block)), tuple(block)
        seen[key] = seen.get(key, -1) + 1
        found.append(numbers[min(seen[key], len(numbers) - 1)] if numbers else None)
    free = [number for number in range(len(ours)) if number not in found]
    for index, block in enumerate(theirs):
        if found[index] is not None:
            continue
        lines, name = set(block[1:]), block[0].partition(" ")[2]
        alike = lambda number: len(lines.intersection(ours[number][1:]))  # noqa: E731
        best = max(named.get(name) or free, key=alike, default=None)
        if best is not None and (name in named or 2 * alike(best) > max(len(block), len(ours[best])) - 1):
            found[index] = best
    return found


def _undone(original, block, lost, found):
    """The lines of a block at hand (found) without what the colours did to it. block: [(line, origin)] as written, lost:
    the indexes of the original's lines the colours took out there. What was switched off by hand stays off."""
    steps = SequenceMatcher(None, [_core(line) for line, _ in block], [_core(line) for line in found],
                            False).get_opcodes()
    his = {_core(line).split(" ")[0] for name, _, _, j1, j2 in steps if name != "equal" for line in found[j1:j2]}
    off = HEAD.match(found[0])[1] if not HEAD.match(block[0][0])[1] else ""
    lines, waiting = [], list(lost)

    def back(before):
        while waiting and waiting[0] < before:
            line = original[waiting.pop(0)]
            if _core(line).split(" ")[0] not in his:
                lines.append(off + line)

    for name, i1, i2, j1, j2 in steps:
        if name == "equal":
            for (line, origin), now in zip(block[i1:i2], found[j1:j2]):
                if origin < 0:
                    continue
                back(origin)
                before, start = original[origin], now[:len(now) - len(_core(now))]
                lines.append(before if start == line[:len(line) - len(_core(line))] else start + _core(before))
            continue
        back(max((origin for _, origin in block[i1:i2]), default=-1))
        lines += found[j1:j2]
    back(len(original))
    return lines


def merge(original, written, origins, found):
    """The original's lines with the changes someone made by hand in the file the Runbook wrote: the file at hand, block
    by block without the colours. original, found: FilterDocument; written: the lines written; origins: the line of the
    original each came from, ADDED, OWN, FRAME."""
    rest = [(line, origin) for line, origin in zip(written, origins) if origin not in (OWN, FRAME)]
    frames = _paragraphs(line for line, origin in zip(written, origins) if origin == FRAME)
    now = _frames_out(take_out(found.lines, written), frames)
    ours, theirs = _blocks([line for line, _ in rest]), _blocks(now)
    lost, apart = _taken_out(original.lines, rest, ours)
    partners = _partners([[_core(line) for line, _ in rest[start:end]] for start, end in ours],
                         [[_core(line) for line in now[start:end]] for start, end in theirs])
    lines, done = [], 0
    for (start, end), number in zip(theirs, partners):
        lines += now[done:start]
        done = end
        if number is None:
            lines += now[start:end]
            continue
        while apart and apart[0][0] <= number:
            lines += [original.lines[index] for index in apart.pop(0)[1]]
        lines += _undone(original.lines, rest[slice(*ours[number])], lost.get(number, ()), now[start:end])
    lines += now[done:]
    return lines + [original.lines[index] for _, part in apart for index in part]


def as_text(lines, like):
    """Lines as a file with the line ends and the byte order mark of a document."""
    return ("\ufeff" if like.bom else "") + like.newline.join(lines) + (like.newline if like.final_newline else "")


# ---------------------------------------------------------------------------------------------- the originals kept


class FilterFiles:
    """The kept originals of the local filters, and the one way to change such a filter. root: a folder in the
    Runbook's data."""

    def __init__(self, root):
        self.root = Path(root)

    def folder(self, path):
        name = os.path.normcase(Path(path).name)
        slug = re.sub(r"[^\w.() -]+", "_", Path(path).stem).strip(" .")[:60] or "Filter"
        return self.root / f"{slug}-{hashlib.sha256(name.encode('utf-8', 'replace')).hexdigest()[:8]}"

    def _file(self, folder, kind, sha):
        return folder / f"{kind}-{sha[:16]}.{'json' if kind == 'stand' else 'filter'}"

    def _homes(self, path):
        """The filter's own folder first, then the others: a file copied under a new name still finds its original."""
        own = self.folder(path)
        try:
            others = sorted(folder for folder in self.root.iterdir() if folder.is_dir() and folder != own)
        except OSError:
            others = []
        return [own, *others]

    def kept(self, path, sha):
        """The bytes of an original by its hash, None when they are gone or damaged."""
        for folder in self._homes(path):
            try:
                raw = self._file(folder, "original", sha).read_bytes()
            except OSError:
                continue
            if digest(raw) == sha:
                return raw
        return None

    def written(self, path, sha):
        """[(hashes of what the Runbook made of an original, newest first; the origins of its lines; its bytes)], one
        for each folder that knows it."""
        found = []
        for folder in self._homes(path):
            try:
                data = json.loads(self._file(folder, "stand", sha).read_text(encoding="utf-8"))
                hashes, origins = [str(each) for each in data["written"]], [int(each) for each in data["lines"]]
                raw = self._file(folder, "geschrieben", sha).read_bytes()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            found.append((hashes, origins, raw))
        return found

    def original(self, path, raw=None):
        """The filter below the file at hand (see the module text); reads only."""
        path = Path(path)
        raw = path.read_bytes() if raw is None else raw
        if not is_changed(raw):
            return Original(raw, path)
        mark = MARK.search(raw)
        sha, palette = (mark[1].decode(), mark[2].decode()) if mark else ("", "")
        kept = self.kept(path, sha) if sha else None
        records = self.written(path, sha) if kept is not None else []
        if any(digest(raw) in hashes for hashes, _, _ in records):
            return Original(kept, path)
        found = parse_filter(decode_filter(raw), path)
        for hashes, origins, before in records:
            lines = parse_filter(decode_filter(before)).lines
            if hashes and digest(before) == hashes[0] and len(lines) == len(origins):
                below = Original(kept, path).document
                merged = merge(below, lines, origins, found)
                if merged == below.lines and (found.newline, found.final_newline) == (below.newline,
                                                                                      below.final_newline):
                    return Original(kept, path)
                return Original(as_text(merged, found).encode("utf-8"), path)
        plain = as_text(take_out(found.lines), found).encode("utf-8")
        if kept is not None and palette:
            return Original(kept, path, "missing")  # shown as it was; what was changed since cannot be told
        return Original(plain, path, "" if digest(plain) == sha or not palette else "missing")

    # ------------------------------------------------------------------------------------------ writing

    @contextmanager
    def lock(self, wait=LOCK_WAIT):
        """One writer at a time, also from a second Runbook."""
        self.root.mkdir(parents=True, exist_ok=True)
        path, end = self.root / "schreibt.lock", time.monotonic() + wait
        while True:
            try:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except (FileExistsError, PermissionError):  # Windows: refused while the last one is being deleted
                try:
                    if time.time() - path.stat().st_mtime > LOCK_AGE:
                        path.unlink()
                        continue
                except OSError:
                    pass
                if time.monotonic() > end:
                    raise
                time.sleep(.02)
        try:
            yield
        finally:
            path.unlink(missing_ok=True)

    def write(self, path, compose, put):
        """Change a local filter: compose(Original) gives (text, origins), None for the original itself. put(path, raw)
        replaces the file. The original is on the disk before the filter is touched, and any error leaves both as they
        were. Returns what takes the change back, None when the file is right as it is."""
        path = Path(path)
        with self.lock():
            for _ in range(3):
                before, raw = _stamp(path), path.read_bytes()
                original = self.original(path, raw)
                if original.trouble:
                    raise OriginalMissing(f"Original fehlt: {path.name}")
                made = compose(original)
                new = original.raw if made is None else made[0].encode("utf-8")
                if new == raw:
                    return None
                if not os.access(path, os.W_OK):  # Linux replaces a protected file without a word
                    raise PermissionError(13, "Schreibgeschützt", str(path))
                undo = self._remember(path, original, new, made[1]) if made is not None else lambda: None
                try:
                    if _stamp(path) != before:
                        undo()
                        continue  # exported anew this very moment: once more, over that one
                    put(path, new)
                except BaseException:
                    undo()
                    raise

                def back():
                    with self.lock():
                        put(path, raw)
                        undo()

                return back
        raise PermissionError(13, "Wird gerade geändert", str(path))

    def _remember(self, path, original, new, origins):
        """Keep the original and what becomes of it; returns what takes the record back."""
        folder, raw, sha = self.folder(path), original.raw, original.sha
        folder.mkdir(parents=True, exist_ok=True)
        kept = self._file(folder, "original", sha)
        if self._read(kept) != raw:
            save(kept, raw)
            if kept.read_bytes() != raw:
                raise OSError(f"Sicherung nicht lesbar: {kept.name}")
        text, state = self._file(folder, "geschrieben", sha), self._file(folder, "stand", sha)
        before = [(file, self._read(file)) for file in (text, state)]
        hashes = next((hashes for hashes, _, _ in self.written(path, sha)), [])

        def undo():
            for file, old in before:
                if self._read(file) == old:
                    continue
                try:
                    if old is None:
                        file.unlink(missing_ok=True)
                    else:
                        save(file, old)
                except OSError:
                    logging.warning("Itemfilter: %s nicht zurückgesetzt.", file.name, exc_info=True)

        try:
            save(text, new)
            save(state, json.dumps({"name": path.name, "written": [digest(new), *hashes[:1]],
                                    "lines": list(origins)}).encode("utf-8"))
        except BaseException:
            undo()
            raise
        self._clear(folder, sha)
        return undo

    def keep(self, path, raw):
        """A copy the player changed by hand stays here for good: it is about to be written anew from its source."""
        folder = self.folder(path)
        folder.mkdir(parents=True, exist_ok=True)
        file = self._file(folder, "von-hand", digest(raw))
        if self._read(file) != raw:
            save(file, raw)

    def _clear(self, folder, current):
        """Of many originals (each export is one) the first and the newest stay."""
        found = sorted(folder.glob("original-*.filter"), key=lambda file: file.stat().st_mtime_ns)
        for file in found[1:-(KEPT - 1)]:
            sha = file.stem.partition("-")[2]
            if current.startswith(sha):
                continue
            for old in (file, folder / f"geschrieben-{sha}.filter", folder / f"stand-{sha}.json"):
                try:
                    old.unlink(missing_ok=True)
                except OSError:
                    logging.warning("Itemfilter: %s nicht gelöscht.", old.name, exc_info=True)

    @staticmethod
    def _read(path):
        try:
            return path.read_bytes()
        except OSError:
            return None


def _stamp(path):
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


def save(path, raw):
    """Write a file whole or not at all, and see it on the disk before anything else goes on."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(temporary, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        for wait in (.05, .1, .2, 0):
            try:
                temporary.replace(path)
                return
            except PermissionError:  # Windows: a scanner, or the game reading it this moment
                if not wait or not os.access(path, os.W_OK):
                    raise
                time.sleep(wait)
    finally:
        temporary.unlink(missing_ok=True)
