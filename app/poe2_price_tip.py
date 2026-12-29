"""The tooltip of the price check: behind the i of a chip, in every view (mixed into TradeDialog)."""

import tkinter as tk

from poe2_money import money_text
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image

TIP_DELAY = 400  # ms over the i before its tooltip shows, as over a term in the HUD (poe2_term_tooltip.DELAY_MS)
TIP_WIDTH = 340  # logical pixels a tooltip line wraps at, as in the HUD (poe2_term_tooltip.MAX_WIDTH)


class TipMixin:
    """`tip` is the tooltip's window, `tip_job` the wait before it shows."""
    tip = tip_job = None

    def _info_dot(self, parent, tip):
        """A small i as the item filter draws it: over it, or pressed, the tip's tooltip (_show_tip)."""
        px, colors = self.px, self.colors
        size = px(18)
        dot = tk.Canvas(parent, width=size, height=size, bg=parent.cget("bg"), highlightthickness=0, bd=0,
                        cursor="question_arrow")
        rest, lit = (mix_color(parent.cget("bg"), colors.text, share) for share in (.12, .24))
        dot.disc = pill_image(dot, size, size, rest), pill_image(dot, size, size, lit)
        disc = dot.create_image(0, 0, anchor="nw", image=dot.disc[0])
        mark = dot.create_text(size / 2, size / 2, text="i", fill=colors.muted, font=(self.family, self.pt(9), "bold"))

        def light(on):
            dot.itemconfigure(disc, image=dot.disc[on])
            dot.itemconfigure(mark, fill=colors.text if on else colors.muted)

        def enter(_event):
            light(True)
            self._tip_later(dot, tip)

        def leave(_event):
            light(False)
            self._hide_tip()

        dot.bind("<Enter>", enter)
        dot.bind("<Leave>", leave)
        dot.bind("<Button-1>", lambda _event: self._show_tip(dot, tip))
        return dot

    def _tip_later(self, widget, tip, above=None):
        self._hide_tip()
        self.tip_job = self.window.after(TIP_DELAY, lambda: self._show_tip(widget, tip, above))

    def _show_tip(self, widget, tip, above=None):
        """A tooltip as the HUD draws its own (poe2_term_tooltip) and the item filter's i does: a thin edge, the title
        in the accent colour, the text below, under the widget and inside the screen. It lets clicks through and
        leaves the keyboard with the game. `above`: the row it stands on instead, so that the rows still to come and the
        search button below them stay in sight."""
        if self.tip_job is not None:
            self.window.after_cancel(self.tip_job)
            self.tip_job = None
        if not widget.winfo_exists():
            return
        px, theme = self.px, self.theme
        window = self.tip
        if window is None or not window.winfo_exists():
            window = self.tip = tk.Toplevel(self.window)
            window.withdraw()
            window.overrideredirect(True)
            window.attributes("-topmost", True)
            window.frame = tk.Frame(window, padx=px(10), pady=px(7))
            window.frame.pack(fill="both", expand=True)
            window.title_label = tk.Label(window.frame, anchor="w", justify="left", bd=0)
            window.title_label.pack(anchor="w")
            # A price in the tip shows its currency's picture, never its word (poe2_money; Fabi, 22.12.2026).
            window.body_label = money_text(window.frame)
            window.sheet = None  # a tip with pictures, drawn instead of the two labels
            window.body_label.pack(anchor="w", pady=(px(3), 0))
        title, body, *card = tip
        if window.sheet is not None:
            window.sheet.destroy()
            window.sheet = None
        control = self.field  # lighter than the cards below it
        window.configure(bg=control)
        window.frame.configure(bg=control)
        window.title_label.configure(text=title, bg=control, fg=getattr(theme, "accent", None) or self.colors.text,
                                     font=(self.heading_family, self.pt(10), "bold"), wraplength=px(TIP_WIDTH))
        window.body_label.configure(text=body, bg=control, fg=getattr(theme, "text", None) or self.colors.text,
                                    font=(self.family, self.pt(10)), wraplength=px(TIP_WIDTH))
        window.title_label.pack_forget()
        window.body_label.pack_forget()
        if card:
            window.sheet = self._tip_card(window.frame, card[0], control)
        else:
            window.title_label.pack(anchor="w")
        # A name alone (the currencies of "Preis in") needs no line below it.
        if body and not card:
            window.body_label.pack(anchor="w", pady=(px(3), 0))
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        edge, gap = (widget, px(6)) if above is None else (above, 0)
        x, y, over = widget.winfo_rootx(), edge.winfo_rooty() + edge.winfo_height() + gap, edge.winfo_rooty() - gap - height
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y if above is None else edge.winfo_rooty())) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        if x + width > right:
            x = max(left, widget.winfo_rootx() + widget.winfo_width() - width)
        if y + height > bottom or above is not None and over >= top:
            y = max(top, over)
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        window.lift()
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                window.update_idletasks()
                native.set_click_mode(window, True, no_activate=True)
            except (OSError, tk.TclError):
                pass

    def _tip_card(self, parent, card, ground):
        """What an omen takes, drawn as on the crafting card (poe2_crafting_finish.draw_omens)."""
        from types import SimpleNamespace

        from poe2_crafting_finish import draw_omens
        from poe2_sheet import Sheet

        owner = SimpleNamespace(
            px=self.px, palette=self.colors, hint=SimpleNamespace(hide=lambda: None),
            font=lambda size=10, weight="normal": (self.family, self.pt(size), weight))
        sheet, width = Sheet(parent, owner, lambda sheet, width: draw_omens(sheet, width, card), ground), self.px(TIP_WIDTH)
        sheet.unbind("<Configure>")  # the tip still has the last one's width for a moment
        sheet.show(width)
        sheet.configure(width=width)
        sheet.pack(anchor="w", pady=self.px(3))
        return sheet

    def _hide_tip(self):
        if self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        if self.tip is not None and self.tip.winfo_exists():
            self.tip.withdraw()
