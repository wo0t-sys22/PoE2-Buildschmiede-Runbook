"""Browse the bundled recommendations for PoE 2 game settings in the Companion."""

from functools import lru_cache
import tkinter as tk
from tkinter import font as tkfont
from urllib.parse import urlsplit
import webbrowser

from poe2_hud_icons import hud_icon
from poe2_overlay_controls import GuideSearchEntry, patch_badge, round_off, set_command
from poe2_overlay_lookup import FAQ_TOPICS, QUERY_LIMIT, editorial_entries, search_text
from poe2_overlay_theme_art import mix_color
from poe2_r18_features import BASE_DIR, read_json
from poe2_round_art import arrow_disc, fold_disc


@lru_cache(maxsize=1)
def game_settings_catalog():
    return read_json(BASE_DIR / "shared-data" / "game-settings-guide.json")


def render_game_settings(window, parent, entry):
    render_settings_panel(parent, window.display_language, window.theme, window.layout.px, window.ui_font,
                          window=window, entry=entry)


def render_settings_panel(parent, language, theme, px, ui_font, *, window=None, entry=None, on_navigate=None):
    """Show the same searchable recommendations in the HUD, tutorial, and Options."""
    english = language == "en"
    label_lang = "de" if language == "de" else "en"
    prose_lang = "en" if english else "de"
    guide = game_settings_catalog()
    categories = guide.get("categories", ())
    faq = guide.get("faq", {})
    surface = window.hud_bg if window else parent.cget("bg")
    line = theme.edge if window else mix_color(surface, theme.text, .12)
    muted = mix_color(theme.text, surface, .32)
    # Colour direction B (Fabi, 18.12.2026): signs and headings white.
    ink = theme.text
    panel = tk.Frame(parent, bg=surface)
    panel.pack(fill="x")
    expanded = window.game_settings_expanded if window else set()
    icons = {"grafik": "modifier", "spiel": "settings", "benutzeroberflaeche": "compact",
             "ton": "detailed", "eingabe": "keyboard", "benachrichtigungen": "faq"}

    def label(container, text, *, color=theme.text, points=10, font=None, bottom=0):
        control = tk.Label(container, text=text, width=1, anchor="w", justify="left", bd=0,
                           bg=container.cget("bg"), fg=color, padx=0, pady=0, font=font or ui_font(points))
        control.pack(fill="x", pady=(0, px(bottom)))

        def wrap(event):
            width = max(1, event.width - 2 * control.winfo_pixels(control.cget("padx")))
            if control.winfo_pixels(control.cget("wraplength")) != width:
                control.configure(wraplength=width)

        control.bind("<Configure>", wrap)
        return control

    intro_text = "Recommended PC settings" if english else "Empfohlene PC-Startwerte"
    if window:
        # The page's heading is the grey band with the round picture of the FAQ's basics (Fabi, 19.12.2026).
        from poe2_lookup_view import faq_topic_art
        title = window.section_heading_band(panel, entry.title if entry else "", FAQ_TOPICS["basics"][1],
                                            art=faq_topic_art("basics")).heading
    else:
        title = label(panel, entry.title if entry else "", color=ink, font=ui_font(11, "bold"), bottom=3)
        title.pack_forget()
    # In the HUD what the values are for and their patch share one round card (Fabi, 22.12.2026: no loose lines).
    card = window.card_shell(panel, radius=px(12), inset=px(5)) if window else None
    if card:
        card.pack(fill="x", pady=(0, px(6)))
    intro = label(card.body if card else panel, intro_text, color=theme.text if card else muted,
                  points=10 if card else 9, bottom=0 if card else 4 if guide.get("patch") else 8)
    if card:
        intro.pack_configure(side="left", expand=True, padx=(px(5), 0), pady=px(2))
    version = None
    if patch := guide.get("patch"):
        version = patch_badge(card.body if card else panel, patch, language, base=theme.control, text=theme.text,
                              font=ui_font(9 if card else 8, "bold"), px=px, status=guide.get("patchStatus"))
        if card:
            version.pack(side="right", padx=(px(6), px(3)), before=intro)
        else:
            version.pack(anchor="w", pady=(0, px(8)))
    if not categories:
        intro.configure(text="The guide is currently unavailable." if english else
                        "Der Guide ist gerade nicht verfügbar.")
        return

    results = tk.Frame(panel, bg=surface)

    def sign(mark, text):
        """The way on (›) or a fold (+, -) at the end of a row: in the HUD a drawn arrow in a disc, else the text."""
        mark.configure(text=text, fg=ink)
        if not window:
            return
        ground, size = mark.cget("bg"), max(14, ui_font(10).metrics("linespace"))
        lit = mix_color(theme.control, ink, .16)
        mark.sign_image = arrow_disc(mark, size, 1, lit, lit, ink, horizontal=True) if text == "›" \
            else fold_disc(mark, size, text == "-", theme.control, ink)
        mark.configure(image=mark.sign_image, compound="none")

    def row(container, text, command, *, marker="", icon="settings", value=""):
        if window:
            item, _ = window.lookup_row(container, text, command, icon, ink, badge=value)
            if value or not marker:
                return item, None
            badge = tk.Label(item, bg=item.cget("bg"), bd=0, cursor="hand2")
            sign(badge, marker)
            badge.grid(row=0, column=1, sticky="e", padx=(px(4), px(5)))
            badge.bind("<ButtonRelease-1>", lambda _: command())
            return item, badge

        item = tk.Frame(container, bg=surface)
        item.pack(fill="x")
        item.columnconfigure(0, weight=1)
        button = tk.Button(item, text=text, command=command, cursor="hand2", width=1, anchor="w", justify="left",
                           font=ui_font(10),
                           bg=surface, activebackground=theme.active, activeforeground=theme.text, fg=theme.text,
                           relief="flat", overrelief="flat", bd=0, highlightthickness=1,
                           highlightbackground=surface, highlightcolor=ink, padx=px(5), pady=px(6))
        button.image = hud_icon(button, icon, px(16), ink)
        button.configure(image=button.image, compound="left")
        button.grid(row=0, column=0, sticky="nsew")

        indicator = None
        button.bind("<Configure>", lambda event: button.configure(wraplength=max(1, event.width - px(28))))
        if value:
            value_button = tk.Button(item, text=value, command=command, justify="left", wraplength=px(144),
                                     font=ui_font(9, "bold"), bg=mix_color(surface, ink, .13), fg=ink,
                                     activebackground=theme.active, activeforeground=theme.text,
                                     cursor="hand2", relief="flat", bd=0, highlightthickness=0, takefocus=False,
                                     padx=px(6), pady=px(3))
            value_button.grid(row=0, column=1, sticky="ew", padx=(px(4), px(2)))
            round_off(value_button, px(8))
        elif marker:
            indicator = tk.Label(item, text=marker, bg=surface, fg=ink, font=ui_font(12), bd=0,
                                 padx=px(6), cursor="hand2")
            indicator.grid(row=0, column=1)
            indicator.bind("<ButtonRelease-1>", lambda _: button.invoke())
        tk.Frame(item, bg=line, height=px(1)).grid(row=1, column=0, columnspan=2, sticky="ew")
        return item, indicator

    def disclosure(key, text, render, *, value="", icon="settings"):
        # In the HUD what unfolds stands on a card like the row above it.
        shell = window.card_shell(results, radius=px(12), inset=px(6)) if window else None
        body = shell.body if shell else tk.Frame(results, bg=surface, padx=px(8), pady=px(6))
        place = shell or body

        def show():
            if not body.winfo_children():
                render(body)
            place.pack(fill="x", after=item.lookup_card if shell else item, pady=(0, px(4 if shell else 0)))
            if indicator is not None:
                sign(indicator, "-")

        def toggle():
            if place.winfo_manager():
                place.pack_forget()
                if indicator is not None:
                    sign(indicator, "+")
                expanded.discard(key)
            else:
                expanded.add(key)
                show()
            if window:
                window._schedule_targets()

        item, indicator = row(results, text, toggle, marker="+", icon=icon, value=value)
        if key in expanded:
            show()

    def setting_body(body, category, setting):
        path = (category["label"][label_lang], *setting.get(f"menu_{label_lang}", [setting["label"][label_lang]]))
        label(body, " › ".join(path), color=muted, points=9, bottom=3)
        notes = setting.get("recommendation_note", {})
        if note := notes.get(language) or notes.get(prose_lang):
            label(body, note)
        if related := setting.get("guide"):
            destination = next((item for item in editorial_entries(language) if item.category == "tips"
                                and urlsplit(item.url).path == related["path"]), None)
            if destination:
                if window:
                    row(body, related["label"][prose_lang], lambda: window._pick_lookup(destination), marker="›")
                else:
                    row(body, related["label"][prose_lang], lambda: webbrowser.open(destination.url), marker="↗")

    def setting_row(category, setting):
        key = category["id"], setting["label"]["en"]
        recommendations = setting.get("recommendation", {})
        disclosure(key, setting["label"][label_lang], lambda body: setting_body(body, category, setting),
                   icon=icons.get(category["id"], "settings"),
                   value=recommendations.get(language) or recommendations.get(prose_lang, ""))

    category_id, query = window.game_settings_filter if window else ("", "")
    search_value = tk.StringVar(panel, query)
    # Without an outline, also in the focus: the caret shows it, as in the search bar (Fabi, 22.12.2026).
    points = window.search_points if window else 10
    high = window.search_height() if window else 2 * ((
        tkfont.Font(root=panel, font=ui_font(points)).metrics("linespace") + px(12) + 1) // 2)
    search_box = tk.Frame(panel, bg=theme.field_color, highlightthickness=0, height=high)
    search_box.pack(fill="x", pady=(0, px(8)))
    search_box.grid_propagate(False)
    search_box.columnconfigure(1, weight=1)
    search_box.rowconfigure(0, weight=1)
    round_off(search_box, high // 2)
    field = GuideSearchEntry(search_box, width=1, textvariable=search_value,
                             bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                             selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                             font=ui_font(points), bd=0, highlightthickness=0)
    field.grid(row=0, column=1, sticky="nsew")

    def search_focus():
        field.focus_force()

    search_icon = tk.Button(search_box, command=search_focus, bg=theme.field_color, activebackground=theme.field_color,
                            cursor="hand2", bd=0, highlightthickness=0, takefocus=False, padx=0, pady=0)
    search_icon.image = hud_icon(search_icon, "lookup", window._icon_pixels(15) if window else px(15), theme.text)
    search_icon.configure(image=search_icon.image)
    search_icon.grid(row=0, column=0, padx=(high // 2, px(8)))  # clear of the round end
    prompt = tk.Button(search_box, text="Search settings" if english else "Einstellungen suchen",
                       command=search_focus, font=ui_font(points), anchor="w", cursor="hand2",
                       bg=theme.field_color, fg=muted, activebackground=theme.field_color, activeforeground=muted,
                       bd=0, relief="flat", highlightthickness=0, takefocus=False, padx=0, pady=0)
    clear = tk.Button(search_box, text="×", command=lambda: search_value.set(""),
                      bg=theme.field_color, fg=muted, activebackground=theme.field_color, activeforeground=theme.text,
                      font=ui_font(12), cursor="hand2", bd=0, highlightthickness=0, padx=px(7), pady=0)
    clear.grid(row=0, column=2, sticky="ns", padx=(0, px(6)))
    results.pack(fill="x")

    def sync_search(_event=None):
        focused = field.focus_get() is field
        has_query = bool(search_value.get())
        if focused or has_query:
            prompt.place_forget()
        else:
            prompt.place(in_=field, relwidth=1, relheight=1)
            prompt.lift()
        if has_query:
            clear.grid()
        else:
            clear.grid_remove()
        if window:
            window._schedule_targets()

    def faq_steps(body, item):
        for index, step in enumerate(item["steps"][prose_lang], 1):
            step_row = tk.Frame(body, bg=body.cget("bg"))
            step_row.pack(fill="x", pady=(0, px(5)))
            tk.Label(step_row, text=f"{index}.", bg=body.cget("bg"), fg=ink, font=ui_font(10, "bold"),
                     bd=0, padx=0, pady=0).pack(side="left", anchor="n", padx=(0, px(6)))
            label(step_row, step)

    def faq_rows(terms):
        ignored = {"ich", "mein", "meine", "mir", "hab", "habe", "das", "der", "die", "ist", "sind",
                   "es", "und", "im", "bei", "wenn", "zu", "aber", "the", "my", "is", "are", "it",
                   "when", "and", "in", "on", "with", "a", "to", "at", "even", "though", "really"}
        query = set(terms) - ignored
        ranked = []
        for item in faq["entries"]:
            words = set(search_text(item["keywords"]).split())
            score = len(query & words)
            if not terms or query and score >= min(2, len(query)):
                ranked.append((score, item))
        if not ranked:
            return False
        if terms:
            label(results, faq["label"][prose_lang], color=ink, font=ui_font(12, "bold"), bottom=4)
        if window:
            window.notice_card(results, faq["intro"][prose_lang])
        else:
            label(results, faq["intro"][prose_lang], bottom=8)
        for _, item in sorted(ranked, key=lambda match: -match[0]):
            disclosure(("faq", item["id"]), item["label"][prose_lang],
                       lambda body, item=item: faq_steps(body, item), icon="faq")
        return True

    def back():
        if search_value.get():
            search_value.set("")
        elif category_id:
            select("")
        elif window:
            window._lookup_back()

    if not window:
        def overview():
            nonlocal category_id
            category_id = ""
            search_value.set("")

        previous = tk.Button(panel, text="‹ All categories" if english else "‹ Zur Übersicht", command=overview,
                             bg=surface, fg=ink, activebackground=theme.active, activeforeground=theme.text,
                             font=ui_font(10), bd=0, highlightthickness=1, highlightbackground=surface,
                             highlightcolor=ink, relief="flat", cursor="hand2", padx=px(3), pady=px(4))

    def select(ident):
        nonlocal category_id
        category_id = ident
        draw()

    def draw(*_):
        query = search_value.get()[:QUERY_LIMIT]
        terms = search_text(query).split()
        active = next((category for category in categories if category["id"] == category_id), None)
        in_faq = bool(faq) and category_id == "faq" and not terms
        caption = entry.title if entry else ""
        if in_faq:
            caption = faq["label"][prose_lang]
        elif active and not terms:
            caption = active["label"][label_lang]
        title.configure(text=caption)
        if window:
            window.game_settings_filter = category_id, query
            set_command(window.lookup_back, back)
        elif active or in_faq:
            previous.pack(before=intro if intro.winfo_manager() else search_box, anchor="w", pady=(0, px(4)))
            if not terms:
                title.pack(after=previous, fill="x", pady=(0, px(3)))
            else:
                title.pack_forget()
        else:
            previous.pack_forget()
            title.pack_forget()
        if card:
            if in_faq:
                card.pack_forget()
            elif not card.winfo_manager():
                card.pack(before=search_box, fill="x", pady=(0, px(6)))
        elif in_faq:
            intro.pack_forget()
            if version:
                version.pack_forget()
        elif not intro.winfo_manager():
            intro.pack(before=search_box, fill="x", pady=(0, px(4 if version else 8)))
            if version:
                version.pack(after=intro, anchor="w", pady=(0, px(8)))
        for child in results.winfo_children():
            child.destroy()

        if in_faq:
            faq_rows(terms)
        elif not active and not terms:
            for category in categories:
                ident = category["id"]
                row(results, category["label"][label_lang], lambda ident=ident: select(ident),
                    marker="›", icon=icons.get(ident, "settings"))
            if faq:
                row(results, faq["label"][prose_lang], lambda: select("faq"), marker="›", icon="faq")
        else:
            visible = categories if terms else (active,)
            matched = False
            for category in visible:
                rows = []
                for setting in category["settings"]:
                    keywords = search_text(" ".join((*category["label"].values(), *setting["label"].values(),
                                                    *setting.get("keywords", ()),
                                                    *setting.get("menu_de", ()), *setting.get("menu_en", ()),
                                                    *setting.get("recommendation", {}).values(),
                                                    *setting.get("recommendation_note", {}).values())))
                    if all(term in keywords for term in terms):
                        rows.append(setting)
                if rows and terms:
                    label(results, category["label"][label_lang], color=ink, points=9, bottom=2)
                for setting in rows:
                    setting_row(category, setting)
                matched = matched or bool(rows)
            if terms and faq:
                matched = faq_rows(terms) or matched
            if not matched:
                label(results, "No matching settings." if english else "Keine passende Einstellung gefunden.", color=muted)
        sync_search()
        if window:
            window.route_canvas.yview_moveto(0)
        elif on_navigate:
            on_navigate()

    field.bind("<FocusIn>", sync_search)
    field.bind("<FocusOut>", sync_search)

    def clear_search(_event):
        search_value.set("")
        return "break"

    field.bind("<Escape>", clear_search)
    trace = search_value.trace_add("write", draw)
    panel.bind("<Destroy>", lambda event: search_value.trace_remove("write", trace) if event.widget is panel else None)
    draw()
