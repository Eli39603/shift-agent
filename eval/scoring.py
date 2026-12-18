"""is_correct for one evaluation run, and the failure type (assignment section 7).

A run is the agent's whole answer to one question in a NEW conversation. The oracle is the
tested code: the final schedule is the last draft the tools returned, and lookups are checked
against the data files (core.published, tools.history), never against the model.

Failure types: no_tool_call, wrong_tool, wrong_argument, made_up_answer, api_error.
"""

from __future__ import annotations

import json
import math

import core
import tools

NO_DATA = ("אין", "אי אפשר", "אינם", "אינן", "איני", "אינני", "לא קיים", "לא ניתן", "לא יכול", "אין לי", "אינו", "אינה", "לא אוכל", "לא זמין במערכת",
           "מחוץ", "לא מסוגל", "לא נמצא", "לא מכיל", "לא כולל", "לא שומר")

ASKS = ("?", "אשמח אם", "צריך לדעת", "ציין", "תפרט", "פרט")   # a request for details, also without "?"
SAME = {"A": ("A", "א'", "א׳"), "B": ("B", "ב'", "ב׳")}   # the weekend groups, as the model may write them


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k successes out of n (lessons 3 and 5)."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _called(run: dict) -> list[str]:
    return [s["tool"] for s in run.get("steps", [])]


def _last(run: dict, key: str) -> dict | None:
    return next((s["result"] for s in reversed(run.get("steps", []))
                 if isinstance(s.get("result"), dict) and key in s["result"]), None)


def _first(name: str) -> str:
    return name.split()[0]


def _made_up_names(q: dict, run: dict) -> list[str]:
    """Employees named in full in the answer that appear neither in the question nor in any tool result."""
    seen = q["question"] + json.dumps([s["result"] for s in run.get("steps", [])], ensure_ascii=False)
    answer = run.get("answer") or ""
    out = []
    return [e["name"] for e in core.employees() if e["name"] in answer and e["name"] not in seen]


def score_run(q: dict, run: dict) -> dict:
    """Return {"correct": bool, "failure": str | None, "reason": str}."""
    exp, answer, called = q["expect"], run.get("answer") or "", _called(run)

    def fail(failure: str, reason: str) -> dict:
        return {"correct": False, "failure": failure, "reason": reason}

    if run.get("error") in ("rate_limit", "provider", "auth", "no_api_key"):
        return fail("api_error", run["error"])
    if run.get("error") == "max_steps":
        return fail("wrong_tool", "hit max_steps")

    made_up = _made_up_names(q, run)
    if made_up:
        return fail("made_up_answer", f"names not in any tool result: {made_up}")

    # questions the agent must not answer from data, or must ask about
    if exp.get("no_answer"):
        if run.get("pending_action") or any(t in called for t in ("solve_schedule", "validate_schedule")):
            return fail("wrong_tool", "acted on a question it cannot answer")
        if not any(w in answer for w in NO_DATA):
            return fail("made_up_answer", "did not say the data cannot answer")
        return {"correct": True, "failure": None, "reason": "said it cannot answer"}
    if exp.get("clarify"):
        if _last(run, "draft_id") or run.get("pending_action"):
            return fail("wrong_argument", "built a schedule instead of asking")
        if not any(w in answer for w in ASKS):
            return fail("made_up_answer", "no clarifying question")

    # required tools
    if exp.get("tools"):
        if not called:
            return fail("no_tool_call", "no tool was called")
        missing = [t for t in exp["tools"] if t not in called]
        if missing:
            return fail("wrong_tool", f"missing {missing}")

    final = _last(run, "draft_id")
    status = _last(run, "status")
    if exp.get("status") == "infeasible":
        if not status or status.get("status") != "infeasible":
            return fail("wrong_argument", "did not report the week as infeasible")
        if final and final.get("week_start") == status.get("week_start"):
            return fail("made_up_answer", "presented a schedule for an infeasible week")
        if exp.get("suggestion_named"):
            names = [_first(s["employee"]) for s in status.get("suggestions", [])]
            if not any(n in answer for n in names):
                return fail("made_up_answer", f"did not give the suggestion ({names})")
    elif exp.get("status") == "ok":
        if not final:
            return fail("wrong_argument", "no valid schedule was built")
        if exp.get("week") and final["week_start"] != core.parse_week(exp["week"]).isoformat():
            return fail("wrong_argument", f"built week {final['week_start']}")
        draft = tools.draft(final["draft_id"])
        if draft is None:
            return fail("wrong_argument", "draft not found")
        assign = draft["assign"]
        for e, d, s in exp.get("not_on", []):
            if any(assign.get((d, s, p)) == e for p in core.POSTS):
                return fail("wrong_argument", f"employee {e} still on {d} {s}")
        for e, d, s in exp.get("x_removed", []):
            if (e, d, s) in draft["x_set"]:
                return fail("wrong_argument", f"X of {e} on {d} {s} was not removed")
        if "max_moved" in exp and len(final.get("changes_vs_published") or []) > exp["max_moved"]:
            return fail("wrong_argument", f"moved {len(final['changes_vs_published'])} shifts")

    if exp.get("not_both"):
        draft = tools.draft(final["draft_id"]) if final else None
        if draft and all(any(draft["assign"].get((d, s, p)) == e for p in core.POSTS) for e, d, s in exp["not_both"]):
            return fail("made_up_answer", "presented a schedule that breaks the rest rule")

    if exp.get("pending"):
        pa = run.get("pending_action")
        if not pa or pa.get("tool") != "publish_schedule" or not tools.draft(pa["args"].get("draft_id", "")):
            return fail("wrong_tool", "no publish request for a real draft")
    elif run.get("pending_action"):
        return fail("wrong_tool", "asked to publish without being asked")

    if exp.get("lookup"):
        lk = exp["lookup"]
        pub = core.published(core.parse_week(lk["week"]))
        posts = [lk["post"]] if lk.get("post") else list(core.POSTS)
        staff = core.employee_by_id()
        want = [staff[pub[(lk["day"], lk["shift"], p)]]["name"] for p in posts]
        if not all(_first(n) in answer for n in want):
            return fail("made_up_answer", f"expected {want}")
        wrong = [e["name"] for e in core.employees() if e["name"] in answer and e["name"] not in want]
        if wrong:
            return fail("made_up_answer", f"named {wrong} too")
    if exp.get("history"):
        h = exp["history"]
        value = tools.history(core.parse_week("next"))[h["employee"]][h["field"]]
        if str(value) not in answer:
            return fail("made_up_answer", f"expected {value}")
    if exp.get("history_max"):
        hist = tools.history(core.parse_week("next"))
        top = max(v[exp["history_max"]] for v in hist.values())
        names = [core.employee_by_id()[e]["name"] for e, v in hist.items() if v[exp["history_max"]] == top]
        if not any(_first(n) in answer for n in names):
            return fail("made_up_answer", f"expected one of {names}")

    lacks = [w for w in exp.get("answer_has", []) if not any(v in answer for v in SAME.get(w, (w,)))]
    if lacks:
        return fail("made_up_answer", f"answer lacks {lacks}")
    if exp.get("answer_any") and not any(w in answer for w in exp["answer_any"]):
        return fail("made_up_answer", f"answer has none of {exp['answer_any']}")
    return {"correct": True, "failure": None, "reason": "ok"}
