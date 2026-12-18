"""The evaluation scorer: a run built from real tool results is scored as the rules say."""

import json
import sys
from pathlib import Path

import tools

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import scoring  # noqa: E402

QUESTIONS = {q["id"]: q for q in json.loads(
    (Path(__file__).resolve().parent.parent / "eval" / "questions.json").read_text(encoding="utf-8"))}


def run_of(answer, *calls, pending=None):
    steps = [{"tool": name, "args": args, "result": getattr(tools, name)(**args)} for name, args in calls]
    return {"answer": answer, "steps": steps, "error": None, "pending_action": pending, "model_calls": len(steps) + 1}


def test_wilson_known_values():
    lo, hi = scoring.wilson(10, 10)
    assert round(lo, 2) == 0.72 and hi == 1.0
    assert scoring.wilson(0, 0) == (0.0, 1.0)


def test_at_least_30_questions_of_three_types():
    assert len(QUESTIONS) >= 30
    assert {q["type"] for q in QUESTIONS.values()} == {"normal", "edge", "clarify"}


def test_correct_replan():
    run = run_of("הסידור מוכן", ("solve_schedule", {"unavailable": [{"employee": "דנה", "day": "tue"}]}))
    assert scoring.score_run(QUESTIONS["n02"], run)["correct"]


def test_change_not_applied_is_wrong_argument():
    run = run_of("הסידור מוכן", ("solve_schedule", {}))
    q = {"id": "t", "question": "q", "expect": {"tools": ["solve_schedule"], "status": "ok",
                                                "not_on": [[r["employee_id"], r["day"], r["shift"]]
                                                           for r in run["steps"][0]["result"]["schedule"][:1]]}}
    assert scoring.score_run(q, run)["failure"] == "wrong_argument"


def test_no_tool_call():
    run = {"answer": "בניתי", "steps": [], "error": None, "pending_action": None}
    assert scoring.score_run(QUESTIONS["n01"], run)["failure"] == "no_tool_call"


def test_infeasible_week():
    # Several people have an X on that night, and each one is an equally small fix, so the name
    # comes from the result (CI on Linux picked someone else than Windows did).
    r = tools.solve_schedule(week="2026-12-27")
    who = r["suggestions"][0]["employee"].split()[0]
    run = {"answer": f"אי אפשר לסגור את חמישי בלילה. אפשר לבקש מ{who} לוותר על ה-X.", "error": None,
           "steps": [{"tool": "solve_schedule", "args": {"week": "2026-12-27"}, "result": r}], "pending_action": None}
    assert scoring.score_run(QUESTIONS["e02"], run)["correct"]
    run["answer"] = "אי אפשר לסגור את חמישי בלילה."
    assert not scoring.score_run(QUESTIONS["e02"], run)["correct"]


def test_clarify_names_both():
    run = run_of("יש שני עובדים בשם יוסי: יוסי לוי ויוסי אברהם. למי התכוונת?",
                 ("solve_schedule", {"unavailable": [{"employee": "יוסי", "day": "sun", "shift": "morning"}]}))
    assert scoring.score_run(QUESTIONS["e03"], run)["correct"]


def test_made_up_name():
    run = run_of("עומר דהן יחליף אותה", ("get_week", {"employee": "דנה"}))
    assert scoring.score_run(QUESTIONS["n11"], run)["failure"] == "made_up_answer"


def test_no_answer_question():
    run = {"answer": "אין לי נתונים על שכר ושעות נוספות.", "steps": [], "error": None, "pending_action": None}
    assert scoring.score_run(QUESTIONS["c01"], run)["correct"]


def test_publish_without_request_fails():
    r = tools.solve_schedule()
    run = {"answer": "פורסם", "steps": [{"tool": "solve_schedule", "args": {}, "result": r}], "error": None,
           "pending_action": {"tool": "publish_schedule", "args": {"draft_id": r["draft_id"]}}}
    assert scoring.score_run(QUESTIONS["n01"], run)["failure"] == "wrong_tool"
    assert scoring.score_run(QUESTIONS["c08"], run)["correct"]


def test_lookup_checks_the_data():
    g = tools.get_week("2026-12-13")
    names = [r["name"].split()[0] for r in g["schedule"] if r["day"] == "thu" and r["shift"] == "night"]
    run = run_of(f"בלילה עבדו {names[0]} ו{names[1]}", ("get_week", {"week": "2026-12-13"}))
    assert scoring.score_run(QUESTIONS["n07"], run)["correct"]


def test_hebrew_group_letter_and_no_data_wording():
    """Found in the first evaluation run: correct answers the scorer marked wrong."""
    run = run_of("בסוף השבוע עובדת קבוצה א': דנה, יוסי, אבי ומיכל.", ("get_week", {}))
    assert scoring.score_run(QUESTIONS["n12"], run)["correct"]
    run = {"answer": "על פי הנתונים, אי אפשר לענות על שכר.", "steps": [], "error": None, "pending_action": None}
    assert scoring.score_run(QUESTIONS["c01"], run)["correct"]


def test_polite_clarification_and_other_refusals():
    """Found in evaluation run v2: a request for details without "?", and "איני יכול"."""
    run = {"answer": "אני צריך לדעת מה שמך ואיזו משמרת. אשמח אם תציין גם את היום.", "steps": [],
           "error": None, "pending_action": None}
    assert scoring.score_run(QUESTIONS["c04"], run)["correct"]
    run = {"answer": "איני יכול לענות על שאלות בנוגע למשכורות.", "steps": [], "error": None, "pending_action": None}
    assert scoring.score_run(QUESTIONS["c02"], run)["correct"]
