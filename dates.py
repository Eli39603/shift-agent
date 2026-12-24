"""Dates in the manager's words, worked out in code: "tomorrow", "tonight", "next Tuesday", "17.12".

The model is told which date each expression is, so it never counts days (it got "tomorrow" right
in 0 of 5 tries in the review of 24.12.2026). "Today" is the app's clock, core.current_time().
"""

from __future__ import annotations

import datetime as dt
import re

import core

_DAY_CODE = {he: code for code, he in core.DAY_HE.items()}
_ANY_DAY = "|".join(_DAY_CODE)
_START = r"(?<![א-ת])[ושבלמכ]{0,3}"      # a word of its own, also after a prefix ("ומחר", "שמחר")
_END = r"(?![א-ת])"
_SHIFT_OF = r"(?<!משמרת )(?<!משמרות )"    # "משמרת הלילה" is the night shift, not tonight


def day_code(date: dt.date) -> str:
    return core.DAYS[(date.weekday() + 1) % 7]


def tonight(now: dt.datetime) -> dt.date:
    """The day the night shift belongs to: after midnight it is still yesterday's."""
    return now.date() - dt.timedelta(days=now.hour < core.SHIFT_START_HOUR["morning"])


def coming(day: str, now: dt.datetime) -> dt.date:
    """The next date after today with this weekday."""
    return next(d for n in range(1, 8) if day_code(d := now.date() + dt.timedelta(days=n)) == day)


def _written_date(m: re.Match, now: dt.datetime) -> dt.date | None:
    """17.12, 17/12/26: without a year, the closest one. Ignored outside the weeks the app knows."""
    day, month, year = int(m[1]), int(m[2]), m[3]
    found = []
    for y in ([int(year) + (2000 if len(year) < 4 else 0)] if year else [now.year - 1, now.year, now.year + 1]):
        try:
            found.append(dt.date(y, month, day))
        except ValueError:
            continue
    best = min(found, key=lambda d: abs(d - now.date()), default=None)
    first = min(core.published_weeks(), default=core.parse_week(now.date()))
    last = core.parse_week("next") + dt.timedelta(weeks=8)
    return best if best and (year or first <= best < last) else None


def in_message(text: str, now: dt.datetime | None = None, week_in_view: dt.date | None = None) -> list[dict]:
    """The dates and weeks a message names: [{"said", "week"} or {"said", "week", "day"}], where week is
    a date in the week, as the tools take it. `week_in_view`: the week a weekday alone belongs to."""
    now = now or core.current_time()
    today, this = now.date(), core.parse_week(now.date())
    out: list[dict] = []

    def add(said: str, date: dt.date, day: str | None = None) -> None:
        item = {"said": said, "week": date.isoformat(), **({"day": day} if day else {})}
        if item not in out:
            out.append(item)

    def on(said: str, date: dt.date) -> None:
        add(said, date, day_code(date))

    # a day, by a word
    for word, n in {"היום": 0, "הערב": 0, "הבוקר": 0, "מחר": 1, "מחרתיים": 2, "אתמול": -1, "שלשום": -2}.items():
        if re.search(_START + _SHIFT_OF + word + _END, text):
            on(word, today + dt.timedelta(days=n))
    if re.search(_START + _SHIFT_OF + "הלילה" + _END, text):
        on("הלילה (night)", tonight(now))
    for m in re.finditer(rf"({_ANY_DAY})\s+הקרובה?{_END}", text):
        on(m[0], coming(_DAY_CODE[m[1]], now))
    # a week: by a word or by a date in it
    weeks = []
    for pattern, date in ((r"ה?שבוע הבא", core.parse_week("next")), (r"ה?שבוע הקרוב", this + dt.timedelta(weeks=1)),
                          (r"ה?שבוע שעבר", this - dt.timedelta(weeks=1)),
                          (r"השבוע(?! (?:הבא|הקרוב|שעבר|של|ש[במ]|ה?מתחיל))(?: הזה)?", this)):
        if m := re.search(_START + "(" + pattern + ")" + _END, text):
            weeks.append(date)
            add(m[1], date)
    for m in re.finditer(r"(?<![\d.])(\d{1,2})[./](\d{1,2})(?:[./](\d{4}|\d{2}))?(?!\d)", text):
        date = _written_date(m, now)
        if date is None:
            continue
        if re.search(r"שבוע(?: של| שמתחיל ב| ש?ב)?[\s-]*$", text[:m.start()]):
            weeks.append(date)
            add(f"השבוע של {m[0]}", date)
        else:
            on(m[0], date)
    # a weekday alone: in the week the message names, else in the one in view
    week = core.parse_week(weeks[0]) if len(weeks) == 1 else week_in_view if not weeks and not out else None
    if week:
        # "יום שלישי", "בשלישי", "יום ג'" or "שבת"; never a bare "ראשון" or "שני", which also count things
        for m in re.finditer(rf"(?:יום\s+|(?<![א-ת])[ושלמ]{{0,2}}ב)({_ANY_DAY})(?!\s+הקרוב){_END}"
                             rf"|{_START}(שבת)(?!\s+הקרוב){_END}|יום\s+([א-ו])['׳]", text):
            day = core.DAYS["אבגדהו".index(m[3])] if m[3] else _DAY_CODE[m[1] or m[2]]
            add(core.DAY_HE[day], core.day_date(week, day), day)
    return out


def note(text: str, now: dt.datetime | None = None, week_in_view: dt.date | None = None) -> str:
    """What is added to the manager's message on its way to the model."""
    found = in_message(text, now, week_in_view)
    if not found:
        return ""
    return "\n\n[Dates in this message, worked out by the app. Pass them as they are: " + "; ".join(
        f'{f["said"]} -> week="{f["week"]}"' + (f', day="{f["day"]}"' if "day" in f else "") for f in found) + "]"


def calendar(now: dt.datetime | None = None) -> str:
    """The clock and the weeks around it, for the system prompt."""
    now = now or core.current_time()
    today, planning, out_weeks = now.date(), core.parse_week("next"), core.published_weeks()
    running = next((s for s in reversed(core.SHIFTS) if now.hour >= core.SHIFT_START_HOUR[s]), core.SHIFTS[-1])
    this = core.parse_week(today)
    weeks = [this + dt.timedelta(weeks=n) for n in range((planning - this).days // 7 + 2)] or [planning]
    label = {this: "השבוע", this + dt.timedelta(weeks=1): "השבוע הקרוב", planning: "השבוע הבא, the planning week"}
    return "\n".join([
        f"Now: {today} {now:%H:%M}, יום {core.DAY_HE[day_code(today)]}. The {running} shift is on.",
        "Coming days: " + ", ".join(f"{day_code(d)} {d}" for d in (today + dt.timedelta(days=n) for n in range(1, 8)))
        + ".",
        "Weeks, Sunday to Saturday: " + "; ".join(
            f"{w}{f' ({label[w]})' if w in label else ''}, "
            f"{'published' if w in out_weeks else 'no published schedule yet'}" for w in weeks) + ".",
        "The planning week: " + ", ".join(f"{d} {core.day_date(planning, d):%d.%m}" for d in core.DAYS) + ".",
        "A message may end with [Dates in this message ...]: those dates are worked out by the app. Pass exactly "
        "that `week` and `day` to the tool.",
        'A weekday alone ("ביום שלישי") is in the week this conversation is about; if it is not about one yet, '
        "in the planning week."])
