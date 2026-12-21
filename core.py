"""The domain in one place: days, shifts, posts, the data files and the schedule rules.

A week runs Sunday to Saturday: 7 days x 3 shifts = 21 slots, and each slot has two posts
(control room and patrol), so a week has 42 cells to staff. The solver (solver.py), the agent
tools (tools.py), the UI and the tests all use the rules from here, so they cannot disagree.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
import os
from pathlib import Path

import storage

DATA_DIR = Path(__file__).resolve().parent / "data"

DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
DAY_HE = {"sun": "ראשון", "mon": "שני", "tue": "שלישי", "wed": "רביעי", "thu": "חמישי",
          "fri": "שישי", "sat": "שבת"}
SHIFTS = ("morning", "evening", "night")
SHIFT_HE = {"morning": "בוקר", "evening": "צהריים", "night": "לילה"}
SHIFT_HOURS = {"morning": "06:00-14:00", "evening": "14:00-22:00", "night": "22:00-06:00"}
POSTS = ("control", "patrol")
POST_HE = {"control": 'חמ"ל', "patrol": "סיור"}

SLOTS = [(d, s) for d in DAYS for s in SHIFTS]          # time order: slot i+1 starts when slot i ends
SLOT_INDEX = {slot: i for i, slot in enumerate(SLOTS)}
CELLS = [(d, s, p) for d, s in SLOTS for p in POSTS]     # the 42 cells of a week
WEEKEND_DAYS = ("fri", "sat")

# Shifts per week. A full-timer works 8 in the week their weekend group is on duty
# (5 Sunday-Thursday + 3 on Friday-Saturday) and 2 in the other week: 5 on average.
TARGETS = {"full": {"on": 8, "off": 2}, "student": {"on": 2, "off": 2}}
MAX_EXTRA = 2          # hard cap: target + 2 shifts (a 6th or 7th shift happens, more does not)
MAX_X_PER_WEEK = 5     # each employee may mark up to 5 shifts as unavailable (the X sheet)
ANCHOR_SUNDAY = dt.date(2026, 10, 25)   # weekend group A is on duty in this week
# The weekly cycle: employees send and change their X's until the end of Tuesday; on Wednesday the
# manager publishes next week's schedule. Days before the Sunday the planned week starts:
SUBMIT_UNTIL_DAYS_BEFORE = 5   # Tuesday
PUBLISH_DAYS_BEFORE = 4        # Wednesday
CHANGE_LOCK_HOURS = 48         # a shift in the schedule can be changed until 2 days before it starts
SHIFT_START_HOUR = {"morning": 6, "evening": 14, "night": 22}
DAY_NAME_HE = ("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון")   # by date.weekday()


# ---------- data files ----------

def read_csv(name: str) -> list[dict]:
    """A table as dicts of strings: the CSV in data/, or Supabase on the live app (storage.py)."""
    return storage.read_rows(DATA_DIR, name)


def write_csv(name: str, rows: list[dict], fields: list[str], scope: dict | None = None) -> None:
    """Save a whole table; `scope` names the rows that changed (see storage.write_rows)."""
    storage.write_rows(DATA_DIR, name, rows, fields, scope)


def meta() -> dict:
    path = DATA_DIR / "meta.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def employees() -> list[dict]:
    return [{"employee_id": int(r["employee_id"]), "name": r["name"], "employment": r["employment"],
             "weekend_group": r["weekend_group"] or None} for r in read_csv("employees.csv")]


def employee_by_id() -> dict[int, dict]:
    return {e["employee_id"]: e for e in employees()}


# ---------- weeks ----------

def parse_week(value) -> dt.date:
    """'next' (the week being planned), or any date: the Sunday of its week."""
    if value in (None, "", "next"):
        value = meta().get("planning_week")
        if not value:
            raise ValueError("no planning week in data/meta.json")
    day = value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))
    return day - dt.timedelta(days=(day.weekday() + 1) % 7)


def day_date(week: dt.date, day: str) -> dt.date:
    return week + dt.timedelta(days=DAYS.index(day))


# ---------- the weekly cycle: send X's until Tuesday, publish on Wednesday ----------

def current_time() -> dt.datetime:
    """The app's clock. The synthetic data is set in December 2026, so the demo runs at a fixed
    time (meta.json "now", or DEMO_NOW in the environment); without one, the real time."""
    value = os.getenv("DEMO_NOW") or meta().get("now")
    return dt.datetime.fromisoformat(value) if value else dt.datetime.now()


def time_text(value: str, fmt: str = "%d.%m %H:%M") -> str:
    """A stored timestamp for display. A value that does not parse is shown as it is, so one
    bad row in the database never takes a page down."""
    try:
        return dt.datetime.fromisoformat(str(value)).strftime(fmt)
    except ValueError:
        return str(value)


def submit_deadline(week: dt.date) -> dt.datetime:
    """The last moment to send or change X's for `week`: Tuesday 23:59 before it."""
    day = week - dt.timedelta(days=SUBMIT_UNTIL_DAYS_BEFORE)
    return dt.datetime.combine(day, dt.time(23, 59))


def publish_day(week: dt.date) -> dt.date:
    """The Wednesday the schedule of `week` comes out."""
    return week - dt.timedelta(days=PUBLISH_DAYS_BEFORE)


def submission_open(week: dt.date, at: dt.datetime | None = None) -> bool:
    return (at or current_time()) <= submit_deadline(week) and not published(week)


def shift_start(week: dt.date, day: str, shift: str) -> dt.datetime:
    return dt.datetime.combine(day_date(week, day), dt.time(SHIFT_START_HOUR[shift]))


def is_locked(week: dt.date, day: str, shift: str, at: dt.datetime | None = None) -> bool:
    """A shift that starts in less than CHANGE_LOCK_HOURS (or already started) cannot be changed."""
    return shift_start(week, day, shift) < (at or current_time()) + dt.timedelta(hours=CHANGE_LOCK_HOURS)


def locked_cells(week: dt.date, assign: dict, at: dt.datetime | None = None) -> dict:
    """The cells of a schedule that can no longer change: {(day, shift, post): employee_id}."""
    when = at or current_time()
    return {c: e for c, e in assign.items() if is_locked(week, c[0], c[1], when)}


def lock_text(at: dt.datetime | None = None) -> str:
    """Until when shifts are locked, e.g. 'יום שני 14.12 ב-20:00'."""
    t = (at or current_time()) + dt.timedelta(hours=CHANGE_LOCK_HOURS)
    return f"יום {DAY_NAME_HE[t.weekday()]} {t:%d.%m} ב-{t:%H:%M}"


def deadline_text(week: dt.date) -> str:
    d = submit_deadline(week)
    return f"יום {DAY_NAME_HE[d.weekday()]} {d:%d.%m} ב-{d:%H:%M}"


def publish_text(week: dt.date) -> str:
    p = publish_day(week)
    return f"יום {DAY_NAME_HE[p.weekday()]} {p:%d.%m}"


def weekend_group(week: dt.date) -> str:
    """The group whose Friday-Saturday it is: A and B alternate every week."""
    return "A" if ((week - ANCHOR_SUNDAY).days // 7) % 2 == 0 else "B"


def target(emp: dict, week: dt.date) -> int:
    on = emp["weekend_group"] == weekend_group(week)
    return TARGETS[emp["employment"]]["on" if on else "off"]


def is_weekend(day: str) -> bool:
    return day in WEEKEND_DAYS


# ---------- employees by name ----------

def find_employee(ref) -> tuple[dict | None, dict | None]:
    """Resolve an id or a name (full or first name). Returns (employee, None) or (None, error).
    An ambiguous or unknown name returns `candidates`, so the agent asks instead of guessing."""
    staff = employees()
    if isinstance(ref, int) or str(ref).strip().isdigit():
        e = next((e for e in staff if e["employee_id"] == int(ref)), None)
        return (e, None) if e else (None, {"error": f"אין עובד עם מספר {ref}"})
    name = " ".join(str(ref).split())
    exact = [e for e in staff if e["name"] == name]
    if exact:
        return exact[0], None
    first = [e for e in staff if e["name"].split()[0] == name or name in e["name"].split()]
    if len(first) == 1:
        return first[0], None
    if len(first) > 1:
        return None, {"error": f"יש כמה עובדים בשם {name}", "clarify": True,
                      "candidates": [{"employee_id": e["employee_id"], "name": e["name"]} for e in first]}
    close = difflib.get_close_matches(name, [e["name"] for e in staff], n=3, cutoff=0.6)
    return None, {"error": f"לא נמצא עובד בשם {name}", "clarify": bool(close),
                  "candidates": [{"employee_id": e["employee_id"], "name": e["name"]}
                                 for e in staff if e["name"] in close]}


# ---------- availability, published schedules, the employee app ----------

def unavailable(week: dt.date) -> set[tuple[int, str, str]]:
    """The X's for a week: (employee_id, day, shift)."""
    out = set()
    for r in read_csv("availability.csv"):
        d = dt.date.fromisoformat(r["date"])
        if week <= d < week + dt.timedelta(days=7):
            out.add((int(r["employee_id"]), DAYS[(d.weekday() + 1) % 7], r["shift"]))
    return out


def published(week: dt.date) -> dict[tuple[str, str, str], int]:
    """The approved schedule of a week: (day, shift, post) -> employee_id. Empty if none."""
    out = {}
    for r in read_csv("schedules.csv"):
        d = dt.date.fromisoformat(r["date"])
        if week <= d < week + dt.timedelta(days=7):
            out[(DAYS[(d.weekday() + 1) % 7], r["shift"], r["post"])] = int(r["employee_id"])
    return out


def published_weeks() -> list[dt.date]:
    """Every week that has a published schedule, oldest first."""
    return sorted({parse_week(r["date"]) for r in read_csv("schedules.csv")})


def past_weeks(at: dt.datetime | None = None) -> list[dt.date]:
    """Published weeks up to and including the current one, newest first (the history tab)."""
    this_week = parse_week((at or current_time()).date())
    return [w for w in reversed(published_weeks()) if w <= this_week]


def check_pin(employee_id: int, pin: str) -> bool:
    """Demo login for the employee app (data/accounts.csv). Not real authentication."""
    return any(int(r["employee_id"]) == employee_id and r["pin"] == str(pin).strip()
               for r in read_csv("accounts.csv"))


def submissions(week: dt.date) -> dict[int, str]:
    """Who sent their X sheet for this week: employee_id -> when (ISO time)."""
    return {int(r["employee_id"]): r["submitted_at"] for r in read_csv("submissions.csv")
            if r["week"] == week.isoformat()}


def save_x_marks(week: dt.date, employee_id: int, marks: set[tuple[str, str]],
                 now: dt.datetime | None = None) -> dict:
    """An employee sends their X sheet: `marks` = {(day, shift)} replaces their X's for the week.
    Open until Tuesday 23:59 before the week; refused after that or once the week is published
    (from then on, changes go through the manager). `now` defaults to current_time()."""
    if employee_id not in employee_by_id():
        return {"error": f"אין עובד עם מספר {employee_id}"}
    bad = [m for m in marks if m not in SLOT_INDEX]
    if bad:
        return {"error": f"משמרת לא תקינה: {bad[0]}"}
    if len(marks) > MAX_X_PER_WEEK:
        return {"error": f"אפשר לסמן עד {MAX_X_PER_WEEK} X'ים בשבוע (סומנו {len(marks)})"}
    if published(week):
        return {"error": "הסידור לשבוע הזה כבר יצא. לשינוי צריך לדבר עם מנהל המשמרות."}
    when = now or current_time()
    if when > submit_deadline(week):
        return {"error": f"ההגשה לשבוע הזה נסגרה ב{deadline_text(week)}. "
                         "לשינוי צריך לדבר עם מנהל המשמרות."}
    # The file is grouped by week, then employee: put the new rows where this employee's rows of
    # the week stand, so a save changes only that employee's lines.
    end = week + dt.timedelta(days=7)
    rows = read_csv("availability.csv")
    in_week = lambda r: week <= dt.date.fromisoformat(r["date"]) < end  # noqa: E731
    at = next((i for i, r in enumerate(rows) if in_week(r) and int(r["employee_id"]) >= employee_id),
              max((i + 1 for i, r in enumerate(rows) if in_week(r)), default=len(rows)))
    new = [{"employee_id": employee_id, "date": day_date(week, d).isoformat(), "shift": s}
           for d, s in sorted(marks, key=SLOT_INDEX.get)]
    mine = lambda r: in_week(r) and int(r["employee_id"]) == employee_id  # noqa: E731
    out = [r for r in rows[:at] if not mine(r)] + new + [r for r in rows[at:] if not mine(r)]
    stamp = when.isoformat(timespec="minutes")
    subs = [r for r in read_csv("submissions.csv")
            if not (int(r["employee_id"]) == employee_id and r["week"] == week.isoformat())]
    subs.append({"employee_id": employee_id, "week": week.isoformat(), "submitted_at": stamp})
    try:
        write_csv("availability.csv", out, ["employee_id", "date", "shift"],
                  scope={"employee_id": employee_id, "date": (week.isoformat(), end.isoformat())})
        write_csv("submissions.csv", subs, ["employee_id", "week", "submitted_at"],
                  scope={"employee_id": employee_id, "week": week.isoformat()})
    except storage.StorageError:
        return {"error": "ההגשה לא נשמרה: אין חיבור למאגר הנתונים. כדאי לנסות שוב בעוד דקה."}
    return {"saved": True, "x_count": len(marks), "submitted_at": stamp}


# ---------- change requests: an employee asks to be let off a published shift ----------

REQUEST_FIELDS = ["request_id", "week", "employee_id", "day", "shift", "post", "reason", "status",
                  "created_at", "answered_at", "answer_note", "seen"]
PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
STATUS_HE = {PENDING: "ממתינה לתשובה", APPROVED: "אושרה", REJECTED: "נדחתה"}


def change_requests(week: dt.date | None = None, employee_id: int | None = None) -> list[dict]:
    """Change requests, newest first; optionally of one week and/or one employee."""
    rows = [r for r in read_csv("requests.csv")
            if (week is None or r["week"] == week.isoformat())
            and (employee_id is None or int(r["employee_id"]) == employee_id)]
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)


def _save_request(row: dict) -> None:
    rows = [r for r in read_csv("requests.csv") if r["request_id"] != row["request_id"]] + [row]
    write_csv("requests.csv", rows, REQUEST_FIELDS, scope={"request_id": row["request_id"]})


def request_change(week: dt.date, employee_id: int, cell: tuple[str, str, str], reason: str = "",
                   now: dt.datetime | None = None) -> dict:
    """An employee asks to be let off one of their published shifts. Open until 2 days before the
    shift; after that it goes by phone. The manager answers in the dashboard."""
    when = now or current_time()
    if published(week).get(cell) != employee_id:
        return {"error": "המשמרת הזו לא שלך בסידור שפורסם"}
    if is_locked(week, cell[0], cell[1], when):
        return {"error": "פחות מיומיים עד המשמרת. בקשה כזו כבר לא שולחים באפליקציה: צריך להתקשר למנהל המשמרות."}
    if any(r["status"] == PENDING and (r["day"], r["shift"]) == cell[:2]
           for r in change_requests(week, employee_id)):
        return {"error": "כבר שלחת בקשה על המשמרת הזו, והיא ממתינה לתשובה"}
    row = {"request_id": f"R{employee_id}-{week:%m%d}-{cell[0]}-{cell[1]}-{when:%d%H%M%S}",
           "week": week.isoformat(), "employee_id": employee_id, "day": cell[0], "shift": cell[1], "post": cell[2],
           "reason": str(reason).strip()[:200], "status": PENDING,
           "created_at": when.isoformat(timespec="seconds"), "answered_at": "", "answer_note": "", "seen": "0"}
    try:
        _save_request(row)
    except storage.StorageError:
        return {"error": "הבקשה לא נשלחה: אין חיבור למאגר הנתונים. כדאי לנסות שוב בעוד דקה."}
    return {"saved": True, "request": row}


def answer_request(request_id: str, approved: bool, note: str = "", now: dt.datetime | None = None) -> dict:
    """The manager's answer. The employee sees it as an alert the next time the app checks."""
    row = next((r for r in read_csv("requests.csv") if r["request_id"] == request_id), None)
    if row is None:
        return {"error": "הבקשה לא נמצאה"}
    if row["status"] != PENDING:
        return {"error": "כבר ענית על הבקשה הזו"}
    row = {**row, "status": APPROVED if approved else REJECTED, "answer_note": str(note).strip()[:200],
           "answered_at": (now or current_time()).isoformat(timespec="seconds"), "seen": "0"}
    _save_request(row)
    return {"saved": True, "request": row}


def unseen_answers(employee_id: int) -> list[dict]:
    """Answers the employee has not acknowledged yet (the alert)."""
    return [r for r in change_requests(employee_id=employee_id) if r["status"] != PENDING and r["seen"] != "1"]


def mark_seen(request_id: str) -> None:
    row = next((r for r in read_csv("requests.csv") if r["request_id"] == request_id), None)
    if row and row["seen"] != "1":
        _save_request({**row, "seen": "1"})


def worked_last_night_before(week: dt.date) -> set[int]:
    """Who worked Saturday night of the previous week: they cannot start Sunday morning."""
    prev = published(week - dt.timedelta(days=7))
    return {e for (d, s, _p), e in prev.items() if d == "sat" and s == "night"}


# ---------- the rules ----------

def counts(assign: dict) -> dict[int, int]:
    out: dict[int, int] = {}
    for e in assign.values():
        out[e] = out.get(e, 0) + 1
    return out


def validate(week: dt.date, assign: dict, x_marks: set | None = None) -> dict:
    """Check a schedule against the hard rules; report the soft ones as warnings.

    Hard (violations): every cell staffed once by a known employee, one post per shift,
    no two consecutive shifts (8 hours rest, including Saturday night -> Sunday morning
    across weeks), nobody on a shift they marked X, at most target + 2 shifts.
    Soft (warnings): shifts above or below the weekly target, weekend work outside the
    group on duty.
    """
    staff = employee_by_id()
    x_marks = unavailable(week) if x_marks is None else x_marks
    violations, warnings = [], []

    def where(d, s, p=None):
        return f"{DAY_HE[d]} {SHIFT_HE[s]}" + (f" ({POST_HE[p]})" if p else "")

    for d, s, p in CELLS:
        e = assign.get((d, s, p))
        if e is None:
            violations.append({"rule": "uncovered", "day": d, "shift": s, "post": p,
                               "text": f"{where(d, s, p)}: אין עובד"})
        elif e not in staff:
            violations.append({"rule": "unknown_employee", "day": d, "shift": s, "post": p,
                               "text": f"{where(d, s, p)}: עובד {e} לא קיים"})

    by_emp: dict[int, list[tuple[str, str]]] = {}
    for (d, s, _p), e in assign.items():
        by_emp.setdefault(e, []).append((d, s))
    late = worked_last_night_before(week)
    for e, slots in by_emp.items():
        name = staff.get(e, {}).get("name", str(e))
        seen = set()
        for d, s in slots:
            if (d, s) in seen:
                violations.append({"rule": "two_posts", "employee_id": e, "day": d, "shift": s,
                                   "text": f"{name} משובץ פעמיים ב{where(d, s)}"})
            seen.add((d, s))
            if (e, d, s) in x_marks:
                violations.append({"rule": "unavailable", "employee_id": e, "day": d, "shift": s,
                                   "text": f"{name} סימן X על {where(d, s)}"})
        idx = sorted({SLOT_INDEX[sl] for sl in seen})
        for a, b in zip(idx, idx[1:], strict=False):
            if b == a + 1:
                d, s = SLOTS[b]
                violations.append({"rule": "rest", "employee_id": e, "day": d, "shift": s,
                                   "text": f"{name}: {where(*SLOTS[a])} ואחריה {where(d, s)}, בלי 8 שעות מנוחה"})
        if e in late and 0 in idx:
            violations.append({"rule": "rest", "employee_id": e, "day": "sun", "shift": "morning",
                               "text": f"{name}: לילה במוצאי השבת הקודמת ואחריו ראשון בבוקר"})

    n = counts(assign)
    group = weekend_group(week)
    for e, emp in staff.items():
        t, got = target(emp, week), n.get(e, 0)
        if got > t + MAX_EXTRA:
            violations.append({"rule": "too_many", "employee_id": e,
                               "text": f"{emp['name']}: {got} משמרות, יותר מ-{t + MAX_EXTRA}"})
        elif got != t:
            warnings.append({"rule": "over_target" if got > t else "under_target", "employee_id": e,
                             "shifts": got, "target": t,
                             "text": f"{emp['name']}: {got} משמרות במקום {t}"})
        weekend = sum(1 for (d, _s, _p), x in assign.items() if x == e and is_weekend(d))
        if weekend and emp["weekend_group"] != group:
            warnings.append({"rule": "weekend_off_group", "employee_id": e, "shifts": weekend,
                             "text": f"{emp['name']} עובד בסוף שבוע שאינו בתורו ({weekend} משמרות)"})
    return {"valid": not violations, "violations": violations, "warnings": warnings}
