"""The four agent tools: normal use, edge cases, bad input, and the write action."""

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

def _dana_draft():
    r = tools.solve_schedule("next")
    return r["draft_id"], tools.draft(r["draft_id"])["assign"]


def test_move_keeps_the_move_and_every_rule():
    did, assign = _dana_draft()
    src = ("tue", "evening", "patrol")
    assert assign[src] == 1                                   # Dana, from the solver
    r = tools.move_shift(did, 1, src, ("wed", "evening", "control"))
    new = tools.draft(r["draft_id"])
    assert new["assign"][("wed", "evening", "control")] == 1
    assert all(new["assign"][("tue", "evening", p)] != 1 for p in core.POSTS)
    assert r["validation"]["valid"]
    assert core.validate(new["week"], new["assign"], new["x_set"])["valid"]
    assert r["shifts_moved"] == len(tools.changes(assign, new["assign"])) >= 2
    assert new["x_set"] == tools.draft(did)["x_set"]           # a move is not an X


def test_earlier_moves_stay_when_moving_again():
    did, _ = _dana_draft()
    r1 = tools.move_shift(did, 1, ("tue", "evening", "patrol"), ("wed", "evening", "control"))
    a1 = tools.draft(r1["draft_id"])["assign"]
    eid = a1[("thu", "morning", "control")]
    r2 = tools.move_shift(r1["draft_id"], eid, ("thu", "morning", "control"), ("thu", "evening", "patrol"))
    a2 = tools.draft(r2["draft_id"])["assign"]
    assert a2[("thu", "evening", "patrol")] == eid
    assert a2[("wed", "evening", "control")] == 1                    # the first move is still there
    assert all(a2[("tue", "evening", p)] != 1 for p in core.POSTS)


def test_move_refuses_x_and_double_booking():
    did, assign = _dana_draft()
    assert "X" in tools.move_shift(did, 1, ("tue", "evening", "patrol"), ("wed", "night", "control"))["error"]
    assert "כבר משובץ" in tools.move_shift(did, 1, ("tue", "evening", "patrol"), ("mon", "night", "control"))["error"]
    assert "לא משובץ" in tools.move_shift(did, 1, ("wed", "morning", "control"), ("wed", "evening", "control"))["error"]
    assert "error" in tools.move_shift("D999", 1, ("tue", "evening", "patrol"), ("wed", "evening", "control"))


def test_move_frees_the_shift_that_would_break_rest():
    did, assign = _dana_draft()                              # Dana works Monday morning
    assert assign[("mon", "morning", "control")] == 1
    r = tools.move_shift(did, 1, ("tue", "evening", "patrol"), ("sun", "night", "control"))
    assert "error" not in r                                  # Sunday night: the solver frees Monday morning
    assert tools.draft(r["draft_id"])["assign"][("mon", "morning", "control")] != 1
