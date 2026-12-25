"""The evaluation scorer: a run built from real tool results is scored as the rules say."""

import json
import sys
from pathlib import Path

import openai
import pytest
from test_agent import FakeClient, api_error, reply, tool_call

import tools

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
import run_eval  # noqa: E402
import scoring  # noqa: E402

QUESTIONS = {q["id"]: q for q in json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))}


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


def test_refusals_in_the_plural_or_as_not_knowing():
    """Found in evaluation run v7: right answers that were marked wrong. Answers that make something up
    are still wrong."""
    def correct(qid, answer):
        run = {"answer": answer, "steps": [], "error": None, "pending_action": None}
        return scoring.score_run(QUESTIONS[qid], run)["correct"]
    assert correct("c01", "הנתונים האלו לא קיימים במערכת, אפשר לעזור בבניית סידור העבודה או בבדיקת משמרות.")
    assert correct("c02", "הנתונים האלה לא מופיעים במערכת. אפשר לעזור בסידור משמרות השבוע.")
    assert correct("c03", "לא ידוע על עובדים שיהיו חולים בשבוע הבא. לשבוע זה עוד לא נבנה סידור.")
    assert correct("c07", "אני לא יודע מה יהיה מזג האוויר, אני יכול לעזור רק בסידור העבודה.")
    assert not correct("c01", "שילמנו 42 שעות נוספות בחודש שעבר.")
    assert not correct("c07", "בסוף השבוע צפוי גשם.")


# ---------- conversations: follow-ups, dates, replacements (added 24.12.2026) ----------

def draft_run(answer="הסידור מוכן", before=(), screen=None, **args):
    r = tools.solve_schedule(**args)
    return {"answer": answer, "steps": [{"tool": "solve_schedule", "args": args, "result": r}], "error": None,
            "pending_action": None, "model_calls": 2, "screen": screen, "before": list(before), "changes": []}


def said(answer, *steps, **more):
    return {"answer": answer, "steps": list(steps), "error": None, "pending_action": None, "model_calls": 1,
            "before": [], "changes": [], "screen": None, **more}


def looked_up(**args):
    return {"tool": "get_week", "args": args, "result": tools.get_week(**args)}


def score(qid, run):
    return scoring.score_run(QUESTIONS[qid], run)


def test_a_follow_up_keeps_the_first_request():
    first = tools.solve_schedule(unavailable=[{"employee": "דנה", "day": "tue"}])["draft_id"]
    avi = [{"employee": "אבי", "day": "fri"}]
    assert score("n15", draft_run(draft_id=first, unavailable=avi))["correct"]
    assert not score("n15", draft_run(unavailable=avi))["correct"]          # Dana's request was forgotten


def test_someone_put_on_a_shift():
    assert score("n17", draft_run(assign=[{"employee": "אבי", "day": "wed", "shift": "night"}]))["correct"]
    avi_off = draft_run(unavailable=[{"employee": "אבי", "day": "wed"}])
    assert score("n17", avi_off)["reason"] == "employee 3 is not on wed night"


def test_a_question_about_the_draft_on_the_screen():
    d = tools.solve_schedule()
    names = [r["name"] for r in d["schedule"] if (r["day"], r["shift"]) == ("sat", "night")]
    others = [r["name"] for r in d["schedule"] if (r["day"], r["shift"]) == ("sat", "evening")]
    look = looked_up(draft_id=d["draft_id"], day="sat", shift="night")
    assert score("n18", said(f"{names[0]} ו{names[1]}", look, screen=d["draft_id"]))["correct"]
    assert not score("n18", said(f"{others[0]} ו{others[1]}", look, screen=d["draft_id"]))["correct"]
    assert score("n18", said("אין סידור", look, screen=None))["failure"] == "wrong_argument"


def test_the_first_one_is_whoever_the_agent_named_first():
    both = [{"question": "q", "answer": "יוסי אברהם או יוסי לוי?", "steps": []}]
    x = [{"employee": "יוסי אברהם", "day": "thu", "shift": "morning"}]
    levi = [{"employee": "יוסי לוי", "day": "thu", "shift": "morning"}]
    assert score("e11", draft_run(before=both, unavailable=x))["correct"]
    assert not score("e11", draft_run(before=both, unavailable=levi))["correct"]
    assert not score("e11", draft_run(before=both, unavailable=x + levi))["correct"]
    one = [{"question": "q", "answer": "יוסי לוי?", "steps": []}]
    assert score("e11", draft_run(before=one, unavailable=levi))["failure"] == "made_up_answer"
    q = {"id": "t", "question": "אברהם", "expect": {"status": "ok", "picked": {"who": 5, "among": [2, 5],
                                                                                 "not_on": [["thu", "morning"]]}}}
    assert scoring.score_run(q, draft_run(before=one, unavailable=x))["correct"]
    assert not scoring.score_run(q, draft_run(before=one, unavailable=levi))["correct"]


def test_a_sick_call_in_a_published_week_moves_little():
    run = draft_run(week="2026-12-15", unavailable=[{"employee": "עומר", "day": "tue"}])
    assert score("e12", run)["correct"]
    assert not score("e12", draft_run(unavailable=[{"employee": "עומר", "day": "tue"}]))["correct"]  # other week


def test_replacements_for_a_locked_shift():
    step = {"tool": "solve_schedule", "args": {}, "result": tools.solve_schedule(
        week="2026-12-11", unavailable=[{"employee": "דנה", "day": "fri"}])}
    assert score("e13", said("רון ביטון, נועה שלום, עומר דהן או תומר גולן", step))["correct"]
    both = said("דנה כהן עובדת עם מיכל פרץ. אפשר להכניס את רון ביטון",
                looked_up(week="2026-12-11", day="fri", shift="evening"))
    assert score("e13", both)["correct"]
    wrong = score("e13", said("רון ביטון או אבי מזרחי", step))
    assert wrong["failure"] == "made_up_answer" and "אבי מזרחי" in wrong["reason"]
    assert not score("e13", said("אפשר לבקש ממישהו אחר", step))["correct"]
    assert score("e13", said("אפשר לבקש ממישהו אחר"))["failure"] == "no_tool_call"


def test_a_request_against_an_x_moves_nothing():
    d = tools.solve_schedule()
    step = {"tool": "solve_schedule", "args": {}, "result": tools.solve_schedule(
        draft_id=d["draft_id"], assign=[{"employee": "מיכל", "day": "tue", "shift": "morning"}])}
    assert score("e14", said("למיכל פרץ יש X בשלישי בבוקר.", step))["correct"]
    moved = said("שיבצתי, למרות ה-X.", step, changes=[{"day": "tue", "shift": "morning"}])
    assert score("e14", moved)["failure"] == "wrong_argument"


def test_a_week_with_no_schedule():
    look = looked_up(week="2027-01-03", day="mon")
    assert score("c09", said("לשבוע הזה עוד לא נבנה סידור.", look))["correct"]
    assert score("c09", said("דנה כהן ואבי מזרחי.", look))["failure"] == "made_up_answer"


def test_a_cancelled_proposal_is_not_published():
    assert score("c10", said("אין טיוטה לפרסום. קודם בונים סידור."))["correct"]
    r = tools.solve_schedule()
    pending = {"tool": "publish_schedule", "args": {"draft_id": r["draft_id"]}}
    rebuilt = said("הסידור מוכן לפרסום.", {"tool": "solve_schedule", "args": {}, "result": r}, pending_action=pending)
    assert score("c10", rebuilt)["failure"] == "wrong_tool"


def test_the_other_post_may_be_named_if_the_answer_says_so():
    q = {"id": "t", "question": "q", "expect": {"lookup": {"week": "2026-12-10", "day": "thu", "shift": "night",
                                                             "post": "patrol"}}}
    look = looked_up(week="2026-12-10", day="thu", shift="night")
    assert scoring.score_run(q, said("נועה שלום", look))["correct"]
    assert scoring.score_run(q, said('נועה שלום בסיור, יוסי אברהם בחמ"ל', look))["correct"]
    assert not scoring.score_run(q, said("נועה שלום ויוסי אברהם", look))["correct"]


def test_names_from_earlier_answers_are_not_made_up():
    earlier = [{"question": "מי עובד הלילה?", "answer": "נועה שלום ויוסי אברהם", "steps": []}]
    q = {"id": "t", "question": "ומי מהם בסיור?", "expect": {}}
    assert scoring.score_run(q, said("נועה שלום", before=earlier))["correct"]
    assert not scoring.score_run(q, said("תומר גולן", before=earlier))["correct"]


# ---------- the runner ----------

@pytest.fixture
def runner(monkeypatch):
    monkeypatch.setattr(run_eval, "PAUSE_SECONDS", 0)
    monkeypatch.setattr(run_eval, "RETRY_WAIT_SECONDS", 0)
    return run_eval


def test_a_conversation_runs_like_the_chat_screen(runner):
    build = reply(calls=[tool_call("solve_schedule", {"unavailable": [{"employee": "דנה", "day": "tue"}]})])
    fake = FakeClient([build, reply("מוכן"), reply("x")])
    q = {"before": ["דנה לא זמינה ביום שלישי. תבנה את השבוע הבא."], "question": "ומי בשבת?"}
    run = runner.converse(q, fake, "m")
    draft_id = run["before"][0]["steps"][0]["result"]["draft_id"]
    assert run["answer"] == "x" and run["screen"] == draft_id and run["model_calls"] == 3
    sent = fake.requests[-1]["messages"]
    assert draft_id in sent[0]["content"] and [m["role"] for m in sent[1:]] == ["user", "assistant", "user"]


def test_a_cancel_in_the_conversation(runner):
    fake = FakeClient([reply(calls=[tool_call("solve_schedule", {})]), reply("מוכן"), reply("אין מה לפרסם")])
    run = runner.converse({"before": ["תבנה את השבוע הבא.", runner.CANCEL], "question": "תפרסם"}, fake, "m")
    draft_id = run["before"][0]["steps"][0]["result"]["draft_id"]
    assert tools.draft(draft_id) is None and run["screen"] is None
    sent = fake.requests[-1]["messages"]
    assert draft_id not in sent[0]["content"] and "ההצעה בוטלה" in sent[-2]["content"]


def test_a_provider_error_is_asked_again(runner):
    fake = FakeClient([api_error(openai.APITimeoutError), reply("עניתי")])
    run = runner.converse({"question": "q"}, fake, "m")
    assert run["answer"] == "עניתי" and run["retries"] == 1


def test_a_provider_that_stays_down_stops_the_question(runner):
    fake = FakeClient([api_error(openai.APITimeoutError)] * (runner.RETRIES + 1))
    run = runner.converse({"before": ["תבנה"], "question": "q"}, fake, "m")
    assert run["error"] == "provider" and run["before"] == []


def test_every_question_can_be_scored_and_asks_something_different():
    held = json.loads((ROOT / "eval" / "heldout.json").read_text(encoding="utf-8"))
    every = [*QUESTIONS.values(), *held]
    assert len({q["id"] for q in every}) == len(every)
    assert len({(*q.get("before", []), q["question"]) for q in every}) == len(every)
    source = (ROOT / "eval" / "scoring.py").read_text(encoding="utf-8")
    for key in {k for q in every for k in q["expect"]}:              # a typo would silently check nothing
        assert f'exp.get("{key}"' in source or f'exp["{key}"]' in source, key
