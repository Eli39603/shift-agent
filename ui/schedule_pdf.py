"""The weekly schedule as a one-page PDF to print or send: a colored table per post, then a summary
per employee. It shows only who works when, never the X's.

Hebrew is right to left: every text goes through the Unicode bidi algorithm (python-bidi), and the
first column is drawn at the right edge. The font is DejaVu Sans, which comes with matplotlib."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import matplotlib
from bidi import get_display
from fpdf import FPDF

import core

FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
# The colors of the app (ui/style.py).
BRAND, INK, MUTED, LINE, WHITE = (9, 67, 109), (13, 34, 45), (83, 100, 110), (222, 227, 230), (254, 254, 254)
ACCENT, HEAD, WEEKEND, AMBER = (10, 204, 255), WHITE, (245, 245, 245), (255, 226, 165)
# Per post: the title box, the text on it, and the tint of the shift column.
POST_COLORS = {"control": (BRAND, WHITE, (230, 237, 242)), "patrol": (ACCENT, INK, (222, 248, 255))}
MARGIN, WIDTH = 10, 277          # A4 on its side: 297 mm wide
SHIFT_W = 32
DAY_W = (WIDTH - SHIFT_W) / len(core.DAYS)


class _Page(FPDF):
    def __init__(self) -> None:
        super().__init__(orientation="L", format="A4")
        self.add_font("dejavu", "", FONTS / "DejaVuSans.ttf")
        self.add_font("dejavu", "B", FONTS / "DejaVuSans-Bold.ttf")
        self.set_margin(MARGIN)
        self.set_auto_page_break(False)
        self.set_draw_color(*LINE)
        self.add_page()

    def text_he(self, x: float, y: float, w: float, h: float, text: str, size: float, color: tuple = INK,
                bold: bool = False, align: str = "C") -> None:
        """One line of text in a box; a text wider than the box gets a smaller font."""
        shown = get_display(text, base_dir="R")
        self.set_font("dejavu", "B" if bold else "", size)
        while self.get_string_width(shown) > w - 2 and size > 5:
            size -= 0.5
            self.set_font_size(size)
        self.set_text_color(*color)
        self.set_xy(x, y)
        self.cell(w, h, shown, align=align)

    def box(self, x: float, y: float, w: float, h: float, fill: tuple) -> None:
        self.set_fill_color(*fill)
        self.rect(x, y, w, h, style="DF")


def _right(offset: float, w: float) -> float:
    """The x of a box that starts `offset` mm from the right edge of the table."""
    return MARGIN + WIDTH - offset - w


def _post_table(pdf: _Page, y: float, week: dt.date, assign: dict, post: str) -> float:
    names = {i: e["name"] for i, e in core.employee_by_id().items()}
    title, on_title, light = POST_COLORS[post]
    pdf.set_fill_color(*title)
    pdf.rect(_right(0, SHIFT_W), y, SHIFT_W, 7, style="F")
    pdf.text_he(_right(0, SHIFT_W), y, SHIFT_W, 7, core.POST_HE[post], 11, on_title, bold=True)
    y += 7
    pdf.box(_right(0, SHIFT_W), y, SHIFT_W, 11, HEAD)
    pdf.text_he(_right(0, SHIFT_W), y, SHIFT_W, 11, "משמרת", 10, bold=True)
    for i, d in enumerate(core.DAYS):
        x = _right(SHIFT_W + i * DAY_W, DAY_W)
        pdf.box(x, y, DAY_W, 11, WEEKEND if core.is_weekend(d) else HEAD)
        pdf.text_he(x, y + 1, DAY_W, 5, core.DAY_HE[d], 10, bold=True)
        pdf.text_he(x, y + 5.7, DAY_W, 4, f"{core.day_date(week, d):%d.%m}", 8, MUTED)
    y += 11
    for s in core.SHIFTS:
        pdf.box(_right(0, SHIFT_W), y, SHIFT_W, 12, light)
        pdf.text_he(_right(0, SHIFT_W), y + 1.3, SHIFT_W, 5, core.SHIFT_HE[s], 10, bold=True)
        pdf.text_he(_right(0, SHIFT_W), y + 6.4, SHIFT_W, 4, core.SHIFT_HOURS[s], 8, MUTED)
        for i, d in enumerate(core.DAYS):
            x = _right(SHIFT_W + i * DAY_W, DAY_W)
            pdf.box(x, y, DAY_W, 12, WEEKEND if core.is_weekend(d) else WHITE)
            pdf.text_he(x, y, DAY_W, 12, names.get(assign.get((d, s, post)), "—"), 10)
        y += 12
    return y


def _summary(pdf: _Page, y: float, assign: dict) -> None:
    staff = core.employees()
    w = (WIDTH - SHIFT_W) / len(staff)
    mine = {e["employee_id"]: [c for c, who in assign.items() if who == e["employee_id"]] for e in staff}
    rows = [("משמרות", lambda c: True), ("לילות", lambda c: c[1] == "night"),
            ("סוף שבוע", lambda c: core.is_weekend(c[0]))]
    pdf.box(_right(0, SHIFT_W), y, SHIFT_W, 7, HEAD)
    pdf.text_he(_right(0, SHIFT_W), y, SHIFT_W, 7, "סיכום לעובד", 9, bold=True)
    for i, e in enumerate(staff):
        x = _right(SHIFT_W + i * w, w)
        pdf.box(x, y, w, 7, HEAD)
        pdf.text_he(x, y, w, 7, e["name"], 8.5, bold=True)
    for label, fits in rows:
        y += 7 if label == rows[0][0] else 6
        pdf.box(_right(0, SHIFT_W), y, SHIFT_W, 6, WHITE)
        pdf.text_he(_right(0, SHIFT_W), y, SHIFT_W, 6, label, 9)
        for i, e in enumerate(staff):
            x = _right(SHIFT_W + i * w, w)
            pdf.box(x, y, w, 6, WHITE)
            pdf.text_he(x, y, w, 6, str(sum(fits(c) for c in mine[e["employee_id"]])), 9)


def build_pdf(week: dt.date, assign: dict, draft: bool = False) -> bytes:
    """The PDF of one week. A schedule that was not published yet is marked as a draft."""
    pdf = _Page()
    title = f"סידור משמרות · {week:%d.%m} עד {week + dt.timedelta(days=6):%d.%m.%Y}"
    pdf.set_title(title)
    pdf.set_fill_color(*BRAND)
    pdf.rect(MARGIN, 9, WIDTH, 14, style="F")
    pdf.text_he(MARGIN + 90, 9, WIDTH - 94, 14, title, 16, WHITE, bold=True, align="R")
    if draft:
        pdf.set_fill_color(*AMBER)
        pdf.rect(MARGIN + 4, 12, 58, 8, style="F")
        pdf.text_he(MARGIN + 4, 12, 58, 8, "טיוטה · עוד לא פורסם", 10, INK, bold=True)
    else:
        pdf.text_he(MARGIN + 4, 9, 80, 14, "SHIFT PLANNER", 11, WHITE, align="L")
    y = 28.0
    for post in core.POSTS:
        y = _post_table(pdf, y, week, assign, post) + 5
    _summary(pdf, y, assign)
    pdf.text_he(MARGIN, 199, WIDTH, 5, "נתונים סינתטיים: האנשים והסימונים בדויים.", 7.5, MUTED)
    return bytes(pdf.output())
