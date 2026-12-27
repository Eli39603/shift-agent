"""Smoke tests for the UI: every page of both apps renders without an exception, for every
kind of week, and with a malformed row in the data. Unit tests did not catch a page that crashed
on a timestamp written as 2026-12-9 instead of 2026-12-09; these would have.

Streamlit's AppTest runs app.py in-process, on the private data copy from conftest.py."""

import csv
import datetime as dt
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import core
import tools
from ui import employee, manager

TIMEOUT = 60
APP = str(Path(__file__).resolve().parent.parent / "app.py")


def weeks() -> list[dt.date]:
    """Every week the manager can pick in the sidebar: the 13 published ones (past and current),
    the planning week, and the infeasible week of 27.12 that has no schedule."""
    return manager.week_options()


def run_app(**state) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=TIMEOUT)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    return at


def assert_ok(at: AppTest, where: str) -> None:
    assert not at.exception, f"{where}: {[e.value for e in at.exception]}"


def test_login_page_renders():
    at = run_app()
    assert_ok(at, "login")
    assert len(at.tabs) == 2


@pytest.mark.parametrize("page", [p for p, _label, _icon in manager.NAV])
def test_every_manager_page_renders_for_every_week(page):
    at = run_app(user={"role": "manager"})
    assert_ok(at, "manager home")
    for week in weeks():
        at.session_state["page"] = page
        at.session_state["week"] = week
        at.run()
        assert_ok(at, f"manager {page} {week}")


@pytest.mark.parametrize("page", [employee.MENU, employee.XS, employee.CHANGE, employee.SCHEDULE, employee.HISTORY])
def test_every_employee_page_renders_for_every_employee(page):
    for e in core.employees():
        at = run_app(user={"role": "employee", "employee_id": e["employee_id"]}, emp_page=page)
        assert_ok(at, f"employee {e['name']} {page}")


def _append(name: str, row: dict) -> None:
    path = core.DATA_DIR / name
    with open(path, encoding="utf-8", newline="") as f:
        fields = csv.DictReader(f).fieldnames
    with open(path, "a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fields).writerow(row)


def test_pages_survive_a_malformed_timestamp():
    """One bad value in the database is shown as it is; it does not take the page down."""
    week = core.parse_week("next").isoformat()
    _append("submissions.csv", {"employee_id": 9, "week": week, "submitted_at": "2026-12-9T10:00"})
    _append("requests.csv", {"request_id": "R-bad", "week": week, "employee_id": 1, "day": "wed",
                             "shift": "night", "post": "patrol", "reason": "", "status": "pending",
                             "created_at": "yesterday", "answered_at": "", "answer_note": "", "seen": "0"})
    at = run_app(user={"role": "manager"})
    for page in (manager.AVAIL, manager.REQ):
        at.session_state["page"] = page
        at.run()
        assert_ok(at, f"manager {page} with a bad row")
    at = run_app(user={"role": "employee", "employee_id": 9}, emp_page=employee.XS)
    assert_ok(at, "employee X sheet with a bad row")


def test_every_stored_timestamp_parses():
    """The generated data must be valid ISO 8601: zero-padded days and months."""
    checks = {"submissions.csv": ["week", "submitted_at"], "requests.csv": ["week", "created_at"],
              "schedules.csv": ["date"], "availability.csv": ["date"]}
    for name, columns in checks.items():
        for row in core.read_csv(name):
            for col in columns:
                if row.get(col):
                    dt.datetime.fromisoformat(row[col])


def test_time_text_shows_a_bad_value_as_it_is():
    assert core.time_text("2026-12-09T10:00") == "09.12 10:00"
    assert core.time_text("2026-12-9T10:00") == "2026-12-9T10:00"


# ---------- clicking through a save ----------

def test_manager_builds_and_publishes_with_the_buttons():
    at = run_app(user={"role": "manager"})
    for label in ("בניית סידור", "פרסום הסידור", "✅ אשר"):
        next(b for b in at.button if b.label == label).click().run()
        assert_ok(at, label)
    assert len(core.published(core.parse_week("next"))) == 42
    assert any("הסידור פורסם" in m.value for m in at.markdown)


def test_publishing_is_asked_once_and_can_be_cancelled():
    """The question stands under the banner's button, and not in the chat as well."""
    at = run_app(user={"role": "manager"})
    for label in ("בניית סידור", "פרסום הסידור"):
        next(b for b in at.button if b.label == label).click().run()
    assert sum(b.label == "✅ אשר" for b in at.button) == 1
    next(b for b in at.button if b.label == "❌ בטל").click().run()
    assert not at.exception and at.session_state["pending"] is None
    assert not core.published(core.parse_week("next"))


@pytest.mark.parametrize("week, replaces", [("2026-12-13", True), ("next", False)])
def test_publishing_says_whether_a_schedule_is_replaced(week, replaces):
    draft_id = tools.solve_schedule(week=week)["draft_id"]
    at = run_app(user={"role": "manager"})
    at.session_state["week"], at.session_state["draft_id"] = core.parse_week(week), draft_id
    at.run()
    next(b for b in at.button if b.label == "פרסום הסידור").click().run()
    question = next(i.value for i in at.info if i.value.startswith("לפרסם"))
    assert ("הסידור הקודם" in question) == replaces


def _open_request():
    rid = next(r["request_id"] for r in core.change_requests() if r["status"] == core.PENDING)
    at = run_app(user={"role": "manager"})
    at.session_state["page"] = manager.REQ
    at.run()
    at.button(key=f"check_{rid}").click().run()
    return at, rid


def test_manager_approves_a_request():
    at, rid = _open_request()
    at.button(key=f"approve_{rid}").click().run()
    assert_ok(at, "approve")
    assert next(r for r in core.change_requests() if r["request_id"] == rid)["status"] == core.APPROVED


def test_a_stale_request_preview_is_explained_and_can_be_checked_again():
    at, rid = _open_request()
    week = next(core.parse_week(r["week"]) for r in core.change_requests() if r["request_id"] == rid)
    other = tools.solve_schedule(week=week.isoformat(), unavailable=[{"employee": "דנה", "day": "sat"}])
    assert tools.publish_schedule(other["draft_id"])["published"]       # another manager was faster
    at.button(key=f"approve_{rid}").click().run()
    assert_ok(at, "stale approve")
    errors = [e.value for e in at.error]
    assert any("יש לבנות טיוטה מחדש" in e for e in errors), errors
    at.button(key=f"check_{rid}").click().run()
    at.button(key=f"approve_{rid}").click().run()
    assert next(r for r in core.change_requests() if r["request_id"] == rid)["status"] == core.APPROVED


def test_no_answer_in_time_is_shown_on_the_page(monkeypatch):
    monkeypatch.setattr(tools.solver, "TIME_LIMIT", 0.0)
    at = run_app(user={"role": "manager"})
    next(b for b in at.button if b.label == "בניית סידור").click().run()
    assert any("לא הושלמה" in e.value for e in at.error)
