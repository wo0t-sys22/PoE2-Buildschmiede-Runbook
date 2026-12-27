"""Phase-specific guide copy, with links into the editable setup."""

from collections import Counter
from dataclasses import dataclass
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from urllib.parse import quote

from poe2_build_import_interface_controls import Pill, RoundCard
from poe2_build_editorial import BUILD_TOPICS, PHASE_TOPICS, editorial_lines, phase_label, reference_parts
from poe2_build_loadout import SLOTS, slot_label
from poe2_build_terms import gem_color, gem_entry, gem_spans
from poe2_overlay_theme_art import status_color, theme_family
from poe2_r18_features import ITEM_COLORS, term_key, term_matches
from poe2_sheet import ModeTrack
from poe2_spectre import spectre_title, unbound_name
from poe2_website_content import LIMITS


TOPICS = {
    "overview": ("Überblick", "Overview"),
    "general": ("Spielweise", "Playstyle"),
    "why": ("Mechanik", "Mechanics"),
    "quests": ("Questwahl", "Quests"),
    "gems": ("Fertigkeiten", "Skills"),
    "gear": ("Ausrüstung", "Gear"),
    "tree": ("Passivbaum", "Passive tree"),
}
TAB_TOPICS = ("gear", "gems", "tree")
BLOCK_TOPICS = {
    "gems": "gems", "gemPriority": "gems", "rotation": "gems",
    "gear": "gear", "itemPriority": "gear", "crafting": "gear",
    "tree": "tree", "asc": "tree",
}


@dataclass
class GuideField:
    owner: dict
    path: tuple
    heading: str
    value: str
    lines: bool = False

    def write(self, value):
        parent = self.owner
        for key in self.path[:-1]:
            if isinstance(parent, dict) and not isinstance(parent.get(key), (dict, list)):
                parent[key] = {}
            parent = parent[key]
        value = value.strip()
        parent[self.path[-1]] = [line.strip() for line in value.splitlines() if line.strip()] if self.lines else value


def guide_fields(phase, topic, text):
    """Retain the source of every paragraph, including published HUD guides."""
    fields = []

    def add(path, heading, value, *, lines=False):
        if lines and isinstance(value, list):
            value = "\n".join(row for row in value if isinstance(row, str))
        if isinstance(value, str) and value.strip():
            fields.append(GuideField(phase, path, heading, value, lines))

    label = text(*TOPICS[topic])
    if topic == "general":
        add(("note",), label, phase.get("note"))
    hints = phase.get("guideHints")
    if topic != "general" and isinstance(hints, dict):
        add(("guideHints", topic), label, hints.get(topic), lines=True)
    original = phase.get("overlayStage")
    if isinstance(original, dict):
        for key, group, heading in (("quick", "general", label), ("next", "general", text(*PHASE_TOPICS["next"])),
                                    ("playstyle", "general", label), ("nextSteps", "general", text(*PHASE_TOPICS["next"])),
                                    ("why", "why", label), ("quests", "quests", label),
                                    ("skills", "gems", label), ("craft", "gear", label), ("passives", "tree", label)):
            if group == topic:
                add(("overlayStage", key), heading, original.get(key), lines=key not in ("quick", "next"))
    guide = phase.get("guideText")
    if isinstance(guide, dict):
        for key, value in guide.items():
            if BLOCK_TOPICS.get(key, "general") == topic:
                add(("guideText", key), label, value)
        blocks = guide.get("blocks")
        for index, block in enumerate(blocks if isinstance(blocks, list) else ()):
            if not isinstance(block, dict):
                continue
            if BLOCK_TOPICS.get(str(block.get("placement") or block.get("type")), "general") == topic:
                title = block.get("title")
                add(("guideText", "blocks", index, "text"), title if isinstance(title, str) and title else label,
                    block.get("text"))
    if not fields:
        path = ("note",) if topic == "general" else ("guideHints", topic)
        fields.append(GuideField(phase, path, label, "", topic != "general"))
    return fields


def reader_fields(build, phase, topic, text, language):
    """Display all sources for this topic; localized edits go into the chosen language only."""
    if topic == "overview":
        owner, keys, labels = build, BUILD_TOPICS, BUILD_TOPICS
    else:
        owner = phase
        keys = ("next", "playstyle") if topic == "general" else (topic,)
        labels = PHASE_TOPICS
    fields = [GuideField(owner, ("editorial", key, language), text(*labels[key]),
                         "\n".join(editorial_lines(owner, key, language)), lines=True) for key in keys]
    if topic != "overview":
        fields.extend(field for field in guide_fields(phase, topic, text) if field.value)
    return fields


@dataclass(frozen=True)
class GuideLink:
    kind: str
    target: str | int
    name: str
    aliases: tuple = ()


def guide_links(phase, setup, data, language, fields=()):
    """Use the website's item:, gem:, group: and node: namespaces."""
    links = {}

    def gem(ident, fallback=""):
        if not isinstance(ident, str) or not ident:
            return
        row = next((data[group][ident] for group in ("skills", "supports", "previewSkills", "previewSupports")
                    if ident in data.get(group, {})), {})
        name = unbound_name((row.get("de") if language == "de" else None) or row.get("name") or fallback)
        if name:
            names = tuple(x for x in (row.get("name"), row.get("de")) if isinstance(x, str))
            links[f"gem:{ident}"] = GuideLink("gem", ident, name, names)

    counts = Counter()
    for index, group in enumerate(setup.get("gems", [])):
        ident = group["id"]
        ref = group.get("overlayRef")
        gem(ident, ref.get("name", "") if isinstance(ref, dict) else "")
        link = links.get(f"gem:{ident}")
        if link:
            key = f"group:{ident}-{counts[ident]}"
            title = spectre_title(data, ident, group.get("monster"), language) or link.name
            links[key] = GuideLink("group", index, f"{title} · Setup {index + 1}")
        counts[ident] += 1
        for socket in group.get("sockets", []):
            gem(socket.get("id") if isinstance(socket, dict) else socket)
    extra = phase.get("gemReferences")
    for row in extra if isinstance(extra, list) else ():
        if isinstance(row, dict):
            gem(row.get("id"))
    for slot in dict.fromkeys((*SLOTS, *setup.get("gear", {}))):
        item = setup.get("gear", {}).get(slot, {})
        ref = item.get("overlayRef")
        name = next((item[key] for key in ("sourceName", "unique", "item", "base") if item.get(key)), None)
        name = name or (ref.get("name") if isinstance(ref, dict) else "")
        label = slot_label(slot, language)
        links[f"item:{slot}"] = GuideLink("item", slot, f"{label} · {name}" if name else label, (name,) if name else ())
    node_paths = list(setup.get("tree", {}).values())
    explicit_nodes = []
    for field in fields:
        for _, ref, _ in reference_parts(field.value):
            kind, _, ident = ref.partition(":")
            if kind == "gem":
                gem(ident)
            elif kind == "node":
                explicit_nodes.append(ident)
    for path in [*node_paths, explicit_nodes]:
        if not isinstance(path, list):
            continue
        for node in path:
            ident = str(node)
            row = data["nodes"].get(ident, {})
            name = (row.get("de") if language == "de" else None) or row.get("name")
            if name:
                links[f"node:{ident}"] = GuideLink("node", ident, name)
    return links


def linked_segments(value, links, language=None):
    """Resolve authored targets first, then whole catalogue and equipped-item names."""
    aliases = {}
    for key, link in links.items():
        if language and link.kind == "gem":
            continue
        for name in link.aliases:
            if isinstance(name, str) and len(name.strip()) >= 3:
                alias = term_key(name)
                aliases[alias] = key if aliases.get(alias, key) == key else None
    aliases = {name: key for name, key in aliases.items() if key}
    for part, key, token in reference_parts(value):
        if token:
            yield part, key if key in links else None
            continue
        matches = list(term_matches(part, aliases))
        if language:
            preferred = {link.target for link in links.values() if link.kind == "gem" and link.aliases}
            matches.extend((start, end, f"gem:{ident}") for start, end, ident in gem_spans(part, language, preferred))
        offset = 0
        for start, end, target in sorted(matches, key=lambda hit: (hit[0], -hit[1])):
            if start < offset:
                continue
            if start > offset:
                yield part[offset:start], None
            yield part[start:end], target
            offset = end
        if offset < len(part):
            yield part[offset:], None


class BuildImportGuideMixin:
    def make_phases(self, page):
        """Guide notes of the selected phase. The phase rail beside the tabs picks and orders the phases."""
        self.guide_topic = "general"
        self.guide_resize_job = None
        self.guide_reader_width = 0
        page.columnconfigure(1, weight=1)
        page.rowconfigure(0, weight=1)
        self.guide_page = right = ttk.Frame(page)
        right.grid(row=0, column=1, sticky="nsew")
        # The topics as the tabs of the large windows, the note in a quiet card, as on the pages beside it.
        host = self.host or self
        looks, colors = getattr(host, "round_looks", host.looks), host.palette
        px, card_ground = looks.px, colors.card
        self.guide_topics = ModeTrack(right, host, [(topic, self.text(*labels)) for topic, labels in TOPICS.items()],
                                      self.select_guide_topic)
        self.guide_topics.frame.pack(anchor="w", pady=(0, px(12)))
        self.guide_topic_rows = 1
        card = RoundCard(right, looks, fill=card_ground, edge=card_ground, ground=colors.shell, padx=18, pady=16,
                         radius=px(16))
        card.pack(fill="x")
        self.guide_title = tk.Label(card.body, anchor="w", bg=card_ground, fg=colors.text, bd=0, padx=0, pady=0,
                                    font=(looks.family, 15, "bold"))
        self.guide_title.pack(fill="x", pady=(0, px(8)))
        self.guide_box = box = tk.Frame(card.body, bg=card_ground)
        box.pack(fill="x")
        self.guide_reader = reader = tk.Text(box, wrap="word", borderwidth=0, padx=0, pady=0, height=5, width=1,
                                              font=(theme_family(self.app), 12), cursor="arrow", highlightthickness=0,
                                              takefocus=True, bg=card_ground, fg=colors.text, relief="flat",
                                              selectbackground=colors.tones["selected"][0], selectforeground=colors.text)
        reader.build_import_colors = True
        self.guide_scroll = ttk.Scrollbar(box, command=reader.yview)
        reader.configure(yscrollcommand=self.guide_scroll.set)
        reader.pack(fill="both", expand=True)
        reader.tag_configure("heading", foreground=self.theme.accent, spacing1=3, spacing3=3,
                             font=(theme_family(self.app, heading=True), 12, "bold"))
        reader.tag_configure("strengths", foreground=status_color(self.theme, "#a0ee7d"))
        reader.tag_configure("weaknesses", foreground=status_color(self.theme, "#ffbdb0"))
        reader.tag_configure("link", underline=True, foreground=self.theme.accent)
        reader.tag_configure("focused", background=self.theme.selection_color, foreground=self.theme.selection_text)
        reader.tag_bind("link", "<Button-1>", self.follow_guide_reference)
        reader.tag_bind("link", "<Enter>", lambda _: reader.configure(cursor="hand2"))
        reader.tag_bind("link", "<Leave>", lambda _: reader.configure(cursor="arrow"))
        reader.bind("<Tab>", lambda _: self.step_guide_reference(1))
        reader.bind("<Shift-Tab>", lambda _: self.step_guide_reference(-1))
        if reader.tk.call("tk", "windowingsystem") == "x11":
            reader.bind("<ISO_Left_Tab>", lambda _: self.step_guide_reference(-1))
        reader.bind("<Return>", lambda _: self.follow_guide_reference())
        reader.bind("<FocusOut>", lambda _: reader.tag_remove("focused", "1.0", "end"))
        self.guide_actions = bar = tk.Frame(card.body, bg=card_ground)
        bar.pack(fill="x", pady=(px(12), 0))

        def pill(parent, command):
            return Pill(parent, "", command, looks=looks, size=12, padx=16, pady=6)

        self.guide_edit, self.guide_open = pill(bar, self.edit_guide_field), pill(bar, self.open_guide_topic)
        self.guide_edit.pack(side="left")
        self.guide_open.pack(side="right")
        self.guide_setup = tk.Frame(right, bg=colors.shell)
        self.guide_setup_links = [pill(self.guide_setup, lambda tab=tab: self.tabs.select(tab)) for tab in range(3)]
        right.bind("<Configure>", self.fit_guide_page)
        reader.bind("<Configure>", self.guide_reader_resized)
        reader.bind("<Destroy>", self.cancel_guide_resize)

    def cancel_guide_resize(self, _event=None):
        if self.guide_resize_job is not None:
            self.guide_reader.after_cancel(self.guide_resize_job)
            self.guide_resize_job = None

    def fit_guide_page(self, event):
        """The topics in one row, in a narrow window in two."""
        pills = tuple(self.guide_topics.pills.values())
        gap = self.looks.px(3)
        rows = 1 if sum(pill.winfo_reqwidth() + gap for pill in pills) + self.looks.px(12) <= event.width else 2
        if rows != self.guide_topic_rows:
            self.guide_topic_rows, columns = rows, -(-len(pills) // rows)
            for pill in pills:
                pill.pack_forget()
            for index, pill in enumerate(pills):
                pill.grid(row=index // columns, column=index % columns, sticky="ew", padx=(gap if index % columns else 0, 0))
        self.schedule_guide_height()

    def guide_reader_resized(self, event):
        if event.width != self.guide_reader_width:
            self.guide_reader_width = event.width
            self.schedule_guide_height()

    def schedule_guide_height(self, _event=None):
        if self.guide_resize_job is None:
            self.guide_resize_job = self.guide_reader.after_idle(self.fit_guide_height)

    def fit_guide_height(self):
        self.guide_resize_job = None
        reader = self.guide_reader
        if reader.winfo_width() < 3 or self.guide_page.winfo_height() < 10:
            return
        line_height = tkfont.Font(root=reader, font=reader.cget("font")).metrics("linespace")
        usable = (self.guide_page.winfo_height() - self.guide_box.winfo_rooty() + self.guide_page.winfo_rooty()
                  - self.guide_actions.winfo_reqheight() - self.looks.px(12 + 16) - 8)
        if self.guide_setup.winfo_manager():
            usable -= self.guide_setup.winfo_reqheight() + self.looks.px(12)
        # Include heading spacing. Use display lines so wrapping tracks the actual window width.
        lines = (reader.count("1.0", "end", "displaylines") or (1,))[0]
        headings = len(reader.tag_ranges("heading")) // 2
        required = lines + (headings * 6 + line_height - 1) // line_height
        capacity = max(2, usable // max(1, line_height))
        if required > capacity and not self.guide_scroll.winfo_manager():
            self.guide_scroll.pack(side="right", fill="y", before=reader)
        elif required <= capacity and self.guide_scroll.winfo_manager():
            # Extra horizontal space can only reduce wrapping when the scrollbar disappears.
            self.guide_scroll.pack_forget()
        desired = max(2, min(required, capacity))
        if int(reader.cget("height")) != desired:
            reader.configure(height=desired)

    def show_phase_shortcuts(self, phase, topic):
        for button in self.guide_setup_links:
            button.pack_forget()
        self.guide_setup.pack_forget()
        if not phase or topic not in ("general", "overview", "why", "quests"):
            return
        gear = sum(bool(item) for item in self.setup.get("gear", {}).values())
        gems = len(self.setup.get("gems", []))
        nodes = len({str(ident) for path in self.setup.get("tree", {}).values() for ident in path})
        labels = ((gear, self.text("Ausrüstung", "Gear")), (gems, self.text("Fertigkeiten", "Skills")),
                  (nodes, self.text("Passivpunkte", "Passive nodes")))
        for button, (count, label) in zip(self.guide_setup_links, labels):
            if count:
                button.button.configure(text=f"{label} · {count} →")
                button.pack(side="left", padx=(0, self.looks.px(8)))
        if gear or gems or nodes:
            self.guide_setup.pack(fill="x", pady=(self.looks.px(12), 0))

    def refresh_phases(self):
        self.select_guide_topic(self.guide_topic)

    def guide_excerpt(self, tab_index):
        if tab_index not in range(len(TAB_TOPICS)) or self.phase < 0:
            return ""
        fields = reader_fields(self.build, self.build["phases"][self.phase], TAB_TOPICS[tab_index],
                               self.text, self.language)
        value = next((field.value for field in fields if field.value), "")
        return "".join(label for label, _, _ in reference_parts(value)).split("\n", 1)[0]

    def show_guide_topic(self, tab_index):
        self.tabs.select(3)
        self.select_guide_topic(TAB_TOPICS[tab_index])

    def open_guide_topic(self):
        if self.guide_topic in TAB_TOPICS:
            self.tabs.select(TAB_TOPICS.index(self.guide_topic))

    def follow_guide_reference(self, event=None):
        reader = self.guide_reader
        index = f"@{event.x},{event.y}" if event else reader.tag_nextrange("focused", "1.0")
        if not event and index:
            index = index[0]
        if index:
            ref = next((self.guide_targets[tag] for tag in reader.tag_names(index) if tag in self.guide_targets), None)
            if ref:
                self.open_guide_target(ref.kind, ref.target)
        return "break"

    def step_guide_reference(self, step):
        reader = self.guide_reader
        current = reader.tag_nextrange("focused", "1.0")
        reader.tag_remove("focused", "1.0", "end")
        span = (reader.tag_nextrange("link", current[1] if current else "1.0") if step > 0 else
                reader.tag_prevrange("link", current[0] if current else "end"))
        if span:
            reader.tag_add("focused", *span)
            reader.see(span[0])
        else:
            neighbour = reader.tk_focusNext() if step > 0 else reader.tk_focusPrev()
            if neighbour:
                neighbour.focus_set()
        return "break"

    def select_guide_topic(self, topic):
        self.guide_topic = topic
        reader = self.guide_reader
        reader.configure(state="normal")
        reader.delete("1.0", "end")
        for tag in reader.tag_names():
            if tag.startswith(("ref-", "tip-")):
                reader.tag_delete(tag)
        self.guide_topics.show(topic)
        is_phase = self.phase >= 0
        phase = self.build["phases"][self.phase] if is_phase else {}
        title = self.build.get("name") if topic == "overview" else phase_label(phase, self.language)
        self.guide_title.configure(text=title or self.text("Aktuelles Setup", "Current setup"))
        self.guide_fields = reader_fields(self.build, phase, topic, self.text, self.language)
        links = guide_links(phase, self.setup, self.data, self.language, self.guide_fields)
        self.guide_links = links
        self.guide_targets = {}
        self.guide_tooltips = {}
        active_tags = {}
        tip_tags = {}

        def plain(label):
            tipper = getattr(self.app, "term_tips", None)
            start = reader.index("end-1c")
            reader.insert("end", label, ())
            for a, b, color in term_matches(label, ITEM_COLORS):
                tag = f"color-{color}"
                reader.tag_configure(tag, foreground=color)
                reader.tag_add(tag, f"{start}+{a}c", f"{start}+{b}c")
            for a, b in tipper.spans(label) if tipper else ():
                entry = tipper.lookup(label[a:b])
                if entry:
                    if entry not in tip_tags:
                        tag = tip_tags[entry] = f"tip-{len(tip_tags)}"
                        self.guide_tooltips[tag] = entry
                        reader.tag_configure(tag, underline=True)
                    reader.tag_add(tip_tags[entry], f"{start}+{a}c", f"{start}+{b}c")

        def insert(label, key=None):
            if key and key.startswith("gem:") and key not in links:
                ident = key[4:]
                entry = gem_entry(ident, self.language)
                if entry:
                    links[key] = GuideLink("gem", ident, entry[0])
            if key not in links:
                plain(label)
                return
            if key not in active_tags:
                tag = active_tags[key] = f"ref-{len(active_tags)}"
                ref = self.guide_targets[tag] = links[key]
                if ref.kind == "gem":
                    entry = gem_entry(ref.target, self.language)
                    if entry:
                        self.guide_tooltips[tag] = entry
                        reader.tag_configure(tag, foreground=gem_color(ref.target))
            reader.insert("end", label, ("link", active_tags[key]))

        visible = [field for field in self.guide_fields if field.value]
        if visible:
            for index, field in enumerate(visible):
                if index:
                    reader.insert("end", "\n\n")
                if len(visible) > 1 or topic == "overview":
                    role = field.path[1] if topic == "overview" else None
                    sign = {"strengths": "+  ", "weaknesses": "−  "}.get(role, "")
                    reader.insert("end", sign + field.heading + "\n", ("heading", role) if sign else ("heading",))
                for label, key in linked_segments(field.value, links, self.language):
                    insert(label, key)
        elif topic == "overview":
            reader.insert("end", self.text("Welche Idee steckt hinter dem Build? Ergänze hier seine Stärken und Schwächen.",
                                           "What makes the build work? Add its strengths and weaknesses here."))
        elif is_phase:
            reader.insert("end", self.text("Für diese Phase gibt es hier noch keinen Hinweis.",
                                           "There is no note for this part of the phase yet."))
        else:
            reader.insert("end", self.text("Wähle eine Phase oder erstelle eine aus deinem aktuellen Setup.",
                                           "Select a phase or create one from your current setup."))
        references = phase.get("gemReferences")
        extra = [(f"gem:{row.get('id')}", row.get("label")) for row in references if isinstance(row, dict)
                 and f"gem:{row.get('id')}" in links] if topic == "gems" and isinstance(references, list) else []
        if extra:
            reader.insert("end", "\n\n")
            reader.insert("end", self.text("Im Guide empfohlen", "Recommended in this guide") + "\n", "heading")
            for index, (key, hint) in enumerate(extra):
                if index:
                    reader.insert("end", "\n")
                insert(links[key].name, key)
                if isinstance(hint, str) and hint.strip():
                    for label, linked in linked_segments(f"  ·  {hint}", links, self.language):
                        insert(label, linked)
        reader.tag_raise("focused")
        reader.configure(state="disabled")
        self.guide_edit.button.configure(state="normal" if is_phase or topic == "overview" else "disabled",
                                         text=self.text("Hinweis bearbeiten", "Edit note") if visible else
                                              self.text("+ Hinweis", "+ Add note"))
        if topic in TAB_TOPICS:
            self.guide_open.button.configure(text=self.text(*{"gear": ("Inventar öffnen →", "Open inventory →"),
                "gems": ("Fertigkeiten öffnen →", "Open skills →"), "tree": ("Baum öffnen →", "Open tree →")}[topic]))
            self.guide_open.pack(side="right")
        else:
            self.guide_open.pack_forget()
        self.show_phase_shortcuts(phase, topic)
        self.schedule_guide_height()

    def save_phase_notes(self):
        # Edits are committed in the modal editor before the interface can change phase or save.
        pass

    def edit_guide_field(self):
        if self.phase < 0 and self.guide_topic != "overview":
            return
        dialog = tk.Toplevel(self.window)
        dialog.transient(self.window)
        dialog.attributes("-topmost", True)  # in front of the HUD and the game, like every popup
        dialog.title(self.text("Hinweis bearbeiten", "Edit note"))
        pane = ttk.Frame(dialog, padding=12)
        pane.pack(fill="both", expand=True)
        fields = self.guide_fields
        choice = ttk.Combobox(pane, values=[f"{i + 1} · {f.heading}" for i, f in enumerate(fields)], state="readonly")
        first = next((index for index, field in enumerate(fields) if field.value), 0)
        choice.current(first)
        if len(fields) > 1:
            choice.pack(fill="x", pady=(0, 6))
        advice = ttk.Label(pane)
        advice.pack(fill="x", pady=(0, 3))
        box = tk.Text(pane, width=55, height=9, wrap="word", undo=True, padx=7, pady=6)
        box.pack(fill="both", expand=True)
        box.tag_configure("ref", foreground=self.theme.accent, underline=True)
        bar = ttk.Frame(pane)
        bar.pack(fill="x", pady=(8, 4))
        links = self.guide_links
        keys = sorted(links, key=lambda key: links[key].name.casefold())
        picker = ttk.Combobox(bar, values=[links[k].name for k in keys], state="readonly", width=20)
        picker.set(self.text("Verweis wählen", "Choose reference"))
        picker.pack(side="left", fill="x", expand=True)
        tokens = {}
        drafts = [field.value for field in fields]
        active = first

        def insert_reference(at, label, key, raw):
            tag = f"token-{len(tokens)}"
            tokens[tag] = (label, key, raw)
            box.insert(at, label, ("ref", tag))

        def render():
            tokens.clear()
            box.delete("1.0", "end")
            field = fields[active]
            if field.path[0] == "editorial":
                lang = {"de": self.text("Deutsch", "German"), "en": self.text("Englisch", "English"),
                        "hybrid": "Hybrid"}[self.language]
                advice.configure(text=lang + " · " + self.text("Ein Hinweis pro Zeile", "One note per line"))
            else:
                advice.configure(text=self.text("Importierter Originaltext", "Imported original text"))
            for label, key, raw in reference_parts(drafts[active]):
                if raw:
                    insert_reference("end", label, key, raw)
                else:
                    box.insert("end", label, ())
            box.edit_reset()

        def content():
            result = []
            for kind, value, index in box.dump("1.0", "end-1c", text=True):
                tag = next((tag for tag in box.tag_names(index) if tag in tokens), "")
                if tag:
                    old_label, key, raw = tokens[tag]
                    value = raw if value == old_label else f"[[{quote(key, safe='')}|{quote(value, safe='')}]]"
                result.append(value)
            return "".join(result)

        def select(_event):
            nonlocal active
            drafts[active] = content()
            active = choice.current()
            render()

        def attach():
            if 0 <= picker.current() < len(keys):
                key = keys[picker.current()]
                label = links[key].name
                insert_reference("insert", label, key, f"[[{quote(key, safe='')}|{quote(label, safe='')}]]")
                box.focus_set()

        def apply():
            drafts[active] = content()
            for field, value in zip(fields, drafts):
                if field.path[0] == "editorial" and value != field.value:
                    rows = [row.strip() for row in value.splitlines() if row.strip()]
                    if len(rows) > LIMITS["lines"] or any(len(row) > LIMITS["line"] for row in rows):
                        maximum, length = LIMITS["lines"], LIMITS["line"]
                        self.error(self.text(
                            f"{field.heading}: Pro Abschnitt sind bis zu {maximum} Hinweise mit je {length} Zeichen möglich.",
                            f"{field.heading}: Each section accepts up to {maximum} notes of {length} characters each."),
                            parent=dialog)
                        return
            for field, value in zip(fields, drafts):
                if value != field.value:
                    field.write(value)
            dialog.destroy()
            self.select_guide_topic(self.guide_topic)

        choice.bind("<<ComboboxSelected>>", select)
        ttk.Button(bar, text=self.text("Einfügen", "Insert"), command=attach).pack(side="left", padx=(5, 0))
        end = ttk.Frame(pane)
        end.pack(fill="x", pady=(4, 0))
        ttk.Button(end, text=self.text("Übernehmen", "Apply"), command=apply).pack(side="right")
        ttk.Button(end, text=self.text("Abbrechen", "Cancel"), command=dialog.destroy).pack(side="right", padx=5)
        self.apply_palette(pane)
        render()
        self.looks.dress(dialog)
        dialog.grab_set()
        box.focus_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.bind("<Control-Return>", lambda _: apply())
