"""The tutorial with its live HUD preview and the news since the last update; the welcome opens from here and lives in
poe2_welcome_view.

Colour direction B (Fabi, 18.12.2026), as in the HUD: grey surfaces and buttons, the theme's dark blue for what is
chosen, its sand only on the one main button, white headings and icons, round tiles and pills, no frames or rings.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import font as tkfont, ttk

import server
from poe2_experience import FOCUS_MODES
from poe2_game_settings_ui import render_settings_panel
from poe2_hotkeys import display_hotkey, price_key, reading_key, runbook_key_does_all
from poe2_item_check_intro import item_check_title
from poe2_language import pair_text, without_well
from poe2_overlay_base import BRAND_URL, HUD_ICON_ART, MODE_LABELS, WelcomeSample
from poe2_overlay_controls import AutoHideScrollbar, bind_wheel, round_corners
from poe2_overlay_theme_art import mix_color
from poe2_overlay_version import APP_NAME, DISPLAY_LABEL, VERSION
from poe2_round_art import CARD_RADIUS, disc_icon, photo_disc, pill_button
from poe2_settings_tiles import PICTURES, SCENES, SceneTitle
from plattform import place_window, window_origin

# The pages of the news since the last update (Fabi, 18.12.2026: "Neuerungen seit dem letzten Update"): the points
# below, then the price check with its views. Fabi writes the points of each new version here; a hotfix such as
# 2.2.1 keeps those of its release and shows none (poe2_overlay_version.news_release).
NEWS_PAGES = ("highlights", "price")
# (art, a .png of images/options or a picture of the packs; glyph if it is missing; title; text), each text per language: de with the German client's names,
# hybrid and en with the English ones (rulebook § 3).
NEWS_POINTS = (
    # v.2.4, from the release notes of 2.4.
    ("assets/items/bb10ceb119ad5aa2547e.webp", "lookup",
     {"de": "Item-Finder", "en": "Item Finder"},
     {"de": "Öffne ihn unter „Tools“ und klick an, was du suchst. Gute Mods stehen schon drin, der Snipe Mode sucht nur "
            "richtig gute Items.",
      "en": "Open it under “Tools” and click what you are looking for. Good mods are already filled in, Snipe Mode looks "
            "for really good items only."}),
    ("topic-handeln.png", "market",
     {"de": "Preis-Check neu geordnet", "en": "A tidier price check"},
     {"de": "Eine Zeile je Mod, vorn Präfix oder Suffix mit Tier. „Pseudo“ und „Basis-Item“ sind aufgebaut wie in Exiled "
            "Exchange 2.",
      "hybrid": "Eine Zeile je Mod, vorn Prefix oder Suffix mit Tier. „Pseudo“ und „Base Item“ sind aufgebaut wie in "
                "Exiled Exchange 2.",
      "en": "One line per mod, led by prefix or suffix and tier. “Pseudo” and “Base Item” are laid out as in Exiled "
            "Exchange 2."}),
    ("topics/runbook-brand.png", "tools",
     {"de": "Trade-Seite direkt daneben", "en": "The trade site right beside it"},
     {"de": "Unter Windows öffnet sich die Trade-Seite neben dem Preis-Check. Melde dich dort einmal an, dann geht auch "
            "Weighted Sum.",
      "en": "On Windows, the trade site opens beside the price check. Sign in there once and Weighted Sum works too."}),
    ("assets/items/e2f189d0e424fd6bc51b.webp", "tools",
     {"de": "Was wäre das Item wert?", "en": "What would the item be worth?"},
     {"de": "Ändere dein Item in der Crafting-Werkbank und klick auf „Preis prüfen“. So siehst du, was ein anderer Mod "
            "bringt.",
      "en": "Change your item in the crafting workbench and click “Check price”. That shows what another mod is worth."}),
    ("topic-suche.png", "lookup",
     {"de": "Basen zum Craften finden", "hybrid": "Bases zum Craften finden", "en": "Find bases to craft on"},
     {"de": "Der Item-Finder sucht auch weiße und magische Basen, weiße nach Gegenstandsstufe, Runenplätzen und "
            "Qualität.",
      "hybrid": "Der Item-Finder sucht auch weiße und magische Bases, weiße nach Itemlevel, Runenplätzen und Qualität.",
      "en": "The Item Finder also looks for white and magic bases, white ones by item level, sockets and quality."}),
)


# The pictures of the tutorial's points by their sign. What is itself a sign in the game view (gear, eye, lock, tick)
# keeps it.
POINT_ART = {"lookup": "topic-suchleisten.png", "quest": "topics/area-jungle-ruins.webp",
             "build": HUD_ICON_ART["market_uncut"][0], "market": HUD_ICON_ART["market_currency"][0],
             "endgame": "topics/waystones.webp", "detailed": "topics/book-of-specialisation.webp"}


def news_text(texts, language):
    return texts.get(language) or texts["en" if language == "en" else "de"]


def pill(button, theme, *, primary=False, padx=12, pady=5):
    """A round button of direction B: the main one in the theme's sand with dark type, the others grey."""
    if primary:
        fill = theme.primary_color
        ink, hover = mix_color(fill, "#000000", .8), mix_color(fill, "#ffffff", .14)
    else:
        fill, ink, hover = theme.button_color, theme.text, theme.button_hover
    button.configure(fg=ink, activeforeground=ink, takefocus=True)
    return pill_button(button, fill, hover=hover, padx=padx, pady=pady)


def set_pill_text(button, **options):
    """New text on a pill: its capsule follows on <Configure>, which a shorter text alone does not cause."""
    button.configure(**options)
    try:
        button.event_generate("<Configure>")
    except tk.TclError:
        pass


class OnboardingMixin:
    """Methods of StandaloneOverlay, kept apart to keep the HUD module readable."""

    def open_welcome(self, *, on_done=None, startup=False):
        """The welcome with one question a page (poe2_welcome_view)."""
        from poe2_welcome_view import WelcomeWindow

        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            self.settings.destroy()
        WelcomeWindow(self, on_done=on_done, startup=startup)

    def configured_sample(self, *, fixed_size=False):
        """Preview the HUD exactly as it is configured, as the welcome page showed it before saving."""
        return WelcomeSample(self.language, self.mode, self.card_background, self.card_accents, self.theme_name,
                             self.color_intensity, self.experience_level, fixed_size=fixed_size,
                             focus_detail=self.prefs.get("focus_detail_mode"), level_visible=self.level_visible,
                             timer_visible=self.timer_visible)

    def _resume_after_welcome(self, on_done):
        """The HUD comes back once the welcome or tutorial is gone. Their <Destroy> calls this, and showing the HUD runs
        update_idletasks: with new fonts waiting, Tk then draws the half destroyed window and the Runbook crashes
        (SIGSEGV in FrameWorldChanged, VM 23.12.2026)."""
        def resume():
            if self.closed:
                return
            if self.visible:
                self._sync_hub_content(server.get_location_status())
                self._sync_hud_visibility()
            if on_done is not None:
                on_done()

        self.root.after_idle(resume)

    def open_tutorial(self, *, on_done=None, startup=False, anchor=None):
        self._open_pages("tutorial", on_done=on_done, startup=startup, anchor=anchor)

    def open_news(self, *, on_done=None, startup=False, anchor=None, pages=NEWS_PAGES):
        """What changed since the last update (Fabi, 18.12.2026): once after a new version, and from the tutorial and
        the options. pages picks some of NEWS_PAGES: ("price",) alone is the note on the price check key."""
        self._open_pages("news", on_done=on_done, startup=startup, anchor=anchor, news=tuple(pages))

    def _open_pages(self, kind, *, on_done=None, startup=False, anchor=None, news=()):
        """The tutorial or the news: pages in one window, the tutorial's with a live HUD preview beside it."""
        if self.closed:
            return
        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            # The options open again on the page they showed (StandaloneOverlay.open_settings).
            self.settings_resume_page = self.settings.current_page()
            self.settings.destroy()
            if on_done is None:
                on_done = self.open_settings
        tutorial = kind == "tutorial"
        guide = self.current
        layout, theme = guide.layout, self.theme
        left, top, right, bottom = layout._work_area(*(anchor or (layout.x, layout.y, layout.width, layout.height)))
        work_width, work_height = right - left, bottom - top
        dpi = (self.native.dpi_for_window(self.native.hwnd(guide.window)) if self.native else 0) or layout.dpi
        dpi_scale = dpi / 96
        side_by_side = work_width >= 1010 * dpi_scale
        scale = min(dpi_scale, work_width / 570, work_height / (540 if side_by_side else 960))

        def px(value):
            return max(1, round(value * scale))

        english = self.language == "en"

        def tr(de, en):
            return pair_text(de, en, self.language)

        dialog = tk.Toplevel(self.root, bg=theme.panel)
        dialog.withdraw()
        dialog.title(f"{APP_NAME} · Tutorial" if tutorial
                     else f"{APP_NAME} · {tr('Neu seit dem letzten Update', 'New since the last update')}")
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self.welcome = dialog
        self._sync_hud_visibility()
        # A size larger than before (direction B); named fonts, as the round pills need them.
        heading_font = tkfont.Font(root=dialog, family=self.theme_font(heading=True), size=-px(25), weight="bold")
        label_font = tkfont.Font(root=dialog, family=self.theme_font(), size=-px(15), weight="bold")
        body_font = tkfont.Font(root=dialog, family=self.theme_font(), size=-px(15))
        dialog.onboarding_fonts = (heading_font, label_font, body_font)
        muted = mix_color(theme.text, theme.panel, .24)
        width = px(500)
        radius = px(CARD_RADIUS)
        preview = None
        head = SceneTitle(dialog, width + 2 * px(24), px, theme.panel, muted, (label_font, heading_font))
        head.pack(fill="x")
        panel = tk.Frame(dialog, bg=theme.panel, padx=px(24))
        panel.pack(fill="both", expand=True, pady=(0, px(20)))
        tk.Frame(panel, width=width, height=1, bg=theme.panel).pack(fill="x")
        content = tk.Frame(panel, bg=theme.panel)
        content.pack(fill="x")
        footer = tk.Frame(panel, bg=theme.panel)
        footer.pack(side="bottom", fill="x", pady=(px(18), 0))

        def button(parent, *, primary=False, text="", command=None):
            control = pill(tk.Button(parent, text=text, command=command, font=label_font), theme, primary=primary,
                           padx=px(14), pady=px(6))
            control.bind("<Return>", lambda _event: control.invoke() or "break")
            return control

        back = button(footer)
        skip = button(footer)
        advance = button(footer, primary=True)
        step = 0
        beginner = self.experience_level == "first_steps"
        campaign_step = 2 if beginner else 0
        settings_canvas = None
        dialog_position = None
        manually_moved = False
        preview_job = None
        # The window of the price check view on its step, beside the window like the HUD preview.
        example = None

        def show_preview(x, y, preview_width, preview_height):
            nonlocal preview
            if preview is None:
                preview = self.guide_type(self, welcome_sample=self.configured_sample(fixed_size=True))
                preview.layout.dpi = dpi
                preview.layout.scale = max(1, round(layout.scale * scale / dpi_scale))
                preview.layout._resize_fonts()
                # Fit the sample beside the tutorial even on monitors with a narrow in-game HUD limit.
                preview.layout.unrestricted_preview = True
                preview.window.protocol("WM_DELETE_WINDOW", lambda: None)
            was_hidden = preview.window.state() == "withdrawn"
            if was_hidden:
                preview.window.geometry(f"{preview_width}x{preview_height}+{x}+{y}")
                preview.window.deiconify()
                preview.window.update_idletasks()
            preview.layout.place(x, y, preview_width, preview_height)
            if was_hidden:
                if self.native:
                    self.native.set_click_mode(preview.window, True, no_activate=True)
                preview.apply_theme()

        def has_preview():
            return tutorial and campaign_step <= step < campaign_step + 3

        def place_preview(x, y, window_width, window_height, bounds):
            work_left, work_top, work_right, work_bottom = bounds
            gap = px(10)
            preview_width, preview_height = px(432), px(386)
            before, after = x - work_left - gap, work_right - x - window_width - gap
            above, below = y - work_top - gap, work_bottom - y - window_height - gap
            horizontal, vertical = max(before, after), max(above, below)
            if horizontal * preview_height >= vertical * preview_width:
                preview_width = max(1, min(preview_width, horizontal))
                preview_x = x + window_width + gap if after >= before else x - preview_width - gap
                preview_y = max(work_top, min(y + (window_height - preview_height) // 2, work_bottom - preview_height))
            else:
                preview_height = max(1, min(preview_height, vertical))
                preview_x = max(work_left, min(x + (window_width - preview_width) // 2, work_right - preview_width))
                preview_y = y + window_height + gap if below >= above else y - preview_height - gap
            show_preview(preview_x, preview_y, preview_width, preview_height)
            preview.window.lower(dialog)

        def has_example():
            return example is not None and example.window.winfo_exists()

        def place_example(x, y, window_width, window_height, bounds):
            work_left, work_top, work_right, work_bottom = bounds
            gap = px(16)
            before, after = x - work_left - gap, work_right - x - window_width - gap
            example_width, example_height = example.fit(max(before, after) - gap)
            example_height = min(example_height, work_bottom - work_top - px(40))
            if after >= example_width or after >= before:
                example_x = max(work_left, min(x + window_width + gap, work_right - example_width))
            else:
                example_x = max(work_left, x - gap - example_width)
            example_y = max(work_top, min(y + (window_height - example_height) // 2,
                                          work_bottom - example_height - px(32)))
            example.place(example_x, example_y, example_width, example_height)

        def has_companion():
            return has_preview() or has_example()

        def place_companion(x, y, window_width, window_height, bounds):
            if has_preview():
                place_preview(x, y, window_width, window_height, bounds)
            elif has_example():
                place_example(x, y, window_width, window_height, bounds)

        def dialog_rect():
            # Where geometry() keeps it: KWin under Wayland reports the window below its title bar.
            return (*window_origin(dialog), dialog.winfo_width(), dialog.winfo_height())

        def sync_preview():
            nonlocal preview_job, manually_moved
            preview_job = None
            x, y, w, h = dialog_rect()
            if has_companion() and (x, y) != dialog_position:
                manually_moved = True
                place_companion(x, y, w, h, layout._work_area(x, y, w, h))

        def queue_preview(event):
            nonlocal preview_job
            if event.widget is dialog and has_companion() and window_origin(dialog) != dialog_position:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                preview_job = dialog.after(70, sync_preview)

        def place_dialog():
            nonlocal dialog_position, manually_moved
            dialog.update_idletasks()
            window_width = dialog.winfo_reqwidth()
            window_height = max(dialog.winfo_reqheight(), px(386))
            visible = dialog.state() != "withdrawn"
            current_x, current_y, current_width, current_height = dialog_rect()
            if visible and dialog_position is not None and dialog_position != (current_x, current_y):
                manually_moved = True
            if manually_moved:
                bounds = layout._work_area(current_x, current_y, current_width, current_height)
                work_left, work_top, work_right, work_bottom = bounds
                x = max(work_left, min(current_x, work_right - window_width))
                y = max(work_top, min(current_y, work_bottom - window_height - px(32)))
                if has_companion():
                    place_companion(x, y, window_width, window_height, bounds)
            else:
                x = (left + right - window_width) // 2
                y = (top + bottom - window_height) // 2
                if has_preview():
                    preview_width, preview_height = px(432), px(386)
                    gap = px(22)
                    if side_by_side:
                        x = left + (work_width - window_width - preview_width - gap) // 2
                        preview_x = x + window_width + gap
                        preview_y = y + (window_height - preview_height) // 2
                    else:
                        preview_x = left + (work_width - preview_width) // 2
                        preview_y = top + (work_height - window_height - preview_height - gap - px(32)) // 2
                        y = preview_y + preview_height + gap
                    if visible:
                        show_preview(preview_x, preview_y, preview_width, preview_height)
                elif has_example():
                    gap = px(22)
                    # Room for the widest view: choosing another one leaves the window where it stands.
                    reserved = min(example.widest, max(work_width - window_width - 3 * gap, px(380)))
                    x = left + max(0, (work_width - window_width - gap - reserved) // 2)
                    if visible:
                        place_example(x, y, window_width, window_height, (left, top, right, bottom))
            if not has_preview() and preview is not None and preview.window.state() != "withdrawn":
                preview.layout.finish(persist=False)
                preview.leave()
            dialog_position = x, y
            place_window(dialog, x, y, window_width, window_height)

        def finish():
            dialog.destroy()

        def open_game_shortcuts():
            nonlocal on_done
            if on_done == self.open_settings:
                on_done = None
            finish()
            self.root.after_idle(lambda: self.open_lookup("shortcuts", subcategory="game"))

        def open_news_next():
            """The news from the tutorial's last page; what followed the tutorial follows the news."""
            nonlocal on_done
            then, spot = on_done, dialog_rect()
            on_done = lambda: self.open_news(on_done=then, startup=startup, anchor=spot)
            finish()

        def close(event):
            if event.widget is dialog:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                if preview is not None:
                    preview.close()
                self.welcome = None
                if not self.closed:
                    seen = {}
                    if "highlights" in news:
                        seen["news_seen_version"] = VERSION
                    if "price" in news and price_key(self):
                        seen["item_check_intro_seen"] = True
                    if seen:
                        self.save_preferences(**seen)
                    self._resume_after_welcome(on_done)

        def shortcut(action):
            return self.keys.get(action) or tr("nicht belegt", "unassigned")

        full_lookup = self.allows("campaign_tools")
        tabs = [
            ("lookup", tr("Nachschlagen", "Lookup"),
             tr("Finde Gegenstände, Mechaniken, Guides und mehr. Tags wie #support filtern die Suche nach Themen.",
                "Find items, mechanics, guides, and more. Tags like #support narrow the search by topic.") if full_lookup else
             tr("Finde Gebiete, Gegenstände und Kampagnentipps. Tags wie #support grenzen die Suche ein.",
                "Find areas, items, and campaign tips. Tags like #support narrow the search.")),
        ]
        if guide.section_available("build"):
            tabs.append(("build", tr("Build-Guide", "Build guide"),
                         tr("Sieh dir den ausgewählten Build und seine Empfehlungen an.",
                            "See the selected build and its recommendations.")))
        if guide.section_available("endgame"):
            tabs.append(("endgame", "Endgame", tr("Öffne den Atlas und die Werkzeuge fürs Endgame.",
                                                 "Open the Atlas and endgame tools.")))
        if not full_lookup:
            tabs.insert(0, ("quest", tr("Gebiet", "Area"),
                            tr("Zeigt, was im aktuellen Gebiet wichtig ist: in der Kampagne das Gebiet, im Endgame die Map.",
                               "Shows what matters where you are: a campaign area or an endgame map.")))

        tabs_title = tr("Was steckt in den Reitern?", "What is in each tab?")
        if guide.beginner_view:
            # Its HUD has a search and three questions instead of tabs (poe2_beginner_view).
            tabs_title = tr("So findest du alles", "How to find everything")
            tabs = [
                ("lookup", tr("Suche", "Search"),
                 tr("Klick hinein und du siehst alles auf einen Blick. Oder tippe ein, was du suchst.",
                    "Click it to see everything at a glance, or type what you are looking for.")),
                ("quest", tr("Wo muss ich hin?", "Where do I go?"),
                 tr("Zeigt deinen nächsten Schritt.", "Shows your next step.")),
                ("build", tr("Welcher Build passt?", "Which build fits me?"),
                 tr("Zeigt Builds, die zu deiner Klasse passen.", "Shows builds made for your class.")),
                ("market", tr("Was ist das wert?", "What is it worth?"),
                 tr("Zeigt, wie du einen Preis nachsiehst.", "Shows how to look up a price.")),
            ]

        other_view = MODE_LABELS["focus" if self.mode == "modern" else "modern"][0]  # the same name in every language
        if self.mode in FOCUS_MODES:
            campaign_rows = (
                ("quest", tr("Aktuelles Ziel", "Current objective"),
                 tr("Die Ansicht „Intelligent“ zeigt dir in Akt 1–4 das aktuelle Ziel.",
                    "The Intelligent view shows your current objective in Acts 1–4.") if self.mode == "focus" else
                 tr("„Intelligent (Modern)“ zeigt dir in der Kampagne das aktuelle Ziel und den Weg dorthin.",
                    "Intelligent (Modern) shows your current objective in the campaign and the way there.")),
                ("checkbox", tr("Erledigt", "Done"),
                 tr("Hake das Ziel ab, um den nächsten Schritt zu sehen.",
                    "Check off the objective to see the next step.")),
                ("detailed", tr("Mehr zum Gebiet", "More about this area"),
                 tr("Öffnet Route, Tipps und Bossguide.", "Opens the route, tips and boss guide."))
                if guide.beginner_view and self.mode == "focus" else
                ("detailed", "Route",
                 tr("Kacheln wie Route öffnen zusätzliche Informationen und Tipps zum Gebiet.",
                    "Tiles like Route open extra information and tips for the area.") if self.mode == "focus" else
                 tr("Knöpfe wie Route öffnen zusätzliche Informationen und Tipps zum Gebiet.",
                    "Buttons like Route open extra information and tips for the area.")),
            )
        else:
            overview = (tr("Du siehst kurze Aufgaben und Hinweise für das Gebiet.",
                           "See a short list of tasks and tips for the area.") if self.mode == "veteran" else
                        tr("Du siehst die Aufgaben und Hinweise des Gebiets mit ihren Erklärungen.",
                           "See the area's tasks and tips with their explanations."))
            campaign_rows = (
                ("detailed", tr(*MODE_LABELS[self.mode]), overview),
                ("checkbox", tr("Checkliste", "Checklist"),
                 tr("Hake erledigte Aufgaben ab. Mit einem Klick auf den Titel klappst du einen Abschnitt ein oder aus.",
                    "Check off finished tasks. Click a section title to collapse or expand it.")),
                ("quest", tr("In Städten", "In towns"),
                 tr("Die Jetzt-Kachel zeigt dir die nächste Aufgabe. Darunter findest du die Abschnitte deiner Ansicht.",
                    "The Now card shows your next objective. Your view's sections appear below it.")),
            )

        def card(icon, label, description, art=None):
            """One point of a page as a round grey tile: its picture in a dark disc, white title, muted text."""
            surface = theme.control
            tile = tk.Frame(content, bg=surface)
            tile.pack(fill="x", pady=(0, px(6)))
            tile.columnconfigure(1, weight=1)
            picture = tk.Label(tile, bg=surface, bd=0)
            art = art or tutorial and POINT_ART.get(icon)
            picture.image = photo_disc(picture, PICTURES / art, px(48)) if art and "/" not in art else None
            if picture.image is None:
                picture.image = disc_icon(picture, px(48), art=art if art and "/" in art else None, glyph=icon,
                                          color=theme.text, ground=mix_color(surface, "#000000", .35))
            picture.configure(image=picture.image)
            picture.grid(row=0, column=0, rowspan=2, padx=px(12), pady=px(10))
            tk.Label(tile, text=label, bg=surface, fg=theme.text, font=label_font,
                     anchor="w", padx=0, pady=0).grid(row=0, column=1, sticky="ew", pady=(px(10), 0))
            tk.Label(tile, text=description, bg=surface, fg=muted, font=body_font, padx=0, pady=0,
                     anchor="w", justify="left", wraplength=width - px(86)).grid(
                         row=1, column=1, sticky="ew", padx=(0, px(12)), pady=(px(2), px(10)))
            round_corners(tile, radius, surface, theme.panel)
            return tile

        def close_example():
            nonlocal example
            if has_example():
                example.window.destroy()
            example = None

        def show_example(view, *, place=True):
            """The price check in `view`, with an example ring, beside the window."""
            from poe2_price_view_examples import open_example
            from poe2_price_views import FULL_VIEW

            nonlocal example
            close_example()
            example = open_example(dialog, theme, self.language, px, self, view,
                                   on_detailed=lambda: show_example(FULL_VIEW))
            if place:
                place_dialog()

        def price_view_page():
            # 18.12.2026 (Fabi): no choice here for now. The page shows the standard view, which the price check
            # calls "Intelligent", and leaves the player's saved view alone.
            from poe2_experience import PRICE_VIEW
            from poe2_price_views import VIEWS

            def text(value, **options):
                label = tk.Label(content, text=value, bg=theme.panel, fg=theme.text, font=body_font, anchor="nw",
                                 justify="left", wraplength=width, padx=0, pady=0)
                label.configure(**options)
                return label

            key = price_key(self)
            hotkey = display_hotkey(key, english) if key else ""
            reads = (" Dieselbe Taste liest auch Runenbuch, Brunnen der Seelen, Ritual und Truhe, je nachdem, was "
                     "offen ist.", " The same key also reads the Runeshape book, Well of Souls, Ritual and stash tab, "
                     "whichever is open.")
            if getattr(self.native, "well_reading", True) is False:
                reads = without_well(reads)
            text(tr(f"Fahre im Spiel mit der Maus über ein Item und drück {hotkey}. Das Runbook öffnet den Preis-Check "
                    "mit passenden Angeboten aus dem offiziellen Trade.",
                    f"In game, hover over an item and press {hotkey}. The Runbook opens the price check with "
                    "matching listings from the official trade site.") + (
                 tr(*reads) if runbook_key_does_all(self) else "") if key else
                 tr("Der Preis-Check zeigt den Preis eines Items mit passenden Angeboten aus dem offiziellen Trade.",
                    "The price check shows an item's price with matching listings from the official trade "
                    "site.")).pack(fill="x", pady=(0, px(12)))
            text(tr(f"Standard ist die Ansicht „{VIEWS[PRICE_VIEW][1]}“: ein Verkaufsvorschlag in einem Satz, "
                    "Angebote und Suche sind eingeklappt. Daneben siehst du sie mit einem Beispiel.",
                    f"The standard view is “{VIEWS[PRICE_VIEW][2]}”: a selling suggestion in one sentence, with "
                    "listings and search folded. An example shows beside this one.")).pack(fill="x")
            show_example(PRICE_VIEW, place=False)

        def news_page():
            key = display_hotkey(reading_key(self, True), english)
            for art, glyph, title, text in NEWS_POINTS:
                card(glyph, news_text(title, self.language), news_text(text, self.language).replace("{key}", key),
                     art=art)

        def beginner_intro_page():
            def paragraph(text):
                tk.Label(content, text=text, bg=theme.panel, fg=theme.text, font=body_font, anchor="w", justify="left",
                         wraplength=width, padx=0, pady=0).pack(fill="x", pady=(0, px(10)))

            paragraph(tr("Mach dich mit der Steuerung vertraut, folge den ersten Aufgaben und probiere Fertigkeiten aus, "
                         "bis du eine findest, die dir Spaß macht.",
                         "Get comfortable with the controls, follow the first quests, and try different skills "
                         "until you find one you enjoy."))
            paragraph(tr("Wenn du auf der Website anfangen möchtest, nimm den Wegweiser. Lass unbekannte Menüs und "
                         "Erklärungen auf der Website und im Runbook erst mal liegen. Du kannst darauf zurückkommen, "
                         "wenn du sie brauchst.",
                         "If you'd like to start on the website, open the site guide. Skip unfamiliar menus and "
                         "explanations on the site and in the Runbook until you need them."))
            # A web button of direction B: the theme's blue, no frame.
            link = button(content, text=tr("Buildschmiede-Wegweiser ↗", "Buildschmiede Site Guide ↗"),
                          command=lambda: webbrowser.open(f"{BRAND_URL}wegweiser/?sprache={self.language}"))
            link.pack(anchor="w", pady=(0, px(12)))
            paragraph(tr("Wenn du merkst, dass du Hilfe brauchst, nutze gern einen Guide. Gerade beim ersten Charakter "
                         "ist es völlig in Ordnung, ohne Guide, Website und Runbook zu spielen. Wenn dir vieles noch "
                         "fremd ist, genieß einfach das Spiel und seine schöne Kampagne.",
                         "Use a guide whenever you feel like you could use some help. For your first character, it's "
                         "perfectly fine to play without a guide, the website, or the Runbook. If it all feels unfamiliar, "
                         "take your time and enjoy the game and its campaign."))

        def game_settings_page():
            panel_height = px(360)
            viewer = tk.Frame(content, bg=theme.panel, height=panel_height)
            viewer.pack(fill="x")
            viewer.grid_propagate(False)
            viewer.columnconfigure(0, weight=1)
            viewport = tk.Canvas(viewer, bg=theme.panel, bd=0, highlightthickness=0,
                                 width=1, height=1)
            viewport.grid(row=0, column=0, sticky="ew")
            note = tk.Label(viewer, bg=theme.panel, fg=muted, font=body_font, width=1, wraplength=width,
                            anchor="w", justify="left", padx=0, pady=0,
                            text=tr("Diese Übersicht zeigt nur Einstellungen, für die wir einen bestimmten Wert oder "
                                    "eine Änderung empfehlen. Weitere Optionen findest du im Spiel.",
                                    "This list only shows settings where we recommend a specific value or change. "
                                    "You'll find the other options in the game."))
            note_gap = px(10)
            note.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(note_gap, 0))
            style = ttk.Style(dialog)
            style_name = "Tutorial.Vertical.TScrollbar"
            style.layout(style_name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": True, "sticky": "nswe"}),
            ]})])
            track = theme.control
            thumb = mix_color(theme.text, track, .42)
            style.configure(style_name, troughcolor=track, bordercolor=track, background=thumb,
                            lightcolor=thumb, darkcolor=thumb, borderwidth=0,
                            arrowsize=px(8), gripsize=0, sliderlength=px(18))
            style.map(style_name, background=[("active", theme.text)])
            scrollbar = AutoHideScrollbar(viewer, orient="vertical", command=viewport.yview, style=style_name)
            scrollbar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
            viewer.columnconfigure(1, minsize=scrollbar.winfo_reqwidth() + px(4))
            viewport.configure(yscrollcommand=scrollbar.set)
            sheet = tk.Frame(viewport, bg=theme.panel)
            item = viewport.create_window(0, 0, window=sheet, anchor="nw")

            def fit_menu(_event=None):
                bounds = viewport.bbox(item)
                if bounds is None:
                    return
                max_height = max(1, panel_height - note_gap - note.winfo_reqheight())
                menu_height = max(1, min(max_height, bounds[3]))
                if viewport.winfo_reqheight() != menu_height:
                    viewport.configure(height=menu_height)
                viewport.configure(scrollregion=(0, 0, bounds[2], max(bounds[3], viewport.winfo_height())))
                if bounds[3] <= viewport.winfo_height():
                    viewport.yview_moveto(0)

            def resize_menu(event):
                viewport.itemconfigure(item, width=event.width)
                fit_menu()

            viewport.bind("<Configure>", resize_menu)
            sheet.bind("<Configure>", fit_menu)

            def font(points, weight="normal"):
                return (self.theme_font(), -px(points * 4 / 3), weight)

            render_settings_panel(sheet, self.language, theme, px, font, on_navigate=lambda: viewport.yview_moveto(0))
            return viewport

        if tutorial:
            # The price check views moved to the news since the last update (Fabi, 18.12.2026).
            scenes = tuple(SCENES[tile] for tile in (*(("start", "keys") if beginner else ()),
                                                     "campaign", "build", "look", "keys"))
            steps = (
                (tr("Kampagnenansichten", "Campaign views"), (
                    *campaign_rows,
                    ("settings", tr("Kampagnenansicht", "Campaign view"),
                     tr(f"Unter Optionen → Kampagne wählst du jederzeit eine andere Ansicht, zum Beispiel „{other_view}“.",
                        f"In Options → Campaign, choose another view at any time, such as {other_view}.")),
                )),
                (tabs_title, tabs),
                (tr("Die Spielansicht bedienen", "Control the in-game view"), (
                    ("settings", tr("Optionen", "Options"),
                     tr("Am Zahnrad neben dem Logo passt du Größe, Transparenz und weitere Einstellungen an.",
                        "Use the gear next to the logo to adjust size, opacity, and other settings.")),
                    ("eye", tr("Runbook einklappen", "Collapse Runbook"),
                     tr("Mit dem Auge klappst du das Runbook ein und wieder aus. Die Kopfzeile bleibt sichtbar.",
                        "Use the eye to collapse or expand the Runbook. The header stays visible.")),
                    ("locked", tr("Schloss", "Lock"),
                     tr("Entsperre die Spielansicht rechts am Schloss und ziehe sie dann an der Kopfzeile.",
                        "Use the lock on the right to unlock the in-game view, then drag it by the header.")),
                )),
                (tr("Die wichtigsten Runbook-Tastenkürzel", "Essential Runbook shortcuts"), (
                    ("eye", shortcut(1), tr("Blendet die gesamte Spielansicht ein oder aus.",
                                            "Shows or hides the entire in-game view.")),
                    ("locked", shortcut(2), tr("Sperrt oder entsperrt die Spielansicht.",
                                               "Locks or unlocks the in-game view.")),
                    ("settings", tr("Optionen → Alle Tasten", "Options → All keys"),
                     tr("Hier kannst du die Runbook-Tastenkürzel selbst belegen.",
                        "Assign your own Runbook shortcuts here.")),
                )),
            )
            if beginner:
                steps = ((tr("Spiel in deinem Tempo", "Play at your own pace"), beginner_intro_page),
                         (tr("Empfohlene Spieleinstellungen", "Recommended game settings"), game_settings_page), *steps)
        else:
            key = price_key(self)
            pages = {
                "highlights": (tr("Neu seit dem letzten Update", "New since the last update"), news_page),
                "price": (item_check_title(display_hotkey(key, english), self.language) if key
                          else tr("Preise prüfen", "Check prices"), price_view_page),
            }
            steps = tuple(pages[page] for page in news if page in pages)
            scenes = tuple(SCENES["price"] if page == "price" else (PICTURES / "start.png", .3)
                           for page in news if page in pages)

        def scroll_settings(units):
            if settings_canvas is not None:
                settings_canvas.yview_scroll(units, "units")
                return "break"

        def show_focused_setting(event):
            if settings_canvas is None or not str(event.widget).startswith(f"{settings_canvas}."):
                return
            offset = event.widget.winfo_rooty() - settings_canvas.winfo_rooty()
            height = settings_canvas.winfo_height()
            delta = offset if offset < 0 else max(0, offset + event.widget.winfo_height() - height)
            if delta and (bounds := settings_canvas.bbox("all")):
                settings_canvas.yview_moveto((settings_canvas.canvasy(0) + delta) / max(1, bounds[3]))

        def render(index):
            nonlocal step, settings_canvas
            step = index
            settings_canvas = None
            close_example()
            for widget in content.winfo_children():
                widget.destroy()
            title, rows = steps[step]
            count = f"{step + 1} / {len(steps)}"
            head.show(count if tutorial else f"{count} · {DISPLAY_LABEL}" if len(steps) > 1 else DISPLAY_LABEL, title,
                      scenes[step])
            if callable(rows):
                settings_canvas = rows()
                rows = ()
            for row in rows:
                card(*row)
            for control in (back, skip, advance):
                control.pack_forget()
            last = step == len(steps) - 1
            if tutorial:
                end_label = tr("Losspielen", "Start playing") if startup else tr("Fertig", "Done")
            else:
                end_label = tr("Alles klar", "Got it")
            set_pill_text(advance, text=end_label if last else tr("Weiter", "Next"),
                          command=finish if last else lambda: render(step + 1))
            advance.pack(side="right")
            if not last:
                # Every page of the tutorial can end it, as "Fertig" does (Fabi, 18.12.2026).
                set_pill_text(skip, text=tr("Tutorial überspringen", "Skip tutorial") if tutorial
                              else tr("Schließen", "Close"), command=finish)
                skip.pack(side="right", padx=(0, px(8)))
            if step:
                set_pill_text(back, text=tr("Zurück", "Back"), command=lambda: render(step - 1))
                back.pack(side="left")
            if last and tutorial:
                links = tk.Frame(content, bg=theme.panel)
                links.pack(fill="x", pady=(px(6), 0))
                button(links, text=tr("PoE-2-Tastenbelegung", "PoE 2 key bindings"),
                       command=open_game_shortcuts).pack(side="left", padx=(0, px(8)))
                button(links, text=tr("Neu seit dem letzten Update", "New since the last update"),
                       command=open_news_next).pack(side="left")
            place_dialog()
            advance.focus_set()

        def move_step(event, delta):
            if isinstance(event.widget, tk.Entry):
                return
            index = step + delta
            if 0 <= index < len(steps):
                render(index)
            return "break"

        dialog.protocol("WM_DELETE_WINDOW", finish)
        dialog.bind("<Escape>", lambda _event: finish() or "break")
        dialog.bind("<Left>", lambda event: move_step(event, -1))
        dialog.bind("<Right>", lambda event: move_step(event, 1))
        dialog.bind("<FocusIn>", show_focused_setting)
        dialog.bind("<Configure>", queue_preview)
        dialog.bind("<Destroy>", close)
        bind_wheel(dialog, scroll_settings)
        render(0)
        dialog.deiconify()
        place_dialog()
        if self.native:
            dialog.update_idletasks()
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        advance.focus_set()
