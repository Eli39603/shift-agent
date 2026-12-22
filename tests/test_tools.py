"""The four agent tools: normal use, edge cases, bad input, and the write action."""

import datetime as dt

import core
import tools


def cell(result, day, shift, post):
    return next(r["name"] for r in result["schedule"] if (r["day"], r["shift"], r["post"]) == (day, shift, post))


def names_on(result, day, shift):
    return {r["name"] for r in result["schedule"] if r["day"] == day and r["shift"] == shift}


# ---------- get_week ----------

def test_get_week_planning():
    r = tools.get_week()
    assert r["week_start"] == "2026-12-20" and r["weekend_group_on_duty"] == "A"
    assert r["published"] is False and len(r["employees"]) == 9
    dana = next(e for e in r["employees"] if e["name"] == "דנה כהן")
    assert dana["target"] == 8 and dana["x_count"] == 2


def test_get_week_published_with_history():
    r = tools.get_week("2026-12-13", employee="נועה")
    assert r["published"] is True
    assert all(row["name"] == "נועה שלום" for row in r["schedule"])
    hist = r["employees"][0]["last_13_weeks"]
    assert hist["shifts"] >= hist["nights"] >= 0


def test_get_week_bad_date():
    assert "error" in tools.get_week("next tuesday")


def test_get_week_ambiguous_name():
    assert tools.get_week(employee="יוסי")["clarify"] is True


# ---------- solve_schedule ----------

def test_solve_plain_week():
    r = tools.solve_schedule()
    assert r["status"] == "ok" and r["validation"]["valid"]
    assert len(r["schedule"]) == 42 and r["draft_id"]


def test_solve_whole_day_unavailable():
    r = tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tue"}])
    assert r["status"] == "ok"
    assert "דנה כהן" not in names_on(r, "tue", "morning") | names_on(r, "tue", "evening") | names_on(r, "tue", "night")
    assert len(r["changes_applied"]) == 3


def test_follow_up_keeps_earlier_changes():
    first = tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tue"}])
    second = tools.solve_schedule(draft_id=first["draft_id"],
                                  unavailable=[{"employee": "אבי", "day": "fri", "shift": "morning"}])
    assert second["status"] == "ok"
    tue = names_on(second, "tue", "morning") | names_on(second, "tue", "evening") | names_on(second, "tue", "night")
    assert "דנה כהן" not in tue and "אבי מזרחי" not in names_on(second, "fri", "morning")
    assert len(second["changes_applied"]) == 4


def test_available_removes_an_x():
    r = tools.solve_schedule(available=[{"employee": "תומר", "day": "sun", "shift": "morning"}])
    assert r["status"] == "ok"
    assert (9, "sun", "morning") not in tools.draft(r["draft_id"])["x_set"]


def test_solve_ambiguous_name_asks():
    r = tools.solve_schedule(unavailable=[{"employee": "יוסי", "day": "tue"}])
    assert r["clarify"] is True and len(r["candidates"]) == 2


def test_solve_bad_day():
    assert "error" in tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tuesday"}])


def test_solve_unknown_draft():
    assert "error" in tools.solve_schedule(draft_id="D999")


def test_infeasible_week_explains():
    r = tools.solve_schedule(week="2026-12-31")
    assert r["status"] == "infeasible" and "schedule" not in r
    assert r["bottlenecks"][0]["day"] == "thu" and r["bottlenecks"][0]["shift"] == "night"
    assert r["bottlenecks"][0]["available"] == ["נועה שלום"]
    assert len(r["suggestions"]) == 1 and r["suggestions"][0]["shift"] == "night"


def test_infeasible_then_release_solves():
    r = tools.solve_schedule(week="2026-12-27")
    who = r["suggestions"][0]["employee"]
    fixed = tools.solve_schedule(week="2026-12-27", available=[{"employee": who, "day": "thu", "shift": "night"}])
    assert fixed["status"] == "ok"
    assert names_on(fixed, "thu", "night") == {"נועה שלום", who}


def test_replan_published_week_changes_little():
    pub = tools.get_week("2026-12-13")
    first = pub["schedule"][0]                      # Sunday morning, control
    r = tools.solve_schedule(week="2026-12-13",
                             unavailable=[{"employee": first["name"], "day": "sun", "shift": "morning"}])
    assert r["status"] == "ok"
    assert 1 <= len(r["changes_vs_published"]) <= 8


# ---------- validate_schedule ----------

def test_validate_needs_a_schedule():
    assert "error" in tools.validate_schedule()       # the planning week is not published yet


def test_valid_swap_becomes_a_draft():
    r = tools.solve_schedule()
    off = next(s["name"] for s in r["summary"] if s["target"] == 2 and s["name"] != "תומר גולן")
    # find a weekday evening where `off` is free and not next to their own shifts: let validate decide
    out = tools.validate_schedule(draft_id=r["draft_id"],
                                  swaps=[{"day": "sun", "shift": "night", "employee_in": off, "post": "control"}])
    assert "valid" in out
    if out["valid"]:
        assert out["draft_id"] != r["draft_id"]


def test_swap_into_x_is_a_violation():
    r = tools.solve_schedule()
    out = tools.validate_schedule(draft_id=r["draft_id"],
                                  swaps=[{"day": "tue", "shift": "morning", "employee_in": "מיכל", "post": "patrol"}])
    assert out["valid"] is False and "draft_id" not in out
    assert any(v["rule"] == "unavailable" for v in out["violations"])


def test_swap_employee_out_not_on_shift():
    r = tools.solve_schedule()
    on = {row["name"] for row in r["schedule"] if row["day"] == "mon" and row["shift"] == "morning"}
    away = next(e["name"] for e in core.employees() if e["name"] not in on)
    out = tools.validate_schedule(draft_id=r["draft_id"], swaps=[
        {"day": "mon", "shift": "morning", "employee_in": "דנה", "employee_out": away}])
    assert "error" in out


# ---------- publish_schedule ----------

def test_publish_writes_schedule_and_x(data_copy):
    r = tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tue"}])
    out = tools.publish_schedule(r["draft_id"], "שבוע רגיל")
    assert out["published"] is True and out["shifts"] == 42
    week = core.parse_week("next")
    assert len(core.published(week)) == 42
    assert (1, "tue", "night") in core.unavailable(week)


def test_publish_twice_replaces_the_week():
    r = tools.solve_schedule()
    tools.publish_schedule(r["draft_id"])
    tools.publish_schedule(r["draft_id"])
    assert len(core.published(core.parse_week("next"))) == 42


def test_publish_unknown_draft():
    assert "error" in tools.publish_schedule("D404")


def test_no_change_is_reported_plainly():
    """Marking X where the person was not scheduled moves nothing, and the result says so
    (a model once invented a replacement here)."""
    first = tools.solve_schedule()
    off = next((d, s) for d, s in core.SLOTS
               if all(not (r["employee_id"] == 2 and r["day"] == d and r["shift"] == s) for r in first["schedule"]))
    r = tools.solve_schedule(draft_id=first["draft_id"],
                             unavailable=[{"employee": "יוסי לוי", "day": off[0], "shift": off[1]}])
    assert r["shifts_moved"] == 0 and "note" in r


def test_infeasible_lists_every_person_who_could_fix_it():
    """Several people marked New Year's Eve; each one alone would fix the week. All of them are
    listed, in a fixed order, so the advice does not depend on the solver's tie-break."""
    r = tools.solve_schedule(week="2026-12-27")
    s = r["suggestions"][0]
    names = [s["employee"], *s["alternatives"]]
    assert len(names) > 1 and len(set(names)) == len(names)
    assert tools.solve_schedule(week="2026-12-27")["suggestions"] == r["suggestions"]
    for name in names:   # each suggestion really works
        give_up = [{"employee": name, "day": s["day"], "shift": s["shift"]}]
        fixed = tools.solve_schedule(week="2026-12-27", available=give_up)
        assert fixed["status"] == "ok", name


def test_publish_refuses_a_stale_draft():
    """Two drafts of the same week: after one is published, the other was built on an older
    schedule and must not overwrite it silently."""
    a = tools.solve_schedule()
    b = tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tue"}])
    assert tools.publish_schedule(a["draft_id"])["published"]
    assert "error" in tools.publish_schedule(b["draft_id"])


def test_draft_store_is_bounded(monkeypatch):
    monkeypatch.setattr(tools, "MAX_DRAFTS", 3)
    ids = [tools.solve_schedule()["draft_id"] for _ in range(5)]
    assert len(tools._DRAFTS) == 3 and tools.draft(ids[0]) is None and tools.draft(ids[-1])


def test_publish_refuses_when_employees_changed_x_meanwhile():
    """An employee sends X's from the app after the draft was built: publishing would overwrite
    them, so it is refused and the manager rebuilds."""
    d = tools.solve_schedule()
    core.save_x_marks(core.parse_week("next"), 8, {("sat", "night")})
    assert "X" in tools.publish_schedule(d["draft_id"])["error"]


# ---------- the manager's own move ----------
# The solver may pick a different (equally good) schedule on another machine, so these tests read
# Dana's shifts from the draft instead of assuming them.

DANA = 1


def _draft_and_dana():
    did = tools.solve_schedule("next")["draft_id"]
    d = tools.draft(did)
    mine = sorted((c for c, e in d["assign"].items() if e == DANA), key=lambda c: core.SLOT_INDEX[c[:2]])
    return did, d, mine


def _free_cells(d):
    """Cells in shifts Dana neither works nor marked X, in time order."""
    busy = {c[:2] for c, e in d["assign"].items() if e == DANA} | {(x[1], x[2]) for x in d["x_set"] if x[0] == DANA}
    return [c for c in core.CELLS if c[:2] not in busy]


def _first_move(did, d, mine):
    for src in mine:
        for tgt in _free_cells(d):
            r = tools.move_shift(did, DANA, src, tgt)
            if r.get("draft_id"):
                return src, tgt, r
    raise AssertionError("no valid move found")


def test_move_keeps_the_move_and_every_rule():
    did, d, mine = _draft_and_dana()
    src, tgt, r = _first_move(did, d, mine)
    new = tools.draft(r["draft_id"])
    assert new["assign"][tgt] == DANA
    assert all(new["assign"][(*src[:2], p)] != DANA for p in core.POSTS)
    assert r["validation"]["valid"] and core.validate(new["week"], new["assign"], new["x_set"])["valid"]
    assert r["shifts_moved"] == len(tools.changes(d["assign"], new["assign"])) >= 2
    assert new["x_set"] == d["x_set"]                          # a move is not an X


def test_earlier_moves_stay_when_moving_again():
    did, d, mine = _draft_and_dana()
    src, tgt, r1 = _first_move(did, d, mine)
    d1 = tools.draft(r1["draft_id"])
    other = next(e for c, e in d1["assign"].items() if e != DANA)
    their = [c for c, e in d1["assign"].items() if e == other]
    for c in their:
        for t in core.CELLS:
            r2 = tools.move_shift(r1["draft_id"], other, c, t)
            if r2.get("draft_id"):
                a2 = tools.draft(r2["draft_id"])["assign"]
                assert a2[t] == other
                assert a2[tgt] == DANA                         # the first move is still there
                assert all(a2[(*src[:2], p)] != DANA for p in core.POSTS)
                return
    raise AssertionError("no second move found")


def test_move_refuses_x_double_booking_and_wrong_source():
    did, d, mine = _draft_and_dana()
    x_day, x_shift = next((x[1], x[2]) for x in sorted(d["x_set"]) if x[0] == DANA)
    assert "X" in tools.move_shift(did, DANA, mine[0], (x_day, x_shift, "control"))["error"]
    other_post = {"control": "patrol", "patrol": "control"}
    assert "כבר משובץ" in tools.move_shift(did, DANA, mine[0], (*mine[1][:2], other_post[mine[1][2]]))["error"]
    not_hers = next(c for c in core.CELLS if d["assign"][c] != DANA)
    assert "לא משובץ" in tools.move_shift(did, DANA, not_hers, _free_cells(d)[0])["error"]
    assert "error" in tools.move_shift("D999", DANA, mine[0], _free_cells(d)[0])


def test_move_next_to_another_shift_frees_it_for_rest():
    """Moving Dana into the shift right before one she works: the solver must take her off that
    later shift (8 hours rest), or refuse; it never returns a schedule that breaks the rule."""
    did, d, mine = _draft_and_dana()
    tried = 0
    for later in mine:
        i = core.SLOT_INDEX[later[:2]]
        if i == 0:
            continue
        before = core.SLOTS[i - 1]
        tgt = (*before, "control")
        if tgt not in _free_cells(d):
            continue
        src = next(c for c in mine if c != later)
        r = tools.move_shift(did, DANA, src, tgt)
        tried += 1
        if r.get("draft_id"):
            a = tools.draft(r["draft_id"])["assign"]
            assert a[tgt] == DANA and all(a[(*later[:2], p)] != DANA for p in core.POSTS)
        else:
            assert "error" in r
    assert tried


# ---------- a shift can be changed until 2 days before it starts ----------

WEEK13 = dt.date(2026, 12, 13)


def test_lock_is_48_hours_before_the_shift(monkeypatch):
    monkeypatch.setenv("DEMO_NOW", "2026-12-14T08:00")            # Monday 08:00
    assert core.is_locked(WEEK13, "tue", "morning")                # Tuesday 06:00: 22 hours away
    assert core.is_locked(WEEK13, "wed", "morning")                # Wednesday 06:00: 46 hours away
    assert not core.is_locked(WEEK13, "wed", "evening")            # Wednesday 14:00: 54 hours away
    assert core.is_locked(WEEK13, "sun", "morning")                # already over
    monkeypatch.delenv("DEMO_NOW")
    assert not core.locked_cells(WEEK13, core.published(WEEK13))   # the demo clock: Thursday 10.12


def test_replan_keeps_locked_shifts_and_refuses_an_x_in_them(monkeypatch):
    monkeypatch.setenv("DEMO_NOW", "2026-12-14T08:00")
    pub = core.published(WEEK13)
    tue = next(e for c, e in pub.items() if c == ("tue", "morning", "control"))
    name = core.employee_by_id()[tue]["name"]
    r = tools.solve_schedule(week="2026-12-13", unavailable=[{"employee": name, "day": "tue", "shift": "morning"}])
    assert r.get("locked") and "פחות מיומיים" in r["error"]
    thu = pub[("thu", "evening", "control")]
    r = tools.solve_schedule(week="2026-12-13", unavailable=[
        {"employee": core.employee_by_id()[thu]["name"], "day": "thu", "shift": "evening"}])
    assert r["status"] == "ok"
    new = tools.draft(r["draft_id"])["assign"]
    assert all(new[c] == e for c, e in core.locked_cells(WEEK13, pub).items())   # nothing locked moved


def test_move_and_swap_refuse_locked_shifts(monkeypatch):
    did = tools.solve_schedule("next")["draft_id"]
    d = tools.draft(did)
    src = next(c for c, e in d["assign"].items() if e == DANA)
    monkeypatch.setenv("DEMO_NOW", "2026-12-19T12:00")            # Saturday: Sunday 20.12 is close
    assert core.is_locked(d["week"], "sun", "morning")
    sun = ("sun", "morning", "control")
    if src[:2] != sun[:2]:
        assert tools.move_shift(did, DANA, src, sun).get("locked")
    other = next(e for e in core.employee_by_id() if e != d["assign"][sun])
    r = tools.validate_schedule(draft_id=did, swaps=[{"day": "sun", "shift": "morning", "post": "control",
                                                      "employee_in": core.employee_by_id()[other]["name"]}])
    assert r.get("locked")


def test_publish_refused_when_a_changed_shift_became_locked(monkeypatch):
    pub = core.published(WEEK13)
    thu = pub[("thu", "evening", "control")]
    r = tools.solve_schedule(week="2026-12-13", unavailable=[
        {"employee": core.employee_by_id()[thu]["name"], "day": "thu", "shift": "evening"}])
    assert r["status"] == "ok"
    monkeypatch.setenv("DEMO_NOW", "2026-12-16T08:00")            # now Thursday evening is 2 days away
    out = tools.publish_schedule(r["draft_id"])
    assert out.get("locked") and core.published(WEEK13) == pub


def test_running_out_of_time_is_not_reported_as_infeasible(monkeypatch):
    monkeypatch.setattr(tools.solver, "TIME_LIMIT", 0.0)
    r = tools.solve_schedule()
    assert r.get("timeout") and "לא הושלמה" in r["error"] and r.get("status") != "infeasible"


def test_saturday_night_rest_against_the_next_week():
    """The next week is already published: whoever opens it on Sunday morning cannot work this
    Saturday night."""
    week = core.parse_week("next") - dt.timedelta(weeks=2)
    early = core.works_first_morning_after(week)
    assert early
    r = core.validate(week, {**core.published(week), ("sat", "night", "control"): min(early)})
    assert any(v["rule"] == "rest" and v["day"] == "sat" for v in r["violations"])
    fresh = tools.solver.solve(week, core.unavailable(week))
    assert fresh["status"] == "ok"
    assert not early & {fresh["assign"][("sat", "night", p)] for p in core.POSTS}
