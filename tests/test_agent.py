"""The agent loop with a fake model: no API key, no network. These test OUR loop, not the
model; the model is measured by the evaluation set (eval/)."""

import json
from types import SimpleNamespace

import openai

import agent


def tool_call(name, args, call_id="c1", raw=None):
    return SimpleNamespace(id=call_id, type="function",
                           function=SimpleNamespace(name=name, arguments=raw if raw is not None else json.dumps(args)))


def reply(content=None, calls=None):
    msg = SimpleNamespace(role="assistant", content=content, tool_calls=calls or None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")])


class FakeClient:
    """Returns scripted replies in order and records every request."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def ask(text="שאלה"):
    return [{"role": "user", "content": text}]


def api_error(cls):
    err = cls.__new__(cls)
    Exception.__init__(err, "simulated")
    return err


def test_text_answer_without_tools():
    r = agent.run_agent(ask(), client=FakeClient([reply("שלום")]), model="m")
    assert r["answer"] == "שלום" and r["steps"] == [] and r["model_calls"] == 1


def test_tool_then_answer():
    fake = FakeClient([reply(calls=[tool_call("solve_schedule", {})]), reply("הסידור מוכן")])
    r = agent.run_agent(ask("בנה את השבוע הבא"), client=fake, model="m")
    assert r["answer"] == "הסידור מוכן" and r["steps"][0]["result"]["status"] == "ok"
    tool_msg = fake.requests[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"


def test_system_prompt_has_dates():
    fake = FakeClient([reply("x")])
    agent.run_agent(ask(), client=fake, model="m")
    prompt = fake.requests[0]["messages"][0]["content"]
    assert "2026-12-20" in prompt and "{today}" not in prompt


def test_bad_json_arguments_become_an_error():
    fake = FakeClient([reply(calls=[tool_call("get_week", None, raw="{not json")]), reply("סליחה")])
    r = agent.run_agent(ask(), client=fake, model="m")
    assert "error" in r["steps"][0]["result"]


def test_unknown_tool_becomes_an_error():
    fake = FakeClient([reply(calls=[tool_call("delete_everything", {})]), reply("לא")])
    r = agent.run_agent(ask(), client=fake, model="m")
    assert "unknown tool" in r["steps"][0]["result"]["error"]


def test_wrong_argument_name_becomes_an_error():
    fake = FakeClient([reply(calls=[tool_call("get_week", {"wek": "next"})]), reply("לא")])
    r = agent.run_agent(ask(), client=fake, model="m")
    assert "wrong arguments" in r["steps"][0]["result"]["error"]


def test_write_tool_is_not_executed():
    fake = FakeClient([reply(calls=[tool_call("publish_schedule", {"draft_id": "D1"})])])
    r = agent.run_agent(ask("פרסם"), client=fake, model="m")
    assert r["pending_action"] == {"tool": "publish_schedule", "args": {"draft_id": "D1"}}
    assert r["steps"] == []


def test_max_steps_stops():
    fake = FakeClient([reply(calls=[tool_call("get_week", {})])] * agent.MAX_STEPS)
    r = agent.run_agent(ask(), client=fake, model="m")
    assert r["error"] == "max_steps" and r["model_calls"] == agent.MAX_STEPS


def test_rate_limit_is_friendly():
    r = agent.run_agent(ask(), client=FakeClient([api_error(openai.RateLimitError)]), model="m")
    assert r["error"] == "rate_limit" and "429" in r["answer"]


def test_no_key_message(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    r = agent.run_agent(ask(), model=next(iter(agent.MODELS)), fallback=True)
    assert r["error"] == "no_api_key"


def test_follow_up_gets_the_latest_draft():
    first = FakeClient([reply(calls=[tool_call("solve_schedule", {})]), reply("מוכן")])
    r1 = agent.run_agent(ask(), client=first, model="m")
    draft_id = r1["steps"][0]["result"]["draft_id"]
    second = FakeClient([reply("בסדר")])
    agent.run_agent(ask("ועוד שינוי"), client=second, model="m", earlier_steps=r1["steps"])
    assert draft_id in second.requests[0]["messages"][0]["content"]


def test_execute_pending_publishes():
    fake = FakeClient([reply(calls=[tool_call("solve_schedule", {})]), reply("x")])
    r = agent.run_agent(ask(), client=fake, model="m")
    out = agent.execute_pending({"tool": "publish_schedule", "args": {"draft_id": r["steps"][0]["result"]["draft_id"]}})
    assert out["published"] is True


def test_execute_pending_rejects_read_tools():
    assert "error" in agent.execute_pending({"tool": "get_week", "args": {}})


def test_guessed_full_name_is_stopped():
    """The manager wrote only "יוסי"; the model passed "יוסי לוי" (seen in evaluation run v2).
    The tool does not run; the model gets both candidates and must ask."""
    args = {"unavailable": [{"employee": "יוסי לוי", "day": "wed"}]}
    fake = FakeClient([reply(calls=[tool_call("solve_schedule", args)]), reply("לאיזה יוסי התכוונת?")])
    r = agent.run_agent(ask("יוסי ביקש חופש ביום רביעי"), client=fake, model="m")
    result = r["steps"][0]["result"]
    assert result["clarify"] and {c["name"] for c in result["candidates"]} == {"יוסי לוי", "יוסי אברהם"}
    assert "draft_id" not in result


def test_full_name_the_manager_wrote_runs():
    for said in ("יוסי לוי ביקש חופש ביום רביעי", "לוי ביקש חופש ביום רביעי"):
        args = {"unavailable": [{"employee": "יוסי לוי", "day": "wed"}]}
        fake = FakeClient([reply(calls=[tool_call("solve_schedule", args)]), reply("מוכן")])
        r = agent.run_agent(ask(said), client=fake, model="m")
        assert r["steps"][0]["result"]["status"] == "ok"


def test_full_name_from_an_earlier_answer_runs():
    """After the agent asked, the manager's reply "יוסי לוי" is in the conversation."""
    history = [{"role": "user", "content": "יוסי ביקש חופש ביום רביעי"},
               {"role": "assistant", "content": "לאיזה יוסי?"}, {"role": "user", "content": "יוסי לוי"}]
    args = {"unavailable": [{"employee": "יוסי לוי", "day": "wed"}]}
    fake = FakeClient([reply(calls=[tool_call("solve_schedule", args)]), reply("מוכן")])
    assert agent.run_agent(history, client=fake, model="m")["steps"][0]["result"]["status"] == "ok"


def test_repeated_call_gets_a_note():
    """Seen in evaluation run v3: the same failing validate_schedule call, 5 times in a row."""
    call = tool_call("get_week", {"employee": "דנה"})
    fake = FakeClient([reply(calls=[call]), reply(calls=[call]), reply("זה מה שיש")])
    r = agent.run_agent(ask("מה עם דנה?"), client=fake, model="m")
    assert "note" not in r["steps"][0]["result"] and "note" in r["steps"][1]["result"]
    assert r["answer"] == "זה מה שיש"


def test_employee_out_read_from_the_draft_runs():
    """Seen in evaluation run v3: "put Dana on Saturday morning" -> the model swaps out whoever is
    there (יוסי לוי, read from the draft). That is not a guess and must not be stopped."""
    draft = agent.tools.solve_schedule()
    on = next(r for r in draft["schedule"] if r["employee_id"] == 2)
    args = {"draft_id": draft["draft_id"], "swaps": [{"day": on["day"], "shift": on["shift"],
                                                      "employee_in": "דנה", "employee_out": "יוסי לוי"}]}
    fake = FakeClient([reply(calls=[tool_call("validate_schedule", args)]), reply("בדקתי")])
    r = agent.run_agent(ask("תשבץ את דנה במקום מי שיש שם"), client=fake, model="m")
    assert "candidates" not in r["steps"][0]["result"]
