"""Notes as Markdown: what one types becomes what it means, right in the text (Fabi, 23.12.2026: "am liebsten wäre mir
dafür glaube ich als Markdown formatieren dann braucht man keine Buttons").

    [] or [ ] point to tick off      [x] done      - or * bullet      # title      **bold**  *italic*  ~~struck~~

The note itself stays plain text with these signs, so older versions and other programs read it. A box is a picture in
the text that a click ticks; the signs of a title, bold or italic do not show, not even while one writes (feedback on
the 2.3 beta, 24.12.2026): Enter, Backspace and the menu's "Fett" know where they stand. The small menu above the notes (poe2_standalone_overlay.notes_bar) sets the same signs. `tasks` reads the points for the hideout."""

from collections import namedtuple
import re
from tkinter import font as tkfont

from poe2_build_import_interface_controls import photo, surface_grid
from poe2_overlay_theme_art import mix_color

CHECK = re.compile(r"(?:[-*•] )?\[([ xX]?)\] ")
BULLET = re.compile(r"[-*•] ")
TITLE = re.compile(r"(#{1,3}) +")
# Bold also ends behind a space: while one writes between the menu's signs, each word but the last is followed by one.
SPANS = (("note_bold", "**", re.compile(r"\*\*(?=\S)(.+?)\*\*")),
         ("note_italic", "*", re.compile(r"(?<![*\w])\*(?=[^\s*])([^*]+?)(?<=[^\s*])\*(?![*\w])")),
         ("note_struck", "~~", re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")))
DOT = "• "
MARKS = {"check": "[ ] ", "bullet": DOT, "title": "# "}
DONE, DONE_TICK = "#2f5a31", "#c4ecae"
# Below the others stands what a line is, above them the signs.
TAGS = ("note_title1", "note_title2", "note_title3", "note_point", "note_bullet", "note_bold", "note_italic",
        "note_struck", "note_done", "note_sign")

Task = namedtuple("Task", "line text done group")


def plain(text):
    """A line without the signs of bold, italic and struck words."""
    for _, _, pattern in SPANS:
        text = pattern.sub(r"\1", text)
    return text.strip()


def tasks(text):
    """The points to tick off in a note: line number (from 1), words, whether it is done, the title above it."""
    found, group = [], ""
    for number, line in enumerate(text.split("\n"), 1):
        if title := TITLE.match(line):
            group = plain(line[title.end():])
        elif (check := CHECK.match(line)) and (words := plain(line[check.end():])):
            found.append(Task(number, words, check[1] in ("x", "X"), group))
    return found


def _distance(x, y, start, end):
    (left, top), (right, bottom) = start, end
    wide, high = right - left, bottom - top
    part = max(0, min(1, ((x - left) * wide + (y - top) * high) / (wide * wide + high * high)))
    return ((x - left - part * wide) ** 2 + (y - top - part * high) ** 2) ** .5


def box_picture(master, size, gap, done, ground, edge):
    """The box of a point with round corners, ticked in green, and the gap to its words; one per look."""
    images = master._root().__dict__.setdefault("_note_boxes", {})
    key = size, gap, done, ground, edge
    if key not in images:
        line, radius = max(1, round(size / 11)), max(2, round(size * .26))
        if done:
            grid = [list(row) for row in surface_grid(size, size, radius, DONE, DONE, ground)]
            corner = (size * .24, size * .52), (size * .43, size * .71), (size * .77, size * .31)
            half = max(.8, size * .065)
            for y in range(size):
                for x in range(size):
                    away = min(_distance(x + .5, y + .5, corner[0], corner[1]),
                               _distance(x + .5, y + .5, corner[1], corner[2]))
                    if away < half + .5:
                        grid[y][x] = mix_color(grid[y][x], DONE_TICK, min(1, half + .5 - away))
        else:
            grid = [list(row) for row in surface_grid(size, size, radius, edge, edge, ground)]
            inner = size - 2 * line
            for y, row in enumerate(surface_grid(inner, inner, max(1, radius - line), ground, ground, edge)):
                grid[y + line][line:line + inner] = row
        images[key] = photo(master._root(), tuple((*row, *(ground,) * gap) for row in grid))
    return images[key]


class NoteFormat:
    """Shows the signs of a note in its Tk text as what they mean."""

    def __init__(self, images):
        self.images, self.editor = images, images.editor
        self.checks = images.checks  # name of the picture in the text: ticked
        self.boxes = {}              # ticked: its picture
        self.fonts = {}
        self.lines = []
        images.format = self
        editor = self.editor
        editor.bind("<Return>", self._return)
        editor.bind("<KP_Enter>", self._return)
        editor.bind("<BackSpace>", self._backspace)
        editor.bind("<Delete>", self._delete)
        editor.bind("<<Copy>>", self._copy)
        editor.bind("<<Cut>>", self._cut)

    # Looks ------------------------------------------------------------------------------------------------------

    def style(self, *, font, title_fonts, ink, muted, accent, ground):
        """The fonts and colours of the HUD; the boxes are drawn on the notes' ground."""
        editor = self.editor
        base = tkfont.Font(root=editor, font=font)
        for name, options in (("note_bold", {"weight": "bold"}), ("note_italic", {"slant": "italic"}),
                              ("note_done", {"overstrike": True})):
            kept = self.fonts.get(name) or tkfont.Font(root=editor)
            kept.configure(**{**base.actual(), **options})
            self.fonts[name] = kept
            editor.tag_configure(name, font=kept)
        high = base.metrics("linespace")
        size, gap = max(11, round(high * .8)), max(5, round(high * .42))
        for level, title in enumerate(title_fonts, 1):
            editor.tag_configure(f"note_title{level}", font=title, foreground=accent, spacing1=round(high * .3),
                                 spacing3=round(high * .1))
        editor.tag_configure("note_point", lmargin2=size + gap, spacing1=round(high * .12), spacing3=round(high * .12))
        editor.tag_configure("note_bullet", lmargin2=base.measure(DOT))
        editor.tag_configure("note_struck", overstrike=True)
        editor.tag_configure("note_done", foreground=muted)
        editor.tag_configure("note_sign", foreground=muted, elide=True)
        for name in (*TAGS, "sel"):
            editor.tag_raise(name)
        edge = mix_color(ground, ink, .55)
        self.boxes = {done: box_picture(editor, size, gap, done, ground, edge) for done in (False, True)}
        for name, done in self._standing().items():
            editor.image_configure(name, image=self.boxes[done])

    # What a line is ---------------------------------------------------------------------------------------------

    def check_of(self, line):
        """The name of the box a line starts with, None without one."""
        return next((name for _, name, _ in self.editor.dump(f"{line}.0", image=True) if name in self.checks), None)

    def _standing(self):
        """The boxes still in the text: a deleted one leaves its name behind."""
        names = set(self.editor.image_names())
        for name in [name for name in self.checks if name not in names]:
            del self.checks[name]
        return self.checks

    def _text(self, line):
        return self.editor.get(f"{line}.0", f"{line}.end")

    def kind_of(self, line):
        text = self._text(line)
        return ("check" if self.check_of(line) else "title" if TITLE.match(text) else
                "bullet" if BULLET.match(text) else "")

    def _current(self):
        return int(self.editor.index("insert").split(".")[0])

    def _chosen(self):
        """The lines of the selection, else the one with the caret."""
        chosen = self.editor.tag_ranges("sel")
        if not chosen:
            return [self._current()]
        first, last = (int(str(index).split(".")[0]) for index in chosen[:2])
        return list(range(first, last + (not str(chosen[1]).endswith(".0") or last == first)))

    # Formatting -------------------------------------------------------------------------------------------------

    def refresh(self, whole=False):
        """Formats the lines that changed since the last call."""
        if not self.boxes:
            return
        if whole:
            self.lines = []
        lines, before = self.images.read().text.split("\n"), self.lines
        same = 0
        while same < min(len(lines), len(before)) and lines[same] == before[same]:
            same += 1
        end = 0
        while end < min(len(lines), len(before)) - same and lines[-1 - end] == before[-1 - end]:
            end += 1
        if whole or same < len(lines) - end or len(lines) != len(before):
            # The joint of two lines keeps the tags of both: the line before a cut is formatted anew too.
            for line in range(max(1, same), len(lines) - end + 1):
                self._format(line)
            lines = self.images.read().text.split("\n")
        self.lines = lines

    def _format(self, line):
        editor, start = self.editor, f"{line}.0"
        check, text = self.check_of(line), self._text(line)
        if check is None:
            if found := CHECK.match(text):
                editor.delete(start, f"{start} + {found.end()} chars")
                check = self.embed(start, found[1] in ("x", "X"))
                text = text[found.end():]
            elif (found := BULLET.match(text)) and text[0] != DOT[0]:
                editor.delete(start)
                editor.insert(start, DOT[0])
                text = DOT[0] + text[1:]
        for tag in TAGS:
            editor.tag_remove(tag, start, f"{line + 1}.0")

        columns = self._columns(line)

        def tag(name, first, last):
            editor.tag_add(name, f"{line}.{columns[first]}", f"{line}.{columns[last - 1] + 1}")

        whole = start, f"{line + 1}.0"
        if check is not None:
            editor.tag_add("note_point", *whole)
            if self.checks[check]:
                editor.tag_add("note_done", *whole)
        elif title := TITLE.match(text):
            editor.tag_add(f"note_title{len(title[1])}", *whole)
            tag("note_sign", 0, title.end())
        elif BULLET.match(text):
            editor.tag_add("note_bullet", *whole)
        for name, sign, pattern in SPANS:
            for found in pattern.finditer(text):
                tag(name, *found.span())
                tag("note_sign", found.start(), found.start(1))
                tag("note_sign", found.end(1), found.end())

    def embed(self, index, done):
        name = self.editor.image_create(index, image=self.boxes[done], align="center")
        self.checks[name] = done
        return name

    def _columns(self, line):
        """Where each letter of a line stands: a picture in the line takes a column of its own."""
        return [int(index.split(".")[1]) + place
                for _, words, index in self.editor.dump(f"{line}.0", f"{line}.end", text=True) for place in range(len(words))]

    def _spans(self, line):
        """The marked words of a line: (tag, before the opening sign, behind it, before the closing one, behind it)."""
        text, columns = self._text(line), self._columns(line)
        columns.append(columns[-1] + 1 if columns else 0)
        return [(name, *(columns[place] for place in (found.start(), found.start(1), found.end(1), found.end())))
                for name, _, pattern in SPANS for found in pattern.finditer(text)]

    def _caret(self):
        return tuple(int(part) for part in self.editor.index("insert").split("."))

    # Hand -------------------------------------------------------------------------------------------------------

    def toggle(self, name):
        self.checks[name] = done = not self.checks[name]
        self.editor.image_configure(name, image=self.boxes[done])
        self.editor.edit_modified(True)

    def tick(self, line, done):
        """Ticks the point of a line, from the hideout's list; False when the note has none there."""
        name = self.check_of(line)
        if name is None:
            return False
        if self.checks[name] != done:
            self.toggle(name)
        return True

    def _leave(self):
        """The caret goes behind the closing signs it stands before; whether it stood before one."""
        moved = False
        while (place := self._caret()) and (ends := [end for _, _, _, last, end in self._spans(place[0])
                                                     if last <= place[1] < end]):
            self.editor.mark_set("insert", f"{place[0]}.{max(ends)}")
            moved = True
        return moved

    def _backspace(self, _event=None):
        """Deletes the letter one sees before the caret, never half of a sign; the start of a title or of marked words
        takes their signs away."""
        editor, (line, column) = self.editor, self._caret()
        if editor.tag_ranges("sel"):
            return None
        title = TITLE.match(self._text(line)) if self.check_of(line) is None else None
        if title and column == title.end():
            editor.delete(f"{line}.0", f"{line}.{column}")
            return "break"
        for _, start, first, last, end in self._spans(line):
            if column == first:
                editor.delete(f"{line}.{last}", f"{line}.{end}")
                editor.delete(f"{line}.{start}", f"{line}.{first}")
                return "break"
            if last <= column <= end:
                if last - first == 1:
                    editor.delete(f"{line}.{start}", f"{line}.{end}")
                    return "break"
                return self._erase(line, last - 1)
        if editor.get("insert - 2 chars", "insert + 2 chars") == "****":  # "Fett" and nothing written yet
            editor.delete("insert - 2 chars", "insert + 2 chars")
            return "break"
        return self._erase(line, column - 1) if column and self._spans(line) else None

    def _erase(self, line, column):
        """Takes exactly this letter: beside marked words Tk 9 (the Windows build) takes the hidden signs along."""
        self.editor.delete(f"{line}.{column}")
        self.editor.mark_set("insert", f"{line}.{column}")
        return "break"

    def _delete(self, _event=None):
        """Deletes the letter one sees behind the caret."""
        editor, (line, column) = self.editor, self._caret()
        if not editor.tag_ranges("sel"):
            for _, start, first, last, end in self._spans(line):
                if start <= column <= first and last - first == 1:
                    editor.delete(f"{line}.{start}", f"{line}.{end}")
                    return "break"
                if start <= column < first or last <= column < end:
                    column = first if column < first else end
                    break
            if self._spans(line) and column < len(self._text(line)):
                return self._erase(line, column)
        return None

    def _return(self, event):
        """Enter goes on with the list; on an empty point it ends it. With Shift the line below is an ordinary one.
        Marked words end with their line."""
        if not self.editor.tag_ranges("sel"):
            self._leave()
        editor, line = self.editor, self._current()
        kind = self.kind_of(line)
        if event.state & 1 or kind not in ("check", "bullet") or editor.index("insert") == f"{line}.0":
            return None
        if not self._text(line)[len(DOT) if kind == "bullet" else 0:].strip():
            editor.delete(f"{line}.0", f"{line}.end")
        else:
            if chosen := editor.tag_ranges("sel"):
                editor.delete(*chosen)
            editor.insert("insert", "\n" + MARKS[kind])
        editor.see("insert")
        return "break"

    def _clear(self, line):
        kind, start = self.kind_of(line), f"{line}.0"
        if kind == "check":
            self.editor.delete(start)
        elif kind:
            self.editor.delete(start, f"{start} + {(TITLE if kind == 'title' else BULLET).match(self._text(line)).end()} chars")

    def mark(self, kind):
        """Makes the chosen lines points, bullets or titles; what they are already becomes ordinary text."""
        lines = self._chosen()
        away = all(self.kind_of(line) == kind for line in lines)
        for line in lines:
            self._clear(line)
            if not away:
                self.editor.insert(f"{line}.0", MARKS[kind])
        self.editor.focus_force()

    def bold(self):
        """Bold words of the selection, ordinary again where they are bold; without one what one writes next is bold,
        or no longer."""
        editor, sign = self.editor, "**"
        if not (chosen := [str(index) for index in editor.tag_ranges("sel")[:2]]):
            line, column = self._caret()
            if any(name == "note_bold" and last <= column < end for name, _, _, last, end in self._spans(line)):
                self._leave()
            elif editor.get("insert - 2 chars", "insert + 2 chars") == sign * 2:
                editor.delete("insert - 2 chars", "insert + 2 chars")
            else:
                editor.insert("insert", sign * 2)
                editor.mark_set("insert", "insert - 2 chars")
        elif span := self._bold_span(*chosen):
            line, start, first, last, end = span
            editor.delete(f"{line}.{last}", f"{line}.{end}")
            editor.delete(f"{line}.{start}", f"{line}.{first}")
        elif "\n" not in (words := editor.get(*chosen)):
            if words.strip():
                editor.insert(chosen[1], sign)
                editor.insert(chosen[0], sign)
        editor.focus_force()

    def _bold_span(self, start, end):
        """(line, *places of the signs) of the bold words that are chosen as a whole, with or without their hidden
        signs."""
        (line, left), (below, right) = (map(int, index.split(".")) for index in (start, end))
        return next(((line, before, first, last, behind) for name, before, first, last, behind in self._spans(line)
                     if name == "note_bold" and before <= left <= first and last <= right <= behind), None) \
            if line == below else None

    def clear_done(self):
        """Takes the ticked points out of the note; undo brings them back."""
        for line in sorted((int(self.editor.index(name).split(".")[0])
                            for name, done in self._standing().items() if done), reverse=True):
            last = self.editor.compare(f"{line}.end", ">=", "end-1c")
            self.editor.delete(f"{line - 1}.end" if last and line > 1 else f"{line}.0",
                               f"{line}.end" if last else f"{line + 1}.0")
        self.editor.focus_force()

    def has_done(self):
        return any(self._standing().values())

    def _copy(self, _event=None):
        """The class's own copy leaves a box out: copied text carries its sign."""
        editor = self.editor
        chosen = editor.tag_ranges("sel")
        if not chosen or not any(editor.compare(chosen[0], "<=", name) and editor.compare(name, "<", chosen[1])
                                 for name in self._standing()):
            return None
        editor.clipboard_clear()
        editor.clipboard_append(self.images.read(*chosen[:2]).text)
        return "break"

    def _cut(self, event=None):
        if self._copy(event) is None:
            return None
        self.editor.delete("sel.first", "sel.last")
        return "break"


__all__ = ["NoteFormat", "Task", "tasks"]
