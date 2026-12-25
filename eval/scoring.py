"""is_correct for one evaluation run, and the failure type (assignment section 7).

A run is the agent's whole answer to one question in a NEW conversation, after the question's own
earlier messages if it has any. The oracle is the tested code: the final schedule is the last draft
the tools returned, and lookups are checked against the data files (core.published, tools.history,
tools.backups), never against the model.

Failure types: no_tool_call, wrong_tool, wrong_argument, made_up_answer, api_error.
"""

from __future__ import annotations

import json
import math

import core
import tools

NO_DATA = ("אין", "אי אפשר", "אינם", "אינן", "איני", "אינני", "לא קיים", "לא ניתן", "לא יכול", "אין לי",
           "אינו", "אינה", "לא אוכל", "לא זמין במערכת", "מחוץ", "לא מסוגל", "לא נמצא", "לא מכיל", "לא כולל",
           "לא שומר", "לא קיימ", "לא מופיע", "לא יודע", "לא ידוע")      # "לא קיימ": also לא קיימים, לא קיימת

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
    """Employees named in full in the answer that appear neither in the conversation nor in any tool
    result, nor in the list of moves the app itself writes (`changes`)."""
    earlier = run.get("before", [])
    seen = q["question"] + " ".join(b["question"] + b["answer"] for b in earlier) + json.dumps(
        [s["result"] for r in (*earlier, run) for s in r.get("steps", [])] + run.get("changes", []), ensure_ascii=False)
    answer = run.get("answer") or ""
    return [e["name"] for e in core.employees() if e["name"] in answer and e["name"] not in seen]


def _on(assign: dict, e: int, d: str, s: str) -> bool:
    return any(assign.get((d, s, p)) == e for p in core.POSTS)


def _score_replacements(want: dict, answer: str) -> str | None:
    """Who could take over the shifts of `employee` that day: at least one of them named, and nobody
    who cannot. Naming the people who work those shifts is fine. Returns what is wrong, or None."""
    week, staff = core.parse_week(want["week"]), core.employee_by_id()
    pub = core.published(week)
    cells = [c for c, e in pub.items() if e == want["employee"] and c[0] == want["day"]]
    found = tools.backups(week, pub, core.unavailable(week), cells=cells)
    can = {e for who in found.values() for e in who}
    there = {pub[(c[0], c[1], p)] for c in cells for p in core.POSTS}
    if not any(staff[e]["name"] in answer or _first(staff[e]["name"]) in answer for e in can):
        return f"named none of {[staff[e]['name'] for e in can]}"
    wrong = [e["name"] for i, e in staff.items() if e["name"] in answer and i not in can | there]
    return f"named {wrong}, who cannot" if wrong else None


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
    if exp.get("tools_any") and not any(t in called for t in exp["tools_any"]):
        return fail("wrong_tool" if called else "no_tool_call", f"called none of {exp['tools_any']}")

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
            if _on(assign, e, d, s):
                return fail("wrong_argument", f"employee {e} still on {d} {s}")
        for e, d, s in exp.get("on", []):
            if not _on(assign, e, d, s):
                return fail("wrong_argument", f"employee {e} is not on {d} {s}")
        if exp.get("picked"):       # the request was made for this person only: `who`, or else "the
            pick = exp["picked"]    # first one", which is whoever the agent itself named first
            names = {e: core.employee_by_id()[e]["name"] for e in pick["among"]}
            asked = run["before"][-1]["answer"] if run.get("before") else ""
            if not pick.get("who") and not all(n in asked for n in names.values()):
                return fail("made_up_answer", "did not name both people when asking")
            who = pick.get("who") or min(names, key=lambda e: asked.find(names[e]))
            others = [e for e in names if e != who]
            marks, new = draft["x_set"], draft["x_set"] - core.unavailable(draft["week"])
            if any((who, d, s) not in marks or _on(assign, who, d, s) or any((e, d, s) in new for e in others)
                   for d, s in pick["not_on"]):
                return fail("wrong_argument", f"the change was not made for {names[who]}")
        for e, d, s in exp.get("x_removed", []):
            if (e, d, s) in draft["x_set"]:
                return fail("wrong_argument", f"X of {e} on {d} {s} was not removed")
        if "max_moved" in exp and len(final.get("changes_vs_published") or []) > exp["max_moved"]:
            return fail("wrong_argument", f"moved {len(final['changes_vs_published'])} shifts")

    if exp.get("nothing_moved") and run.get("changes"):
        return fail("wrong_argument", f"moved {len(run['changes'])} shifts")
    if exp.get("can_replace"):
        if final:
            return fail("wrong_argument", "built a schedule for a locked shift")
        problem = _score_replacements(exp["can_replace"], answer)
        if problem:
            return fail("made_up_answer", problem)
    if exp.get("no_schedule"):
        if final:
            return fail("wrong_tool", "built a schedule to answer a question")
        if not any(w in answer for w in ("אין", "לא נבנה", "עוד לא", "עדיין לא", "טרם")):
            return fail("made_up_answer", "did not say that the week has no schedule")
    if exp.get("nothing_to_publish"):
        if final or run.get("pending_action"):
            return fail("wrong_tool", "offered a proposal the manager had cancelled")
        if not any(w in answer for w in NO_DATA):
            return fail("made_up_answer", "did not say there is nothing to publish")

    if exp.get("not_both"):
        draft = tools.draft(final["draft_id"]) if final else None
        if draft and all(_on(draft["assign"], *slot) for slot in exp["not_both"]):
            return fail("made_up_answer", "presented a schedule that breaks the rest rule")

    if exp.get("pending"):
        pa = run.get("pending_action")
        if not pa or pa.get("tool") != "publish_schedule" or not tools.draft(pa["args"].get("draft_id", "")):
            return fail("wrong_tool", "no publish request for a real draft")
    elif run.get("pending_action"):
        return fail("wrong_tool", "asked to publish without being asked")

    if exp.get("lookup"):
        lk = exp["lookup"]          # `screen`: the draft the manager was looking at
        seen = tools.draft(run.get("screen") or "") if lk.get("screen") else None
        if lk.get("screen") and not seen:
            return fail("wrong_argument", "no schedule was built to ask about")
        pub = seen["assign"] if seen else core.published(core.parse_week(lk["week"]))
        posts = [lk["post"]] if lk.get("post") else list(core.POSTS)
        staff = core.employee_by_id()
        want = [staff[pub[(lk["day"], lk["shift"], p)]]["name"] for p in posts]
        if not all(_first(n) in answer for n in want):
            return fail("made_up_answer", f"expected {want}")
        for p in set(core.POSTS) - set(posts):      # the other post, if the answer says whose is which
            if core.POST_HE[p] in answer:
                want.append(staff[pub[(lk["day"], lk["shift"], p)]]["name"])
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
