"""The tools as picture tiles (Fabi, 22.12.2026): on the start page's tab "Tools" and on the page of their own."""

from __future__ import annotations

import tkinter as tk

from poe2_language import display_label
from poe2_tools import WINDOWS, available_more_tools, available_windows, open_tool

# As large as the class pictures of the Builds tab: a handful of tools leaves the room.
TOOL_ICON = 30
# The names keep one size per page, as large as they fit and never larger than the names of the tabs above. A row gets
# fewer tiles instead of names below ROW_POINTS, down to three; below that the names give way, to MIN_POINTS.
MAX_POINTS, ROW_POINTS, MIN_POINTS = 10, 9, 7
# One word that is wider than a tile at ROW_POINTS: it parts with a hyphen at its syllable then, so that one name does
# not cost the whole tab a third row (26.12.2026).
SYLLABLES = {"Einflößungen": ("Ein-", "flößungen"), "Anointments": ("Anoint-", "ments")}
# Tiles in a row at most: in the narrow HUD, and in the desktop window and the vertical HUD, which are wide.
COLUMNS, WIDE_COLUMNS = 4, 10

WINDOWS_TITLE = ("Große Fenster", "Große Fenster", "Large windows")
DOCKED_TITLE = ("Große Tools", "Große Tools", "Large tools")  # on the second monitor they open in the window's tabs
MORE_TITLE = ("Weitere Tools", "Weitere Tools", "More tools")


def name_lines(name, room, measure):
    """The tile's name in at most two lines, broken at a space or after a hyphen ("Crafting-/Werkbank"), which Tk
    does not do by itself; None where a part is wider than room."""
    if " (" in name:  # whose page it is stands below the tool's name (Fabi: "Itemfilter / (Filterblade)")
        lines = name.replace(" (", "\n(").split("\n")
        return lines if max(map(measure, lines)) <= room else None
    if measure(name) <= room:
        return [name]
    breaks = [index + 1 for index, letter in enumerate(name) if letter in " -" and 0 < index < len(name) - 1]
    lines = [(name[:at].rstrip(), name[at:]) for at in breaks]
    fitting = [pair for pair in lines if max(map(measure, pair)) <= room]
    return list(min(fitting, key=lambda pair: max(map(measure, pair)))) if fitting else None


def even_columns(count, most):
    """Tiles in a row: as few rows as `most` allows, then rows as even as possible (six are 3 + 3, not 4 + 2).
    Nine stand 3 x 3, never 5 + 4 (Fabi, 27.12.2026), or all in one row."""
    if count == 9 and most < 9:
        most = min(most, 3)
    return min(range(1, max(1, min(count, most)) + 1), key=lambda columns: (-(-count // columns), -count % columns))


def render_tools_tab(guide, parent, language):
    """Below the tab "Tools": the big windows."""
    _tiles(guide, parent, available_windows(guide), language, {})


def render_tools_page(guide, parent, language):
    """The page behind the tab: the big windows, then the other tools."""
    sizes = {}
    for title, sign, tools in ((DOCKED_TITLE if guide.desktop_mode else WINDOWS_TITLE, "expand", available_windows(guide)),
                               (MORE_TITLE, "tools", available_more_tools(guide))):
        if not tools:
            continue
        heading, body = guide.section_card(parent, sign)
        heading.configure(text=display_label(title, language), cursor="arrow", takefocus=False)
        _tiles(guide, body, tools, language, sizes)


def _tiles(guide, parent, tools, language, sizes):
    """The tiles of one card. sizes, shared by the cards of a page: {draw function of a card: the largest font its
    names fit at}; the page takes the smallest of them."""
    px = guide.layout.px
    grid = tk.Frame(parent, bg=parent.cget("bg"), width=1)
    grid.pack(fill="x", pady=(0, px(4)))
    cells = []
    for tool in tools:
        def action(tool=tool):
            open_tool(tool, guide)

        picture = (tool.picture, tool.zoom) if tool.zoom else tool.picture
        tile = (tool.name(language), "tools", None, action, picture)
        # What is a window also there needs no new tab: the middle click opens it like the left one.
        tab = tool.paged or tool in WINDOWS and tool.key != "price-check"
        cell, button = guide._lookup_shortcut_card(grid, tile, padding=(0, px(3)), icon_size=TOOL_ICON,
                                                   points=MAX_POINTS, goal=True, new_tab=tab)
        if guide.desktop_mode and not tab:
            button.bind("<Button-2>", lambda _event, action=action: (action(), "break")[1])
        # The name may not widen its tile: the grid shares its width evenly.
        button.configure(width=1)
        button.tool = tool
        cells.append((cell, button))
    # GuideWindow.hud_hover_actions makes their tooltips.
    guide.route_rows.tool_tiles = (*getattr(guide.route_rows, "tool_tiles", ()), *(button for _, button in cells))
    fonts = [guide.ui_font(points) for points in range(MAX_POINTS, MIN_POINTS - 1, -1)]
    most = WIDE_COLUMNS if guide.desktop_mode or guide.vertical_hud else COLUMNS
    drawn = room = 0  # the grid's width at the last look, and what a tile leaves its name

    def lines_of(name, font):
        def measure(text):
            return guide._text_width(font, text)

        parts = SYLLABLES.get(name)
        if parts and guide._text_width(fonts[MAX_POINTS - ROW_POINTS], name) > room:
            return list(parts) if max(map(measure, parts)) <= room else None
        return name_lines(name, room, measure)

    def lines_at(font):
        lines = [lines_of(button.tool.name(language), font) for _, button in cells]
        return lines if all(lines) else None

    def draw(font):
        for (_, button), name in zip(cells, lines_at(font) or [[button.tool.name(language)] for _, button in cells]):
            button.configure(font=font, text="\n".join(name))

    def fit(width):
        nonlocal drawn, room
        if width <= 1 or width == drawn:
            return
        drawn = width
        # No padding beside the names and no gap between the tiles: so they keep their size at four in a row.
        chrome = guide._lookup_label_chrome(cells[0][1], 0) + 2 * cells[0][0].inset
        picture = cells[0][1].hud_icon.width()
        for limit in range(min(most, len(cells)), 0, -1):
            columns = even_columns(len(cells), limit)
            room = width // columns - chrome
            smallest = fonts[MAX_POINTS - ROW_POINTS if columns > 3 else -1]
            if columns <= 2 or picture <= room and lines_at(smallest):
                break
        sizes[draw] = next((index for index, font in enumerate(fonts) if lines_at(font)), len(fonts) - 1)
        for card in sizes:
            card(fonts[max(sizes.values())])
        rest = len(cells) % columns
        # Two grid columns per tile, so a last row with fewer of them stands in the middle.
        for column in range(2 * max(columns, grid.grid_size()[0] // 2)):
            used = column < 2 * columns
            grid.columnconfigure(column, weight=int(used), uniform="tools" if used else "")
        for index, (cell, _) in enumerate(cells):
            row, column = divmod(index, columns)
            shift = columns - rest if rest and index >= len(cells) - rest else 0
            cell.grid(row=row, column=2 * column + shift, columnspan=2, sticky="nsew",
                      pady=(px(4) if row else 0, 0))

    # Laid out once before the page has its width, so its height is about right from the start.
    fit(px(COLUMNS * 96))
    grid.bind("<Configure>", lambda event: fit(event.width))
