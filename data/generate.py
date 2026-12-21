"""Create the synthetic data with a fixed seed:  python data/generate.py

The structure follows a real security company that guards a town (two posts, three 8-hour
shifts, weekend groups that alternate); the people and their X's are invented.

- employees.csv     9 employees: 8 full-timers in weekend groups A and B, one student
- availability.csv  the X's: (employee_id, date, shift) = cannot work that shift
- schedules.csv     the published schedules of the 13 weeks (three months) before the planning week
- meta.json         the week being planned ("next week") and the demo clock (Thursday 10.12.2026, 20:00)
- accounts.csv      demo login codes for the employee app (synthetic, printed in the README)
- submissions.csv   who sent their X sheet for a week, and when
- requests.csv      employees' requests to be let off a published shift (one pending, from Noa)

Cases put in on purpose:
- two employees named Yossi (the agent must ask which one);
- the planning week (20.12.2026) can be staffed, but only tightly;
- the week of 27.12.2026 cannot: on New Year's Eve (Thursday night) only one person is free;
- Omer has not sent his X sheet for the planning week yet (the manager's dashboard shows it).
"""

import datetime as dt
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import core  # noqa: E402
import solver  # noqa: E402

os.environ.pop("STORAGE", None)   # always writes the local files in data/, never Supabase

SEED = 42
PLANNING_WEEK = dt.date(2026, 12, 20)
DEMO_NOW = "2026-12-10T20:00"   # Thursday evening: X sheets for 20.12 open until Tuesday 15.12 23:59,
#                                  and every shift of the week of 13.12 is still more than 2 days away
HISTORY_WEEKS = 13   # three months

EMPLOYEES = [
    (1, "דנה כהן", "full", "A"), (2, "יוסי לוי", "full", "A"), (3, "אבי מזרחי", "full", "A"),
    (4, "מיכל פרץ", "full", "A"), (5, "יוסי אברהם", "full", "B"), (6, "רון ביטון", "full", "B"),
    (7, "נועה שלום", "full", "B"), (8, "עומר דהן", "full", "B"), (9, "תומר גולן", "student", ""),
]

# The X sheet of the planning week (Sunday 20.12.2026), written by hand.
PLANNING_X = {
    1: [("wed", "night"), ("thu", "morning")],
    2: [("sun", "morning"), ("sun", "evening"), ("mon", "night")],
    3: [("thu", "evening"), ("thu", "night")],
    4: [("mon", "morning"), ("tue", "morning"), ("wed", "morning")],
    5: [("mon", "evening"), ("mon", "night"), ("tue", "evening"), ("tue", "night"), ("wed", "evening")],
    6: [("thu", "morning"), ("thu", "evening"), ("thu", "night"), ("fri", "morning")],
    7: [("sun", "night"), ("mon", "night"), ("tue", "night"), ("wed", "night")],
    8: [],
    9: [("sun", "morning"), ("mon", "morning"), ("tue", "morning"), ("wed", "morning"), ("thu", "morning")],
}
# The week after (27.12.2026): New Year's Eve is Thursday night; everyone but Noa marked it.
NEW_YEAR_X = {e: [("thu", "night")] for e in (1, 2, 3, 4, 5, 6, 8, 9)}
NEW_YEAR_X[2] += [("fri", "evening")]
NEW_YEAR_X[7] = [("sun", "morning"), ("mon", "morning")]


def random_x(rng: random.Random, week: dt.date) -> dict[int, list]:
    out = {}
    for e, _name, _employment, group in EMPLOYEES:
        on_duty = group == core.weekend_group(week)
        k = rng.randint(0, 3 if on_duty else 5)
        out[e] = rng.sample(core.SLOTS, k)
    return out


def x_rows(week: dt.date, marks: dict[int, list]) -> list[dict]:
    return [{"employee_id": e, "date": core.day_date(week, d).isoformat(), "shift": s}
            for e, slots in marks.items() for d, s in sorted(slots, key=core.SLOT_INDEX.get)]


def write_accounts() -> None:
    """Demo codes 1111, 1222, ... 1999: anyone can try the employee app. Not real security."""
    core.write_csv("accounts.csv", [{"employee_id": e, "pin": f"1{e}{e}{e}"} for e, *_ in EMPLOYEES],
                   ["employee_id", "pin"])


def write_submissions() -> None:
    # sent on Wednesday and Thursday, before the demo clock (Thursday 20:00)
    at = lambda e: f"2026-12-{9 + e % 2:02d}T{8 + e:02d}:00"  # noqa: E731
    nxt = PLANNING_WEEK + dt.timedelta(weeks=1)
    rows = [{"employee_id": e, "week": PLANNING_WEEK.isoformat(), "submitted_at": at(e)}
            for e, *_ in EMPLOYEES if e != 8]
    rows += [{"employee_id": e, "week": nxt.isoformat(), "submitted_at": at(e)} for e, *_ in EMPLOYEES]
    core.write_csv("submissions.csv", rows, ["employee_id", "week", "submitted_at"])


def write_requests() -> None:
    """One pending request, so the manager's requests page has something to answer: Noa asks to be
    let off her first shift of the week of 13.12 that is still more than 2 days away."""
    week = PLANNING_WEEK - dt.timedelta(weeks=1)
    now = dt.datetime.fromisoformat(DEMO_NOW)
    cell = next(c for c, e in sorted(core.published(week).items(), key=lambda kv: core.SLOT_INDEX[kv[0][:2]])
                if e == 7 and not core.is_locked(week, c[0], c[1], now))
    core.write_csv("requests.csv", [], core.REQUEST_FIELDS)
    core.request_change(week, 7, cell, "יש לי בדיקה רפואית שנקבעה לשעה הזו", now=now - dt.timedelta(hours=2))


def main() -> None:
    rng = random.Random(SEED)
    core.write_csv("employees.csv",
                   [{"employee_id": e, "name": n, "employment": t, "weekend_group": g} for e, n, t, g in EMPLOYEES],
                   ["employee_id", "name", "employment", "weekend_group"])
    core.write_csv("availability.csv", [], ["employee_id", "date", "shift"])
    core.write_csv("schedules.csv", [], ["date", "shift", "post", "employee_id"])
    (core.DATA_DIR / "meta.json").write_text(json.dumps({"planning_week": PLANNING_WEEK.isoformat(), "now": DEMO_NOW,
                                                         "seed": SEED},
                                                        indent=2) + "\n", encoding="utf-8")

    availability, schedules = [], []
    for k in range(HISTORY_WEEKS, 0, -1):
        week = PLANNING_WEEK - dt.timedelta(weeks=k)
        marks = random_x(rng, week)
        while True:   # a past week was staffed, so drop random X's until it can be
            x_set = {(e, d, s) for e, slots in marks.items() for d, s in slots}
            result = solver.solve(week, x_set)
            if result["status"] == "ok":
                break
            e = rng.choice([e for e, slots in marks.items() if slots])
            marks[e].pop()
        availability += x_rows(week, marks)
        schedules += [{"date": core.day_date(week, d).isoformat(), "shift": s, "post": p, "employee_id": e}
                      for (d, s, p), e in sorted(result["assign"].items(),
                                                  key=lambda kv: (core.SLOT_INDEX[kv[0][:2]], kv[0][2]))]
        # written week by week: the next week's solve reads this week's Saturday night
        core.write_csv("schedules.csv", schedules, ["date", "shift", "post", "employee_id"])

    availability += x_rows(PLANNING_WEEK, PLANNING_X)
    availability += x_rows(PLANNING_WEEK + dt.timedelta(weeks=1), NEW_YEAR_X)
    core.write_csv("availability.csv", availability, ["employee_id", "date", "shift"])
    write_accounts()
    write_submissions()
    write_requests()
    print(f"employees: {len(EMPLOYEES)}, X's: {len(availability)}, published shifts: {len(schedules)}")


if __name__ == "__main__":
    main()
