"""Phases of the Build Import Interface: picking, naming and ordering every guide phase."""

from uuid import uuid4

from poe2_build_art import PORTRAIT, build_icon
from poe2_build_import_interface_controls import PlanPrompt
from poe2_build_editorial import phase_label
from poe2_build_import_interface import phase_setup
from poe2_tree_versions import planner_tree



def tree_nodes(setup):
    """Every allocated passive of a setup, over the shared tree, both weapon sets and the ascendancy."""
    tree = setup.get("tree", {})
    return {str(ident) for path in (tree.values() if isinstance(tree, dict) else ()) if isinstance(path, list)
            for ident in path}


def node_count(count, language):
    """"18 Knoten", "18 Nodes", "18 nodes"."""
    if language == "de":
        return f"{count} Knoten"
    return f"{count} {'Node' if language == 'hybrid' else 'node'}{'' if count == 1 else 's'}"


def phase_title(phase, language):
    return phase_label({**phase, "range": ""}, language)


class PhaseDialog(PlanPrompt):
    """Name and level range of a guide phase in one dialog."""

    def __init__(self, parent, title, labels, values, *, looks, accept="OK", cancel="Cancel"):
        super().__init__(parent, looks, title, fields=tuple(zip(labels, values)), accept=accept, cancel=cancel)

    def validate(self):
        if self.entries[0].get().strip():
            return True
        self.entries[0].focus_set()
        return False


class BuildImportPhaseRailMixin:
    def phase_caption(self):
        if self.phase < 0:
            return self.text("Aktuelles Setup", "Current setup")
        return phase_label(self.build["phases"][self.phase], self.language)

    def phase_detail(self, index):
        """Level range and how many passives the phase adds to the one before."""
        if index < 0:
            return self.text("Gesamtes Setup", "Whole setup")
        phases = self.build["phases"]
        phase = phases[index]
        level = phase.get("range") or (self.text(f"ab Lv {phase['min_level']}", f"from lv {phase['min_level']}")
                                       if isinstance(phase.get("min_level"), int) else "")
        nodes = tree_nodes(phase.get("setup", {}))
        if index:
            added = len(nodes - tree_nodes(phases[index - 1].get("setup", {})))
            change = "+" + node_count(added, self.language) if added else ""
        else:
            change = node_count(len(nodes), self.language) if nodes else ""
        return " · ".join(filter(None, (level, change)))

    def phase_titles(self):
        """"Aktuelles Setup" first, then every phase, as the phase picker and Planung list them."""
        return [self.text("Aktuelles Setup", "Current setup"),
                *(phase_title(phase, self.language) or self.text("Ohne Namen", "Untitled")
                  for phase in self.build["phases"])]

    def show_portrait(self):
        tree = planner_tree()
        asc = self.setup.get("ascendancy")
        ref = tree.get("ascArt", {}).get(asc) if asc else None
        ref = ref or self.classes.get(self.setup.get("className"), {}).get("image")
        size = self.portrait_size
        # The tree's faint background art, opaque and lit as in the ascendancies' own entries: as it is, the figure was
        # nearly black at this size.
        image = build_icon(self.window, PORTRAIT + ref, size, circle=True) if ref else None
        if image is None:
            image = self.icon("build", self.theme.accent, round(size * .64))
        self.portrait_image = image
        self.portrait.configure(image=image, width=size, height=size)

    def phase_context(self, event, index):
        menu = self.phase_menu
        menu.delete(0, "end")
        if index >= 0:
            self.select_phase(index)
            last = len(self.build["phases"]) - 1
            menu.add_command(label=self.text("Umbenennen …", "Rename …"), command=lambda: self.rename_phase(index))
            menu.add_command(label=self.text("Nach oben", "Move up"), command=lambda: self.move_phase(-1),
                             state="normal" if index > 0 else "disabled")
            menu.add_command(label=self.text("Nach unten", "Move down"), command=lambda: self.move_phase(1),
                             state="normal" if index < last else "disabled")
            menu.add_separator()
            menu.add_command(label=self.text("Neue Phase aus diesem Setup", "New phase from this setup"),
                             command=self.add_phase)
            menu.add_separator()
            menu.add_command(label=self.text("Phase entfernen …", "Remove phase …"), command=self.remove_phase)
        else:
            self.select_phase(index)
            menu.add_command(label=self.text("Neue Phase aus diesem Setup", "New phase from this setup"),
                             command=self.add_phase)
        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()
        return "break"

    def select_phase(self, index):
        if index == self.phase:
            return
        self.phase = index
        self.remember_phase()
        self.refresh()

    def step_phase(self, step):
        target = self.phase + step
        if -1 <= target < len(self.build["phases"]):
            self.select_phase(target)
        return "break"

    def remember_phase(self):
        self.build["phaseId"] = self.build["phases"][self.phase]["id"] if self.phase >= 0 else ""

    def phase_fields(self, default=None):
        """Ask for name and level range together, so the second field never waits without focus."""
        default = default or {}
        name = default.get("names", {}).get(self.language) or default.get("name", "")
        return PhaseDialog(self.window, self.text("Guide-Phase", "Guide phase"),
                           (self.text("Name der Phase", "Phase name"),
                            self.text("Stufenbereich (optional, z. B. 31–39)", "Level range (optional, e.g. 31–39)",
                                      "Levelbereich (optional, z. B. 31–39)")),
                           (name, default.get("range", "")), looks=self.looks,
                           accept=self.text("Übernehmen", "Apply"), cancel=self.text("Abbrechen", "Cancel")).result

    def add_phase(self):
        phases = self.build["phases"]
        if len(phases) < 100 and (fields := self.phase_fields()):
            phases.append({"id": uuid4().hex, "name": fields[0], "range": fields[1], "setup": phase_setup(self.setup)})
            self.phase = len(phases) - 1
            self.remember_phase()
            self.refresh()

    def rename_phase(self, index=None):
        index = self.phase if index is None else index
        if index < 0:
            return
        if index != self.phase:
            self.select_phase(index)
        phase = self.build["phases"][index]
        if fields := self.phase_fields(phase):
            if phase.get("names"):
                phase["names"][self.language] = fields[0]
            else:
                phase["name"] = fields[0]
            if phase.get("range", "") != fields[1]:
                phase.pop("min_level", None)
                phase["range"] = fields[1]
            self.refresh()

    def remove_phase(self):
        if self.phase >= 0 and self.ask(self.text("Phase entfernen", "Remove phase"),
                                        self.text("Diese Phase mit ihrem Setup und ihren Hinweisen entfernen?",
                                                  "Remove this phase with its setup and notes?"),
                                        self.text("Entfernen", "Remove"), danger=True):
            phases = self.build["phases"]
            phases.pop(self.phase)
            self.phase = min(self.phase, len(phases) - 1)
            self.remember_phase()
            self.refresh()

    def move_phase(self, offset):
        phases = self.build["phases"]
        target = self.phase + offset
        if self.phase >= 0 and 0 <= target < len(phases):
            phases[self.phase], phases[target] = phases[target], phases[self.phase]
            self.phase = target
            self.remember_phase()
            self.refresh()

    def previous_tree(self):
        """Passive paths of the phase before the current one, or None without one."""
        if self.phase <= 0:
            return None
        tree = self.build["phases"][self.phase - 1].get("setup", {}).get("tree", {})
        return tree if isinstance(tree, dict) else {}
