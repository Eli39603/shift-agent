"""Dates in the manager's words (dates.py). The app's clock in these tests is the demo one: Thursday
10.12.2026, 20:00; the planning week is 20.12."""

import datetime as dt

import pytest

import agent
import core
import dates

PLANNING = dt.date(2026, 12, 20)


def found(text: str, **kw) -> list[tuple]:
    return [(f["week"], f.get("day")) for f in dates.in_message(text, **kw)]


@pytest.mark.parametrize("text, date, day", [
    ("עומר חולה מחר", "2026-12-11", "fri"),
    ("ומחר?", "2026-12-11", "fri"),
    ("מי עובד מחר במשמרת הלילה?", "2026-12-11", "fri"),     # the night shift, not tonight
    ("ומה מחרתיים?", "2026-12-12", "sat"),
    ("מי עובד היום?", "2026-12-10", "thu"),
    ("מי עובד הלילה?", "2026-12-10", "thu"),
    ("מי עבד אתמול בלילה?", "2026-12-09", "wed"),
    ("עומר חולה ביום שלישי הקרוב", "2026-12-15", "tue"),
    ("ומי בשבת הקרובה?", "2026-12-12", "sat"),
    ("דנה לא יכולה בחמישי הקרוב", "2026-12-17", "thu"),     # today is Thursday: the next one
    ("מי עובד ב-17.12 בצהריים?", "2026-12-17", "thu"),
    ("מי עובד ב-17/12/2026?", "2026-12-17", "thu"),
    ("ומי ב-3.1?", "2027-01-03", "sun"),                    # the closest 3 January, in the next year
])
def test_one_day(text, date, day):
    assert found(text) == [(date, day)]


@pytest.mark.parametrize("text, week", [
    ("תבנה את השבוע הבא", "2026-12-20"), ("תבנה סידור לשבוע הבא", "2026-12-20"), ("מי עובד השבוע?", "2026-12-10"),
    ("תבנה את השבוע של 27.12.", "2026-12-27"), ("השבוע שמתחיל ב-20.12", "2026-12-20"),
    ("מה היה בשבוע שעבר?", "2026-12-03"), ("מי עובד בשבוע הקרוב?", "2026-12-13"),
])
def test_one_week(text, week):
    (value, day), = found(text)
    assert core.parse_week(value) == core.parse_week(week) and day is None


def test_a_weekday_belongs_to_the_week_named_in_the_message():
    assert ("2026-12-17", "thu") in found("מי עבד ביום חמישי בשבוע של 13.12?", week_in_view=PLANNING)
    assert ("2026-12-22", "tue") in found("דנה לא יכולה ביום שלישי. תבנה את השבוע הבא.")
    assert ("2026-12-11", "fri") in found("מי עובד השבוע ביום שישי?", week_in_view=PLANNING)


def test_a_weekday_alone_belongs_to_the_week_in_view():
    assert found("דנה לא יכולה ביום שלישי", week_in_view=PLANNING) == [("2026-12-22", "tue")]
    assert found("ובשבת?", week_in_view=PLANNING) == [("2026-12-26", "sat")]
    assert found("ביום ג' בבוקר", week_in_view=PLANNING) == [("2026-12-22", "tue")]
    assert found("דנה לא יכולה ביום שלישי") == []           # no week in view: left to the conversation


@pytest.mark.parametrize("text", ["הראשון", "השני", "יש שני עובדים בשם יוסי", "עבדו 2.5 שעות יותר", "מי הבא בתור?",
                                  "ב-14:30", "כמה משמרות לילה יש?", "במשמרת הלילה מי עובד?", "35.40"])
def test_words_that_are_not_dates(text):
    assert found(text, week_in_view=PLANNING) == []


def test_after_midnight_tonight_is_still_the_running_night():
    now = dt.datetime(2026, 12, 18, 2, 30)
    assert found("מי עובד הלילה?", now=now) == [("2026-12-17", "thu")]
    assert found("ומחר?", now=now) == [("2026-12-19", "sat")]


def test_every_weekday_that_is_coming_is_within_a_week():
    for n in range(14):
        now = dt.datetime(2026, 12, 10, 20) + dt.timedelta(days=n)
        for code, he in core.DAY_HE.items():
            (value, day), = found(f"{he} הקרוב", now=now)
            d = dt.date.fromisoformat(value)
            assert day == code == dates.day_code(d) and 1 <= (d - now.date()).days <= 7


def test_the_prompt_follows_the_app_clock(monkeypatch):
    assert "Now: 2026-12-10 20:00" in agent.system_prompt() and "2026-12-20 (השבוע הבא" in agent.system_prompt()
    monkeypatch.setenv("DEMO_NOW", "2026-12-18T02:30")
    prompt = agent.system_prompt()
    assert "Now: 2026-12-18 02:30, יום שישי. The night shift is on." in prompt and "{" not in prompt
    assert "2026-12-13 (השבוע), published; 2026-12-20 (השבוע הבא" in prompt
