"""The four agent tools. Each is deterministic, returns a JSON-serializable dict, and on a
problem returns {"error": ...} instead of raising (CLAUDE.md).

- get_week          read: employees, X's, targets, the published schedule, fairness history
- solve_schedule    compute: run the solver with availability changes, validate, return a draft
- validate_schedule compute: apply manual swaps to a draft and check every rule
- publish_schedule  write: save a draft as the week's schedule (only after the manager confirms)

Drafts live in memory under a draft_id, so a follow-up question ("and Avi can't on
Thursday either") continues from the last draft instead of starting over.
"""

from __future__ import annotations

import datetime as dt
import itertools
import uuid

import core
import solver
import storage

HISTORY_WEEKS = 13   # three months
TIMEOUT_TEXT = ("הבדיקה לא הושלמה: נגמר זמן החישוב לפני שנמצאה תשובה. זה לא אומר שאין סידור אפשרי. "
                "כדאי לנסות שוב.")
MAX_DRAFTS = 200     # drafts live in process memory; the oldest are dropped
_DRAFTS: dict[str, dict] = {}
_ids = itertools.count(1)


# ---------- helpers ----------

def _week(value) -> tuple[dt.date | None, dict | None]:
    try:
        return core.parse_week(value), None
    except (ValueError, TypeError):
        return None, {"error": f"תאריך שבוע לא תקין: {value}. יש לתת תאריך YYYY-MM-DD או next"}


def _label(d: str, s: str, p: str | None = None) -> str:
    return f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" + (f" ({core.POST_HE[p]})" if p else "")


def _rows(assign: dict, week: dt.date) -> list[dict]:
    staff = core.employee_by_id()
    return [{"day": d, "date": core.day_date(week, d).isoformat(), "shift": s, "post": p,
             "employee_id": assign[(d, s, p)], "name": staff[assign[(d, s, p)]]["name"]}
            for d, s, p in core.CELLS if (d, s, p) in assign]


def _summary(assign: dict, week: dt.date) -> list[dict]:
    out = []
    for e in core.employees():
        mine = [(d, s) for (d, s, _p), x in assign.items() if x == e["employee_id"]]
        out.append({"employee_id": e["employee_id"], "name": e["name"], "shifts": len(mine),
                    "target": core.target(e, week), "nights": sum(s == "night" for _d, s in mine),
                    "weekend_shifts": sum(core.is_weekend(d) for d, _s in mine)})
    return out


def changes(before: dict, after: dict) -> list[dict]:
    """The cells whose employee differs between two schedules, with a Hebrew line for each."""
    if not before:
        return []
    staff = core.employee_by_id()
    name = lambda e: staff[e]["name"] if e in staff else None  # noqa: E731
    return [{"day": d, "shift": s, "post": p, "before": name(before.get((d, s, p))),
             "after": name(after.get((d, s, p))),
             "text": f"{_label(d, s, p)}: {name(before.get((d, s, p))) or '-'} ← {name(after.get((d, s, p))) or '-'}"}
            for d, s, p in core.CELLS if before.get((d, s, p)) != after.get((d, s, p))]


def history(week: dt.date) -> dict[int, dict]:
    """Per employee over the weeks before `week`: shifts, nights and weekend shifts."""
    start = week - dt.timedelta(weeks=HISTORY_WEEKS)
    out = {e["employee_id"]: {"shifts": 0, "nights": 0, "weekend_shifts": 0} for e in core.employees()}
    for r in core.read_csv("schedules.csv"):
        d = dt.date.fromisoformat(r["date"])
        e = int(r["employee_id"])
        if start <= d < week and e in out:
            out[e]["shifts"] += 1
            out[e]["nights"] += r["shift"] == "night"
            out[e]["weekend_shifts"] += core.DAYS[(d.weekday() + 1) % 7] in core.WEEKEND_DAYS
    return out


def _marks(items, x_set: set, add: bool) -> tuple[list[str], dict | None]:
    """Apply availability changes [{employee, day, shift?}] to x_set. No shift = the whole day."""
    done = []
    for item in items or []:
        if not isinstance(item, dict):
            return done, {"error": "כל שינוי זמינות צריך להיות אובייקט עם employee, day ו-shift"}
        emp, err = core.find_employee(item.get("employee", ""))
        if err:
            return done, err
        day, shift = item.get("day"), item.get("shift")
        if day not in core.DAYS:
            return done, {"error": f"יום לא תקין: {day}. אחד מ-{', '.join(core.DAYS)}"}
        if shift not in (None, "", *core.SHIFTS):
            return done, {"error": f"משמרת לא תקינה: {shift}. אחת מ-{', '.join(core.SHIFTS)}"}
        for s in ([shift] if shift else core.SHIFTS):
            key = (emp["employee_id"], day, s)
            (x_set.add if add else x_set.discard)(key)
            done.append(f"{emp['name']}: {'נוסף X' if add else 'הוסר X'} ב{_label(day, s)}")
    return done, None


def _draft(week: dt.date, assign: dict, x_set: set, notes: list[str], base: dict,
           pins: dict | None = None, blocked: set | None = None) -> str:
    draft_id = f"D{next(_ids)}"
    while len(_DRAFTS) >= MAX_DRAFTS:
        _DRAFTS.pop(next(iter(_DRAFTS)))
    _DRAFTS[draft_id] = {"week": week, "assign": dict(assign), "x_set": set(x_set), "notes": list(notes),
                         "published_before": base, "x_file_before": core.unavailable(week),
                         "pins": dict(pins or {}), "blocked": set(blocked or ()),
                         "op_id": str(uuid.uuid4())}   # publishing twice with it saves once
    return draft_id


def draft(draft_id: str) -> dict | None:
    """A draft by id (the UI uses it to show and approve a schedule)."""
    return _DRAFTS.get(draft_id)


# ---------- tool 1: read ----------

def get_week(week: str = "next", employee: str | None = None) -> dict:
    """Employees, targets and X's of a week, its published schedule if any, and the history."""
    w, err = _week(week)
    if err:
        return err
    emp = None
    if employee:
        emp, err = core.find_employee(employee)
        if err:
            return err
    x_set = core.unavailable(w)
    hist = history(w)
    pub = core.published(w)
    people = []
    for e in core.employees():
        if emp and e["employee_id"] != emp["employee_id"]:
            continue
        x = [{"day": d, "shift": s} for (i, d, s) in sorted(x_set, key=lambda k: core.SLOT_INDEX[k[1:]])
             if i == e["employee_id"]]
        people.append({**e, "target": core.target(e, w), "x_marks": x, "x_count": len(x),
                       f"last_{HISTORY_WEEKS}_weeks": hist[e["employee_id"]]})
    rows = _rows(pub, w)
    if emp:
        rows = [r for r in rows if r["employee_id"] == emp["employee_id"]]
    return {"week_start": w.isoformat(), "week_end": (w + dt.timedelta(days=6)).isoformat(),
            "weekend_group_on_duty": core.weekend_group(w), "employees": people,
            "published": bool(pub), "schedule": rows,
            "summary": _summary(pub, w) if pub and not emp else None}


# ---------- tool 2: solve ----------

def solve_schedule(week: str = "next", unavailable: list | None = None, available: list | None = None,
                   draft_id: str | None = None, keep_published: bool = True) -> dict:
    """Build the week's schedule with the solver. `unavailable` / `available` change the X's
    (e.g. "Dana can't on Tuesday"); `draft_id` continues from an earlier draft. When the week
    is already published and keep_published is true, the new schedule changes as little as
    possible. Every schedule returned has passed validation."""
    base_draft = _DRAFTS.get(draft_id) if draft_id else None
    if draft_id and base_draft is None:
        return {"error": f"לא נמצא טיוטה {draft_id}. יש להריץ solve_schedule בלי draft_id"}
    if base_draft:
        w, x_set, notes = base_draft["week"], set(base_draft["x_set"]), list(base_draft["notes"])
    else:
        w, err = _week(week)
        if err:
            return err
        x_set, notes = core.unavailable(w), []
    added, err = _marks(unavailable, x_set, add=True)
    if err:
        return err
    removed, err = _marks(available, x_set, add=False)
    if err:
        return err
    notes += added + removed

    pub = core.published(w)
    base = base_draft["assign"] if base_draft else (pub if keep_published else {})
    pins = base_draft["pins"] if base_draft else {}
    blocked = base_draft["blocked"] if base_draft else set()
    pins = {c: e for c, e in pins.items() if (e, *c[:2]) not in x_set}   # a new X beats an old move
    frozen = core.locked_cells(w, pub or base or {})   # less than 2 days away: stays as it is
    hit = next(((c, e) for c, e in frozen.items() if (e, *c[:2]) in x_set), None)
    if hit:
        (c, e) = hit
        return _locked_error(c, core.employee_by_id()[e]["name"])
    result = solver.solve(w, x_set, base=base or None, pins={**pins, **frozen}, blocked=blocked)
    if result["status"] == "timeout":
        return {"error": TIMEOUT_TEXT, "timeout": True}
    if result["status"] != "ok":
        return _infeasible(w, x_set, notes)

    check = core.validate(w, result["assign"], x_set)
    if not check["valid"]:   # never show a schedule that breaks a rule
        return {"error": "הפותר החזיר סידור שלא עבר בדיקה", "violations": check["violations"]}
    new_id = _draft(w, result["assign"], x_set, notes, pub, pins, blocked)
    vs_draft = changes(base_draft["assign"], result["assign"]) if base_draft else None
    moved = vs_draft if base_draft else changes(pub, result["assign"]) if pub else None
    out = {"status": "ok", "draft_id": new_id, "week_start": w.isoformat(),
           "weekend_group_on_duty": core.weekend_group(w), "changes_applied": notes,
           "schedule": _rows(result["assign"], w), "summary": _summary(result["assign"], w),
           "changes_vs_published": changes(pub, result["assign"]), "changes_vs_draft": vs_draft,
           "validation": check}
    if moved is not None:   # re-planning: say plainly how many shifts moved, also when none did
        out["shifts_moved"] = len(moved)
        if not moved:
            out["note"] = ("הסידור לא השתנה: השינויים בזמינות לא נגעו במשמרות שכבר היו משובצות "
                           "(העובד לא היה משובץ שם).")
    return out


def _infeasible(w: dt.date, x_set: set, notes: list[str]) -> dict:
    """Why the week cannot be staffed, and whom to ask to give up an X.

    The solver finds the fewest X's to give up. When several people marked the same shift, any
    of them may do; every one who would really fix the week is listed (checked by solving), the
    one with the most X's that week first, so the answer does not depend on the solver's tie-break."""
    diag = solver.diagnose(w, x_set)
    staff = core.employee_by_id()
    x_count = {e: sum(1 for (i, _d, _s) in x_set if i == e) for e in staff}
    release = set(diag["release"])
    suggestions = []
    for e, d, s in diag["release"]:
        holders = sorted((o for (o, d2, s2) in x_set if (d2, s2) == (d, s)), key=lambda o: (-x_count[o], o))
        others = release - {(e, d, s)}
        works = [o for o in holders
                 if o == e or solver.solve(w, x_set - others - {(o, d, s)})["status"] == "ok"]
        names = [staff[o]["name"] for o in works]
        suggestions.append({"employee": names[0], "alternatives": names[1:], "day": d, "shift": s,
                            "text": f"לבקש מ{names[0]} לוותר על ה-X ב{_label(d, s)}"
                                    + (f" (גם {len(names) - 1} אחרים שסימנו X שם יכולים)" if names[1:] else "")})
    return {"status": "infeasible", "week_start": w.isoformat(), "changes_applied": notes,
            "bottlenecks": [{"day": b["day"], "shift": b["shift"], "missing": b["missing"],
                             "available": [staff[e]["name"] for e in b["available"]],
                             "text": f"{_label(b['day'], b['shift'])}: "
                                     + (f"פנוי רק עובד אחד ({staff[b['available'][0]]['name']})"
                                        if len(b["available"]) == 1 else "אין אף עובד פנוי")}
                            for b in diag["bottlenecks"]],
            "suggestions": suggestions,
            "message": "אין סידור שעומד בכל הכללים עם ה-X'ים הנוכחיים."}


def _locked_error(cell: tuple, name: str | None = None) -> dict:
    who = f" ({name})" if name else ""
    return {"error": f"{_label(*cell)}{who} מתחילה בעוד פחות מיומיים, ומשמרת כזו כבר לא משנים בסידור "
                     f"(נעול עד {core.lock_text()}). שינוי כזה סוגרים ישירות מול העובדים.",
            "locked": True}


# ---------- the manager's own move (UI) ----------

def move_shift(draft_id: str, employee_id: int, from_cell: tuple[str, str, str],
               to_cell: tuple[str, str, str]) -> dict:
    """The manager moves an employee by hand, e.g. Dana from Tuesday evening to Monday night.
    The move is kept as it is, and the solver re-plans the rest of the week around it with as few
    other changes as possible and every rule kept. Earlier moves in this draft stay in place.
    Returns a new draft, or an error that says why the move cannot be made."""
    d0 = _DRAFTS.get(draft_id)
    if d0 is None:
        return {"error": f"לא נמצאה טיוטה {draft_id}"}
    staff = core.employee_by_id()
    if employee_id not in staff:
        return {"error": f"אין עובד עם מספר {employee_id}"}
    if from_cell not in core.CELLS or to_cell not in core.CELLS:
        return {"error": "משמרת לא תקינה"}
    w, assign, x_set = d0["week"], d0["assign"], d0["x_set"]
    name = staff[employee_id]["name"]
    if assign.get(from_cell) != employee_id:
        return {"error": f"{name} לא משובץ ב{_label(*from_cell)}"}
    if from_cell == to_cell:
        return {"error": "זו אותה משמרת"}
    for c in (from_cell, to_cell):
        if core.is_locked(w, c[0], c[1]):
            return _locked_error(c)
    already = next((c for c, e in assign.items() if e == employee_id and c[:2] == to_cell[:2]), None)
    if already and already != from_cell:
        return {"error": f"{name} כבר משובץ ב{_label(*already)}"}
    if (employee_id, *to_cell[:2]) in x_set:
        return {"error": f"ל{name} יש X ב{_label(*to_cell[:2])}. אפשר להוריד את ה-X בצ'אט ואז להזיז."}
    pins = {c: e for c, e in d0["pins"].items() if c not in (from_cell, to_cell)}
    pins[to_cell] = employee_id
    blocked = {b for b in d0["blocked"] if b != (employee_id, *to_cell[:2])}
    if from_cell[:2] != to_cell[:2]:          # same shift, other post: no need to block the shift
        blocked.add((employee_id, *from_cell[:2]))
    result = solver.solve(w, x_set, base=assign, pins=pins, blocked=blocked)
    if result["status"] == "timeout":
        return {"error": TIMEOUT_TEXT, "timeout": True}
    if result["status"] != "ok":
        return {"error": f"אי אפשר להזיז את {name} ל{_label(*to_cell)} בלי לשבור כלל "
                         "(מנוחה של 8 שעות, X'ים, או מכסת משמרות). המהלכים הקודמים נשארו."}
    check = core.validate(w, result["assign"], x_set)
    if not check["valid"]:
        return {"error": "הפותר החזיר סידור שלא עבר בדיקה", "violations": check["violations"]}
    note = f"הזזה ידנית: {name} מ{_label(*from_cell)} ל{_label(*to_cell)}"
    new_id = _draft(w, result["assign"], x_set, d0["notes"] + [note], d0["published_before"], pins, blocked)
    moved = changes(assign, result["assign"])
    return {"status": "ok", "draft_id": new_id, "changes_vs_draft": moved, "shifts_moved": len(moved),
            "note": note, "validation": check}


# ---------- who could step in (UI) ----------

def backups(week: dt.date, assign: dict, x_set: set, now: dt.datetime | None = None) -> dict[tuple, list[int]]:
    """For every shift that has not started: who could take it over if the person on it cannot come,
    with no other change to the week. {(day, shift, post): [employee_id]}, fewest shifts first.
    "Could" is core.validate: the replacement adds no violation the week did not have already."""
    when = now or core.current_time()
    broken = lambda a: {v["text"] for v in core.validate(week, a, x_set)["violations"]}  # noqa: E731
    before, n = broken(assign), core.counts(assign)
    ids = sorted(core.employee_by_id(), key=lambda e: (n.get(e, 0), e))
    out = {}
    for c in assign:
        if core.shift_start(week, c[0], c[1]) <= when:
            continue
        busy = {assign.get((*c[:2], p)) for p in core.POSTS}
        out[c] = [o for o in ids if o not in busy and (o, *c[:2]) not in x_set
                  and broken({**assign, c: o}) <= before]
    return out


# ---------- tool 3: validate ----------

def validate_schedule(week: str = "next", draft_id: str | None = None, swaps: list | None = None) -> dict:
    """Check a schedule: the draft `draft_id`, or the week's published schedule. `swaps` are manual
    changes [{day, shift, employee_in, employee_out | post}]. A valid result becomes a new draft."""
    if draft_id:
        d0 = _DRAFTS.get(draft_id)
        if d0 is None:
            return {"error": f"לא נמצא טיוטה {draft_id}"}
        w, assign, x_set, notes = d0["week"], dict(d0["assign"]), d0["x_set"], list(d0["notes"])
    else:
        w, err = _week(week)
        if err:
            return err
        assign, x_set, notes = core.published(w), core.unavailable(w), []
        if not assign:
            return {"error": "לשבוע הזה אין סידור מפורסם. קודם בונים טיוטה עם solve_schedule"}
    before = dict(assign)
    for sw in swaps or []:
        if not isinstance(sw, dict) or sw.get("day") not in core.DAYS or sw.get("shift") not in core.SHIFTS:
            return {"error": "כל החלפה צריכה day, shift ו-employee_in"}
        e_in, err = core.find_employee(sw.get("employee_in", ""))
        if err:
            return err
        post = sw.get("post")
        if sw.get("employee_out"):
            e_out, err = core.find_employee(sw["employee_out"])
            if err:
                return err
            post = next((p for p in core.POSTS
                         if assign.get((sw["day"], sw["shift"], p)) == e_out["employee_id"]), None)
            if post is None:
                return {"error": f"{e_out['name']} לא משובץ ב{_label(sw['day'], sw['shift'])}"}
        if post not in core.POSTS:
            return {"error": "יש לציין employee_out (את מי מחליפים) או post"}
        if core.is_locked(w, sw["day"], sw["shift"]) and assign.get((sw["day"], sw["shift"], post)):
            return _locked_error((sw["day"], sw["shift"], post))
        assign[(sw["day"], sw["shift"], post)] = e_in["employee_id"]
        notes.append(f"החלפה ידנית: {e_in['name']} ב{_label(sw['day'], sw['shift'], post)}")
    check = core.validate(w, assign, x_set)
    out = {"week_start": w.isoformat(), **check, "changes": changes(before, assign),
           "summary": _summary(assign, w)}
    if check["valid"] and swaps:
        out["draft_id"] = _draft(w, assign, x_set, notes, core.published(w))
        out["schedule"] = _rows(assign, w)
    return out


# ---------- tool 4: write ----------

def publish_schedule(draft_id: str, note: str = "") -> dict:
    """Save a draft as the week's published schedule, with its availability changes.
    A write action: the agent loop never runs it; the UI does after the manager confirms."""
    return publish_draft(draft_id, note)


def publish_draft(draft_id: str, note: str = "", request_id: str | None = None, answer_note: str = "") -> dict:
    """publish_schedule, and with `request_id` also approve that change request: one save, all or
    nothing. The agent cannot reach `request_id`; only the requests page passes it."""
    d = _DRAFTS.get(draft_id)
    if d is None:
        return {"error": f"לא נמצא טיוטה {draft_id}"}
    w, assign = d["week"], d["assign"]
    check = core.validate(w, assign, d["x_set"])
    if not check["valid"]:
        return {"error": "הטיוטה לא עוברת בדיקה ולא נשמרה", "violations": check["violations"]}
    try:
        r = core.save_week(w, assign, d["x_set"], d["published_before"] or {}, d["x_file_before"], d["op_id"],
                           str(note)[:300], request_id, str(answer_note).strip()[:200])
    except storage.StorageError:
        return {"error": "המאגר לא אישר שהסידור נשמר. הסידור הקודם לא נמחק. כדאי לנסות שוב בעוד דקה: "
                         "ניסיון חוזר לא יפרסם פעמיים.", "retry": True}
    if r["status"] == "locked":   # time passed since the draft was built
        return _locked_error(r["cell"])
    if r["status"] in NOT_SAVED:
        return {"error": NOT_SAVED[r["status"]], "stale": True}
    return {"published": True, "week_start": w.isoformat(), "shifts": len(assign), "note": note[:300],
            "changes_applied": d["notes"]}


NOT_SAVED = {
    "stale_schedule": "הסידור של השבוע הזה השתנה מאז שהטיוטה נבנתה. יש לבנות טיוטה מחדש.",
    "stale_x": "עובדים עדכנו X'ים מאז שהטיוטה נבנתה. יש לבנות טיוטה מחדש כדי לא לדרוס אותם.",
    "rest": "הסידור של שבוע סמוך השתנה, ועכשיו אין 8 שעות מנוחה בין השבועות. יש לבנות טיוטה מחדש.",
    "request_answered": "כבר ענו על הבקשה הזו, ולכן הסידור לא שונה.",
}
