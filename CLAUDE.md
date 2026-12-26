# CLAUDE.md

## Overview
AI agent that helps the shift manager of a security company build and re-plan the weekly
schedule (2 posts x 3 shifts x 7 days). A CP-SAT solver builds every schedule; the model only
translates the manager's request into tool calls and explains the result.
Full requirements: `SPEC.md`. Synthetic data. Free LLM tiers only.

## Stack
- Python 3.11, OR-Tools CP-SAT (solver), Streamlit + Altair (UI), pandas, pytest
- `openai` SDK as an OpenAI-compatible client: Google Gemini free models by default
  (`GOOGLE_API_KEY`), OpenRouter free models as the fallback (`OPENROUTER_API_KEY`)

## Code conventions
- `core.py` is the only place with the domain rules (`validate`). The solver, the tools, the UI
  and the evaluation all use it; never copy a rule elsewhere.
- Every agent tool is deterministic and returns a JSON-serializable dict; on failure it returns
  `{"error": "<message>"}` and never raises.
- The model never builds or edits a schedule: solve_schedule / validate_schedule do. It does not
  work out dates (`dates.py` does) or describe who moved (written in code from the two schedules).
- Days are `sun..sat`, shifts `morning/evening/night`, posts `control/patrol`. Hebrew only in
  text meant for people.
- Type hints on every public function.

## Structure
```
core.py            # days, shifts, posts, targets, data access, validate()
storage.py         # CSV (default, tests, eval) or Supabase (live app) for availability/submissions/schedules
solver.py          # CP-SAT model, objective weights, diagnose() for infeasible weeks
tools.py           # the 4 agent tools + in-memory drafts
dates.py           # the manager's words for dates ("tomorrow", "next Tuesday", 17.12) -> week and day
agent.py           # agent loop (max 6 model calls), system prompt, tool schemas, checks on the answer, fallback
app.py             # login, then one of the two apps
ui/manager.py      # manager app: weekly schedule (by post / by employee / backup map), chat, X sheets, fairness
ui/answers.py      # the tables under a chat answer, from the tool results
ui/employee.py     # employee app (phone): mark and send X's, see the published schedule
ui/share.py        # the WhatsApp message of a published week
ui/schedule_pdf.py # the weekly schedule as a one-page PDF (the download button)
ui/style.py        # shared CSS and renderers (board_html, page_header, tiles); colors also in .streamlit/config.toml
ui/assets/         # the logo (svg) and the browser icon (png)
data/generate.py   # synthetic data, seed 42, three months of history
supabase/          # schema.sql, atomic_writes.sql (transactions; run before deploying) + seed.py
tests/             # pytest: rules + solver, tools, storage (fake Supabase), agent loop (fake model), scorer
eval/              # questions.json (44, dev), heldout.json (18), scoring.py, run_eval.py, report.py, results/
docs/              # landing page (GitHub Pages), report.pdf, demo.mp4, demo-short.mp4, the team's guides
```

## Do / Don't
- Do read `SPEC.md` before changing a rule; expected values in tests come from the spec.
- Do keep exactly 4 agent tools.
- Do run `python data/generate.py` after changing the data generator, then `pytest -q`.
- Don't write to `data/*.csv` except through `publish_schedule` after UI confirmation.
- Don't change or delete existing tests to make code pass.
- Don't tune the agent on `eval/heldout.json`: it measures, it is not for fixing. Fixes are found
  with the development set and logged in `eval/README.md`.
- Don't commit `.env` or any API key. Don't commit directly to `main`.
- Every change goes to a branch and then through a PR to `main`: CI green and an approval from
  another team member (GitHub enforces both since 22.12.2026).

## Testing
- `ruff check .` and `pytest -q` (no API key needed; each test runs on a private copy of `data/`).
  tests/test_postgres.py needs TEST_DATABASE_URL (a throwaway PostgreSQL; CI has one), else it is skipped.
  CI runs both on every PR; main accepts changes only through a PR with CI green and a teammate's approval.
- Agent answers are measured by the evaluation set:
  `python eval/run_eval.py --model <id>` (resumable), then `python eval/report.py`.
