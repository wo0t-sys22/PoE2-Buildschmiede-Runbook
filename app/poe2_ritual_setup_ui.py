"""Editable tablet slots inside the native Atlas guide."""

from dataclasses import replace
import tkinter as tk

from poe2_language import display_label, pair_text
from poe2_overlay_controls import FlowRow, detail_action
from poe2_ritual_setup import (GOALS, PRESETS, TABLET_KINDS, RitualSetup, SetupError,
                              affix_options, evaluate, set_affixes, set_tablet, slot_count,
                              tablet_needs_rare)


TABS = {
    "omens": ("Omen-Farm", "Omen-Farm", "Omen farming"),
    "tier-zero": ("T0-Ausbau", "T0-Ausbau", "T0 upgrade"),
    "custom": ("Baukasten", "Baukasten", "Builder"),
}
TABLET_PATH = "market/modules/site/images/topics"
SLOT_ART = {
    "": (None, "empty_socket"),
    "ritual": (f"{TABLET_PATH}/tablet-ritual.webp", "ritual"),
    "freedom-of-faith": (None, "ritual"),
    "abyss": (f"{TABLET_PATH}/tablet-abyss.webp", "atlas_tablets"),
    "irradiated": ("atlas/tablet-generic.webp", "atlas_tablets"),
}
SHORT_AFFIX = {
    "ritual-omens": ("Omen-Chance", "Omen-Chance", "Omen chance"),
    "ritual-tribute": ("Günstig würfeln", "Günstige Rerolls", "Cheap rerolls"),
    "ritual-deferrals": ("Aufbewahren", "Defer", "Deferral"),
    "ritual-more-tribute": ("Mehr Tribut", "Mehr Tribute", "More Tribute"),
    "ritual-rerolls": ("Extra-Neuwürfe", "Extra-Rerolls", "Extra rerolls"),
}
WAYSTONE_OPTIONS = (("0", 0), ("1–2", 1), ("3–5", 3), ("6+", 6))


class RitualSetupView:
    def __init__(self):
        self.tab = "omens"
        self.custom = RitualSetup()
        self.slot = None
        self.map_open = False
        self.explained = set()
        self.error = ()

    @property
    def setup(self):
        return PRESETS.get(self.tab, self.custom)

    @staticmethod
    def _label(panel, de, en, hybrid=None):
        return display_label((de, hybrid or pair_text(de, en, "hybrid"), en), panel.get_language())

    @staticmethod
    def _redraw(panel, reveal=""):
        panel.render(top_index=panel.text.index("@0,0"))
        if reveal and (ranges := panel.text.tag_ranges(reveal)):
            panel.scroll_target_job = panel.after_idle(panel._scroll_to_target, ranges[0], True)

    def _change_tab(self, panel, tab, *, copy=False):
        if tab == self.tab:
            return
        if copy:
            self.custom = self.setup
        self.tab = tab
        self.slot = None
        self.map_open = False
        self.error = ()
        self._redraw(panel)

    def _toggle_map(self, panel):
        self.map_open = not self.map_open
        if self.map_open:
            self.slot = None
        self._redraw(panel, "ritual-map-options" if self.map_open else "")

    def _change_map(self, panel, **changes):
        self.custom = replace(self.custom, **changes)
        self.error = ()
        self._redraw(panel)

    def _toggle_slot(self, panel, index):
        self.slot = None if self.slot == index else index
        self.map_open = False
        self.error = ()
        self._redraw(panel, "ritual-slot-editor" if self.slot is not None else "")

    def _toggle_affix(self, panel, index, affix, data):
        selected = self.custom.tablets[index].affixes
        affixes = tuple(key for key in selected if key != affix) if affix in selected else (*selected, affix)
        self._edit(panel, set_affixes, index, affixes, data)

    def _edit(self, panel, operation, *args):
        try:
            self.custom = operation(self.custom, *args)
            self.error = ()
        except SetupError as error:
            self.error = error.labels
        self._redraw(panel, "ritual-slot-error" if self.error else "")

    def _toggle_details(self, panel):
        if self.tab in self.explained:
            self.explained.remove(self.tab)
            self._redraw(panel)
        else:
            self.explained.add(self.tab)
            self._redraw(panel, "ritual-detail-start")

    @staticmethod
    def _control_row(panel, *, flow=True):
        background = panel.text["bg"]
        holder = tk.Frame(panel.text, bg=background)
        holder.detail_inset, holder.detail_right = panel.detail_inset, panel.detail_right
        row = FlowRow(holder, bg=background, gap=panel.tile_gap) if flow else tk.Frame(holder, bg=background)
        row.grid(row=0, column=0, sticky="ew")
        panel.card_grids.append((holder, 1, ()))
        panel._embed_line(holder)
        return row

    def render(self, panel, data, preset, tone):
        language = panel.get_language()
        custom = self.tab == "custom"
        setup = self.setup
        capacity = slot_count(setup)
        panel._text_cards(((display_label(title, language), tone, self.tab == tab,
                            lambda tab=tab: self._change_tab(panel, tab)) for tab, title in TABS.items()), 3)

        if custom:
            used = sum(bool(tablet.kind) for tablet in setup.tablets[:capacity])
            setting = self._label(panel, f"Map einstellen · {used}/{capacity} belegt",
                                  f"Map settings · {used}/{capacity} filled")
            panel._text_cards(((setting, tone, self.map_open, lambda: self._toggle_map(panel)),), 1)
            if self.map_open:
                panel._attach_next()
                self._map_options(panel, tone)

        if capacity:
            choices = (self._slot_choice(panel, index, tablet, tone)
                       for index, tablet in enumerate(setup.tablets[:capacity]))
            panel._text_cards(choices, capacity if capacity <= 3 else 2, stacked=True)
        else:
            panel._line(self._label(panel, "Dieser Wegstein öffnet keine Tafelplätze.",
                                   "This Waystone opens no Tablet slots."), "muted", checkable=False)

        assessment = evaluate(setup, goal=None if custom else self.tab, atlas_data=data)
        with panel._detail_block(tone):
            title = display_label(GOALS[assessment.goal], language)
            if custom:
                title = self._label(panel, "Einschätzung", "Assessment") + " · " + title
            panel._line(title, "decision", checkable=False)
            panel._line(display_label(assessment.summary, language), checkable=False)
            if assessment.notes:
                panel._line(display_label(assessment.notes[0], language), checkable=False)

        if self.slot is not None and self.slot < capacity:
            self._slot_editor(panel, data, self.slot, tone, custom)

        actions = self._control_row(panel)
        panel._button(actions, *detail_action(self.tab not in self.explained, language, lambda: self._toggle_details(panel)))
        if not custom:
            panel._button(actions, self._label(panel, "In Baukasten übernehmen", "Use in Builder"),
                          lambda: self._change_tab(panel, "custom", copy=True))
        if self.tab in self.explained:
            start = panel.text.index("end-1c")
            self._details(panel, preset, assessment, tone)
            panel.text.tag_add("ritual-detail-start", start, "end-1c")

    def _slot_choice(self, panel, index, tablet, tone):
        language = panel.get_language()
        title = display_label(TABLET_KINDS[tablet.kind], language)
        if not tablet.kind:
            title = (self._label(panel, "Tafel wählen", "Choose tablet") if self.tab == "custom"
                     else self._label(panel, "Freier Platz", "Open slot"))
        elif tablet.affixes:
            first = SHORT_AFFIX.get(tablet.affixes[0])
            if first:
                title += "\n" + display_label(first, language)
            if len(tablet.affixes) > 1:
                title += f" +{len(tablet.affixes) - 1}"
        art, icon = SLOT_ART[tablet.kind]
        return title, tone, self.slot == index, lambda: self._toggle_slot(panel, index), art, icon

    def _map_options(self, panel, tone):
        setup = self.custom
        start = panel.text.index("end-1c")
        with panel._detail_block(tone):
            panel._line(self._label(panel, "Wegstein-Modifikatoren", "Waystone modifiers", "Waystone-Mods"),
                        "decision", checkable=False)
            panel._text_cards(((label, tone, setup.waystone_mods == mods,
                                lambda mods=mods: self._change_map(panel, waystone_mods=mods))
                               for label, mods in WAYSTONE_OPTIONS), 4)
            tags = (
                ("city", self._label(panel, "Stadt-Map", "City map", "City Map")),
                ("precursor", self._label(panel, "Geschichte der Wegbereiter · +1 Tafel",
                                          "History of the Precursors · +1 Tablet",
                                          "History of the Precursors · +1 Tablet")),
                ("rite", self._label(panel, "Ritus der Namenlosen", "Rite of the Nameless", "Rite of the Nameless")),
            )
            toggles = self._control_row(panel)
            for key, title in tags:
                active = getattr(setup, key)
                panel._button(toggles, ("✓  " if active else "□  ") + title,
                              lambda key=key, active=active: self._change_map(panel, **{key: not active}), active)
        panel.text.tag_add("ritual-map-options", start, "end-1c")

    def _slot_editor(self, panel, data, index, tone, custom):
        start = panel.text.index("end-1c")
        tablet = self.setup.tablets[index]
        language = panel.get_language()
        with panel._detail_block(tone):
            panel._line(self._label(panel, f"Tafelplatz {index + 1}", f"Tablet slot {index + 1}"),
                        "decision", checkable=False)
            if custom:
                kinds = tuple(TABLET_KINDS)
                holder = self._control_row(panel, flow=False)
                panel._dropdown(self._label(panel, "Tafeltyp", "Tablet type"), "", tuple(
                    display_label(TABLET_KINDS[kind], language) for kind in kinds), parent=holder,
                    index=kinds.index(tablet.kind), on_change=lambda pos: self._edit(panel, set_tablet, index, kinds[pos]))
            elif not tablet.kind:
                panel._line(self._label(panel, "Hier passt eine Abgrund-Tafel oder eine Bestrahlte Tafel.",
                                       "Use this slot for an Abyss or Irradiated Tablet.",
                                       "Hier passt ein Abyss oder Irradiated Tablet."), checkable=False)
            rows = affix_options(tablet.kind, data)
            if tablet_needs_rare(tablet, data):
                panel._line(self._label(panel, "Diese Affixe brauchen eine seltene Tafel.",
                                       "These modifiers require a rare Tablet.",
                                       "Diese Affixe brauchen ein seltenes Tablet."), "muted", checkable=False)
            if tablet.kind == "freedom-of-faith":
                panel._line(self._label(panel, "Freiheit des Glaubens verdoppelt Neuwürfe. Gaben kosten mehr Tribut.",
                                       "Freedom of Faith doubles rerolls. Favours cost more Tribute.",
                                       "Freedom of Faith verdoppelt Rerolls. Favours kosten mehr Tribute."),
                            checkable=False)
            if rows and custom:
                choices = self._control_row(panel)
                for row in rows:
                    key = row["id"]
                    selected = key in tablet.affixes
                    panel._button(choices, ("✓  " if selected else "□  ") + panel._text(row["label"]),
                                  lambda key=key: self._toggle_affix(panel, index, key, data), selected)
            elif rows:
                for row in rows:
                    if row["id"] in tablet.affixes:
                        panel._line(row.get("roll_de", row["roll"]) if language == "de" else row["roll"],
                                    checkable=False)
            if self.error:
                error_start = panel.text.index("end-1c")
                panel._line(display_label(self.error, language), "warning", checkable=False)
                panel.text.tag_add("ritual-slot-error", error_start, "end-1c")
        panel.text.tag_add("ritual-slot-editor", start, "end-1c")

    def _details(self, panel, preset, assessment, tone):
        language = panel.get_language()
        with panel._detail_block(tone):
            for note in assessment.notes[1:]:
                panel._line(display_label(note, language), checkable=False)
            key = assessment.goal if assessment.goal in PRESETS else "foundation"
            section = next((section for section in preset["sections"] if section["id"] == key), None)
            if section:
                for line in section["basis"]:
                    panel._line(line, checkable=False)
