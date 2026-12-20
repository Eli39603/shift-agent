"""Agent loop: the model asks, the code runs the tools (lessons 5-6).

- OpenAI-compatible client: Google Gemini free models by default, OpenRouter as the other
  provider. Switching model or provider is configuration (MODELS), not code.
- At most MAX_STEPS model calls per question.
- Fallback (app only): when a model hits its rate limit (429) or its provider fails, the next
  model in MODELS answers. The evaluation never falls back: it measures one model.
- Tool errors go back to the model as observations; they never crash the loop.
- The write tool (publish_schedule) is NOT run by the loop: it comes back as `pending_action`,
  and the UI runs `execute_pending` only after the manager clicks "אשר".
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import openai
from dotenv import load_dotenv

import core
import tools

load_dotenv(Path(__file__).resolve().parent / ".env")

BASE_URL = os.getenv("BASE_URL", "https://openrouter.ai/api/v1")
DEFAULT_MODEL = os.getenv("MODEL", "")
MAX_STEPS = 6
PROVIDERS = {
    "openrouter": {"base_url": BASE_URL, "key_env": "OPENROUTER_API_KEY"},
    "google": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "key_env": "GOOGLE_API_KEY"},
}
# The models the app offers (UI requirement 6), in fallback order. The first is the default.
MODELS = {
    "gemini-3.1-flash-lite": "google",
    "gemini-3.5-flash-lite": "google",
    "nvidia/nemotron-3.5-super-vl:free": "openrouter",
    "nvidia/nemotron-3-ultra-550b-a55b:free": "openrouter",
}

SYSTEM_PROMPT = """## Context
You assist the shift manager of a security company that guards a town. There are two posts,
the control room (חמ"ל, post "control") and the patrol (סיור, post "patrol"), staffed 24/7:
three shifts a day - morning 06-14, evening ("צהריים") 14-22, night 22-06 - so 42 cells a week
(Sunday to Saturday). 9 employees: 8 full-timers in two weekend groups (A, B) that take turns,
one weekend each; a full-timer works 8 shifts in their weekend week and 2 in the other.
One student works 2 shifts a week. Each employee marks X on shifts they cannot work.
Hard rules: every cell staffed, one post per shift, 8 hours rest (never two consecutive
shifts, also Saturday night -> Sunday morning), nobody on their X, at most target + 2 shifts.
Today is {today}. "Next week" / "השבוע הבא" is the planning week starting {planning}.

## Goal
Help the manager build and fix the weekly schedule. The solver builds schedules; you never
build or change a schedule yourself.

## Constraints
- To build or re-plan a week, call solve_schedule. Pass what the manager says as changes:
  someone cannot work -> `unavailable`; someone can after all -> `available`. A whole day
  = omit `shift`. Days are sun, mon, tue, wed, thu, fri, sat.
- Continuing the same conversation ("and also ..."), pass the latest `draft_id` from the
  earlier results so the earlier changes are kept.
- A specific swap the manager asks for ("put Dana instead of Yossi on Sunday morning"):
  call validate_schedule with the swap. If it breaks a rule, explain which, and offer to let
  the solver find a valid replacement (solve_schedule with the person unavailable).
- Questions about who works when, X's, targets or past nights: call get_week.
- Pass employee names to the tools exactly as the manager wrote them. Never complete a first
  name into a full name yourself, even after reading the staff list: two employees may share it.
- If a tool returns `candidates` (an ambiguous or unknown name), do not guess: list them and
  ask which one the manager meant.
- If solve_schedule returns "infeasible": say which shift cannot be covered and why (from
  `bottlenecks`), and give the `suggestions` (who could give up an X). Never present a schedule.
- Every name, shift and number in the answer must come from a tool result.
- When re-planning, describe ONLY the moves listed in changes_vs_draft (or changes_vs_published).
  If shifts_moved is 0, say the schedule did not change and why (the `note`). Never describe a
  replacement that is not in that list.
- Call publish_schedule only when the manager explicitly asks to approve / publish a draft.
- If the data cannot answer the question (salaries, overtime pay, the future), say so.

## Format
Answer in plain Hebrew, short. Use Hebrew day and shift names, never field names like
draft_id or employee_id. Write the way a shift manager talks to a colleague: no greeting, no
"I'd be happy to help", no apology, no exclamation marks, no emojis. If you cannot do
something, say so in one sentence and say what you can do instead.
The app shows the schedule table, so do NOT write the schedule: write 2-4 sentences - what
changed, who is affected, and any warning.
"""

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "get_week",
        "description": ("Read a week: employees, their targets and X's, the weekend group on duty, the published "
                        "schedule (if any) and "
                        "each employee's shifts, nights and weekend shifts in the last three months."),
        "parameters": {"type": "object", "properties": {
            "week": {"type": "string", "description": "'next' (default) or any date YYYY-MM-DD in the week"},
            "employee": {"type": "string", "description": "Only this employee (name or first name)"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "solve_schedule",
        "description": ("Build the week's schedule with the solver, after availability changes. Returns a validated "
                        "draft (draft_id, schedule, per-employee summary, changes) or status 'infeasible' with the "
                        "bottlenecks and suggestions. A published week is changed as little as possible."),
        "parameters": {"type": "object", "properties": {
            "week": {"type": "string", "description": "'next' (default) or a date YYYY-MM-DD"},
            "unavailable": {"type": "array", "description": "New X's: who cannot work when", "items": {
                "type": "object", "properties": {
                    "employee": {"type": "string"},
                    "day": {"type": "string", "enum": list(core.DAYS)},
                    "shift": {"type": "string", "enum": list(core.SHIFTS), "description": "Omit for the whole day"}},
                "required": ["employee", "day"]}},
            "available": {"type": "array", "description": "X's to remove: who can work after all", "items": {
                "type": "object", "properties": {
                    "employee": {"type": "string"},
                    "day": {"type": "string", "enum": list(core.DAYS)},
                    "shift": {"type": "string", "enum": list(core.SHIFTS)}},
                "required": ["employee", "day"]}},
            "draft_id": {"type": "string", "description": "Continue from this earlier draft"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "validate_schedule",
        "description": ("Check a schedule against every rule: a draft (draft_id) or the published week, after manual "
                        "swaps. Returns violations and warnings; a valid swap becomes a new draft."),
        "parameters": {"type": "object", "properties": {
            "week": {"type": "string", "description": "'next' (default) or a date, when there is no draft_id"},
            "draft_id": {"type": "string"},
            "swaps": {"type": "array", "items": {
                "type": "object", "properties": {
                    "day": {"type": "string", "enum": list(core.DAYS)},
                    "shift": {"type": "string", "enum": list(core.SHIFTS)},
                    "employee_in": {"type": "string", "description": "Who takes the shift"},
                    "employee_out": {"type": "string", "description": "Who is replaced"},
                    "post": {"type": "string", "enum": list(core.POSTS), "description": "When no employee_out"}},
                "required": ["day", "shift", "employee_in"]}}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "publish_schedule",
        "description": "Publish a draft as the week's schedule. Write action: the manager must confirm in the UI.",
        "parameters": {"type": "object", "properties": {
            "draft_id": {"type": "string"},
            "note": {"type": "string", "description": "Up to 300 characters"}},
            "required": ["draft_id"]}}},
]

READ_TOOLS = {"get_week": tools.get_week, "solve_schedule": tools.solve_schedule,
              "validate_schedule": tools.validate_schedule}
WRITE_TOOLS = {"publish_schedule": tools.publish_schedule}

FRIENDLY = {
    "no_api_key": "לא הוגדר מפתח API. יש להוסיף GOOGLE_API_KEY או OPENROUTER_API_KEY לקובץ ‎.env.",
    "rate_limit": "כל המודלים הזמינים הגיעו למגבלת הבקשות (429). נסו שוב בעוד דקה, או מחר כשהמכסה מתאפסת.",
    "auth": "מפתח ה-API נדחה על ידי הספק. בדקו את המפתח בקובץ ‎.env או ב-Secrets של Streamlit.",
    "provider": "אין כרגע חיבור לספק המודל. נסו שוב בעוד רגע.",
    "max_steps": "לא הצלחתי להשלים את התשובה בתוך מגבלת הצעדים. נסו לנסח את הבקשה בצורה ממוקדת יותר.",
    "empty": "לא התקבלה תשובה מהמודל. נסו שוב.",
}
API_ERRORS = ("rate_limit", "provider", "auth")   # provider-side failures that allow a fallback


def system_prompt(today: dt.date | None = None) -> str:
    planning = core.parse_week("next")
    return SYSTEM_PROMPT.replace("{today}", (today or dt.date.today()).isoformat()) \
                        .replace("{planning}", planning.isoformat())


def make_client(model: str | None = None) -> openai.OpenAI | None:
    """Client for the model's provider (OpenRouter if unknown); None when its key is missing."""
    provider = PROVIDERS[MODELS.get(model, "openrouter")]
    key = os.getenv(provider["key_env"])
    if not key:
        return None
    return openai.OpenAI(api_key=key, base_url=provider["base_url"], max_retries=0)


def _names_in(args: dict) -> list[str]:
    """The employee names the manager is expected to give. Not employee_out: that is whoever the
    schedule has on the shift, which the model rightly reads from the draft (evaluation run v3)."""
    items = [args, *(args.get("unavailable") or []), *(args.get("available") or []), *(args.get("swaps") or [])]
    return [str(i[k]) for i in items if isinstance(i, dict)
            for k in ("employee", "employee_in") if i.get(k) and not str(i[k]).isdigit()]


def _guessed_name(args: dict, said: str) -> dict | None:
    """A full name the manager never wrote, for a first name two employees share, is the model's
    guess (seen in evaluation: "יוסי" became "יוסי לוי"). Ask instead of running the tool."""
    staff = core.employees()
    for name in _names_in(args):
        e, _ = core.find_employee(name)
        if e is None or e["name"] in said or e["name"].split()[-1] in said:
            continue
        first = e["name"].split()[0]
        same = [s for s in staff if s["name"].split()[0] == first]
        if len(same) > 1:
            return {"error": f"המנהל כתב רק {first}, ויש כמה עובדים בשם הזה", "clarify": True,
                    "candidates": [{"employee_id": s["employee_id"], "name": s["name"]} for s in same]}
    return None


def _call_tool(name: str, raw_args: str, said: str = "") -> tuple[dict, dict]:
    """Run a read tool. Returns (args, result); any problem becomes {"error": ...}.
    `said` is the manager's own text in this conversation, to catch guessed names."""
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
    except (json.JSONDecodeError, ValueError) as e:
        return {}, {"error": f"invalid JSON arguments: {e}"}
    func = READ_TOOLS.get(name)
    if func is None:
        return args, {"error": f"unknown tool '{name}'"}
    if name != "get_week" and (guess := _guessed_name(args, said)):
        return args, guess
    try:
        return args, func(**args)
    except TypeError as e:
        return args, {"error": f"wrong arguments for {name}: {e}"}
    except Exception as e:  # a tool must never crash the loop
        return args, {"error": f"{name} failed: {e}"}


def _result(answer, steps, error=None, pending=None, model_calls=0) -> dict:
    return {"answer": answer, "steps": steps, "error": error, "pending_action": pending,
            "model_calls": model_calls}


def earlier_results(steps: list[dict]) -> str:
    """The latest draft from earlier answers, as a system-prompt section. The chat history
    carries only text, so without it a follow-up ("and also...") would lose the draft."""
    latest = next((s["result"] for s in reversed(steps)
                   if isinstance(s.get("result"), dict) and s["result"].get("draft_id")), None)
    if not latest:
        return ""
    brief = {k: latest.get(k) for k in ("draft_id", "week_start", "changes_applied", "summary")}
    return ("\n## Earlier tool results\nThe latest draft in this conversation. Pass its draft_id to "
            "continue from it; call the tools again for anything not here.\n" + json.dumps(brief, ensure_ascii=False))


def run_agent(history: list[dict], client=None, model: str | None = None, max_steps: int = MAX_STEPS,
              fallback: bool = False, earlier_steps: list[dict] | None = None,
              today: dt.date | None = None) -> dict:
    """Answer the last user message. Returns {"answer", "steps": [{tool, args, result}], "error",
    "pending_action", "model_calls", "model" (the one that answered), "skipped"}."""
    model = model or DEFAULT_MODEL or next(iter(MODELS))
    chain = [model] + ([m for m in MODELS if m != model] if fallback else [])
    prompt = system_prompt(today) + earlier_results(earlier_steps or [])
    r, used, skipped, calls = None, None, [], 0
    for m in chain:
        c = client or make_client(m)
        if c is None:
            skipped.append(m)
            continue
        r = _run_once(history, c, m, max_steps, prompt)
        calls += r["model_calls"]
        if r["error"] not in API_ERRORS:
            used = m
            break
        skipped.append(m)
    if r is None:
        r = _result(FRIENDLY["no_api_key"], [], "no_api_key")
    r.update(model_calls=calls, model=used, skipped=skipped)
    return r


def _run_once(history: list[dict], client, model: str, max_steps: int, prompt: str) -> dict:
    """The agent loop on one model."""
    messages = [{"role": "system", "content": prompt}, *history]
    said = " ".join(m["content"] for m in history if m["role"] == "user")
    steps = []
    for calls_made in range(1, max_steps + 1):
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, tools=TOOL_SCHEMAS, temperature=0)
        except openai.RateLimitError:
            return _result(FRIENDLY["rate_limit"], steps, "rate_limit", None, calls_made)
        except openai.AuthenticationError:
            return _result(FRIENDLY["auth"], steps, "auth", None, calls_made)
        except (openai.APIConnectionError, openai.APIStatusError):
            return _result(FRIENDLY["provider"], steps, "provider", None, calls_made)

        msg = response.choices[0].message
        calls = msg.tool_calls or []
        if not calls:
            return _result(msg.content or FRIENDLY["empty"], steps, None, None, calls_made)

        messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
            {"id": c.id, "type": "function",
             "function": {"name": c.function.name, "arguments": c.function.arguments},
             # Gemini requires its thought_signature back with each tool call.
             **({"extra_content": c.extra_content} if getattr(c, "extra_content", None) else {})}
            for c in calls]})

        for c in calls:
            if c.function.name in WRITE_TOOLS:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                text = msg.content or "הסידור מוכן לפרסום. יש ללחוץ \"אשר\" כדי לפרסם אותו."
                return _result(text, steps, None, {"tool": c.function.name, "args": args}, calls_made)
            args, result = _call_tool(c.function.name, c.function.arguments, said)
            if any(s["tool"] == c.function.name and s["args"] == args for s in steps):
                # seen in evaluation: the model repeated a failing call until max_steps
                result = {**result, "note": "You already made this exact call and got this result. "
                                            "Do not repeat it: answer the manager now."}
            steps.append({"tool": c.function.name, "args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": c.id,
                             "content": json.dumps(result, ensure_ascii=False)})

    return _result(FRIENDLY["max_steps"], steps, "max_steps", None, max_steps)


def execute_pending(action: dict) -> dict:
    """Run a confirmed write action. Called by the UI only after the manager clicks "אשר"."""
    func = WRITE_TOOLS.get(action.get("tool"))
    if func is None:
        return {"error": f"'{action.get('tool')}' is not a confirmable write action"}
    try:
        return func(**action.get("args", {}))
    except TypeError as e:
        return {"error": f"wrong arguments: {e}"}
