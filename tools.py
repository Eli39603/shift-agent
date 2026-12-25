"""The four agent tools. Each is deterministic, returns a JSON-serializable dict, and on a
problem returns {"error": ...} instead of raising (CLAUDE.md).

- get_week          read: employees, X's, targets, the schedule (published, or the draft on the screen),
                    who could step in for whom, three months of history
- solve_schedule    compute: run the solver with availability changes and with the shifts the manager
                    wants someone on, validate, return a draft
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


def _bad_slot(day, shift=None, post=None) -> dict | None:
    """An error when the day, the shift or the post is not one of ours; None when they are fine."""
    if day not in core.DAYS:
        return {"error": f"יום לא תקין: {day}. אחד מ-{', '.join(core.DAYS)}"}
    if shift not in (None, "", *core.SHIFTS):
        return {"error": f"משמרת לא תקינה: {shift}. אחת מ-{', '.join(core.SHIFTS)}"}
    if post not in (None, "", *core.POSTS):
        return {"error": f"עמדה לא תקינה: {post}. אחת מ-{', '.join(core.POSTS)}"}
    return None


def _started(week: dt.date) -> bool:
    return core.shift_start(week, "sun", "morning") <= core.current_time()


def _too_late(week: dt.date) -> dict:
    return {"error": f"השבוע של {week:%d.%m.%Y} כבר התחיל או עבר, ולכן אי אפשר לבנות לו סידור חדש."}


def _base(week, draft_id) -> tuple[dt.date | None, dict | None, dict | None]:
    """(week, draft to continue from or None, error). A date in another week wins over the draft."""
    d = _DRAFTS.get(draft_id) if draft_id else None
    if draft_id and d is None:
        return None, None, _no_draft(draft_id)
    if d and week in (None, "", "next"):
        return d["week"], d, None
    w, err = _week(week)
    return w, d if d and d["week"] == w else None, err


def _no_draft(draft_id) -> dict:
    return {"error": f"לא נמצאה טיוטה {draft_id}. צריך לבנות סידור מחדש."}


def changes(before: dict, after: dict) -> list[dict]:
    """The cells whose employee differs between two schedules, with a Hebrew line for each."""
    if not before:
        return []
    staff = core.employee_by_id()
    name = lambda e: staff[e]["name"] if e in staff else None  # noqa: E731
    return [{"day": d, "shift": s, "post": p, "before": name(before.get((d, s, p))),
             "after": name(after.get((d, s, p))),
             "text": f"{_label(d, s, p)}: {name(after.get((d, s, p))) or 'אף אחד'} "
                     f"במקום {name(before.get((d, s, p))) or 'אף אחד'}"}
            for d, s, p in core.CELLS if before.get((d, s, p)) != after.get((d, s, p))]


def who_moves(moves: list[dict]) -> list[dict]:
    """The same changes per person: which shifts they were taken off and which they were put on."""
    out: dict[str, dict] = {}
    for key, side in (("taken_off", "before"), ("put_on", "after")):
        for c in moves:
            if c[side]:
                out.setdefault(c[side], {"taken_off": [], "put_on": []})[key].append(_label(c["day"], c["shift"]))
    for m in out.values():          # the same shift in both: only the post changed
        same = [x for x in m["taken_off"] if x in m["put_on"]]
        if same:
            m.update(taken_off=[x for x in m["taken_off"] if x not in same],
                     put_on=[x for x in m["put_on"] if x not in same], other_post_on=same)
    return [{"name": name, **m} for name, m in out.items()]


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


def _extremes(hist: dict[int, dict]) -> dict:
    """Who has the most and who has the fewest, worked out here and not by the model. A tie lists everyone."""
    staff, out = core.employee_by_id(), {"most": {}, "fewest": {}}
    for field in ("shifts", "nights", "weekend_shifts"):
        for label, pick in (("most", max), ("fewest", min)):
            value = pick(h[field] for h in hist.values())
            out[label][field] = {"value": value, "employees": [staff[e]["name"] for e, h in hist.items()
                                                               if h[field] == value]}
    return out


def _marks(items, x_set: set, add: bool, week: dt.date) -> tuple[list[str], dict | None]:
    """Apply availability changes [{employee, day, shift?}] to x_set. No shift = the whole day.
    A shift that already started is over: a new X does not touch it."""
    done = []
    for item in items or []:
        if not isinstance(item, dict):
            return done, {"error": "כל שינוי זמינות צריך להיות אובייקט עם employee, day ו-shift"}
        emp, err = core.find_employee(item.get("employee", ""))
        if err:
            return done, err
        day, shift = item.get("day"), item.get("shift")
        if bad := _bad_slot(day, shift):
            return done, bad
        ahead = [s for s in ([shift] if shift else core.SHIFTS)
                 if not add or core.shift_start(week, day, s) > core.current_time()]
        if not ahead:
            return done, {"error": f"{_label(day, shift) if shift else core.DAY_HE[day]} "
                                   f"{core.day_date(week, day):%d.%m} כבר התחיל או עבר, ולכן אין מה לשנות בו."}
        for s in ahead:
            key = (emp["employee_id"], day, s)
            what = ("כבר היה X" if key in x_set else "נוסף X") if add else "הוסר X" if key in x_set else "לא היה X"
            (x_set.add if add else x_set.discard)(key)
            done.append(f"{emp['name']}: {what} ב{_label(day, s)}")
    return done, None


def _placements(items, week: dt.date, x_set: set, current: dict) -> tuple[list[dict], dict | None]:
    """Read the manager's requests to put someone on a shift: [{employee, day, shift?, post?, from_day?,
    from_shift?}]. `current` is the schedule as it stands. Returns (requests, None) or ([], error)."""
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            return [], {"error": "כל שיבוץ צריך להיות אובייקט עם employee, day ו-shift"}
        emp, err = core.find_employee(item.get("employee", ""))
        if err:
            return [], err
        e, name = emp["employee_id"], emp["name"]
        day, shift, post = item.get("day"), item.get("shift") or None, item.get("post") or None
        if bad := _bad_slot(day, shift, post):
            return [], bad
        where = _label(day, shift, post) if shift else core.DAY_HE[day]
        there = [c for c, x in current.items() if x == e and c[0] == day and shift in (None, c[1])
                 and post in (None, c[2])]
        leaves, source = set(), set()        # the shifts they leave; what stays closed to them after that
        if item.get("from_day") or item.get("from_shift"):
            f_day, f_shift = item.get("from_day") or day, item.get("from_shift") or None
            if bad := _bad_slot(f_day, f_shift):
                return [], bad
            leaves = {c[:2] for c, x in current.items() if x == e and c[0] == f_day and f_shift in (None, c[1])}
            source = {(f_day, s) for s in ([f_shift] if f_shift else core.SHIFTS)} - {(day, shift)}
            if not leaves:
                return [], {"error": f"{name} לא בסידור ב{_label(f_day, f_shift) if f_shift else core.DAY_HE[f_day]}"}
        if not there:
            if all((e, day, s) in x_set for s in ([shift] if shift else core.SHIFTS)):
                return [], {"error": f"ל{name} יש X ב{where}. אפשר לשבץ שם רק אם מורידים את ה-X, "
                                     "והמנהל צריך לאשר את זה.", "x_conflict": True}
            if shift and current and core.is_locked(week, day, shift):
                return [], _locked_error((day, shift))
        for slot in leaves:
            if core.is_locked(week, *slot):
                return [], _locked_error(slot, name)
        out.append({"employee_id": e, "name": name, "day": day, "shift": shift, "post": post, "where": where,
                    "there": bool(there), "from": source})
    return out, None


def _conflicts(week: dt.date, pins: dict, must: set, frozen: dict, x_set: set) -> list[str]:
    """Why the manager's own placements cannot stand, whatever the rest of the week looks like. The
    rules are core.validate's, run on a week that holds only these shifts."""
    partial = {**pins, **frozen}
    for e, d, s in sorted(must, key=lambda m: (core.DAYS.index(m[1]), m[2] or "", m[0])):
        if s is None or e in (partial.get((d, s, p)) for p in core.POSTS):
            continue
        post = next((p for p in core.POSTS if (d, s, p) not in partial), None)
        if post is None:
            return [f"{_label(d, s)}: שתי העמדות כבר תפוסות לפי בקשות קודמות"]
        partial[(d, s, post)] = e
    return [v["text"] for v in core.validate(week, partial, x_set)["violations"] if v["rule"] != "uncovered"]


def _draft(week: dt.date, assign: dict, x_set: set, notes: list[str], base: dict,
           pins: dict | None = None, blocked: set | None = None, must: set | None = None) -> str:
    draft_id = f"D{next(_ids)}"
    while len(_DRAFTS) >= MAX_DRAFTS:
        _DRAFTS.pop(next(iter(_DRAFTS)))
    _DRAFTS[draft_id] = {"week": week, "assign": dict(assign), "x_set": set(x_set), "notes": list(notes),
                         "published_before": base, "x_file_before": core.unavailable(week),
                         "pins": dict(pins or {}), "blocked": set(blocked or ()), "must": set(must or ()),
                         "op_id": str(uuid.uuid4())}   # publishing twice with it saves once
    return draft_id


def draft(draft_id: str) -> dict | None:
    """A draft by id (the UI uses it to show and approve a schedule)."""
    return _DRAFTS.get(draft_id)


def describe_draft(draft_id: str) -> dict | None:
    """What the agent is told about the draft on the manager's screen."""
    d = _DRAFTS.get(draft_id)
    return d and {"draft_id": draft_id, "week_start": d["week"].isoformat(), "changes_applied": d["notes"],
                  "summary": _summary(d["assign"], d["week"])}


def cancel_draft(draft_id: str) -> None:
    """The manager turned a proposal down (UI): it can no longer be continued, offered or published."""
    _DRAFTS.pop(draft_id, None)


# ---------- tool 1: read ----------

def get_week(week: str | None = None, employee: str | None = None, day: str | None = None, shift: str | None = None,
             draft_id: str | None = None) -> dict:
    """A week as it stands (default: the one being planned): employees, targets, X's, the schedule and
    the history. With `draft_id` the schedule is that draft's; the agent loop fills it in for the draft
    on the manager's screen. `employee`, `day` and `shift` narrow the answer, and every shift in it then
    says who could step in."""
    if week == "next":              # here "next week" is what was asked, not a default
        week = core.parse_week(week).isoformat()
    w, d0, err = _base(week, draft_id)
    if err:
        return err
    if (day or shift) and (bad := _bad_slot(day or core.DAYS[0], shift)):
        return bad
    emp = None
    if employee:
        emp, err = core.find_employee(employee)
        if err:
            return err
    pub = core.published(w)
    assign, x_set = (d0["assign"], d0["x_set"]) if d0 else (pub, core.unavailable(w))
    source = "draft" if d0 else "published" if pub else "none"
    rows = [r for r in _rows(assign, w) if (not emp or r["employee_id"] == emp["employee_id"])
            and day in (None, "", r["day"]) and shift in (None, "", r["shift"])]
    out = {"week_start": w.isoformat(), "week_end": (w + dt.timedelta(days=6)).isoformat(),
           "weekend_group_on_duty": core.weekend_group(w),
           "weekend_employees": [e["name"] for e in core.employees() if e["weekend_group"] == core.weekend_group(w)],
           "published": bool(pub), "source": source}
    if d0:
        out["source_note"] = "זה הסידור שעל המסך של המנהל: טיוטה, עוד לא פורסמה."
        out["changes_vs_published"] = [c for c in changes(pub, assign) if day in (None, "", c["day"])
                                       and shift in (None, "", c["shift"])]
    elif not pub:
        out["source_note"] = "לשבוע הזה עוד לא נבנה סידור."
        if day:
            out.update(_closest_published(w, day, shift))
    if day:
        out["date"] = core.day_date(w, day).isoformat()
    if emp or day:
        names = {e["employee_id"]: e["name"] for e in core.employees()}
        can = backups(w, assign, x_set, cells=[(r["day"], r["shift"], r["post"]) for r in rows])
        for r in rows:
            c = (r["day"], r["shift"], r["post"])
            if c in can:
                r["can_replace"] = [names[e] for e in can[c]]
            r["locked"] = core.is_locked(w, *c[:2])
        if any(r["locked"] and "can_replace" in r for r in rows):
            out["locked_note"] = ("המשמרת מתחילה בעוד פחות מ-48 שעות ולכן הסידור כבר לא משתנה. "
                                  "אפשר להתקשר למי שיכול להחליף.")
        out["marked_x"] = [{"day": d, "shift": s, "name": names[e]}
                           for e, d, s in sorted(x_set, key=lambda k: (core.SLOT_INDEX[k[1:]], k[0]))
                           if (not emp or e == emp["employee_id"]) and day in (None, "", d) and shift in (None, "", s)]
    if emp or not day:
        hist = history(core.parse_week("next"))    # three months, whatever week was asked for
        out["employees"] = []
        for e in core.employees():
            if emp and e["employee_id"] != emp["employee_id"]:
                continue
            x = [{"day": d, "shift": s} for (i, d, s) in sorted(x_set, key=lambda k: core.SLOT_INDEX[k[1:]])
                 if i == e["employee_id"]]
            out["employees"].append({**e, "target": core.target(e, w), "x_marks": x, "x_count": len(x),
                                     f"last_{HISTORY_WEEKS}_weeks": hist[e["employee_id"]]})
        if not emp:
            out[f"last_{HISTORY_WEEKS}_weeks_ranking"] = _extremes(hist)
    out["schedule"] = rows
    out["summary"] = _summary(assign, w) if assign and not emp and not day else None
    return out


def _closest_published(week: dt.date, day: str, shift: str | None) -> dict:
    """The same day in the published week closest to this one, for a question about a week that has no
    schedule yet ("who works on Thursday night?")."""
    weeks = core.published_weeks()
    if not weeks:
        return {}
    w = min(weeks, key=lambda p: abs(p - week))
    return {"closest_published": {"date": core.day_date(w, day).isoformat(), "week_start": w.isoformat(),
                                  "schedule": [r for r in _rows(core.published(w), w) if r["day"] == day
                                               and shift in (None, "", r["shift"])]}}


# ---------- tool 2: solve ----------

def solve_schedule(week: str = "next", unavailable: list | None = None, available: list | None = None,
                   assign: list | None = None, draft_id: str | None = None, keep_published: bool = True) -> dict:
    """Build the week's schedule with the solver. `unavailable` / `available` change the X's
    (e.g. "Dana can't on Tuesday"); `assign` puts someone on a shift and the solver moves the others
    around it; `draft_id` continues from an earlier draft. When the week is already published and
    keep_published is true, the new schedule changes as little as possible. Every schedule returned
    has passed validation."""
    w, base_draft, err = _base(week, draft_id)
    if err:
        return err
    x_set, notes = ((set(base_draft["x_set"]), list(base_draft["notes"])) if base_draft
                    else (core.unavailable(w), []))
    pub = core.published(w)
    if not pub and _started(w):
        return _too_late(w)
    x_before = set(x_set)
    added, err = _marks(unavailable, x_set, True, w)
    if err:
        return err
    removed, err = _marks(available, x_set, False, w)
    if err:
        return err
    base = base_draft["assign"] if base_draft else (pub if keep_published else {})
    placed, err = _placements(assign, w, x_set, base)
    if err:
        return err
    notes += added + removed + [f"שיבוץ לפי בקשה: {p['name']} ב{p['where']}" for p in placed]

    pins, blocked, must = ((dict(base_draft["pins"]), set(base_draft["blocked"]), set(base_draft["must"]))
                           if base_draft else ({}, set(), set()))
    earlier = (dict(pins), set(blocked), set(must))
    for p in placed:                      # the latest request wins over an earlier one
        e, d, s = p["employee_id"], p["day"], p["shift"]
        blocked = {b for b in blocked if b[:2] != (e, d) or s not in (None, b[2])} | {(e, *f) for f in p["from"]}
        left = p["from"] | ({(d, s)} if s else set())
        pins = {c: x for c, x in pins.items() if x != e or c[:2] not in left}
        must = {m for m in must if m[0] != e or m[1:] not in left | {(f[0], None) for f in p["from"]}}
        if s and p["post"]:
            pins[(d, s, p["post"])] = e
        else:
            must.add((e, d, s))
    pins = {c: e for c, e in pins.items() if (e, *c[:2]) not in x_set}   # a new X beats an old move
    must = {m for m in must if not all((*m[:2], s) in x_set for s in ([m[2]] if m[2] else core.SHIFTS))}
    frozen = core.locked_cells(w, pub or base or {})   # less than 2 days away: stays as it is
    hit = [(c, e) for c, e in frozen.items() if (e, *c[:2]) in x_set
           and core.shift_start(w, *c[:2]) > core.current_time()]
    if hit:
        return _locked_absence(w, hit, pub or base, x_set)
    if placed and (why := _conflicts(w, pins, must, frozen, x_set)):
        return _cannot_place(placed, why)

    if placed and all(p["there"] for p in placed) and not any(p["from"] for p in placed) and x_set == x_before:
        result = {"status": "ok", "assign": dict(base)}      # they already work there: nothing to solve
    else:
        result = solver.solve(w, x_set, base=base or None, pins={**pins, **frozen}, blocked=blocked, must=must)
    if result["status"] == "timeout":
        return {"error": TIMEOUT_TEXT, "timeout": True}
    if result["status"] != "ok":
        if placed and solver.solve(w, x_set, base=base or None, pins={**earlier[0], **frozen}, blocked=earlier[1],
                                   must=earlier[2])["status"] == "ok":
            return _cannot_place(placed, ["אי אפשר לאייש סביבו את שאר המשמרות בלי לשבור כלל (מנוחה, X'ים או מכסה)"])
        return _infeasible(w, x_set, notes)

    check = core.validate(w, result["assign"], x_set)
    if not check["valid"]:   # never show a schedule that breaks a rule
        return {"error": "הפותר החזיר סידור שלא עבר בדיקה", "violations": check["violations"]}
    new_id = _draft(w, result["assign"], x_set, notes, pub, pins, blocked, must)
    vs_draft = changes(base_draft["assign"], result["assign"]) if base_draft else None
    moved = vs_draft if base_draft else changes(pub, result["assign"]) if pub else None
    out = {"status": "ok", "draft_id": new_id, "week_start": w.isoformat(),
           "weekend_group_on_duty": core.weekend_group(w), "changes_applied": notes,
           "schedule": _rows(result["assign"], w), "summary": _summary(result["assign"], w),
           "changes_vs_published": changes(pub, result["assign"]), "changes_vs_draft": vs_draft,
           "validation": check}
    asked = {(i["day"], s) for i in [*(unavailable or []), *(available or [])]
             for s in ([i["shift"]] if i.get("shift") else core.SHIFTS)}
    asked |= {(p["day"], p["shift"]) for p in placed if p["shift"]}
    if asked and moved is None:       # a new schedule: who works on the shifts the manager spoke about
        names = {e["employee_id"]: e["name"] for e in core.employees()}
        out["now_on_these_shifts"] = [{"day": d, "shift": s, "text": f"{_label(d, s)}: " + ", ".join(
            f"{names[result['assign'][(d, s, p)]]} ({core.POST_HE[p]})" for p in core.POSTS)}
            for d, s in sorted(asked, key=core.SLOT_INDEX.get)]
    if moved is not None:   # re-planning: say plainly how many shifts moved, also when none did
        out["shifts_moved"] = len(moved)
        out["same_as_before"] = not moved and x_set == x_before
        if not moved:
            staff = core.employee_by_id()
            why = [f"{p['name']} כבר ב{p['where']}" for p in placed if p["there"]]
            why += [f"{staff[e]['name']} לא היה בסידור ב{core.DAY_HE[d]} {core.day_date(w, d):%d.%m}"
                    for e, d in dict.fromkeys((e, d) for e, d, s in sorted(
                        x_set - x_before, key=lambda k: (core.SLOT_INDEX[k[1:]], k[0])))]
            out["note"] = "הסידור לא השתנה" + (": " + ", ".join(why) if why else "") + "."
    else:
        on_target = sum(e["shifts"] == e["target"] for e in out["summary"])
        out["note"] = (f"סידור חדש לשבוע {w:%d.%m} עד {w + dt.timedelta(days=6):%d.%m}: כל {len(core.CELLS)} המשבצות "
                       f"מאוישות בלי הפרות, ו-{on_target} מתוך {len(out['summary'])} עובדים ביעד המשמרות שלהם.")
    return out


def _cannot_place(placed: list[dict], why: list[str]) -> dict:
    by_name: dict[str, list[str]] = {}
    for p in placed:
        by_name.setdefault(p["name"], []).append(f"ב{p['where']}")
    who = ", ".join(f"{name} {' ו'.join(where)}" for name, where in by_name.items())
    return {"error": f"אי אפשר לשבץ את {who}. {'; '.join(why)}.", "not_possible": True, "reasons": why}


def _locked_absence(w: dt.date, hit: list[tuple], assign: dict, x_set: set) -> dict:
    """Someone cannot come to a shift less than 2 days away. The schedule stays as it is, so the answer
    says who could step in, for the manager to call."""
    staff = core.employee_by_id()
    found = backups(w, assign, x_set, cells=[c for c, _e in hit])
    err = _locked_error(hit[0][0], staff[hit[0][1]]["name"])
    who = [{"shift": _label(*c), "date": core.day_date(w, c[0]).isoformat(), "instead_of": staff[e]["name"],
            "can_replace": [staff[o]["name"] for o in found.get(c, [])]} for c, e in hit]
    nobody = "אף אחד, בלי להזיז עוד מישהו"
    err["error"] += "".join(f" יכולים להיכנס ב{h['shift']}: {', '.join(h['can_replace']) or nobody}." for h in who)
    return {**err, "replacements": who}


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
        return _no_draft(draft_id)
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
    must = {m for m in d0["must"] if m[0] != employee_id or m[1:] not in (from_cell[:2], (from_cell[0], None))}
    result = solver.solve(w, x_set, base=assign, pins=pins, blocked=blocked, must=must)
    if result["status"] == "timeout":
        return {"error": TIMEOUT_TEXT, "timeout": True}
    if result["status"] != "ok":
        return {"error": f"אי אפשר להזיז את {name} ל{_label(*to_cell)} בלי לשבור כלל "
                         "(מנוחה של 8 שעות, X'ים, או מכסת משמרות). המהלכים הקודמים נשארו."}
    check = core.validate(w, result["assign"], x_set)
    if not check["valid"]:
        return {"error": "הפותר החזיר סידור שלא עבר בדיקה", "violations": check["violations"]}
    note = f"הזזה ידנית: {name} מ{_label(*from_cell)} ל{_label(*to_cell)}"
    new_id = _draft(w, result["assign"], x_set, d0["notes"] + [note], d0["published_before"], pins, blocked, must)
    moved = changes(assign, result["assign"])
    return {"status": "ok", "draft_id": new_id, "changes_vs_draft": moved, "shifts_moved": len(moved),
            "note": note, "validation": check}


# ---------- who could step in (the backup map, get_week and a last-minute absence) ----------

def backups(week: dt.date, assign: dict, x_set: set, now: dt.datetime | None = None,
            cells: list | None = None) -> dict[tuple, list[int]]:
    """For every shift that has not started (or only the `cells` asked for): who could take it over if
    the person on it cannot come, with no other change to the week. {(day, shift, post): [employee_id]},
    fewest shifts first. "Could" is core.validate: the replacement adds no violation the week did not
    have already."""
    when = now or core.current_time()
    broken = lambda a: {v["text"] for v in core.validate(week, a, x_set)["violations"]}  # noqa: E731
    before, n = broken(assign), core.counts(assign)
    ids = sorted(core.employee_by_id(), key=lambda e: (n.get(e, 0), e))
    out = {}
    for c in assign if cells is None else cells:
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
    w, d0, err = _base(week, draft_id)
    if err:
        return err
    if d0:
        assign, x_set, notes = dict(d0["assign"]), d0["x_set"], list(d0["notes"])
        pins, blocked, must = dict(d0["pins"]), set(d0["blocked"]), set(d0["must"])
    else:
        assign, x_set, notes = core.published(w), core.unavailable(w), []
        pins, blocked, must = {}, set(), set()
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
            if e_out == e_in:
                return {"error": f"המנהל לא אמר מי נכנס במקום {e_out['name']}. כדי שהפותר ימצא מחליף קוראים "
                                 "ל-solve_schedule עם unavailable"}
            post = next((p for p in core.POSTS
                         if assign.get((sw["day"], sw["shift"], p)) == e_out["employee_id"]), None)
            if post is None:
                return {"error": f"{e_out['name']} לא משובץ ב{_label(sw['day'], sw['shift'])}"}
        if post not in core.POSTS:
            return {"error": "חסר את מי מחליפים (employee_out). כדי לשבץ עובד במשמרת בלי לומר במקום מי, "
                             "קוראים ל-solve_schedule עם assign"}
        if core.is_locked(w, sw["day"], sw["shift"]) and assign.get((sw["day"], sw["shift"], post)):
            return _locked_error((sw["day"], sw["shift"], post))
        # a later re-plan keeps this swap, like a move by hand
        cell, out_id = (sw["day"], sw["shift"], post), assign.get((sw["day"], sw["shift"], post))
        must = {m for m in must if m[0] != out_id or m[1:] not in (cell[:2], (cell[0], None))}
        blocked = (blocked | {(out_id, *cell[:2])}) - {(e_in["employee_id"], *cell[:2])}
        pins[cell] = assign[cell] = e_in["employee_id"]
        notes.append(f"החלפה ידנית: {e_in['name']} ב{_label(sw['day'], sw['shift'], post)}")
    blocked = {(e, d, s) for e, d, s in blocked if e not in (assign.get((d, s, p)) for p in core.POSTS)}
    check = core.validate(w, assign, x_set)
    out = {"week_start": w.isoformat(), **check, "changes": changes(before, assign),
           "summary": _summary(assign, w)}
    if check["valid"] and swaps:
        out["draft_id"] = _draft(w, assign, x_set, notes, core.published(w), pins, blocked, must)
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
        return _no_draft(draft_id)
    w, assign = d["week"], d["assign"]
    if not d["published_before"] and _started(w):
        return _too_late(w)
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
