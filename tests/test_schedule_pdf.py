"""The PDF of a weekly schedule: what is written on the page, read from the drawing calls."""

import datetime as dt
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import core
from ui import schedule_pdf

APP = str(Path(__file__).resolve().parent.parent / "app.py")
WEEK = dt.date(2026, 12, 13)


@pytest.fixture
def drawn(monkeypatch):
    """Every text put on the page, with its place: (x, y, width, height, text)."""
    out, real = [], schedule_pdf._Page.text_he

    def spy(self, x, y, w, h, text, *args, **kwargs):
        out.append((x, y, w, h, text))
        real(self, x, y, w, h, text, *args, **kwargs)
    monkeypatch.setattr(schedule_pdf._Page, "text_he", spy)
    return out


def test_every_cell_is_in_its_place(drawn):
    assign = core.published(WEEK)
    assert schedule_pdf.build_pdf(WEEK, assign).startswith(b"%PDF")
    names = {e["name"] for e in core.employees()}
    # Tables from the top; in a row, right to left. The names above the summary are not cells.
    cells = sorted((t for t in drawn if t[4] in names and t[3] == 12), key=lambda t: (t[1], -t[0]))
    staff = core.employee_by_id()
    assert [t[4] for t in cells] == [staff[assign[(d, s, p)]]["name"]
                                     for p in core.POSTS for s in core.SHIFTS for d in core.DAYS]


def test_everything_fits_on_one_page(drawn):
    pdf = schedule_pdf.build_pdf(WEEK, core.published(WEEK))
    assert pdf.count(b"/Type /Page\n") == 1
    assert all(x >= 0 and x + w <= 297 and y + h <= 210 for x, y, w, h, _ in drawn)


def test_empty_cell_and_draft_mark(drawn):
    assign = core.published(WEEK)
    del assign[("tue", "night", "patrol")]
    schedule_pdf.build_pdf(WEEK, assign, draft=True)
    shown = [t[4] for t in drawn]
    assert shown.count("—") == 1 and any("טיוטה" in t for t in shown)
    drawn.clear()
    schedule_pdf.build_pdf(WEEK, core.published(WEEK))
    assert not any("טיוטה" in t[4] or t[4] == "—" for t in drawn)


@pytest.mark.parametrize("page", ["home", "hist"])
def test_the_manager_can_download_the_pdf(page):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["user"] = {"role": "manager"}
    at.run()
    at.session_state["week"] = WEEK
    at.session_state["page"] = page
    at.run()
    assert not at.exception
    assert "הורדת הסידור (PDF)" in [b.proto.label for b in at.get("download_button")]
