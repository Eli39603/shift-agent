"""The weekly schedule as an optimization problem (OR-Tools CP-SAT).

Hard constraints are the rules of core.validate. Among the schedules that keep them, the
objective prefers, by weight:
- each employee at their weekly target (8 / 2 for full-timers by weekend group, 2 for the student);
- weekend shifts only for the group on duty;
- nights spread out (no more than 2 a week per person when possible);
- when re-planning a published week, as few changes as possible.

When no schedule keeps the hard rules, `diagnose` explains why: the shifts that do not have
two available people, and the smallest set of X's that, if given up, makes the week possible.
One search worker and a fixed seed, so the same input always gives the same schedule.
"""

from __future__ import annotations

import datetime as dt

from ortools.sat.python import cp_model

import core

W_TARGET = 10    # per shift above or below the weekly target
W_WEEKEND = 15   # per weekend shift outside the weekend group on duty
W_NIGHTS = 2     # per night beyond 2 in the week
W_MOVE = 3       # per published shift given to someone else (re-planning)
W_POST = 1       # same person and shift, other post (re-planning)
W_RELEASE = 100  # per X given up (diagnosis only)
NIGHTS_OK = 2
TIME_LIMIT = 10.0


def solve(week: dt.date, x_marks: set, base: dict | None = None, relax: bool = False,
          pins: dict | None = None, blocked: set | None = None, must: set | None = None) -> dict:
    """Return {"status": "ok" | "infeasible" | "timeout", "assign": {(day, shift, post): id}, "released": [...]}.
    "infeasible" is proven; "timeout" means no answer within TIME_LIMIT, so nothing is known.
    `base` is a published schedule to stay close to. With relax=True the X's become soft
    (each one given up costs W_RELEASE), which is how `diagnose` finds the fewest to release.
    The manager's own moves are hard: `pins` {(day, shift, post): id} must stay as they are,
    `blocked` {(id, day, shift)} must not work that shift (without becoming an X), and `must`
    {(id, day, shift)} work that shift at either post (shift None: any shift that day)."""
    staff = core.employees()
    ids = [e["employee_id"] for e in staff]
    group = core.weekend_group(week)
    late, early = core.worked_last_night_before(week), core.works_first_morning_after(week)
    m = cp_model.CpModel()

    x = {(e, c): m.NewBoolVar(f"x{e}_{c}") for e in ids for c in core.CELLS}
    work = {}
    for e in ids:
        for d, s in core.SLOTS:
            w = m.NewBoolVar(f"w{e}_{d}_{s}")
            m.Add(w == sum(x[e, (d, s, p)] for p in core.POSTS))   # at most one post per shift
            work[e, (d, s)] = w
    for c in core.CELLS:
        m.AddExactlyOne(x[e, c] for e in ids)
    for c, e in (pins or {}).items():
        if e in ids:
            m.Add(x[e, c] == 1)
    for e, d, s in blocked or ():
        if e in ids:
            m.Add(work[e, (d, s)] == 0)
    for e, d, s in must or ():
        if e in ids:
            m.Add(sum(work[e, (d, t)] for t in ([s] if s else core.SHIFTS)) >= 1)

    cost, released = [], []
    for emp in staff:
        e = emp["employee_id"]
        for i in range(len(core.SLOTS) - 1):                        # 8 hours rest
            m.Add(work[e, core.SLOTS[i]] + work[e, core.SLOTS[i + 1]] <= 1)
        if e in late:
            m.Add(work[e, core.SLOTS[0]] == 0)
        if e in early:
            m.Add(work[e, core.SLOTS[-1]] == 0)
        for slot in core.SLOTS:
            if (e, *slot) in x_marks:
                if relax:
                    released.append(((e, *slot), work[e, slot]))
                    cost.append(W_RELEASE * work[e, slot])
                else:
                    m.Add(work[e, slot] == 0)

        t = core.target(emp, week)
        n = sum(work[e, slot] for slot in core.SLOTS)
        m.Add(n <= t + core.MAX_EXTRA)
        over, under = m.NewIntVar(0, core.MAX_EXTRA, ""), m.NewIntVar(0, t, "")
        m.Add(n - t == over - under)
        cost += [W_TARGET * over, W_TARGET * under]
        if emp["weekend_group"] != group:
            cost.append(W_WEEKEND * sum(work[e, sl] for sl in core.SLOTS if core.is_weekend(sl[0])))
        extra_nights = m.NewIntVar(0, 7, "")
        m.Add(extra_nights >= sum(work[e, (d, "night")] for d in core.DAYS) - NIGHTS_OK)
        cost.append(W_NIGHTS * extra_nights)

    for (d, s, p), e in (base or {}).items():
        if e in ids:
            cost.append(W_MOVE * (1 - work[e, (d, s)]))
            cost.append(W_POST * (work[e, (d, s)] - x[e, (d, s, p)]))

    m.Minimize(sum(cost))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = TIME_LIMIT
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        proven = status == cp_model.INFEASIBLE
        return {"status": "infeasible" if proven else "timeout", "assign": {}, "released": []}
    assign = {c: e for (e, c), v in x.items() if solver.Value(v)}
    return {"status": "ok", "assign": assign, "optimal": status == cp_model.OPTIMAL,
            "released": [key for key, v in released if solver.Value(v)]}


def bottlenecks(week: dt.date, x_marks: set) -> list[dict]:
    """Shifts with fewer than two people who can work them (X's and the rest rule over
    the week's edges)."""
    ids = [e["employee_id"] for e in core.employees()]
    late, early = core.worked_last_night_before(week), core.works_first_morning_after(week)
    last = len(core.SLOTS) - 1
    out = []
    for i, (d, s) in enumerate(core.SLOTS):
        free = [e for e in ids if (e, d, s) not in x_marks and not (i == 0 and e in late)
                and not (i == last and e in early)]
        if len(free) < len(core.POSTS):
            out.append({"day": d, "shift": s, "available": free, "missing": len(core.POSTS) - len(free)})
    return out


def diagnose(week: dt.date, x_marks: set) -> dict:
    """Why the week cannot be staffed, and the fewest X's to give up so that it can."""
    relaxed = solve(week, x_marks, relax=True)
    return {"bottlenecks": bottlenecks(week, x_marks), "release": relaxed["released"],
            "assign_if_released": relaxed["assign"]}
