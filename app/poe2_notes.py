"""Local notes with images interleaved at text positions."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import time
import tkinter as tk
from uuid import uuid4

from poe2_files import replace_file
from poe2_overlay_controls import brand_title


PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
HISTORY_LIMIT = 100
TYPING_PAUSE = 1  # seconds: letters typed without a longer break are undone together
# Zoom steps of the image view as (zoom, subsample). Tk scales by whole factors only,
# so every step keeps text in screenshots sharp instead of mixing both.
ZOOM_STEPS = ((1, 4), (1, 3), (1, 2), (1, 1), (2, 1), (3, 1), (4, 1), (6, 1), (8, 1))
ACTUAL_SIZE = ZOOM_STEPS.index((1, 1))
FIT_LIMIT = 4
WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")


@dataclass(frozen=True)
class NoteContent:
    text: str = ""
    images: tuple[tuple[int, str], ...] = ()


def _atomic_write(path, data):
    scratch = path.with_name(f".{uuid4().hex}.tmp")
    try:
        scratch.write_bytes(data)
        replace_file(scratch, path)
    finally:
        scratch.unlink(missing_ok=True)


class NotesStore:
    def __init__(self, path):
        self.path = Path(path)
        self.document = self.path.with_suffix(".json")
        self.assets = self.path.with_name(f"{self.path.stem}_images")

    def load(self):
        try:
            data = self.document.read_text(encoding="utf-8")
        except FileNotFoundError:
            try:
                return NoteContent(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return NoteContent()
        note = json.loads(data)
        if not isinstance(note, dict) or note.get("version") != 1 or not isinstance(note.get("text"), str):
            raise ValueError("Invalid local note document")
        text = note["text"]
        refs = note.get("images")
        if not isinstance(refs, list):
            raise ValueError("Invalid local note image list")
        images = []
        last_offset = 0
        for pair in refs:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("Invalid local note image placement")
            offset, digest = pair
            if (type(offset) is not int or not last_offset <= offset <= len(text)
                    or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
                raise ValueError("Invalid local note image reference")
            images.append((offset, digest))
            last_offset = offset
        return NoteContent(text, tuple(images))

    def save(self, note):
        if note.images or self.document.exists():
            contents = json.dumps({"version": 1, "text": note.text, "images": note.images}, ensure_ascii=False)
            _atomic_write(self.document, contents.encode("utf-8"))
        else:
            _atomic_write(self.path, note.text.encode("utf-8"))

    def add_image(self, digest, data):
        path = self.assets / f"{digest}.png"
        if not path.is_file():
            self.assets.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, data)

    def read_image(self, digest):
        with (self.assets / f"{digest}.png").open("rb") as stream:
            return stream.read(MAX_IMAGE_BYTES + 1)


class NoteImages:
    """Keep Tk image positions and mixed text/image edits in the same document."""

    def __init__(self, editor, store, on_open=None):
        self.editor = editor
        self.store = store
        self.on_open = on_open
        self.text_cursor = editor["cursor"] or "xterm"
        self.references = {}
        self.checks = {}     # the boxes of a to-do list: ticked (poe2_note_format)
        self.format = None   # its NoteFormat shows the Markdown signs of the text
        self.typed_at = 0
        self.previews = {}
        self.available_width = 0
        self.current = None
        self.past = []
        self.future = []
        editor.bind("<Configure>", self._resize, add="+")
        editor.bind("<<Undo>>", lambda _event: self._undo_or_redo(self.past, self.future))
        editor.bind("<<Redo>>", lambda _event: self._undo_or_redo(self.future, self.past))
        if on_open is not None:
            editor.bind("<ButtonPress-1>", self._click, add="+")
            editor.bind("<Motion>", self._hover, add="+")

    def _name_at(self, x, y):
        for name in self.editor.image_names():
            box = self.editor.bbox(name)
            if box and box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]:
                return name
        return None

    def _click(self, event):
        name = self._name_at(event.x, event.y)
        if name in self.checks:
            self.format.toggle(name)
        elif name in self.references:
            self.on_open(self.references[name])
        else:
            return None
        return "break"

    def _hover(self, event):
        cursor = "hand2" if self._name_at(event.x, event.y) else self.text_cursor
        if self.editor["cursor"] != cursor:
            self.editor.configure(cursor=cursor)

    def read(self, start="1.0", end="end-1c"):
        text = []
        images = []
        offset = 0
        for kind, value, _index in self.editor.dump(start, end, text=True, image=True):
            if kind == "text":
                text.append(value)
                offset += len(value)
            elif value in self.checks:
                text.append("[x] " if self.checks[value] else "[ ] ")
                offset += 4
            else:
                images.append((offset, self.references[value]))
        return NoteContent("".join(text), tuple(images))

    def load(self, note):
        self._replace(note, "end-1c")
        self.editor.edit_reset()
        self._start_history(self.read())
        self.editor.edit_modified(False)

    def _replace(self, note, caret):
        editor = self.editor
        editor.delete("1.0", "end")
        self.references.clear()
        self.checks.clear()
        offset = 0
        for end, digest in note.images:
            editor.insert("end", note.text[offset:end])
            self._embed("end-1c", digest, self._stored_preview(digest))
            offset = end
        editor.insert("end", note.text[offset:])
        if self.format is not None:
            self.format.refresh(whole=True)
        editor.mark_set("insert", caret)

    def _start_history(self, note):
        # Tk's text undo does not reliably restore embedded images, neither a pasted one nor the box of a point.
        self.editor.configure(undo=False)
        self.current = (note, self.editor.index("insert"))

    def record_edit(self):
        if self.current is None:
            return
        note = self.read()
        before = self.current[0]
        if note != before:
            now = time.monotonic()
            letter = (abs(len(note.text) - len(before.text)) == 1 and note.images == before.images
                      and note.text.count("\n") == before.text.count("\n"))
            if not (letter and now - self.typed_at < TYPING_PAUSE):
                self.past.append(self.current)
                del self.past[:-HISTORY_LIMIT]
            self.typed_at = now if letter else 0
            self.current = (note, self.editor.index("insert"))
            self.future.clear()

    def _undo_or_redo(self, source, destination):
        if self.current is None:
            return None
        self.record_edit()
        if source:
            destination.append(self.current)
            self.current = source.pop()
            self.typed_at = 0
            self._replace(*self.current)
            self.editor.see("insert")
            self.editor.edit_modified(True)
        return "break"

    def insert(self, payloads):
        items = []
        for data in payloads:
            try:
                width = self._png_width(data)
                step = self._step(width)
                digest = sha256(data).hexdigest()
                cached = self.previews.get(digest)
                preview = cached[2] if cached and cached[1] == step else self._preview(data, step)
                self.store.add_image(digest, data)
            except (OSError, ValueError, tk.TclError):
                continue
            self.previews[digest] = (width, step, preview)
            items.append((digest, preview))
        if not items:
            return False
        if self.current is None:
            self._start_history(self.read())
        else:
            self.record_edit()
        selection = self.editor.tag_ranges("sel")
        if selection:
            self.editor.mark_set("insert", selection[0])
            self.editor.delete(*selection)
        for digest, preview in items:
            self._embed("insert", digest, preview)
        self.editor.see("insert")
        self.editor.edit_modified(True)
        return True

    def _embed(self, index, digest, preview):
        name = self.editor.image_create(index, image=preview, padx=1, pady=3)
        self.references[name] = digest

    @staticmethod
    def _png_width(data):
        if not 24 <= len(data) <= MAX_IMAGE_BYTES or not data.startswith(PNG_HEADER):
            raise ValueError("Invalid PNG image")
        width, height = struct.unpack_from(">II", data, 16)
        if not width or not height or width * height > MAX_IMAGE_PIXELS:
            raise ValueError("Unsupported PNG dimensions")
        return width

    def _step(self, width):
        available = self.available_width or 340
        return max(1, (width + available - 1) // available)

    def _preview(self, data, step):
        original = tk.PhotoImage(master=self.editor, data=data, format="png")
        return original.subsample(step, step) if step > 1 else original

    def _stored_preview(self, digest):
        cached = self.previews.get(digest)
        if cached and cached[1] == self._step(cached[0]):
            return cached[2]
        try:
            data = self.store.read_image(digest)
            width = self._png_width(data)
            step = self._step(width)
            preview = self._preview(data, step)
        except (OSError, ValueError, tk.TclError):
            width, step = 18, 1
            preview = tk.PhotoImage(master=self.editor, width=width, height=14)
            preview.put("#805752", to=(0, 0, width, 14))
        self.previews[digest] = (width, step, preview)
        return preview

    def _resize(self, event):
        inset = sum(self.editor.winfo_pixels(self.editor.cget(option))
                    for option in ("padx", "borderwidth", "highlightthickness"))
        width = max(64, event.width - 2 * inset - 2)
        if event.width <= 1 or width == self.available_width:
            return
        self.available_width = width
        for name, digest in self.references.items():
            if name in self.editor.image_names():
                self.editor.image_configure(name, image=self._stored_preview(digest))


class ImageViewer:
    """A note image in its own window: fitted at first, zoomable at the pointer and movable by dragging."""

    def __init__(self, master, data, *, bounds, colors, font, labels, make_button, on_close=None):
        self.on_close = on_close
        self.window = window = tk.Toplevel(master, bg=colors["bg"])
        window.withdraw()
        window.title(brand_title(labels["title"]))
        window.attributes("-topmost", True)
        self.source = tk.PhotoImage(master=window, data=data, format="png")
        self.size = self.source.width(), self.source.height()
        self.step = None
        self.offset = None
        self.drag = None
        self.job = None
        self.photo = None
        bar = tk.Frame(window, bg=colors["bg"], padx=6, pady=6)
        bar.pack(side="top", fill="x")
        for label, action in (("−", lambda: self.zoom(-1)), ("+", lambda: self.zoom(1)),
                              (labels["fit"], self.fit), ("100 %", self.actual)):
            make_button(bar, label, action).pack(side="left", padx=(0, 6))
        self.scale_label = tk.Label(bar, bg=colors["bg"], fg=colors["muted"], font=font)
        self.scale_label.pack(side="left", padx=(4, 0))
        make_button(bar, "✕", self.close).pack(side="right")
        tk.Label(bar, text=labels["hint"], bg=colors["bg"], fg=colors["muted"], font=font).pack(
            side="right", padx=(0, 10))
        self.canvas = canvas = tk.Canvas(window, bg=colors["bg"], bd=0, highlightthickness=0, cursor="fleur",
                                         width=1, height=1)
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Configure>", lambda _event: self._schedule())
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._move)
        canvas.bind("<ButtonRelease-1>", self._release)
        for sequence in WHEEL_EVENTS:
            canvas.bind(sequence, self._wheel)
        for sequence in ("<plus>", "<KP_Add>"):
            window.bind(sequence, lambda _event: self.zoom(1))
        for sequence in ("<minus>", "<KP_Subtract>"):
            window.bind(sequence, lambda _event: self.zoom(-1))
        window.bind("<Escape>", lambda _event: self.close())
        window.protocol("WM_DELETE_WINDOW", self.close)
        # Open as large as the image fits on the monitor, centred, at most nine tenths of its work area.
        left, top, right, bottom = bounds
        room_width, room_height = (right - left) * 9 // 10, (bottom - top) * 9 // 10
        window.update_idletasks()
        bar_height = bar.winfo_reqheight()
        width, height = self._scaled(self._fit_step(room_width, room_height - bar_height))
        width, height = max(420, min(room_width, width)), max(300, min(room_height, height + bar_height))
        window.geometry(f"{width}x{height}+{left + (right - left - width) // 2}+{top + (bottom - top - height) // 2}")
        window.deiconify()
        window.focus_force()

    def _scaled(self, step):
        zoom, subsample = ZOOM_STEPS[step]
        return tuple(-(-length * zoom // subsample) for length in self.size)

    def _view(self):
        return max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())

    def _fit_step(self, width, height):
        fitting = [step for step, (zoom, subsample) in enumerate(ZOOM_STEPS) if zoom <= FIT_LIMIT * subsample
                   and all(scaled <= room for scaled, room in zip(self._scaled(step), (width, height)))]
        return fitting[-1] if fitting else 0

    def _clamp(self, offset, step):
        """Centre an image smaller than the view, otherwise keep the view inside the image."""
        result = []
        for index, (full, view) in enumerate(zip(self._scaled(step), self._view())):
            if full <= view:
                result.append(-((view - full) // 2))
            elif offset is None:
                result.append((full - view) // 2)
            else:
                result.append(min(max(offset[index], 0), full - view))
        return tuple(result)

    def _schedule(self):
        if self.job is None:
            self.job = self.window.after_idle(self._render)

    def _render(self):
        self.job = None
        if not self.window.winfo_exists():
            return
        width, height = self._view()
        if self.step is None:
            self.step = self._fit_step(width, height)
        zoom, subsample = ZOOM_STEPS[self.step]
        left, top = self.offset = self._clamp(self.offset, self.step)
        full_width, full_height = self._scaled(self.step)
        source_width, source_height = self.size
        # Copy only the visible part, aligned to the subsample grid.
        x1, y1 = max(0, left) * subsample // zoom, max(0, top) * subsample // zoom
        x1, y1 = x1 - x1 % subsample, y1 - y1 % subsample
        x2 = min(source_width, -(-min(full_width, left + width) * subsample // zoom) + subsample)
        y2 = min(source_height, -(-min(full_height, top + height) * subsample // zoom) + subsample)
        photo = tk.PhotoImage(master=self.canvas)
        photo.tk.call(photo, "copy", self.source, "-from", x1, y1, x2, y2,
                      "-zoom", zoom, zoom, "-subsample", subsample, subsample)
        self.canvas.delete("image")
        self.canvas.create_image(x1 * zoom // subsample - left, y1 * zoom // subsample - top,
                                 image=photo, anchor="nw", tags="image")
        self.photo = photo
        self.scale_label.configure(text=f"{round(100 * zoom / subsample)} %")

    def set_step(self, step, at=None):
        """Change the zoom step and keep the image point under ``at`` (canvas pixels) in place."""
        step = max(0, min(len(ZOOM_STEPS) - 1, step))
        current = self.step if self.step is not None else self._fit_step(*self._view())
        width, height = self._view()
        x, y = at or (width // 2, height // 2)
        left, top = self._clamp(self.offset, current)
        (zoom, subsample), (new_zoom, new_subsample) = ZOOM_STEPS[current], ZOOM_STEPS[step]
        self.offset = (round((left + x) * subsample / zoom * new_zoom / new_subsample - x),
                       round((top + y) * subsample / zoom * new_zoom / new_subsample - y))
        self.step = step
        self._schedule()

    def zoom(self, direction, at=None):
        current = self.step if self.step is not None else self._fit_step(*self._view())
        self.set_step(current + direction, at)

    def fit(self):
        self.step, self.offset = self._fit_step(*self._view()), None
        self._schedule()

    def actual(self):
        self.set_step(ACTUAL_SIZE)

    def _toggle(self, at):
        fitted = self._fit_step(*self._view())
        if self.step != fitted:
            self.fit()
        else:
            self.set_step(ACTUAL_SIZE if fitted < ACTUAL_SIZE else fitted + 1, at)

    def _press(self, event):
        step = self.step if self.step is not None else self._fit_step(*self._view())
        self.drag = (event.x, event.y, self._clamp(self.offset, step), False)

    def _move(self, event):
        if self.drag is None:
            return
        x, y, (left, top), moved = self.drag
        if not moved and abs(event.x - x) < 4 and abs(event.y - y) < 4:
            return
        self.drag = (x, y, (left, top), True)
        self.offset = (left - event.x + x, top - event.y + y)
        self._schedule()

    def _release(self, event):
        drag, self.drag = self.drag, None
        if drag is not None and not drag[3]:
            self._toggle((event.x, event.y))

    def _wheel(self, event):
        self.zoom(1 if event.num == 4 or getattr(event, "delta", 0) > 0 else -1, (event.x, event.y))
        return "break"

    def close(self):
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        if self.window.winfo_exists():
            self.window.destroy()
        if self.on_close is not None:
            self.on_close(self)
