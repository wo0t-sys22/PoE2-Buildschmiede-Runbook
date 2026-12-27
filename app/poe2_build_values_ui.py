"""Character values of the open phase in the Build Import Interface, from the Rechenkern (poe2_blueprint_calc)."""

import tkinter as tk
from tkinter import ttk

from poe2_blueprint_calc import REASONS, STAT_GROUPS, STAT_NAMES, STATUS_LABELS, reason_text, resolve_stats
from poe2_blueprint_data import number_text as number
from poe2_build_import_interface_controls import Pill, RoundCard, Switch
from poe2_build_import_interface_crafting import _BuildImportDialog
from poe2_build_loadout import slot_label
from poe2_lexicon import catalogue
from poe2_overlay_controls import AutoHideScrollbar
from poe2_overlay_theme_art import mix_color, theme_family
from poe2_tree_versions import tree_catalogue

PENALTIES = ("", "0", "-10", "-20", "-30", "-40", "-50", "-60")
# Always listed, also while open. Other stats only when they are not zero.
CORE = frozenset(("life", "mana", "spiritTotal", "spiritReserved", "spirit", "energyShield", "armour", "evasion",
                  "fire", "cold", "lightning", "chaos", "strength", "dexterity", "intelligence"))
WHERE = {"item": ("Item", "Item"), "rune": ("Rune", "Rune"), "node": ("Knoten", "Node"), "gem": ("Gem", "Gem"),
         "quest": ("Quest", "Quest"), "defence": ("Treffer", "Hit")}
# Areas the calculator names without a source of their own.
AREAS = {"tree": ("Passivbaum", "Passive tree"), "skills": ("Fertigkeiten", "Skills"),
         "scenario": ("Kampfszenario", "Combat scenario")}
STAT_COLORS = {"life": "#ce7775", "mana": "#7798d1", "spirit": "#d5bb79", "spiritTotal": "#d5bb79",
               "spiritReserved": "#d5bb79", "energyShield": "#75b9be",
               "strength": "#e69588", "dexterity": "#9bc68c", "intelligence": "#97b9e8",
               "max-physical": "#d3c7b5", "max-fire": "#eb9778", "max-cold": "#8ec1ec",
               "max-lightning": "#e1c46d", "max-chaos": "#d6a1e9",
               "fire": "#eb9778", "cold": "#8ec1ec", "lightning": "#e1c46d", "chaos": "#d6a1e9"}
OPEN_COLOR = "#d9a35b"


def reckoned_setup(interface):
    """The setup of the open phase as it is reckoned: as a page of the Blueprint planner like in its reading view."""
    setup, index = interface.setup, getattr(interface, "phase", -1)
    if getattr(interface, "host", None) is None:
        return setup
    from poe2_blueprint_data import reckoned
    from poe2_build_import_interface import phase_level

    return reckoned(setup, phase_level(interface.build["phases"][index]) if index >= 0 else None)


def phase_reading(interface, weapon_set=1):
    """The values of the open phase, with the phase's act for the quest rewards as the website passes it."""
    setup = reckoned_setup(interface)
    phase = interface.build["phases"][interface.phase] if getattr(interface, "phase", -1) >= 0 else {}
    section = phase.get("guideSection") or setup.get("phaseSection")
    return resolve_stats({**setup, "phaseSection": section} if section else setup, weapon_set)


class BuildValues(_BuildImportDialog):
    """Life, mana, Spirit, defences and the combat scenario of one phase, with what still keeps values open."""

    def __init__(self, interface):
        looks, colors = interface.looks, interface.palette
        super().__init__(interface, interface.text("Charakterwerte", "Character values"), looks.px(680),
                         looks.px(780), parent=interface.window)
        self.looks, self.colors = looks, colors
        px = looks.px
        self.family = theme_family(interface.app)
        self.heading_family = theme_family(interface.app, heading=True)
        self.body.configure(padding=(px(18), px(16), px(18), px(12)))
        self.weapon_set = tk.StringVar(value=str(getattr(interface, "weapon_set", "1") or "1"))
        shell = colors.shell
        head = tk.Frame(self.body, bg=shell)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Charakterwerte", "Character values"), bg=shell, fg=colors.accent, anchor="w",
                 font=(self.heading_family, 17, "bold")).pack(fill="x")
        self.subtitle = tk.Label(head, bg=shell, fg=colors.muted, anchor="w", font=(self.family, 10))
        self.subtitle.pack(fill="x", pady=(px(2), 0))

        controls = RoundCard(self.body, looks, fill=colors.card, ground=colors.shell, padx=16, pady=12)
        controls.pack(fill="x", pady=(px(14), 0))
        grid = controls.body
        card = colors.card

        def caption(column, de, en):
            tk.Label(grid, text=self.text(de, en), bg=card, fg=colors.muted, anchor="w",
                     font=(self.family, 9, "bold")).grid(row=0, column=column, sticky="w", padx=(0, px(22)),
                                                         pady=(0, px(5)))

        caption(0, "Stufe", "Level")
        self.level = tk.StringVar()
        # Level as a stepper, joined like the phase picker: minus, the number to type, plus.
        stepper = tk.Frame(grid, bg=card)
        stepper.grid(row=1, column=0, sticky="nsw", padx=(0, px(22)))
        Pill(stepper, "−", lambda: self.step_level(-1), looks=looks, size=11, padx=4, pady=0,
             segment="start").pack(side="left", fill="y")
        level = ttk.Entry(stepper, width=4, textvariable=self.level, justify="center",
                          style=looks.entry(card, segment="middle"), font=(self.family, 10, "bold"))
        level.pack(side="left", fill="y")
        level.bind("<KeyRelease>", lambda _: self.store())
        Pill(stepper, "+", lambda: self.step_level(1), looks=looks, size=11, padx=4, pady=0,
             segment="end").pack(side="left", fill="y")
        caption(1, "Kampagnenabzug", "Campaign penalty")
        # The open penalty reads „Offen“ instead of an empty box.
        self.penalty_labels = {value: value.replace("-", "−") if value else self.text("Offen", "Open")
                               for value in PENALTIES}
        self.penalty = ttk.Combobox(grid, values=[self.penalty_labels[value] for value in PENALTIES], width=7,
                                    state="readonly", style=looks.combobox(card), font=(self.family, 10))
        looks.dropdown(self.penalty)
        self.penalty.grid(row=1, column=1, sticky="nsw", padx=(0, px(22)))
        self.penalty.bind("<<ComboboxSelected>>", lambda _: self.store())
        caption(2, "Waffenset", "Weapon set")
        sets = tk.Frame(grid, bg=card)
        sets.grid(row=1, column=2, sticky="nsw", padx=(0, px(22)))
        self.set_pills = {}
        for value, label, segment in (("1", "Set I", "start"), ("2", "Set II", "end")):
            pill = Pill(sets, label, lambda value=value: self.pick_set(value), looks=looks, size=10, padx=10,
                        segment=segment)
            pill.pack(side="left", fill="y")
            self.set_pills[value] = pill
        caption(3, "Kampfszenario", "Combat scenario")
        self.combat = tk.BooleanVar()
        Switch(grid, looks, "", self.combat, self.store,
               states=(self.text("Aus", "Off"), self.text("Ein", "On"))).grid(row=1, column=3, sticky="w")

        area = tk.Frame(self.body, bg=shell)
        area.pack(fill="both", expand=True, pady=(px(14), 0))
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        canvas = self.canvas = tk.Canvas(area, bg=shell, highlightthickness=0, bd=0, width=1, height=1)
        scroll = AutoHideScrollbar(area, orient="vertical", command=canvas.yview,
                                   style=looks.scrollbar(shell))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
        self.inner = tk.Frame(canvas, bg=shell)
        item = canvas.create_window(0, 0, window=self.inner, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(item, width=event.width))
        self.inner.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.window.bind(sequence, self.wheel, add="+")
        self.lines = []
        self.load_inputs()
        self.show_values()
        self.show(level)

    @property
    def calculation(self):
        setup = reckoned_setup(self.interface)
        plan = setup.get("blueprintPlan")
        return plan.get("calculation", {}) if isinstance(plan, dict) and isinstance(plan.get("calculation"), dict) \
            else {}

    def wheel(self, event):
        if isinstance(event.widget, ttk.Combobox):
            return
        top, bottom = self.canvas.yview()
        if top > 0 or bottom < 1:
            down = event.num == 5 or getattr(event, "delta", 0) < 0
            self.canvas.yview_scroll(1 if down else -1, "units")

    def load_inputs(self):
        calc = self.calculation
        level, penalty = calc.get("level"), calc.get("penalty")
        self.level.set(str(level) if type(level) is int else "")
        self.penalty.set(self.penalty_labels.get(str(penalty) if type(penalty) is int else "", ""))
        self.combat.set(calc.get("combat") is True)

    def step_level(self, step):
        text = self.level.get().strip()
        level = int(text) + step if text.isdigit() else (1 if step > 0 else 100)
        self.level.set(str(max(1, min(100, level))))
        self.store()

    def pick_set(self, value):
        self.weapon_set.set(value)
        self.show_values()

    def store(self):
        """Level, penalty and the scenario switch go into the phase's blueprintPlan, as the website keeps them."""
        setup = self.interface.setup
        plan = setup["blueprintPlan"] = setup.get("blueprintPlan") if isinstance(setup.get("blueprintPlan"), dict) \
            else {}
        calc = plan["calculation"] = plan.get("calculation") if isinstance(plan.get("calculation"), dict) else {}
        text = self.level.get().strip()
        if text.isdigit() and 1 <= int(text) <= 100:
            calc["level"] = int(text)
        elif not text:
            calc.pop("level", None)
        penalty = next((value for value, label in self.penalty_labels.items() if label == self.penalty.get()),
                       self.penalty.get())
        if penalty:
            calc["penalty"] = int(penalty)
        else:
            calc.pop("penalty", None)
        if self.combat.get():
            calc["combat"] = True
        else:
            calc.pop("combat", None)
        self.show_values()

    def where(self, where, labelled=False):
        """The source of an open or inactive value in words: item slot, stat names or area, never a raw key."""
        side = 0 if self.lang == "de" else 1
        kind, _, rest = str(where).partition(":")
        if kind in ("item", "rune") and rest:
            slot, _, socket = rest.partition(":")
            name = slot_label(slot, self.lang)
            return f"{WHERE[kind][side]} · {name}" + (f" {int(socket) + 1}" if kind == "rune" and socket.isdigit()
                                                     else "")
        if kind == "defence" and rest:
            stat = STAT_NAMES.get(rest) or STAT_NAMES.get("max-" + rest)
            return f"{WHERE[kind][side]} · {stat[side]}" if stat else WHERE[kind][side]
        label = WHERE.get(kind)
        if kind in ("node", "gem", "quest"):
            # By name, never by the calculator's number; an inactive source has its name behind it anyway.
            return (not labelled and self.source_name(kind, rest)) or label[side]
        if label:
            return f"{label[side]} {rest}".strip()
        if where in AREAS:
            return AREAS[where][side]
        parts = [part.strip() for part in str(where).split("/")]
        if parts and all(part in STAT_NAMES for part in parts):
            return " / ".join(STAT_NAMES[part][side] for part in parts)
        return STAT_NAMES[where][side] if where in STAT_NAMES else str(where)

    def source_name(self, kind, ident):
        """What the player calls a passive, skill or reward the calculator knows by number."""
        if kind == "node":
            record = tree_catalogue()["nodes"].get(ident, {})
            return (record.get("de") if self.lang == "de" else "") or record.get("name") or ""
        if kind == "gem":
            info = next((row for row in self.result["skills"] if str(row.get("index")) == ident), {})
            german = (catalogue()["skills"].get(info.get("id")) or {}).get("de") if self.lang == "de" else ""
            return german or info.get("name") or ""
        return ""

    def reading(self):
        return phase_reading(self.interface, int(self.weapon_set.get()))

    def as_text(self):
        """Everything the cards show, one line each, as a screen reader or a copy would read it."""
        return "\n".join(self.lines)

    # Cards ---------------------------------------------------------------------------------------------------

    def card(self, parent, title, *, color=None):
        colors, px = self.colors, self.looks.px
        card = RoundCard(parent, self.looks, fill=colors.card, padx=14, pady=11)
        body = card.body
        body.columnconfigure(0, weight=1)
        tk.Label(body, text=title, bg=colors.card, fg=color or colors.accent, anchor="w",
                 font=(self.heading_family, 11, "bold")).grid(row=0, column=0, columnspan=2, sticky="ew",
                                                              pady=(0, px(6)))
        self.lines.append(title)
        return card

    def value_row(self, body, name, value, *, color=None, value_color=None, note="", spoken=""):
        colors, px = self.colors, self.looks.px
        row = body.grid_size()[1]
        tk.Label(body, text=name, bg=colors.card, fg=color or colors.text, anchor="w",
                 font=(self.family, 10)).grid(row=row, column=0, sticky="w", pady=(px(1), 0))
        tk.Label(body, text=value, bg=colors.card, fg=value_color or colors.text, anchor="e",
                 font=(self.family, 10, "bold")).grid(row=row, column=1, sticky="e", padx=(px(12), 0),
                                                      pady=(px(1), 0))
        if note:
            tk.Label(body, text=note, bg=colors.card, fg=colors.muted, anchor="w", justify="left",
                     font=(self.family, 8)).grid(row=row + 1, column=0, columnspan=2, sticky="w", pady=(0, px(2)))
        said = " · ".join(filter(None, (note, spoken if spoken not in note else "")))
        self.lines.append(f"{name}: {value}" + (f"  · {said}" if said else ""))

    def text_row(self, body, text, *, color=None, bold=False):
        colors = self.colors
        label = tk.Label(body, text=text, bg=colors.card, fg=color or colors.text, anchor="w", justify="left",
                         font=(self.family, 10, "bold" if bold else "normal"))
        label.grid(row=body.grid_size()[1], column=0, columnspan=2, sticky="ew")
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width)))
        self.lines.append(text)

    def show_values(self):
        lang, de = self.lang, self.lang == "de"
        colors, px = self.colors, self.looks.px
        result = self.result = self.reading()
        display, status = result["display"], result["status"]
        for value, pill in self.set_pills.items():
            pill.set_tone("selected" if value == self.weapon_set.get() else "plain")
        for child in self.inner.winfo_children():
            child.destroy()
        self.lines = []
        open_count = len(result["open"])
        state = STATUS_LABELS["partial" if open_count else "computed"][lang == "en"]
        subtitle = " · ".join(filter(None, (self.interface.phase_caption(), f"PoE 2 {result['patch']}",
                                            self.text("Waffenset ", "Weapon set ") + ("II" if result["set"] == 2
                                                                                      else "I"), state)))
        self.subtitle.configure(text=subtitle)
        self.lines.append(subtitle)

        columns = [tk.Frame(self.inner, bg=colors.shell) for _ in range(2)]
        self.inner.columnconfigure(0, weight=1, uniform="values")
        self.inner.columnconfigure(1, weight=1, uniform="values")
        for index, column in enumerate(columns):
            column.grid(row=0, column=index, sticky="new", padx=(0, px(5)) if index == 0 else (px(5), 0))
        heights = [0, 0]
        for group_de, group_en, keys in STAT_GROUPS:
            rows = [key for key in keys if key in CORE or display.get(key) not in (None, 0)]
            if not rows:
                continue
            # Damage taken belongs to the hit of the combat scenario.
            name = result["scenario"].get("name") if "ehp" in keys else None
            column = heights.index(min(heights))
            card = self.card(columns[column], (group_de if de else group_en) + (f" · {name}" if name else ""))
            card.pack(fill="x", pady=(0, px(10)))
            heights[column] += len(rows) + 2
            for key in rows:
                self.stat_line(card.body, key, display, status, result)

        wide = tk.Frame(self.inner, bg=colors.shell)
        wide.grid(row=1, column=0, columnspan=2, sticky="ew")
        skills = [info for info in result["skills"] if info.get("projectile") or info.get("reservation") or
                  info.get("dot")]
        if skills:
            card = self.card(wide, self.text("Fertigkeiten", "Skills"))
            card.pack(fill="x", pady=(0, px(10)))
            for info in skills:
                name = (catalogue()["skills"].get(info["id"]) or {}).get("de") if de else None
                parts = []
                if info.get("reservation"):
                    parts.append(self.text(f"reserviert {info['reservation']} Wille",
                                           f"reserves {info['reservation']} Spirit"))
                shot = info.get("projectile")
                if shot:
                    parts.append(f"{shot['low']}–{shot['high']}, Ø {number(shot['hit'], lang)}, "
                                 f"{number(shot['rate'], lang)}/s")
                    if shot.get("dps") is not None:
                        parts.append(self.text(f"{number(shot['dps'], lang)} Projektil-DPS",
                                               f"{number(shot['dps'], lang)} projectile DPS"))
                    if shot.get("cost") is not None:
                        parts.append(f"{shot['cost']} Mana")
                dot = info.get("dot")
                if dot:
                    parts.append(self.text(f"{number(dot['rate'], lang)}/s über {number(dot['duration'], lang)} s",
                                           f"{number(dot['rate'], lang)}/s for {number(dot['duration'], lang)} s"))
                self.value_row(card.body, f"{name or info['name']}",
                               self.text(f"Stufe {info['level']}", f"Level {info['level']}"), note=" · ".join(parts))
        if result["inactive"]:
            card = self.card(wide, self.text("Zählt gerade nicht mit", "Not counted right now"))
            card.pack(fill="x", pady=(0, px(10)))
            for entry in result["inactive"]:
                hint = self.hint(entry)
                self.text_row(card.body, f"{self.where(entry['where'], True)} · {entry['label']}" +
                              (f" · {hint}" if hint else ""), color=colors.muted)
        if result["open"]:
            card = self.card(wide, self.text("Noch offen", "Still open"), color=OPEN_COLOR)
            card.pack(fill="x", pady=(0, px(10)))
            for line in dict.fromkeys(f"{self.where(entry['where'])} · {reason_text(entry, lang)}"
                                      for entry in result["open"]):
                self.text_row(card.body, line)
        notes = []
        if any(state == "partial" for state in status.values()):
            notes.append(self.text("≈ Hier fehlen noch Werte, siehe „Noch offen“.",
                                   "≈ Values are still missing here, see “Still open”."))
        for note in notes:
            tk.Label(wide, text=note, bg=colors.shell, fg=colors.muted, anchor="w", justify="left",
                     font=(self.family, 9)).pack(fill="x", pady=(px(2), 0))
            self.lines.append(note)
        self.canvas.yview_moveto(0)

    def hint(self, entry):
        """Why a source is inactive, as the website's Schmiedeplan names it. Conditions stand in the label."""
        reason = entry.get("reason")
        if reason == "equipLevel":
            return self.text("Erfordert Stufe ", "Requires level ") + str(entry.get("requirement"))
        if reason == "questAct":
            return self.text("Ab Akt ", "From Act ") + str(entry.get("act"))
        return reason_text(entry, self.lang) if reason in REASONS else ""

    def stat_line(self, body, key, display, status, result):
        lang, de = self.lang, self.lang == "de"
        colors = self.colors
        name_de, name_en, unit = STAT_NAMES[key]
        name = name_de if de else name_en
        value = display.get(key)
        if value is None:
            self.value_row(body, name, STATUS_LABELS["pending"][self.lang == "en"], color=STAT_COLORS.get(key),
                           value_color=mix_color(colors.muted, colors.card, .15))
            return
        text = number(value, lang) + unit.replace("%", " %" if de else "%")
        notes = []
        resist = result["resists"].get(key)
        if resist and (resist["excess"] or resist["raw"] != resist["effective"]):
            notes.append(self.text(
                f"roh {number(resist['raw'], lang)} · Cap {resist['cap']} · Überschuss {number(resist['excess'], lang)}",
                f"raw {number(resist['raw'], lang)} · cap {resist['cap']} · excess {number(resist['excess'], lang)}"))
        state = status.get(key)
        spoken = ""
        if state and state != "computed":
            spoken = STATUS_LABELS[state][self.lang == "en"]
            if state == "partial":
                text = "≈ " + text
            else:
                notes.append(spoken)
        self.value_row(body, name, text, color=STAT_COLORS.get(key), note=" · ".join(notes), spoken=spoken)
