"""The chat on the manager's screen, clicked through with a scripted model: what the manager sees
after an answer, a proposal that is cancelled, and the tables next to the answers."""

import pytest
from test_agent import FakeClient, reply, tool_call
from test_pages import assert_ok, run_app

import agent
import core
import tools
from ui import answers, manager


@pytest.fixture
def model(monkeypatch):
    """Scripts the model: model(reply, ...) sets what it answers next."""
    fake = FakeClient([])
    monkeypatch.setattr(agent, "make_client", lambda name: fake)

    def script(*replies):
        fake.replies = list(replies)
        return fake
    return script


def ask(at, text: str):
    at.chat_input[0].set_value(text).run()
    assert_ok(at, text)
    return at


def build(**args):
    return reply(calls=[tool_call("solve_schedule", args)])


def all_text(at) -> str:
    return "\n".join(str(e.value) for kind in (at.markdown, at.caption, at.info, at.error, at.warning) for e in kind)


def click(at, label: str):
    next(b for b in at.button if b.label == label).click().run()
    assert_ok(at, label)
    return at


def test_the_screen_before_the_first_question():
    at = run_app(user={"role": "manager"})
    assert 3 <= sum(b.key.startswith("ex") for b in at.button if b.key) <= 5      # assignment, UI requirement 2
    picker = next(s for s in at.selectbox if s.label == "מודל")
    assert list(picker.options) == list(agent.COMPARED)                            # requirement 6
    assert "חמישי, 10.12.2026, 20:00" in all_text(at)


def test_an_example_button_is_asked_and_answered(model):
    model(reply(calls=[tool_call("get_week", {"week": "2026-12-11", "day": "fri", "shift": "night"})]),
          reply("מחר בלילה עובדים אבי מזרחי ויוסי לוי."))
    at = click(run_app(user={"role": "manager"}), manager.EXAMPLES[1])
    assert [m["role"] for m in at.session_state["messages"]] == ["user", "assistant"]
    table = at.table[0].value
    assert list(table["עובד"]) == ["אבי מזרחי", "יוסי לוי"] and set(table["תאריך"]) == {"11.12"}
    assert "רון ביטון" in table["יכולים להחליף"][0]


def test_the_question_is_on_the_screen_while_the_agent_works(model, monkeypatch):
    seen = []
    real = manager.render_message
    monkeypatch.setattr(manager, "render_message", lambda m, q: (seen.append(m["content"]), real(m, q)))
    monkeypatch.setattr(agent, "run_agent", lambda *a, **k: seen.append("AGENT") or agent._result("עניתי", []))
    ask(run_app(user={"role": "manager"}), "שאלה")
    assert seen.index("שאלה") < seen.index("AGENT")


def test_a_crash_in_the_agent_is_a_message_and_not_an_endless_wait(monkeypatch):
    monkeypatch.setattr(agent, "run_agent", lambda *a, **k: 1 / 0)
    at = ask(run_app(user={"role": "manager"}), "שאלה")
    assert "משהו השתבש" in all_text(at) and at.session_state["asking"] is False


def test_a_cancelled_proposal_is_gone_for_good(model):
    model(build(unavailable=[{"employee": "דנה", "day": "tue"}]), reply("נבנה סידור"))
    at = ask(run_app(user={"role": "manager"}), "דנה לא יכולה ביום שלישי. תבנה את השבוע הבא.")
    draft_id = at.session_state["proposal"]["draft_id"]
    at.button(key="cancel_proposal").click().run()
    assert tools.draft(draft_id) is None and "אין כרגע טיוטה" in all_text(at)
    fake = model(reply(calls=[tool_call("publish_schedule", {"draft_id": draft_id})]), reply("אין מה לפרסם"))
    ask(at, "תפרסם")
    assert at.session_state["pending"] is None and not any(b.label == "✅ אשר" for b in at.button)
    assert draft_id not in fake.requests[-1]["messages"][0]["content"]


def test_a_cancelled_change_leaves_the_approved_draft(model):
    at = click(run_app(user={"role": "manager"}), "בניית סידור")
    first = at.session_state["draft_id"]
    model(build(draft_id=first, unavailable=[{"employee": "אבי", "day": "wed"}]), reply("בוצע"))
    ask(at, "אבי לא יכול ברביעי")
    at.button(key="cancel_proposal").click().run()
    assert at.session_state["draft_id"] == first and tools.draft(first)
    fake = model(reply("x"))
    ask(at, "מי עובד בשבת?")
    assert f'"draft_id": "{first}"' in fake.requests[-1]["messages"][0]["content"]


def test_a_change_shows_what_moved_and_waits_for_approval(model):
    model(build(week="2026-12-15", unavailable=[{"employee": "עומר", "day": "tue"}]), reply("בוצע."))
    at = ask(run_app(user={"role": "manager"}), "עומר חולה ביום שלישי הקרוב")
    text = all_text(at)
    assert "מה השתנה" in text and "הסוכן מציע שינוי של 2 משבצות" in text
    assert len(at.table[0].value) == 2 and list(at.table[0].value.columns)[-2:] == ["לפני", "אחרי"]
    at.button(key="approve_proposal").click().run()
    click(at, "פרסום הסידור")
    click(at, "✅ אשר")
    omar = 8
    assert not any(e == omar and d == "tue" for (d, _s, _p), e in core.published(core.parse_week("2026-12-15")).items())


def test_a_failed_request_says_that_nothing_changed(model):
    model(build(week="2026-12-11", unavailable=[{"employee": "דנה", "day": "fri"}]), reply("המשמרת נעולה, אי אפשר."))
    at = ask(run_app(user={"role": "manager"}), "דנה חולה מחר")
    assert "הסידור לא השתנה." in all_text(at) and at.session_state["proposal"] is None


def test_nothing_to_approve_when_nothing_changed(model):
    at = click(run_app(user={"role": "manager"}), "בניית סידור")
    draft_id = at.session_state["draft_id"]
    (day, shift, _p), who = next(iter(tools.draft(draft_id)["assign"].items()))
    name = core.employee_by_id()[who]["name"]
    model(build(draft_id=draft_id, assign=[{"employee": name, "day": day, "shift": shift}]), reply("כבר שם"))
    ask(at, f"תשבץ את {name}")
    assert at.session_state["proposal"] is None and at.session_state["draft_id"] == draft_id
    assert "הסידור לא השתנה" in all_text(at)


# ---------- the tables next to an answer ----------

def read(**args) -> list[dict]:
    return [{"tool": "get_week", "args": args, "result": tools.get_week(**args)}]


def test_table_of_a_shift():
    (caption, df), = answers.tables(read(week="2026-12-14", day="mon", shift="night"), "מי עובד ביום שני בלילה?")
    assert "הסידור שפורסם" in caption and set(df["עובד"]) == {"דנה כהן", "אבי מזרחי"}
    assert "יכולים להחליף" not in df.columns                                       # not asked
    (_, df), = answers.tables(read(week="2026-12-14", day="mon", shift="night"), "מי יכול להחליף ביום שני בלילה?")
    assert "יוסי לוי" in df["יכולים להחליף"][0]


def test_table_of_who_did_most():
    (_, df), = answers.tables(read(), "מי עשה הכי הרבה לילות בשלושת החודשים האחרונים?")
    assert df.iloc[0]["עובד"] == "נועה שלום" and df.iloc[0]["לילות"] == 23 and len(df) == 9
    (_, df), = answers.tables(read(), "ומי עשה הכי מעט לילות?")
    assert df["לילות"].is_monotonic_increasing


def test_table_of_x_marks():
    (_, df), = answers.tables(read(employee="רון ביטון"), "על אילו משמרות סימן רון ביטון X בשבוע הבא?")
    marks = {(core.DAY_HE[d], core.SHIFT_HE[s]) for e, d, s in core.unavailable(core.parse_week("next")) if e == 6}
    assert set(zip(df["יום"], df["משמרת"], strict=True)) == marks


def test_a_week_without_a_schedule_shows_the_closest_one():
    (caption, df), = answers.tables(read(week="2026-12-24", day="thu", shift="night"), "מי עובד בלילה ביום חמישי?")
    assert "13.12" in caption and set(df["תאריך"]) == {"17.12"} and len(df) == 2


def test_a_whole_week_is_shown_as_the_board():
    (_, html), = answers.tables(read(week="2026-12-13"), "תראה לי את הסידור של 13.12")
    assert isinstance(html, str) and html.count("<table") == 2


@pytest.mark.parametrize("question", ["כמה שעות נוספות שילמנו בחודש שעבר?", "מה המשכורת של דנה כהן?"])
def test_no_table_for_a_question_the_data_cannot_answer(question):
    assert answers.tables(read(), question) == []
