"""The backup map, the WhatsApp message and the employee's "a schedule is out" notice."""

import datetime as dt
import urllib.parse
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import core
import solver
import tools
from ui import share

APP = str(Path(__file__).resolve().parent.parent / "app.py")
WEEK13, WEEK = dt.date(2026, 12, 13), dt.date(2026, 12, 20)


def open_app(**user) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["user"] = user
    return at.run()


def texts(elements) -> str:
    return " | ".join(e.value for e in elements)


# ---------- backup map ----------

@pytest.mark.parametrize("week", [WEEK13, WEEK])
def test_backups_are_exactly_the_people_who_fit(week):
    x = core.unavailable(week)
    assign = core.published(week) or solver.solve(week, x)["assign"]
    found = tools.backups(week, assign, x)
    assert set(found) == set(core.CELLS)
    for c, who in found.items():
        for e in set(core.employee_by_id()) - {assign[c]}:
            fits = core.validate(week, {**assign, c: e}, x)["valid"]
            assert (e in who) is fits, (c, e)
        assert assign[c] not in who


def test_backups_when_the_week_already_breaks_a_rule():
    """An X that came after publishing is a violation elsewhere; it must not hide every backup."""
    assign, x = core.published(WEEK13), core.unavailable(WEEK13)
    cell = ("thu", "evening", "control")
    broken = x | {(assign[cell], *cell[:2])}
    assert not core.validate(WEEK13, assign, broken)["valid"]
    found = tools.backups(WEEK13, assign, broken)
    assert found[cell] == tools.backups(WEEK13, assign, x)[cell] and any(found.values())


def test_no_backup_when_everybody_else_marked_x():
    assign = core.published(WEEK13)
    d, s, _p = cell = ("fri", "night", "patrol")
    x = core.unavailable(WEEK13) | {(e, d, s) for e in core.employee_by_id()
                                    if e not in (assign[(d, s, "patrol")], assign[(d, s, "control")])}
    assert tools.backups(WEEK13, assign, x)[cell] == []


def test_shifts_that_started_are_left_out():
    found = tools.backups(WEEK13, core.published(WEEK13), core.unavailable(WEEK13), dt.datetime(2026, 12, 16, 14))
    assert ("wed", "evening", "control") not in found and ("wed", "night", "control") in found
    assert not tools.backups(WEEK13, core.published(WEEK13), set(), dt.datetime(2026, 12, 20))


def test_backup_map_changes_nothing_and_is_not_an_agent_tool():
    import agent
    before = core.published(WEEK13)
    tools.backups(WEEK13, before, core.unavailable(WEEK13))
    assert core.published(WEEK13) == before and not tools._DRAFTS
    assert "backups" not in {**agent.READ_TOOLS, **agent.WRITE_TOOLS}


# ---------- WhatsApp ----------

def test_message_has_every_shift_and_tells_the_two_yossis_apart():
    assign = core.published(WEEK13)
    text = share.schedule_text(WEEK13, assign)
    names = share.short_names()
    assert "יוסי" not in names.values() and names[1] == "דנה"
    lines = text.splitlines()
    for d in core.DAYS:
        at = lines.index(f"*{core.DAY_HE[d]} {core.day_date(WEEK13, d):%d.%m}*")
        for i, s in enumerate(core.SHIFTS, 1):
            who = " / ".join(names[assign[(d, s, p)]] for p in core.POSTS)
            assert lines[at + i] == f"{core.SHIFT_HE[s]}: {who}"
    url = share.whatsapp_url(text)
    assert urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["text"] == [text]


def test_only_a_published_week_can_be_shared():
    at = open_app(role="manager")
    assert not at.get("link_button")                                   # nothing published yet
    next(b for b in at.button if b.label == "בניית סידור").click().run()
    assert not at.get("link_button")                                   # a draft
    next(b for b in at.button if b.label == "פרסום הסידור").click().run()
    next(b for b in at.button if b.label == "✅ אשר").click().run()
    assert not at.exception and at.get("link_button")[0].proto.url.startswith("https://wa.me/?text=")


# ---------- the employee hears about a new schedule ----------

def test_employee_sees_that_a_schedule_is_out_until_opening_it():
    at = open_app(role="employee", employee_id=1)
    n = sum(e == 1 for e in core.published(WEEK13).values())
    assert "יצא סידור" in texts(at.success) and f"{n} משמרות" in texts(at.success)
    at.button(key="open_news").click().run()
    assert not at.exception and at.session_state["emp_page"] == "schedule"
    at.button(key="back_top").click().run()
    assert "יצא סידור" not in texts(at.success)


def test_employee_hears_about_a_schedule_published_while_the_app_is_open():
    at = open_app(role="employee", employee_id=1)
    at.button(key="open_news").click().run()
    at.button(key="back_top").click().run()
    assert tools.publish_schedule(tools.solve_schedule("next")["draft_id"])["published"]
    at.run()
    assert not at.exception and "יצא סידור לשבוע 20.12" in texts(at.success)
    assert any("יצא סידור" in t.value for t in at.toast)


def test_employee_hears_when_their_own_shifts_change():
    at = open_app(role="employee", employee_id=1)
    at.button(key="open_news").click().run()
    at.button(key="back_top").click().run()
    d, s, _p = next(c for c, e in core.published(WEEK13).items() if e == 1 and not core.is_locked(WEEK13, *c[:2]))
    r = tools.solve_schedule(WEEK13.isoformat(), unavailable=[{"employee": "דנה", "day": d, "shift": s}])
    assert tools.publish_schedule(r["draft_id"])["published"]
    at.run()
    assert "הסידור שלך עודכן" in texts(at.success)


def test_no_notice_for_the_current_week(monkeypatch):
    monkeypatch.setenv("DEMO_NOW", "2026-12-14T09:00")
    at = open_app(role="employee", employee_id=1)
    assert not at.exception and "יצא סידור" not in texts(at.success)
