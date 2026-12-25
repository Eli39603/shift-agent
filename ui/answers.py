"""What stands under an answer in the chat: the tool results of that answer as tables (assignment
UI requirement 4). Everything here comes from the results the agent received, never from its text."""

from __future__ import annotations

import re

import pandas as pd

import core
import tools
from ui.style import board_html

HISTORY = f"last_{tools.HISTORY_WEEKS}_weeks"
FIELDS = {"nights": "לילות", "weekend_shifts": "סופי שבוע", "shifts": "משמרות"}


def _kind(question: str) -> str | None:
    """What a question about a week asks for: X's, totals per employee, or who works when."""
    if re.search(r"(?<![A-Za-z])[Xx](?![A-Za-z])|איקס|סימנ|סימן", question):
        return "x"
    if re.search(r"כמה|הכי|יעד|קבוצ|הוגנ|ממוצע|פחות|יותר", question) and re.search(
            r"משמר|ליל|סופ|סוף|יעד|קבוצ|הוגנ", question):
        return "totals"
    return "shifts" if re.search(r"מי|מתי|איפה|סידור|משמר|עובד|להחליף|מחליפ|לוח", question) else None


def shifts_table(results: list[dict], question: str) -> pd.DataFrame:
    """One row per shift, and who could step in when that was asked."""
    replace = re.search("חליפ|חליף|במקומ|יכול|להיכנס|חולה", question)
    rows = []
    for r in results:
        r = r if r["schedule"] else r.get("closest_published", r)
        for c in r["schedule"]:
            date = core.day_date(core.parse_week(r["week_start"]), c["day"])
            row = {"תאריך": f"{date:%d.%m}", "יום": core.DAY_HE[c["day"]], "משמרת": core.SHIFT_HE[c["shift"]],
                   "עמדה": core.POST_HE[c["post"]], "עובד": c["name"]}
            if replace and "can_replace" in c:
                row["יכולים להחליף"] = ", ".join(c["can_replace"]) or "אף אחד, בלי להזיז עוד מישהו"
            if row not in rows:
                rows.append(row)
    return pd.DataFrame(rows).fillna("")


def x_table(results: list[dict]) -> pd.DataFrame:
    rows = []
    for r in results:
        marks = r.get("marked_x") or [{**x, "name": e["name"]} for e in r.get("employees", []) for x in e["x_marks"]]
        for m in sorted(marks, key=lambda m: core.SLOT_INDEX[m["day"], m["shift"]]):
            date = core.day_date(core.parse_week(r["week_start"]), m["day"])
            row = {"תאריך": f"{date:%d.%m}", "יום": core.DAY_HE[m["day"]], "משמרת": core.SHIFT_HE[m["shift"]],
                   "עובד": m["name"]}
            if row not in rows:
                rows.append(row)
    return pd.DataFrame(rows)


def totals_table(results: list[dict], question: str) -> pd.DataFrame:
    """Per employee: the week asked about and the last three months, ordered by what was asked."""
    rows = {}
    for r in results:
        for e in r.get("employees", []):
            week = {"משמרות בשבוע": sum(c["employee_id"] == e["employee_id"] for c in r["schedule"])}
            rows[e["employee_id"]] = {
                "עובד": e["name"], "קבוצה": {"A": "א'", "B": "ב'"}.get(e["weekend_group"], "סטודנט"),
                **{he: e[HISTORY][k] for k, he in FIELDS.items()},
                **(week if r["schedule"] else {}), "יעד לשבוע": e["target"]}
    df = pd.DataFrame(list(rows.values()))
    if df.empty:
        return df
    field = "nights" if "ליל" in question else "weekend_shifts" if re.search("סופ|סוף", question) else "shifts"
    fewest = re.search("הכי מעט|הכי פחות|פחות", question) is not None
    return df.sort_values(FIELDS[field], ascending=fewest, kind="stable")


def source_text(result: dict) -> str:
    week = core.parse_week(result["week_start"])
    what = {"published": "הסידור שפורסם", "draft": "הטיוטה שעל המסך, עוד לא פורסמה"}.get(result["source"], "")
    return f"שבוע {week:%d.%m}" + (f": {what}" if what else "")


def tables(steps: list[dict], question: str) -> list[tuple[str, pd.DataFrame | str]]:
    """[(caption, table or html)] for an answer that only read the data."""
    reads = [s for s in steps if s["tool"] == "get_week" and not s["result"].get("error")]
    kind = _kind(question)
    if not reads or not kind:
        return []
    results = [s["result"] for s in reads]
    narrow = [s["result"] for s in reads if s["args"].get("employee") or s["args"].get("day")]
    if kind == "x" and not (df := x_table(results)).empty:
        return [("ה-X'ים שסומנו", df)]
    if kind == "totals" and not (df := totals_table(results, question)).empty:
        return [(f"סיכום {tools.HISTORY_WEEKS} השבועות שלפני {core.parse_week('next'):%d.%m.%Y}", df)]
    if narrow and not (df := shifts_table(narrow, question)).empty:
        shown = [r if r["schedule"] else {**r.get("closest_published", r), "source": "published"} for r in narrow]
        return [(" · ".join(dict.fromkeys(source_text(r) for r in shown if r["schedule"])), df)]
    if not narrow and results[-1]["schedule"] and re.search("סידור|לוח|מי עובד|מי עבד", question):
        r = results[-1]
        assign = {(c["day"], c["shift"], c["post"]): c["employee_id"] for c in r["schedule"]}
        return [(source_text(r), board_html(core.parse_week(r["week_start"]), assign, notes={}))]
    return []
