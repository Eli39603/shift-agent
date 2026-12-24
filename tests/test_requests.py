"""What the manager asks for in the chat, at the level of the tools: put someone on a shift, read the
draft on the screen, find a replacement, and what is refused. Each case failed, or was not possible,
in the full review of 24.12.2026 (eval/README.md)."""

import datetime as dt

import pytest

import core
import tools

NEXT = "2026-12-20"
DANA, YOSSI_LEVI, AVI, MICHAL, RON, NOA = 1, 2, 3, 4, 6, 7


def on(draft_id: str, employee_id: int, day: str, shift: str | None = None) -> bool:
    assign = tools.draft(draft_id)["assign"]
    return any(e == employee_id and d == day and shift in (None, s) for (d, s, _p), e in assign.items())


def put(employee: str, day: str, shift: str | None = None, **more) -> dict:
    return {"employee": employee, "day": day, **({"shift": shift} if shift else {}), **more}


@pytest.fixture
def base() -> str:
    return tools.solve_schedule()["draft_id"]


# ---------- "put X on a shift" ----------

def test_put_on_a_shift_never_does_something_else(base):
    """Every employee on every shift: either they are on it in a valid schedule, or an error that says
    why. Before, the model passed the request as "cannot work", the opposite."""
    done = 0
    for e in core.employees():
        for day, shift in core.SLOTS:
            r = tools.solve_schedule(draft_id=base, assign=[put(e["name"], day, shift)])
            if r.get("draft_id"):
                d = tools.draft(r["draft_id"])
                assert on(r["draft_id"], e["employee_id"], day, shift), (e["name"], day, shift)
                assert core.validate(d["week"], d["assign"], d["x_set"])["valid"]
                done += 1
            else:
                assert r["error"] and e["name"] in r["error"], (e["name"], day, shift, r)
    assert done > 100


def test_put_on_a_shift_is_kept_by_the_next_change(base):
    r = tools.solve_schedule(draft_id=base, assign=[put("אבי", "wed", "night")])
    r = tools.solve_schedule(draft_id=r["draft_id"], unavailable=[put("רון", "mon")])
    assert on(r["draft_id"], AVI, "wed", "night") and not on(r["draft_id"], RON, "mon")


def test_put_on_any_shift_of_a_day(base):
    assert not on(base, NOA, "mon") or not on(base, NOA, "tue")
    for day in ("mon", "tue"):
        r = tools.solve_schedule(draft_id=base, assign=[put("נועה", day)])
        assert on(r["draft_id"], NOA, day)


def test_put_on_an_x_is_refused_until_the_x_is_removed(base):
    ask = [put("מיכל", "tue", "morning")]
    r = tools.solve_schedule(draft_id=base, assign=ask)
    assert r["x_conflict"] and "X" in r["error"] and "draft_id" not in r
    r = tools.solve_schedule(draft_id=base, assign=ask, available=ask)
    assert on(r["draft_id"], MICHAL, "tue", "morning")


def test_put_that_breaks_the_rest_rule_says_so(base):
    r = tools.solve_schedule(draft_id=base, assign=[put("דנה", "fri", "night"), put("דנה", "sat", "morning")])
    assert r["not_possible"] and "8 שעות מנוחה" in r["error"] and "draft_id" not in r


def test_put_after_last_saturday_night_says_so(base):
    assert RON in core.worked_last_night_before(core.parse_week("next"))
    r = tools.solve_schedule(draft_id=base, assign=[put("רון", "sun", "morning")])
    assert r["not_possible"] and "מוצאי" in r["error"]


def test_put_where_they_already_are_changes_nothing(base):
    day, shift, _post = next(c for c, e in tools.draft(base)["assign"].items() if e == DANA)
    r = tools.solve_schedule(draft_id=base, assign=[put("דנה", day, shift)])
    assert r["same_as_before"] and r["shifts_moved"] == 0 and "כבר" in r["note"]


def test_move_from_one_day_to_another(base):
    assert on(base, DANA, "mon") and not on(base, DANA, "thu", "night")
    r = tools.solve_schedule(draft_id=base, assign=[put("דנה", "thu", "night", from_day="mon")])
    assert on(r["draft_id"], DANA, "thu", "night") and not on(r["draft_id"], DANA, "mon")
    assert (DANA, "mon", "morning") not in tools.draft(r["draft_id"])["x_set"]      # moved, not marked X
    off = next(d for d in core.DAYS if not on(base, DANA, d))
    r = tools.solve_schedule(draft_id=base, assign=[put("דנה", "thu", "night", from_day=off)])
    assert "לא בסידור" in r["error"]


def test_move_within_the_day(base):
    r = tools.solve_schedule(draft_id=base, assign=[put("דנה", "mon", "night", from_day="mon", from_shift="morning")])
    assert on(r["draft_id"], DANA, "mon", "night") and not on(r["draft_id"], DANA, "mon", "morning")


def test_a_new_x_beats_an_earlier_request(base):
    r = tools.solve_schedule(draft_id=base, assign=[put("אבי", "wed", "night")])
    r = tools.solve_schedule(draft_id=r["draft_id"], unavailable=[put("אבי", "wed", "night")])
    assert r["status"] == "ok" and not on(r["draft_id"], AVI, "wed", "night")


def test_put_on_a_locked_shift_is_refused():
    r = tools.solve_schedule(week="2026-12-11", assign=[put("נועה", "fri", "evening")])
    assert "48" in r["error"] or "יומיים" in r["error"]


@pytest.mark.parametrize("bad", ["Dana", [put("דנה", "someday")], [put("דנה", "mon", "noon")], [put("משה", "mon")],
                                 [put("יוסי", "mon")], ["דנה"]])
def test_a_bad_request_is_an_error_not_a_crash(base, bad):
    assert tools.solve_schedule(draft_id=base, assign=bad)["error"]


def test_a_manual_swap_is_kept_by_a_later_solve():
    draft = tools.solve_schedule()
    swap = None
    for row in draft["schedule"]:
        for e in core.employees():
            args = {"day": row["day"], "shift": row["shift"], "employee_in": e["name"], "employee_out": row["name"]}
            r = tools.validate_schedule(draft_id=draft["draft_id"], swaps=[args])
            if r.get("draft_id") and e["employee_id"] != row["employee_id"]:
                swap = (r["draft_id"], e["employee_id"], row)
                break
        if swap:
            break
    draft_id, who, row = swap
    r = tools.solve_schedule(draft_id=draft_id, unavailable=[put("תומר", "tue", "night")])
    assert tools.draft(r["draft_id"])["assign"][(row["day"], row["shift"], row["post"])] == who


def test_replacing_someone_with_themselves_points_to_the_solver():
    """ "Replace Dana on Monday morning" names nobody to come instead (3.5 passed Dana for both)."""
    draft = tools.solve_schedule()
    row = draft["schedule"][0]
    r = tools.validate_schedule(draft_id=draft["draft_id"], swaps=[
        {"day": row["day"], "shift": row["shift"], "employee_in": row["name"], "employee_out": row["name"]}])
    assert "solve_schedule" in r["error"] and "draft_id" not in r


def test_two_people_trade_posts_and_the_week_can_still_be_solved():
    draft = tools.solve_schedule()
    a, b = [r for r in draft["schedule"] if (r["day"], r["shift"]) == ("wed", "morning")]
    r = tools.validate_schedule(draft_id=draft["draft_id"], swaps=[
        {"day": "wed", "shift": "morning", "employee_in": b["name"], "post": a["post"]},
        {"day": "wed", "shift": "morning", "employee_in": a["name"], "post": b["post"]}])
    again = tools.solve_schedule(draft_id=r["draft_id"], unavailable=[put("תומר", "tue", "night")])
    assert again["status"] == "ok"
    assert tools.draft(again["draft_id"])["assign"][("wed", "morning", a["post"])] == b["employee_id"]


# ---------- reading: the draft on the screen, replacements, history ----------

def test_a_week_without_a_schedule_says_so():
    r = tools.get_week()
    assert r["source"] == "none" and r["schedule"] == [] and "לא נבנה" in r["source_note"]


def test_the_draft_on_the_screen_is_what_is_read(base):
    r = tools.get_week(day="sat", shift="night", draft_id=base)
    assign = tools.draft(base)["assign"]
    assert r["source"] == "draft" and "טיוטה" in r["source_note"] and r["date"] == "2026-12-26"
    assert {(c["post"], c["employee_id"]) for c in r["schedule"]} == {
        (p, assign[("sat", "night", p)]) for p in core.POSTS}


def test_another_week_is_not_read_from_the_draft(base):
    assert tools.get_week("2026-12-14", draft_id=base)["source"] == "published"
    other = tools.solve_schedule(week="2026-12-13", unavailable=[put("עומר", "tue")])["draft_id"]
    assert tools.get_week(draft_id=other)["week_start"] == "2026-12-13"
    assert tools.get_week("next", draft_id=other)["week_start"] == NEXT


def test_a_date_in_another_week_wins_over_the_draft(base):
    """A draft of next week is on the screen; "Omar is sick this Tuesday" is about 15.12, not 22.12."""
    r = tools.solve_schedule(week="2026-12-15", draft_id=base, unavailable=[put("עומר", "tue")])
    assert r["week_start"] == "2026-12-13" and r["shifts_moved"] == 2


def test_a_draft_of_a_published_week_shows_what_differs():
    d = tools.solve_schedule(week="2026-12-13", unavailable=[put("עומר", "tue")])
    r = tools.get_week(day="tue", draft_id=d["draft_id"])
    assert r["changes_vs_published"] and {c["day"] for c in r["changes_vs_published"]} == {"tue"}


def test_replacements_are_the_people_who_fit():
    week = core.parse_week("2026-12-14")
    r = tools.get_week("2026-12-14", day="mon", shift="night")
    names = {e["employee_id"]: e["name"] for e in core.employees()}
    found = tools.backups(week, core.published(week), core.unavailable(week))
    for c in r["schedule"]:
        assert c["can_replace"] == [names[e] for e in found[(c["day"], c["shift"], c["post"])]]
    dana = next(c for c in r["schedule"] if c["name"] == "דנה כהן")
    assert dana["can_replace"] == ["יוסי לוי", "מיכל פרץ", "תומר גולן", "עומר דהן"]


def test_no_replacement_for_a_shift_that_is_over():
    row = tools.get_week("2026-12-09", day="wed", shift="morning")["schedule"][0]
    assert "can_replace" not in row and row["locked"]


def test_history_does_not_depend_on_the_week_asked_about():
    """On 3.1.2027 the same question gave 20 nights instead of 23: the three months moved with the week."""
    for week in ("next", "2027-01-03", "2026-12-06"):
        r = tools.get_week(week)
        noa = next(e for e in r["employees"] if e["employee_id"] == NOA)
        assert noa["last_13_weeks"]["nights"] == 23
        assert r["last_13_weeks_ranking"]["most"]["nights"] == {"value": 23, "employees": ["נועה שלום"]}


def test_a_tie_names_everyone():
    r = tools.get_week()
    shifts = {e["name"]: e["last_13_weeks"]["shifts"] for e in r["employees"]}
    top = r["last_13_weeks_ranking"]["most"]["shifts"]
    assert set(top["employees"]) == {n for n, v in shifts.items() if v == max(shifts.values())}
    assert len(top["employees"]) > 1


def test_the_answer_says_who_works_on_the_shifts_asked_about():
    r = tools.solve_schedule(unavailable=[put("דנה", "tue", "morning")])
    assign, names = tools.draft(r["draft_id"])["assign"], {e["employee_id"]: e["name"] for e in core.employees()}
    line, = r["now_on_these_shifts"]
    assert all(names[assign[("tue", "morning", p)]] in line["text"] for p in core.POSTS)


def test_also_when_the_person_already_had_an_x_there():
    """"Replace Yossi on Sunday morning": Yossi Levi had marked that shift, and the answer did not say who works."""
    r = tools.solve_schedule(unavailable=[put("יוסי לוי", "sun", "morning")])
    assert (YOSSI_LEVI, "sun", "morning") in core.unavailable(core.parse_week("next"))
    assert r["changes_applied"] == ["יוסי לוי: כבר היה X בראשון בוקר"]
    line, = r["now_on_these_shifts"]
    assert line["day"] == "sun" and line["shift"] == "morning" and "יוסי לוי" not in line["text"]


# ---------- a last-minute absence, and what is refused ----------

def test_absence_on_a_locked_shift_names_who_could_step_in():
    r = tools.solve_schedule(week="2026-12-11", unavailable=[put("דנה", "fri")])
    assert r["locked"] and "draft_id" not in r
    who = r["replacements"][0]
    assert who["instead_of"] == "דנה כהן" and who["date"] == "2026-12-11"
    week = core.parse_week("2026-12-11")
    cell = next(c for c, e in core.published(week).items() if e == DANA and c[0] == "fri")
    names = {e["employee_id"]: e["name"] for e in core.employees()}
    assert who["can_replace"] == [names[e] for e in
                                  tools.backups(week, core.published(week), core.unavailable(week))[cell]]
    assert all(n in r["error"] for n in who["can_replace"])


def test_absence_of_someone_who_does_not_work_that_day():
    r = tools.solve_schedule(week="2026-12-11", unavailable=[put("עומר", "fri")])
    assert r["status"] == "ok" and r["shifts_moved"] == 0 and "לא השתנה" in r["note"]


def test_a_shift_that_is_over_cannot_be_changed():
    r = tools.solve_schedule(week="2026-12-10", unavailable=[put("אבי", "thu", "morning")])
    assert "כבר התחיל או עבר" in r["error"]


def test_a_new_schedule_for_a_week_that_passed_is_refused():
    assert "כבר התחיל או עבר" in tools.solve_schedule(week="2025-01-05")["error"]


def test_a_week_that_started_since_the_draft_was_built_is_not_published(base, monkeypatch):
    monkeypatch.setenv("DEMO_NOW", "2026-12-21T10:00")
    assert "כבר התחיל או עבר" in tools.publish_schedule(base)["error"]
    assert not core.published(dt.date.fromisoformat(NEXT))


def test_a_cancelled_proposal_is_gone(base):
    tools.cancel_draft(base)
    assert tools.draft(base) is None and tools.describe_draft(base) is None
    assert "לא נמצאה טיוטה" in tools.publish_schedule(base)["error"]
    assert "לא נמצאה טיוטה" in tools.solve_schedule(draft_id=base)["error"]
