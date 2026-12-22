# ShiftPlanner: an AI agent for weekly shift scheduling

[עברית](README.he.md)

[![tests](https://github.com/Eli39603/shift-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/Eli39603/shift-agent/actions/workflows/tests.yml)

**Live demo:** https://shiftplanner-agent.streamlit.app (free tier: the first load after a quiet period can take a minute)

**Project page:** https://eli39603.github.io/shift-agent/ (demo video, results) · **Report:** [docs/report.pdf](docs/report.pdf)

The shift manager of a security company writes in plain Hebrew, for example "Dana can't work on
Tuesday" or "Omer is sick tomorrow, re-plan with as few changes as possible". The agent turns the
request into tool calls. An OR-Tools CP-SAT solver builds the schedule, every rule is checked
in code, and the manager sees what changed. Nothing is published until the manager confirms.

The workplace is real: a security company guarding a town, with a control room and a patrol,
three shifts a day and alternating weekends. The people and their constraints are synthetic.

![The weekly schedule after a request in the chat](docs/screenshot.jpg)

## Why this is hard by hand

- 2 posts × 3 shifts × 7 days = 42 cells a week. 9 employees: 8 full-timers in two weekend
  groups, plus a student.
- A full-timer works 8 shifts in their weekend week and 2 in the other: 4·8 + 4·2 + 2 = 42.
  Supply equals demand exactly, so there is no slack.
- The rules interact:
  - 8 hours of rest, so no back-to-back shifts, including Saturday night followed by Sunday morning;
  - up to 5 "X" marks per person per week;
  - weekend crews.
- One sick call can force a chain of swaps. Some weeks cannot be staffed at all, and then the
  manager has to know whom to ask to give up an X.

## What it does

| Request | What happens |
|---|---|
| "Build next week" | The solver builds a schedule that keeps every hard rule and meets the soft goals (shift targets, weekend group, nights spread out). |
| "Avi can't on Thursday" | The week is re-planned from the published schedule, or from the current draft, with as few moves as possible. The changed shifts are highlighted. |
| "Put Dana instead of Yossi on Sunday morning" | The manual swap is checked against every rule. A valid swap becomes a new draft. |
| A week that cannot be staffed | The agent says which shift cannot be covered and whom to ask to give up an X. It lists everyone whose X, given up, would really fix the week (each one checked by solving). |
| "Yossi can't on Sunday" (two Yossis) | The agent asks which one is meant. A code guard stops the model from picking one itself. |
| The manager moves someone by hand (Dana from Tuesday evening to Wednesday evening) | The move is kept as it is and the solver re-plans the rest of the week around it: whoever must change to keep every rule (8 hours rest, X's, shift targets) changes, and nobody else. Earlier moves in the same draft stay. The changed shifts are highlighted. |
| "Publish it" | The publish action comes back as a pending action. It is written only after the manager clicks ✅, and only if neither the week nor anyone's X's changed in the meantime. |

**Nothing changes without the manager.** Every schedule the agent builds or changes comes back
as a proposal under its answer, with the changed shifts listed and a preview. The schedule at the
top of the page changes only when the manager clicks "approve" ("cancel" leaves it as it was), and
the next request starts from the proposal still waiting, or from the approved schedule. Publishing
to the employees is a second, separate confirmation.

**Change requests.** An employee can ask, from the phone, to be let off one of their published
shifts, until 2 days before it (with an optional reason). The request lands on the manager's
"change requests" page. "Who would replace?" runs the solver on the published week with that shift
taken away (as few changes as possible, every rule kept) and shows the result; the manager then
approves and publishes it, or rejects with a note. The employee's app checks every 10 seconds and
shows the answer as a pop-up and a banner until they tap "הבנתי".

**History.** Both apps have a history tab with every week already worked, as it was published.
The manager sees the board, the per-employee view and a summary of the week (shifts against target,
nights, weekend shifts). The employee sees their own shifts highlighted on the board, and a count
of their shifts and nights over the whole period.

**Two apps behind one login.** The shift manager gets the dashboard above. Each employee gets a
phone screen that opens on a menu: next week's X's (tap up to 5 shifts you can't work, send),
a change request, the schedule with your own shifts highlighted, and history. The X's go straight to the manager's availability page, which
shows who has sent their sheet and who hasn't.

**The weekly cycle.** Employees send and change their X's until Tuesday 23:59; on Wednesday the
manager publishes next week's schedule. After Tuesday, or once the week is published, X's can only
be changed through the manager. The synthetic data is set in December 2026, so the demo runs at a
fixed time, Thursday 10.12.2026 20:00 (`now` in `data/meta.json`; `DEMO_NOW` overrides it).
A shift in the schedule can be changed until 2 days (48 hours) before it starts. After that it is
locked: re-planning keeps it as it is, a move or swap into it is refused, and a draft whose changed
shift became locked in the meantime cannot be published. Locked shifts are greyed out.

## Architecture

```mermaid
flowchart LR
    E[Employee · phone] -->|X sheet| EU[Employee app<br/>ui/employee.py]
    EU --> D
    M[Shift manager] -->|Hebrew request| UI[Manager app<br/>ui/manager.py]
    UI --> A[Agent loop<br/>agent.py]
    A <-->|tool calls| LLM[(LLM<br/>Gemini · OpenRouter)]
    A --> T[4 tools<br/>tools.py]
    T --> S[CP-SAT solver<br/>solver.py]
    T --> C[Rules: validate<br/>core.py]
    S --> C
    T --> D[(Data: CSV locally<br/>Supabase on the live app)]
    UI -->|confirm ✅| P[publish_schedule]
    P --> D
```

Design decisions:

- **The model never builds a schedule.** It translates the request into arguments. The solver
  builds the schedule and `core.validate` checks it. Every schedule shown has passed validation.
- **One source of truth for the rules.** `core.validate` is used by the solver's tests, the tools,
  the UI and the evaluation, so they cannot disagree.
- **Four tools, and one of them writes.** `get_week`, `solve_schedule` and `validate_schedule` only
  read or compute. `publish_schedule` writes, and the agent loop never runs it: it returns it as a
  pending action for the UI to confirm.
- **Guards in code where a prompt was not enough.** The evaluation found cases that a prompt rule
  did not fix (see [eval/README.md](eval/README.md)):
  - a full name the manager never wrote, used for a shared first name, returns the candidates
    instead of running the tool;
  - an identical repeated tool call gets a "do not repeat" note.
- **Deterministic solver.** One worker and a fixed seed. Infeasible weeks are explained by solving
  a relaxed model in which each X can be given up at a cost.
- **Free tiers only.** An OpenAI-compatible client works with Gemini and OpenRouter. On a 429 the
  app falls back to the next model in the list. The evaluation never falls back.

## Results

Each question runs in a new conversation at temperature 0. Correctness is decided in code, against
the data and the drafts the tools built ([eval/README.md](eval/README.md)).

| Model | Development set (R = 32) | Held-out set (R = 12, run once) | Model calls per question |
|---|---|---|---|
| gemini-3.1-flash-lite | 32/32 · Wilson 95% [0.89, 1.00] | 12/12 · [0.76, 1.00] | 1.9 |
| gemini-3.5-flash-lite | 30/32 · Wilson 95% [0.80, 0.98] | 12/12 · [0.76, 1.00] | 1.9 |

On this task the two models cannot be told apart: the intervals overlap almost entirely. Both
sets were run again after the history grew to three months (v6); 3.5-flash-lite missed two
development questions it had passed before (details in [eval/README.md](eval/README.md)), so
3.1-flash-lite stays the default. The
choice between them is cost and availability. A full run of the
development set takes about 61 calls against a free quota of 500 a day.

Both models started at 31/32 on the development set. Four documented iterations (v1→v4) fixed the
agent's failures and some scorer bugs. The held-out set was written after the last fix and run
once, so it is the unbiased estimate.

![Accuracy with Wilson intervals](eval/wilson.png)

## Run it

```bash
python -m venv .venv && .venv\Scripts\activate      # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                               # then add a free GOOGLE_API_KEY
streamlit run app.py
```

Demo login codes (synthetic): manager `0000` (or `MANAGER_PIN` in the environment); employees
`1111` (Dana), `1222` (Yossi Levi) and so on up to `1999` (Tomer). They are a demo switch between
the two apps, not real authentication.

Tests (no API key needed) and the evaluation:

```bash
pytest -q
python eval/run_eval.py --model gemini-3.1-flash-lite            # development set, resumable
python eval/run_eval.py --model gemini-3.1-flash-lite --set heldout
python eval/report.py                                            # results.md + wilson.png
```

`python data/generate.py` recreates the synthetic data (seed 42): 9 employees and the three
months of published schedules before the planning week.

Data storage. Locally everything is in the CSV files in `data/`. The live app keeps the four
tables that change while it runs (`availability`: the X's, `submissions`, `schedules`, `requests`:
the change requests) in Supabase, so X's that employees send and published schedules survive a restart. To set it up:
run `supabase/schema.sql` and then `supabase/atomic_writes.sql` in the project's SQL editor, put `STORAGE=supabase`, `SUPABASE_URL`
and `SUPABASE_KEY` (the secret key) in `.env` or in Streamlit Secrets, and copy the synthetic
data with `python supabase/seed.py` (run it again to reset the demo). Every save
is one database transaction: a week is published in full or not at all, two people who save the
same week run one after the other, and a draft built on an older version is refused.
`supabase/atomic_writes_down.sql` undoes the functions. Tests and the evaluation always use the local CSV files.

## Repository

| Path | Contents |
|---|---|
| `core.py` | Domain constants, data access, `validate()`: every rule |
| `storage.py` | CSV or Supabase backend for the tables that change at run time |
| `solver.py` | CP-SAT model and objective weights, `diagnose()` for infeasible weeks |
| `tools.py` | The four agent tools, the manager's manual move and the draft store |
| `agent.py` | Agent loop, system prompt, tool schemas, name guard, model fallback |
| `app.py` | Login, then the manager app or the employee app |
| `ui/` | `manager.py` (schedule, backup map, WhatsApp sharing, chat, X sheets, change requests, history, fairness), `employee.py` (phone: a menu that opens one page at a time: X sheet, change request, schedule, history), `style.py` (shared look) |
| `data/` | Synthetic employees, X marks, 13 published weeks (three months), demo login codes, who sent their X sheet, change requests |
| `supabase/` | `schema.sql` (tables), `atomic_writes.sql` (all-or-nothing saves) and `seed.py` (copy the synthetic data) |
| `docs/` | Landing page (GitHub Pages), report PDF, demo video, manager guide, availability rules, glossary |
| `report/` | Source of the report (`report.html`, printed to `docs/report.pdf`) |
| `scripts/` | `record_demo.py`: records the demo video against a local CSV copy of the app |
| `tests/` | 169 tests: rules and solver, tools, storage (fake Supabase, and a real PostgreSQL in CI), every page, agent loop with a fake model, scorer |
| `eval/` | Question sets, scorer, runner, report and every run's raw results |
| `SPEC.md` · `CLAUDE.md` · `PLAN.md` | Requirements, AI-assistant instructions, project plan |

## Limitations

- Drafts live in process memory: a restart drops a draft that was not published yet. X's,
  submissions, published schedules and change requests are kept in Supabase.
- The 4-digit codes are a demo switch, not real logins.
- The rules are those of one workplace. Holidays and personal preferences are out of scope.
- Fairness over time (nights and weekends over the last three months) is shown, but the solver does not
  yet balance it. That is the next step.

Course project: LLMs and AI agents, Ariel University, 2026–27.
