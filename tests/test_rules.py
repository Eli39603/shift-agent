"""The schedule rules (core.validate) and the solver. Expected values come from the rules in
SPEC.md, not from running the code."""

import datetime as dt

import pytest

import core
import solver
import tools

PLANNING = dt.date(2026, 12, 20)     # weekend group A on duty
NEW_YEAR = dt.date(2026, 12, 27)     # weekend group B on duty; Thursday night has one free person


@pytest.fixture
def good():
    """A valid schedule of the planning week, from the solver."""
    r = solver.solve(PLANNING, core.unavailable(PLANNING))
    assert r["status"] == "ok"
    return r["assign"]


def rules(result):
    return {v["rule"] for v in result["violations"]}


# ---------- weeks and targets ----------

def test_parse_week_returns_sunday():
    assert core.parse_week("2026-12-24") == PLANNING          # a Thursday -> its Sunday
    assert core.parse_week("next") == PLANNING
    assert core.parse_week("2026-12-20") == PLANNING


def test_weekend_groups_alternate():
    assert core.weekend_group(PLANNING) == "A"
    assert core.weekend_group(NEW_YEAR) == "B"
    assert core.weekend_group(PLANNING - dt.timedelta(weeks=2)) == "A"


def test_targets_by_group_and_employment():
    staff = core.employee_by_id()
    assert core.target(staff[1], PLANNING) == 8   # group A, its weekend
    assert core.target(staff[5], PLANNING) == 2   # group B, off weekend
    assert core.target(staff[9], PLANNING) == 2   # the student
    assert core.target(staff[5], NEW_YEAR) == 8


def test_week_supply_equals_demand():
    """42 cells; 4 x 8 + 4 x 2 + 2 = 42: no slack at all."""
    total = sum(core.target(e, PLANNING) for e in core.employees())
    assert total == len(core.CELLS) == 42


# ---------- names ----------

def test_find_by_first_name():
    emp, err = core.find_employee("דנה")
    assert err is None and emp["employee_id"] == 1


def test_ambiguous_first_name_asks():
    emp, err = core.find_employee("יוסי")
    assert emp is None and err["clarify"] is True
    assert {c["name"] for c in err["candidates"]} == {"יוסי לוי", "יוסי אברהם"}


def test_unknown_name_is_an_error():
    emp, err = core.find_employee("משה זוכמיר")
    assert emp is None and "error" in err


# ---------- validate: each hard rule ----------

def test_solver_schedule_is_valid(good):
    assert core.validate(PLANNING, good)["valid"]


def test_uncovered_cell(good):
    del good[("mon", "night", "patrol")]
    assert rules(core.validate(PLANNING, good)) == {"uncovered"}


def test_two_posts_same_shift(good):
    e = good[("mon", "night", "patrol")]
    good[("mon", "night", "control")] = e
    assert "two_posts" in rules(core.validate(PLANNING, good))


def test_consecutive_shifts_break_rest(good):
    e = good[("mon", "evening", "control")]
    good[("mon", "night", "patrol")] = e        # evening then night: 16 hours in a row
    assert "rest" in rules(core.validate(PLANNING, good))


def test_morning_and_night_same_day_allowed():
    """Morning (06-14) and night (22-06) on the same day leave 8 hours: allowed."""
    assign = {("tue", "morning", "control"): 1, ("tue", "night", "control"): 1}
    assert not [v for v in core.validate(PLANNING, assign)["violations"] if v["rule"] == "rest"]


def test_night_then_next_morning_breaks_rest():
    assign = {("tue", "night", "control"): 1, ("wed", "morning", "control"): 1}
    assert "rest" in rules(core.validate(PLANNING, assign))


def test_saturday_night_to_sunday_morning_across_weeks(good):
    late = core.worked_last_night_before(PLANNING)
    assert late, "the previous week has a Saturday night"
    good[("sun", "morning", "control")] = next(iter(late))
    assert "rest" in rules(core.validate(PLANNING, good))


def test_x_mark_is_respected(good):
    good[("tue", "morning", "control")] = 4      # Michal marked X on Tuesday morning
    assert "unavailable" in rules(core.validate(PLANNING, good))


def test_too_many_shifts():
    assign = {(d, "morning", "control"): 9 for d in core.DAYS}   # student, target 2: 7 > 4
    assert "too_many" in rules(core.validate(PLANNING, assign))


def test_soft_rules_are_warnings(good):
    e5 = core.employee_by_id()[5]                # group B: its off weekend
    sat = good[("sat", "morning", "patrol")]
    good[("sat", "morning", "patrol")] = 5
    check = core.validate(PLANNING, good)
    warn = {w["rule"] for w in check["warnings"]}
    assert "weekend_off_group" in warn and e5["weekend_group"] == "B"
    assert sat != 5


# ---------- solver ----------

def test_solver_meets_every_target(good):
    n = core.counts(good)
    for e in core.employees():
        assert n.get(e["employee_id"], 0) == core.target(e, PLANNING)


def test_weekend_only_for_group_on_duty(good):
    group = {e["employee_id"]: e["weekend_group"] for e in core.employees()}
    assert all(group[e] == "A" for (d, _s, _p), e in good.items() if d in core.WEEKEND_DAYS)


def test_solver_is_deterministic(good):
    again = solver.solve(PLANNING, core.unavailable(PLANNING))["assign"]
    assert again == good


def test_replanning_keeps_most_of_the_base(good):
    """One person out for one shift: the rest of the week barely moves."""
    e = good[("mon", "morning", "control")]
    x = core.unavailable(PLANNING) | {(e, "mon", "morning")}
    new = solver.solve(PLANNING, x, base=good)["assign"]
    changed = sum(new[c] != good[c] for c in core.CELLS)
    assert new[("mon", "morning", "control")] != e
    assert 1 <= changed <= 8


def test_infeasible_week():
    assert solver.solve(NEW_YEAR, core.unavailable(NEW_YEAR))["status"] == "infeasible"


def test_diagnose_finds_the_bottleneck_and_one_release():
    d = solver.diagnose(NEW_YEAR, core.unavailable(NEW_YEAR))
    assert [(b["day"], b["shift"], b["missing"]) for b in d["bottlenecks"]] == [("thu", "night", 1)]
    assert len(d["release"]) == 1 and d["release"][0][1:] == ("thu", "night")


# ---------- the employee app ----------

def test_employee_sends_x_sheet():
    week = core.parse_week("next")
    r = core.save_x_marks(week, 8, {("tue", "night"), ("sat", "morning")}, now=dt.datetime(2026, 12, 15, 9))
    assert r["saved"] and r["x_count"] == 2
    assert {(d, s) for e, d, s in core.unavailable(week) if e == 8} == {("tue", "night"), ("sat", "morning")}
    assert core.submissions(week)[8] == "2026-12-15T09:00"


def test_x_sheet_open_until_tuesday_night():
    week = core.parse_week("next")                       # Sunday 20.12.2026
    assert core.submit_deadline(week) == dt.datetime(2026, 12, 15, 23, 59)   # Tuesday
    assert core.publish_day(week) == dt.date(2026, 12, 16)                    # Wednesday
    assert core.save_x_marks(week, 8, {("sun", "night")}, now=dt.datetime(2026, 12, 15, 23, 59))["saved"]
    late = core.save_x_marks(week, 8, {("mon", "night")}, now=dt.datetime(2026, 12, 16, 0, 1))
    assert "נסגרה" in late["error"]
    assert {(d, s) for e, d, s in core.unavailable(week) if e == 8} == {("sun", "night")}   # the late one is not saved
    assert core.submission_open(week, dt.datetime(2026, 12, 14, 12))
    assert not core.submission_open(week, dt.datetime(2026, 12, 16, 8))


def test_demo_clock(monkeypatch):
    monkeypatch.setenv("DEMO_NOW", "2026-12-16T08:00")
    assert core.current_time() == dt.datetime(2026, 12, 16, 8)
    assert not core.submission_open(core.parse_week("next"))


def test_x_sheet_replaces_only_that_employee():
    week = core.parse_week("next")
    others = {k for k in core.unavailable(week) if k[0] != 1}
    core.save_x_marks(week, 1, set())
    assert core.unavailable(week) == others


def test_x_sheet_limits():
    week = core.parse_week("next")
    six = set(core.SLOTS[:6])
    assert "error" in core.save_x_marks(week, 1, six)
    assert "error" in core.save_x_marks(week, 99, set())
    assert "error" in core.save_x_marks(week, 1, {("sun", "noon")})
    published_week = core.parse_week("2026-12-13")
    assert "error" in core.save_x_marks(published_week, 1, set())


def test_demo_login():
    assert core.check_pin(3, "1333") and not core.check_pin(3, "1222") and not core.check_pin(42, "1111")


# ---------- change requests ----------

WEEK13 = dt.date(2026, 12, 13)
DEMO = dt.datetime(2026, 12, 10, 20)


def _a_shift_of(e, week=WEEK13, at=DEMO):
    return next(c for c, x in sorted(core.published(week).items(), key=lambda kv: core.SLOT_INDEX[kv[0][:2]])
                if x == e and not core.is_locked(week, c[0], c[1], at))


def test_employee_requests_a_change_and_gets_the_answer():
    cell = _a_shift_of(8)
    r = core.request_change(WEEK13, 8, cell, "חתונה של אח", now=DEMO)
    assert r["saved"] and r["request"]["status"] == core.PENDING
    assert "ממתינה" in core.request_change(WEEK13, 8, cell, now=DEMO)["error"]     # not twice
    rid = r["request"]["request_id"]
    assert core.unseen_answers(8) == []                                           # no answer yet
    assert core.answer_request(rid, False, "אין מי שיחליף")["saved"]
    alert = core.unseen_answers(8)
    assert [a["status"] for a in alert] == [core.REJECTED] and alert[0]["answer_note"] == "אין מי שיחליף"
    assert "error" in core.answer_request(rid, True)                              # answered already
    core.mark_seen(rid)
    assert core.unseen_answers(8) == []


def test_request_only_for_your_own_shift_and_until_two_days_before():
    cell = _a_shift_of(8)
    other = next(c for c, x in core.published(WEEK13).items() if x != 8)
    assert "לא שלך" in core.request_change(WEEK13, 8, other, now=DEMO)["error"]
    late = core.shift_start(WEEK13, *cell[:2]) - dt.timedelta(hours=47)
    assert "פחות מיומיים" in core.request_change(WEEK13, 8, cell, now=late)["error"]


def test_approving_a_request_replans_and_publishes():
    req = [r for r in core.change_requests() if r["status"] == core.PENDING]
    assert req, "data/generate.py writes one pending request (Noa)"
    r = req[0]
    name = core.employee_by_id()[int(r["employee_id"])]["name"]
    draft = tools.solve_schedule(week=r["week"], unavailable=[{"employee": name, "day": r["day"], "shift": r["shift"]}])
    assert draft["status"] == "ok"
    assert tools.publish_schedule(draft["draft_id"])["published"]
    assert core.published(WEEK13)[(r["day"], r["shift"], r["post"])] != int(r["employee_id"])
    assert core.answer_request(r["request_id"], True)["saved"]
    assert core.unseen_answers(int(r["employee_id"]))[0]["status"] == core.APPROVED


def test_history_weeks_are_the_past_published_ones():
    weeks = core.past_weeks(dt.datetime(2026, 12, 10, 20))
    assert weeks[0] == dt.date(2026, 12, 6) and weeks == sorted(weeks, reverse=True)
    assert dt.date(2026, 12, 13) not in weeks                  # published, but still ahead
    assert len(weeks) == 12 and all(core.published(w) for w in weeks)


def test_warnings_read_right_for_any_employee_and_any_number(good):
    student = next(e for e in core.employees() if e["employment"] == "student")
    cell = next(c for c, e in good.items() if c[0] == "sat" and e != student["employee_id"])
    texts = [w["text"] for w in core.validate(PLANNING, {cell: student["employee_id"]}, set())["warnings"]
             if w["employee_id"] == student["employee_id"]]
    assert texts == [f"{student['name']}: משמרת אחת במקום 2",
                     f"{student['name']}: משמרת אחת בסוף השבוע, לא לפי התורנות"]
    assert core.shifts_text(3) == "3 משמרות"
