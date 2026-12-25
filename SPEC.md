# SPEC: shift-scheduling agent

Assignment idea #5 (shift scheduling), adapted to a real workplace: a security company that
guards a town. The structure and the rules are real; the people and their X's are synthetic.

## User and task
The shift manager builds next week's schedule from the employees' X sheet, and re-plans it
whenever something changes (someone is sick, asks for a day off, cannot come). Today this is
done by hand on a sheet; because the week has no slack at all (see below), every change means
phone calls and asking people to give up an X.

## The workplace
- Two posts, staffed 24/7: control room (חמ"ל, `control`) and patrol (סיור, `patrol`).
  Every employee can work either post.
- Three shifts a day: morning 06:00-14:00, evening ("צהריים") 14:00-22:00, night 22:00-06:00.
- A week is Sunday to Saturday: 21 shifts x 2 posts = **42 cells**.
- 9 employees: 8 full-timers in two weekend groups (A, B) and one student.
- Weekends (Friday morning to Saturday night) alternate between the groups. In its weekend
  week a full-timer works **8** shifts (5 Sunday-Thursday + 3 on the weekend); in the other
  week **2**. The student works **2** a week. 4 x 8 + 4 x 2 + 2 = **42**: supply equals demand.
- The weekend crew of a group: one pair works Fri morning, Fri night and Sat evening; the
  other works Fri evening, Sat morning and Sat night (this follows from the rest rule).
- Each employee may mark up to **5** X's a week (a whole day = 3 X's).
- X's for a week are sent and changed until **Tuesday 23:59** before it; the schedule comes out on **Wednesday**.
- A shift in the schedule can be changed until **48 hours** before it starts; after that it is locked.
- A week that has started cannot get a new schedule; its published schedule can still be changed in the shifts that are not locked.
- An employee may ask to be let off a published shift until **48 hours** before it; the manager approves (re-plan + publish) or rejects, and the employee is alerted.

## Rules
Hard (a schedule that breaks one is never shown):
1. Every cell is staffed by exactly one employee.
2. One post per shift per employee.
3. At least 8 hours rest: never two consecutive shifts, including Saturday night of the
   previous week followed by Sunday morning, and this Saturday night before a published next week. Morning + night on the same day is allowed.
4. Nobody works a shift they marked X.
5. At most target + 2 shifts a week.

Soft (the solver's objective, by weight):
- each employee at their target (10 per shift above or below);
- weekend shifts only for the group on duty (15 per shift; the student is the usual reserve);
- nights spread out (2 per night beyond 2 a week);
- when re-planning: as few changes as possible (3 per shift given to someone else, 1 per post swap).

When the week cannot be staffed, the solver finds the fewest X's to give up (100 each). For each
one, every person who marked that shift and whose X, given up, really fixes the week is listed
(checked by solving), the one with the most X's that week first.

## Tools (tools.py)
| Tool | Takes | Returns |
|---|---|---|
| `get_week` | week (`next` or a date), employee?, day?, shift? | the schedule the manager sees (the draft on the screen, else the published week), the dates, what is locked, who could step in on the shifts asked about, targets, X's, weekend group, three-month history (shifts, nights, weekend shifts) with who has the most and the fewest |
| `solve_schedule` | week, unavailable[], available[], assign[], draft_id? | a validated draft (draft_id, schedule, per-employee summary, changes, shifts_moved, what the result means in words), or `infeasible` with bottlenecks and suggestions, or why the request is not possible (an X, a rule, a locked shift and who could step in) |
| `validate_schedule` | week or draft_id, swaps[] | violations and warnings; a valid swap becomes a new draft, and later re-plans keep it |
| `publish_schedule` | draft_id, note | writes the week to schedules.csv and its X's to availability.csv (write: only after the manager confirms; refused if the week changed since the draft was built; saved in full or not at all, and a repeated click saves once) |

Names: an id, a full name or a first name. An ambiguous or unknown name returns `candidates`
and the agent asks; it never guesses. A full name the manager never wrote, for a first name two
employees share, is treated as the model's guess: the agent loop returns the candidates instead
of running the tool. After the agent asked which one, any answer that picks one counts ("Levi",
"the first one"). If the model does not ask, the question is asked in code.

Requests: `unavailable` is an X, `available` gives one up, `assign` puts someone on a shift (or on
any shift of a day), moving them from another shift if the manager said so. Every request of a
draft is kept when it is re-planned. A request against an X or a rule is refused with the reason;
the agent never gives up an X that the manager did not give up.

Dates: the model does not work them out. `dates.py` finds what the manager wrote (today, tonight,
tomorrow, "next Tuesday", 17.12, "the week of 27.12", a weekday) and adds the exact week and day to
the message, by the app's clock. A weekday alone belongs to the week on the screen. "Tonight" after
midnight is still the running night shift.

What changed is a fact, not a sentence of the model: the list of moves under an answer is written in
code from the two schedules. A proposal the manager cancelled is deleted: it cannot be continued or
published.

## Data (data/generate.py, seed 42)
`employees.csv`, `availability.csv` (one row per X), `schedules.csv` (published weeks),
`meta.json` (the planning week, 20.12.2026). Cases put in on purpose:
- two employees named Yossi;
- the planning week can be staffed, but only tightly;
- the week of 27.12.2026 cannot: on New Year's Eve (Thursday night) only one person is free.

## Correct answer (evaluation)
The schedule the agent presents is the last draft its tools returned; it passed validation and
it keeps every change the manager asked for, also in earlier messages. When there is no schedule, the agent says which
shift cannot be covered and who could give up an X. Lookups match the data files. Questions
the data cannot answer (pay, overtime, the future) are declined, without numbers or names.

## Out of scope
Salaries and overtime pay, holidays as special days, employees' personal preferences.
Stage 2: a score per shift (night, Friday, Saturday) balanced over time in the objective.
