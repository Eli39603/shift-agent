"""The shift manager's app: the weekly schedule, the agent chat, the X sheets and fairness.
Covers the assignment's 8 UI requirements (marked in comments)."""

from __future__ import annotations

import datetime as dt
import html
import json

import altair as alt
import pandas as pd
import streamlit as st

import agent
import core
import tools
from ui import answers, schedule_pdf, share
from ui.style import (
    ICON,
    avatar,
    board_html,
    brand,
    hero,
    icon,
    month_html,
    page_header,
    panel_title,
    table,
    tiles,
    week_label,
)

EXAMPLES = [
    "דנה לא זמינה ביום שלישי. תבנה את השבוע הבא.",
    "מי עובד מחר בלילה, ומי יכול להחליף?",
    "יוסי לא יכול ביום רביעי בבוקר, תסדר מחליף.",
    "תבנה את השבוע של 27.12.",
    "מי עשה הכי הרבה לילות בשלושת החודשים האחרונים?",
]
EXAMPLE_ICONS = [":material/person_off:", ":material/bedtime:", ":material/swap_horiz:",
                 ":material/calendar_add_on:", ":material/bar_chart:"]
HOME, AVAIL, REQ, HIST, FAIR = "home", "avail", "req", "hist", "fair"
NAV = [(HOME, "סידור השבוע", ":material/calendar_month:"), (AVAIL, "זמינות (X)", ":material/event_busy:"),
       (REQ, "בקשות שינוי", ":material/inbox:"), (HIST, "היסטוריה", ":material/history:"),
       (FAIR, "הוגנות לאורך זמן", ":material/balance:")]


# ---------- state ----------

def new_conversation() -> None:
    st.session_state.messages = []
    st.session_state.pending = None
    st.session_state.asking = False      # a question is on the screen and has no answer yet
    st.session_state.draft_id = None
    st.session_state.changed = set()
    st.session_state.infeasible = None
    st.session_state.build_error = None
    st.session_state.proposal = None


def _init_state() -> None:
    if "messages" not in st.session_state:
        new_conversation()
        st.session_state.page = HOME
        st.session_state.model = agent.DEFAULT_MODEL if agent.DEFAULT_MODEL in agent.COMPARED else agent.COMPARED[0]
        st.session_state.week = core.parse_week("next")
    if st.session_state.get("goto_week"):
        st.session_state.week = st.session_state.pop("goto_week")


def week_options() -> list[dt.date]:
    weeks = {core.parse_week(r["date"]) for r in core.read_csv("schedules.csv")}
    planning = core.parse_week("next")
    weeks |= {planning, planning + dt.timedelta(weeks=1)}
    return sorted(weeks)


# ---------- sidebar: navigation, model picker (req. 6), new conversation (req. 1) ----------

def _sidebar(logout) -> None:
    with st.sidebar:
        brand(small=True)
        st.markdown(f"<style>section[data-testid=\"stSidebar\"] .st-key-nav_{st.session_state.page} button "
                    "{background: var(--brand-tint) !important; color: var(--brand) !important; "
                    "box-shadow: inset -4px 0 0 var(--accent) !important;}"
                    f".st-key-nav_{st.session_state.page} button p {{font-weight: 600 !important;}}"
                    "</style>", unsafe_allow_html=True)
        st.markdown('<div class="side-label">תפריט ראשי</div>', unsafe_allow_html=True)
        waiting = sum(r["status"] == core.PENDING for r in core.change_requests())
        for page, label, icon in NAV:
            if page == REQ and waiting:
                label = f"{label} ({waiting})"
            if st.button(label, key=f"nav_{page}", icon=icon, type="tertiary", use_container_width=True):
                st.session_state.page = page
                st.rerun()
        st.divider()
        st.markdown('<div class="side-label">הגדרות</div>', unsafe_allow_html=True)
        options = week_options()
        st.selectbox("שבוע", options, key="week",
                     format_func=lambda w: f"{w:%d.%m} עד {w + dt.timedelta(days=6):%d.%m.%Y}")
        st.selectbox("מודל", list(agent.COMPARED), key="model",
                     help="אם המודל שנבחר לא עונה או הגיע למגבלת הבקשות, עונה מודל אחר, וזה כתוב מתחת לתשובה.")
        if st.button("שיחה חדשה", icon=":material/refresh:", use_container_width=True):
            new_conversation()
            st.rerun()
        st.caption("האפליקציה רצה בשכבה חינמית: אחרי זמן ללא שימוש היא נרדמת, והטעינה הראשונה עשויה לקחת כדקה.")
        logout()


# ---------- rendering helpers ----------

def _day_heads(week: dt.date) -> str:
    return "".join(f'<th class="{"wk" if core.is_weekend(d) else ""}">{core.DAY_HE[d]}'
                   f'<small>{core.day_date(week, d):%d.%m}</small></th>' for d in core.DAYS)


def x_grid_html(week: dt.date, x_set: set) -> str:
    """Who cannot work when: one row per employee, and in each day the shifts they marked X."""
    rows = []
    for e in core.employees():
        cells = "".join(f'<td class="{"wk" if core.is_weekend(d) else ""}">' + "<br>".join(
            f'<span class="chip off">{core.SHIFT_HE[s]}</span>' for s in core.SHIFTS
            if (e["employee_id"], d, s) in x_set) + "</td>" for d in core.DAYS)
        rows.append(f'<tr><td class="who">{avatar(e)}<b>{html.escape(e["name"])}</b></td>{cells}</tr>')
    return (f'<div class="grid-wrap"><table class="grid"><tr><th>עובד</th>{_day_heads(week)}</tr>'
            + "".join(rows) + "</table></div>")


def grid_html(week: dt.date, assign: dict, x_set: set, changed: set | None = None) -> str:
    """Requirement 4 + the project's UI: a weekly table, one row per employee; a chip per shift,
    colored by post; changed cells outlined; X's struck through."""
    changed = changed or set()
    head = _day_heads(week)
    rows = []
    n = core.counts(assign)
    for e in core.employees():
        eid = e["employee_id"]
        group = "סטודנט" if e["employment"] == "student" else f'קבוצה {e["weekend_group"]}'
        cells = []
        for d in core.DAYS:
            chips = []
            for s in core.SHIFTS:
                post = next((p for p in core.POSTS if assign.get((d, s, p)) == eid), None)
                if post:
                    chg = " chg" if (d, s, post) in changed else ""
                    chips.append(f'<span class="chip {post}{chg}" title="{core.SHIFT_HOURS[s]}">'
                                 f'{core.SHIFT_HE[s]} · {html.escape(core.POST_HE[post])}</span>')
                elif (eid, d, s) in x_set:
                    chips.append(f'<span class="chip x">{core.SHIFT_HE[s]}</span>')
            cells.append(f'<td class="{"wk" if core.is_weekend(d) else ""}">{"<br>".join(chips)}</td>')
        t, got = core.target(e, week), n.get(eid, 0)
        rows.append(f'<tr><td class="who"><b>{html.escape(e["name"])}</b><small>{group}</small>'
                    f'<small class="cnt{" off" if got != t else ""}">משמרות: {got}/{t}</small></td>'
                    f'{"".join(cells)}</tr>')
    legend = ('<div class="legend"><span class="chip control">חמ"ל</span> <span class="chip patrol">סיור</span> '
              '<span class="chip x">X</span> לא זמין · '
              '<span class="chip patrol chg">שינוי</span> השתנה בבקשה האחרונה · '
              'משמרות: בפועל/יעד</div>')
    return (f'<div class="grid-wrap"><table class="grid"><tr><th>עובד</th>{head}</tr>'
            + "".join(rows) + "</table></div>" + legend)


def changed_cells(changes: list[dict] | None) -> set:
    return {(c["day"], c["shift"], c["post"]) for c in changes or []}


def schedule_csv(week: dt.date, assign: dict) -> bytes:
    staff = core.employee_by_id()
    cells = sorted(assign.items(), key=lambda kv: (core.SLOT_INDEX[kv[0][:2]], kv[0][2]))
    df = pd.DataFrame([{"תאריך": core.day_date(week, d).isoformat(), "יום": core.DAY_HE[d], "משמרת": core.SHIFT_HE[s],
                        "שעות": core.SHIFT_HOURS[s], "עמדה": core.POST_HE[p], "עובד": staff[e]["name"]}
                       for (d, s, p), e in cells])
    return df.to_csv(index=False).encode("utf-8-sig")


@st.cache_data(max_entries=20, show_spinner=False)
def _pdf(week: dt.date, cells: tuple, draft: bool) -> bytes:
    return schedule_pdf.build_pdf(week, dict(cells), draft)


def download_buttons(week: dt.date, assign: dict, draft: bool = False) -> None:
    """The schedule as a designed PDF, and the same rows as a CSV for Excel."""
    st.download_button("הורדת הסידור (PDF)", _pdf(week, tuple(sorted(assign.items())), draft),
                       f"schedule_{week}.pdf", "application/pdf", icon=":material/picture_as_pdf:")
    st.download_button("הנתונים לאקסל (CSV)", schedule_csv(week, assign), f"schedule_{week}.csv", "text/csv",
                       icon=":material/table_view:")


def show_check(check: dict) -> None:
    """Requirement: violations and warnings; a green mark when there are none."""
    if check["valid"] and not check["warnings"]:
        st.markdown('<div class="okbox">✓ אין חריגות, וכל עובד קיבל את מספר המשמרות שלו</div>',
                    unsafe_allow_html=True)
        return
    for v in check["violations"]:
        st.error(v["text"])
    for w in check["warnings"]:
        st.warning(w["text"])


def change_table(changes: list[dict]) -> None:
    table([{"יום": core.DAY_HE[c["day"]], "משמרת": core.SHIFT_HE[c["shift"]], "עמדה": core.POST_HE[c["post"]],
            "לפני": c["before"] or "-", "אחרי": c["after"] or "-"} for c in changes])


def move_panel(d: dict) -> None:
    """The manager moves someone by hand; the solver re-plans the rest of the week around it."""
    with st.expander("שינוי ידני: להזיז עובד למשמרת אחרת", expanded=bool(st.session_state.get("move_result"))):
        st.caption("בוחרים עובד, את המשמרת שלו ולאן להזיז. ההזזה נשמרת כמו שהיא, ושאר הסידור "
                   "מתעדכן לבד לפי הכללים, עם כמה שפחות שינויים. הזזות קודמות בטיוטה נשארות. "
                   f"אפשר לשנות משמרת רק עד יומיים לפניה (כרגע: משמרות מ{core.lock_text()} והלאה).")
        staff = core.employee_by_id()
        working = sorted({e for e in d["assign"].values()})
        eid = st.selectbox("עובד", working, format_func=lambda e: staff[e]["name"], key="mv_emp")
        mine = sorted((c for c, e in d["assign"].items() if e == eid), key=lambda c: core.SLOT_INDEX[c[:2]])
        label = lambda c: f"{core.DAY_HE[c[0]]} {core.SHIFT_HE[c[1]]} ({core.POST_HE[c[2]]})"  # noqa: E731
        src = st.selectbox("מהמשמרת", mine, format_func=label, key=f"mv_from_{eid}")
        c1, c2, c3 = st.columns(3)
        day = c1.selectbox("ליום", core.DAYS, format_func=core.DAY_HE.get, key="mv_day")
        shift = c2.selectbox("משמרת", core.SHIFTS, format_func=core.SHIFT_HE.get, key="mv_shift")
        post = c3.selectbox("עמדה", core.POSTS, format_func=core.POST_HE.get, key="mv_post")
        if st.button("הזזה ועדכון הסידור", icon=":material/swap_horiz:", use_container_width=True):
            r = tools.move_shift(st.session_state.draft_id, eid, src, (day, shift, post))
            st.session_state.move_result = r
            if r.get("draft_id"):
                st.session_state.draft_id = r["draft_id"]
                st.session_state.changed = changed_cells(r["changes_vs_draft"])
            st.rerun()
        r = st.session_state.get("move_result")
        if r:
            if r.get("error"):
                st.error(r["error"])
            else:
                others = r["shifts_moved"]
                st.success(f'{r["note"]}. הסידור עודכן ({others} משבצות השתנו), וכל הכללים נשמרים.')
                change_table(r["changes_vs_draft"])


def show_infeasible(r: dict) -> None:
    st.error("אין סידור שעומד בכל הכללים עם ה-X'ים הנוכחיים.")
    table([{"משמרת": b["text"], "פנויים": ", ".join(b["available"]) or "אף אחד"} for b in r["bottlenecks"]])
    for s in r["suggestions"]:
        st.info(s["text"])


def render_steps(steps: list[dict]) -> None:
    """Requirement 3: every tool call, its arguments and its result, behind an expander."""
    for s in steps:
        with st.expander(f'כלי: {s["tool"]}'):
            st.write("ארגומנטים:")
            st.code(json.dumps(s["args"], ensure_ascii=False, indent=2), language="json")
            st.write("תוצאה:")
            st.code(json.dumps(s["result"], ensure_ascii=False, indent=2)[:6000], language="json")


def render_results(steps: list[dict], changes: list[dict], question: str) -> None:
    """Requirement 4: the results behind an answer as tables. A build shows what changed, or that
    nothing did; a question about the data shows the rows it was answered from."""
    results = [s["result"] for s in steps]
    builds = [s["result"] for s in steps if s["tool"] in ("solve_schedule", "validate_schedule")]
    draft = next((r for r in reversed(builds) if r.get("draft_id")), None)
    if results and results[-1].get("candidates"):
        table(pd.DataFrame(results[-1]["candidates"]).rename(columns={"employee_id": "מספר", "name": "שם"}))
    if builds and builds[-1].get("status") == "infeasible":
        show_infeasible(builds[-1])
    if changes:
        st.caption("שינויים בסידור:")
        change_table(changes)
    if builds and (draft or {"same_as_before": True}).get("same_as_before"):
        st.caption("הסידור לא השתנה.")
    if not builds:
        for caption, rows in answers.tables(steps, question):
            st.caption(caption)
            if isinstance(rows, str):
                st.markdown(rows, unsafe_allow_html=True)
            else:
                table(rows)


def render_message(m: dict, question: str) -> None:
    with st.chat_message(m["role"], avatar=ICON if m["role"] == "assistant" else ":material/person:"):
        render_steps(m.get("steps") or [])
        (st.warning if m.get("error") else st.markdown)(m["content"])
        render_results(m.get("steps") or [], m.get("changes") or [], question)
        if m.get("fallback_model"):
            st.caption(f'המודל שנבחר לא היה זמין. ענה: {m["fallback_model"]}')


def adopt_draft(steps: list[dict], seen: str | None) -> None:
    """The latest draft from an answer becomes a proposal, unless it is what the manager already sees
    (`seen`). The schedule at the top of the page changes only when they approve it (proposal_box)."""
    draft_id = agent.proposal(steps, seen)
    if draft_id:
        new = tools.draft(draft_id)
        top = tools.draft(st.session_state.draft_id) if st.session_state.draft_id else None
        before = top["assign"] if top and top["week"] == new["week"] else new["published_before"]
        st.session_state.proposal = {"draft_id": draft_id, "new": not before,
                                     "changes": tools.changes(before, new["assign"])}
        st.session_state.infeasible = None
        st.session_state.goto_week = new["week"]
        return
    failed = next((s["result"] for s in reversed(steps) if s["result"].get("status") == "infeasible"), None)
    if failed:
        st.session_state.infeasible = failed
        st.session_state.goto_week = core.parse_week(failed["week_start"])


# ---------- pages ----------

def backup_map(week: dt.date, assign: dict, x_set: set) -> None:
    """What happens if someone cannot come: how many people could take over each shift as is."""
    edges = (core.worked_last_night_before(week), core.works_first_morning_after(week))
    key = (week, core.current_time().replace(minute=0, second=0, microsecond=0),
           repr((sorted(assign.items()), sorted(x_set), *map(sorted, edges))))
    if st.session_state.get("backups", (None,))[0] != key:      # once per schedule, not on every click
        st.session_state.backups = (key, tools.backups(week, assign, x_set))
    found = st.session_state.backups[1]
    if not found:
        st.info("כל המשמרות של השבוע הזה כבר התחילו.")
        return
    names = share.short_names()
    label = lambda c: f"{core.DAY_HE[c[0]]} {core.SHIFT_HE[c[1]]} ({core.POST_HE[c[2]]})"  # noqa: E731
    order = sorted(found, key=lambda c: (core.SLOT_INDEX[c[:2]], c[2]))
    none, one = [c for c in order if not found[c]], [c for c in order if len(found[c]) == 1]
    st.caption("אם מישהו לא יכול להגיע: כמה עובדים יכולים להיכנס במקומו, בלי להזיז אף אחד אחר ובלי לשבור כלל.")
    if none:
        st.error("אין מחליף ישיר: " + ", ".join(label(c) for c in none)
                 + ". ייתכן שאפשר לפתור בהזזה של כמה עובדים. אפשר לבדוק את זה בצ'אט.")
    if one:
        st.warning("יש רק מחליף אחד: " + ", ".join(f"{label(c)}: {names[found[c][0]]}" for c in one) + ".")
    if not none and not one:
        st.success("לכל משמרת יש לפחות שני מחליפים.")

    def note(c: tuple) -> tuple[str, str]:
        who = found[c]
        if not who:
            return "אין מחליף", "b0"
        return ("מחליף: " + names[who[0]], "b1") if len(who) == 1 else (f"{len(who)} מחליפים", "b2")
    st.markdown(board_html(week, assign, notes={c: note(c) for c in found}), unsafe_allow_html=True)
    c = st.selectbox("מי יכול להחליף במשמרת", order, format_func=lambda c: f"{label(c)} · {names[assign[c]]}",
                     key=f"backup_cell_{week}")
    st.markdown("**יכולים להיכנס:** " + (", ".join(names[e] for e in found[c]) or "אף אחד, בלי שינוי נוסף")
                + ("" if not core.is_locked(week, *c[:2]) else " · המשמרת נעולה, אז סוגרים את זה בטלפון"))


def weekend_tile(week: dt.date) -> tuple:
    """Who works this weekend, by name (the group letter alone means nothing to a reader)."""
    group = core.weekend_group(week)
    names = ", ".join(e["name"].split()[0] for e in core.employees() if e["weekend_group"] == group)
    fri, sat = core.day_date(week, "fri"), core.day_date(week, "sat")
    return ("groups", f"סוף השבוע ({fri:%d.%m}–{sat:%d.%m})", names, "names")


def _open_page(page: str) -> None:
    st.session_state.page = page


def _step_week(days: int) -> None:
    st.session_state.week += dt.timedelta(days=days)


def week_header(title: str, state: tuple[str, str] | None = None) -> None:
    """The page title and its week, buttons to the week before and after, the requests bell and the clock."""
    week, options = st.session_state.week, week_options()
    with st.container(horizontal=True, vertical_alignment="center", key="week_header"):
        page_header(title, week_label(week), state)
        for key, days, arrow, tip in (("prev", -7, "chevron_right", "השבוע הקודם"),
                                     ("next", 7, "chevron_left", "השבוע שאחרי")):
            st.button("", icon=f":material/{arrow}:", key=f"week_{key}", help=tip, on_click=_step_week, args=(days,),
                      disabled=week + dt.timedelta(days=days) not in options)
        waiting = sum(r["status"] == core.PENDING for r in core.change_requests())
        st.button(str(waiting) if waiting else "", icon=":material/notifications:", key="bell", on_click=_open_page,
                  args=(REQ,), help="בקשות שינוי שממתינות לתשובה")
        now = core.current_time()
        st.markdown(f'<div class="clock">{icon("schedule")}{now:%d.%m.%Y, %H:%M}</div>', unsafe_allow_html=True)


def _greeting(now: dt.datetime) -> str:
    return ("לילה טוב" if now.hour < 5 else "בוקר טוב" if now.hour < 12 else "צהריים טובים" if now.hour < 17
            else "ערב טוב")


def _week_text(week: dt.date, pub: dict, d: dict | None) -> str:
    """One or two sentences for the banner: where the week stands and what comes next."""
    if pub:
        return ("יש טיוטה עם שינויים שהעובדים עוד לא רואים. פרסום יחליף את הסידור הקודם." if d
                else "הסידור פורסם, והעובדים רואים אותו באפליקציה שלהם.")
    sent = core.submissions(week)
    missing = [e["name"].split()[0] for e in core.employees() if e["employee_id"] not in sent]
    not_sent = f" עוד לא הגישו: {', '.join(missing)}." if missing else " כולם הגישו."
    if core.submission_open(week):
        early = " פרסום לפני כן סוגר את ההגשה." if d else ""
        return (f"הגשת X'ים פתוחה עד {core.deadline_text(week)}, והסידור יוצא ב{core.publish_text(week)}."
                + not_sent + early)
    return f"ההגשה נסגרה ב{core.deadline_text(week)}. הסידור צריך לצאת ב{core.publish_text(week)}." + not_sent


def team_html(week: dt.date, assign: dict) -> str:
    """Each employee's shifts this week against their target."""
    n, rows = core.counts(assign), []
    for e in core.employees():
        got, t = n.get(e["employee_id"], 0), core.target(e, week)
        off = "warn" if assign and got != t else ""
        group = "סטודנט" if e["employment"] == "student" else f'קבוצה {e["weekend_group"]}'
        rows.append(f'<div>{avatar(e)}<span class="n"><b>{html.escape(e["name"])}</b><small>{group}</small></span>'
                    f'<span class="s {off}">{got}/{t}<div class="bar {off}"><i style="width:{min(got / t, 1):.0%}"></i>'
                    '</div></span></div>')
    return '<div class="people">' + "".join(rows) + "</div>"


def _side(week: dt.date, assign: dict) -> None:
    """The side column: the month, the requests that wait for an answer, and the team."""
    st.markdown(month_html(week, set(core.published_weeks()), core.current_time().date()), unsafe_allow_html=True)
    pending = [r for r in core.change_requests() if r["status"] == core.PENDING]
    with st.container(key="panel_requests"):
        panel_title("inbox", "בקשות שינוי", f'<span class="pill warn">{len(pending)}</span>' if pending else "")
        staff = core.employee_by_id()
        if pending:
            rows = "".join(
                f'<div>{avatar(staff[int(r["employee_id"])])}<span class="n">'
                f'<b>{html.escape(staff[int(r["employee_id"])]["name"])}</b><small>{core.DAY_HE[r["day"]]} '
                f'{core.day_date(core.parse_week(r["week"]), r["day"]):%d.%m} · {core.SHIFT_HE[r["shift"]]}</small>'
                '</span></div>' for r in pending[:3])
            st.markdown(f'<div class="people">{rows}</div>', unsafe_allow_html=True)
            st.button("לטיפול בבקשות", key="side_requests", on_click=_open_page, args=(REQ,), use_container_width=True)
        else:
            st.caption("אין בקשות שממתינות לתשובה.")
    with st.container(key="panel_team"):
        panel_title("groups", "הצוות", "משמרות / יעד")
        st.markdown(team_html(week, assign), unsafe_allow_html=True)


def home_page() -> None:
    week = st.session_state.week
    pub = core.published(week)
    d = tools.draft(st.session_state.draft_id) if st.session_state.draft_id else None
    if d and d["week"] != week:
        d = None
    x_set = d["x_set"] if d else core.unavailable(week)
    assign = d["assign"] if d else pub
    state = ("טיוטה, לא פורסמה", "draft") if d else (("מפורסם", "out") if pub else ("עוד לא נבנה", ""))
    week_header("סידור משמרות")
    typed = st.chat_input("כתבו בקשה לסוכן, למשל: דנה לא יכולה ביום שלישי...")     # stays at the bottom of the page
    if typed:                                                            # requirements 1 + 7
        ask_agent(typed)
    main, side = st.columns([3, 1], gap="medium")
    with side, st.container(key="side"):
        _side(week, assign)
    with main:
        with st.container(key="hero"):
            hero(f"{_greeting(core.current_time())}, מנהל המשמרות", _week_text(week, pub, d), state)
            _week_actions(week, pub, d, assign)
        if (st.session_state.pending or {}).get("where") == "banner":
            with st.container(key="panel_confirm"):
                confirm_box()
        if st.session_state.get("build_error"):
            st.error(st.session_state.pop("build_error"))
        check = core.validate(week, assign, x_set) if assign else None
        sent, staff = sum(e["employee_id"] in core.submissions(week) for e in core.employees()), core.employees()
        items = [weekend_tile(week),
                 ("how_to_reg", "הגישו X'ים", f"{sent}/{len(staff)}", "good" if sent == len(staff) else "warn",
                  sent / len(staff)),
                 ("task_alt", "משבצות מאוישות", f"{len(assign)}/42", "good", len(assign) / 42)]
        if check and not check["valid"]:     # only when there is something to fix
            items.append(("error", "חריגות מכללים", len(check["violations"]), "bad"))
        tiles(items)
        if st.session_state.infeasible and core.parse_week(st.session_state.infeasible["week_start"]) == week:
            show_infeasible(st.session_state.infeasible)
        with st.container(key="panel_schedule"):
            _schedule_panel(week, pub, d, assign, x_set, check)
        with st.container(key="panel_chat"):
            chat_section()


def _week_actions(week: dt.date, pub: dict, d: dict | None, assign: dict) -> None:
    """What the manager does with the week, inside the banner."""
    with st.container(horizontal=True):
        if st.button("בניית סידור", icon=":material/calendar_add_on:", type="secondary" if assign else "primary"):
            r = tools.solve_schedule(week=week.isoformat())
            st.session_state.build_error = r.get("error")
            if r.get("draft_id"):
                st.session_state.draft_id, st.session_state.infeasible = r["draft_id"], None
                st.session_state.changed, st.session_state.move_result = set(), None
            else:
                st.session_state.infeasible = r if r.get("status") == "infeasible" else None
            st.rerun()
        if d and st.button("פרסום הסידור", icon=":material/check_circle:", type="primary"):
            st.session_state.pending = {"tool": "publish_schedule", "args": {"draft_id": st.session_state.draft_id},
                                        "where": "banner"}
        if pub and not d:          # only what the employees already see, never a draft
            st.link_button("שיתוף בוואטסאפ", share.whatsapp_url(share.schedule_text(week, pub)),
                           icon=":material/share:")
        if assign:
            download_buttons(week, assign, draft=bool(d))


def _schedule_panel(week: dt.date, pub: dict, d: dict | None, assign: dict, x_set: set, check: dict | None) -> None:
    panel_title("calendar_month", "הסידור השבועי", week_label(week))
    if not assign:
        st.info("עוד אין סידור לשבוע הזה. אפשר לבנות אותו בכפתור למעלה, או לבקש בצ'אט.")
        return
    changed = (changed_cells(tools.changes(pub, assign)) if pub else st.session_state.changed) if d else set()
    locked = set(core.locked_cells(week, assign))
    if locked:
        st.caption(f"משמרות שמתחילות לפני {core.lock_text()} נעולות: אפשר לשנות משמרת רק עד יומיים לפניה.")
    by_post, by_employee, by_backup = st.tabs(["לפי עמדה", "לפי עובד (יעדים ו-X'ים)", "מפת גיבויים"])
    with by_post:
        st.markdown(board_html(week, assign, changed, locked=locked), unsafe_allow_html=True)
    with by_employee:
        st.markdown(grid_html(week, assign, x_set, changed), unsafe_allow_html=True)
    with by_backup:
        backup_map(week, assign, x_set)
    show_check(check)
    if d:
        move_panel(d)


def chat_section() -> None:
    panel_title("forum", "שיחה עם הסוכן")
    now = core.current_time()
    st.caption(f"התאריך במערכת: יום {core.DAY_NAME_HE[now.weekday()]}, {now:%d.%m.%Y}, {now:%H:%M}. "
               'לפיו הסוכן מבין "מחר", "הלילה" או "יום שלישי הקרוב".')
    question = ""
    for m in st.session_state.messages:
        render_message(m, question)
        question = m["content"] if m["role"] == "user" else question

    if st.session_state.asking:      # the question is already on the screen while the agent works
        with st.spinner("עובד על זה..."):
            answer_question()
        st.rerun()

    if not st.session_state.messages:                                    # requirement 2
        st.caption("שאלות לדוגמה:")
        cols = st.columns(2)
        for i, q in enumerate(EXAMPLES):
            if cols[i % 2].button(q, key=f"ex{i}", icon=EXAMPLE_ICONS[i], use_container_width=True):
                ask_agent(q)
                st.rerun()

    proposal_box()

    if (st.session_state.pending or {}).get("where") != "banner":
        confirm_box()


def confirm_box() -> None:
    """Publishing asks once more. The question stands where it was asked for: under the banner's
    button, or in the chat when the agent offered to publish."""
    pending = st.session_state.pending                                   # requirement 5
    if pending:
        d = tools.draft(pending["args"].get("draft_id", ""))
        what = f"השבוע {week_label(d['week'])}" if d else "טיוטה שלא נמצאה"
        replaces = "הסידור הקודם של השבוע יוחלף, והעובדים יראו את החדש." if d and d["published_before"] else \
            "העובדים יראו אותו מיד."
        st.info(f"לפרסם את הסידור של {what}? {replaces}")
        c1, c2 = st.columns(2)
        if c1.button("✅ אשר", use_container_width=True):
            out = agent.execute_pending(pending)
            text = "הסידור פורסם." if out.get("published") else f'הפרסום נכשל: {out.get("error", "שגיאה")}'
            step = {"tool": pending["tool"], "args": pending["args"], "result": out}
            st.session_state.messages.append({"role": "assistant", "content": text, "steps": [step]})
            if pending.get("where") == "banner":       # the chat, with the same words, is further down
                st.toast(text, icon=":material/check_circle:" if out.get("published") else ":material/error:")
            if out.get("published"):   # publishing is itself the manager's approval
                st.session_state.draft_id, st.session_state.proposal = None, None
            st.session_state.pending = None
            st.rerun()
        if c2.button("❌ בטל", use_container_width=True):
            st.session_state.messages.append({"role": "assistant", "content": "בוטל. שום דבר לא נשמר."})
            st.session_state.pending = None
            st.rerun()


def ask_agent(question: str) -> None:
    st.session_state.messages.append({"role": "user", "content": question})
    st.session_state.asking = True


def answer_question() -> None:
    """Run the agent on the conversation so far and add its answer."""
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    # The agent works on what the manager sees: the proposal still waiting for approval, else the
    # draft on the screen (also one built with the button or moved by hand).
    draft_id = (st.session_state.proposal or {}).get("draft_id") or st.session_state.draft_id
    try:
        r = agent.run_agent(history, model=st.session_state.model, fallback=True,
                            earlier_steps=agent.on_screen(draft_id))
    except Exception:   # never show a traceback
        r = {"answer": "משהו השתבש. נסו שוב, או בחרו מודל אחר בסרגל הצד.", "steps": [],
             "error": "unexpected", "pending_action": None}
    used = r.get("model")
    st.session_state.messages.append({"role": "assistant", "content": r["answer"], "steps": r["steps"],
                                      "error": r["error"], "changes": r.get("changes"),
                                      "fallback_model": used if used and used != st.session_state.model else None})
    st.session_state.asking = False
    st.session_state.pending = r["pending_action"]
    adopt_draft(r["steps"], draft_id)


def proposal_box() -> None:
    """The agent's proposal waits here. Approve: it becomes the schedule at the top of the page
    (still a draft; publishing is a separate step). Cancel: nothing changes."""
    p = st.session_state.get("proposal")
    d = tools.draft(p["draft_id"]) if p else None
    if not d:
        return
    n = len(p["changes"])
    what = "סידור חדש" if p["new"] else (f"שינוי של {n} משבצות" if n else "סידור בלי שינוי במשבצות")
    st.info(f"הסוכן מציע {what} לשבוע {week_label(d['week'])}. הסידור למעלה לא ישתנה עד שתאשר.")
    with st.expander("איך ייראה הסידור אחרי השינוי"):
        st.markdown(board_html(d["week"], d["assign"], changed_cells(p["changes"])), unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    if c1.button("אישור השינוי", key="approve_proposal", icon=":material/check:", type="primary",
                 use_container_width=True):
        st.session_state.draft_id = p["draft_id"]
        st.session_state.changed = changed_cells(p["changes"])
        st.session_state.move_result, st.session_state.proposal = None, None
        st.session_state.messages.append({"role": "assistant", "content":
                                          "אושר. השינוי נכנס לסידור כטיוטה. העובדים יראו אותו רק אחרי פרסום."})
        st.rerun()
    if c2.button("ביטול", key="cancel_proposal", icon=":material/close:", use_container_width=True):
        tools.cancel_draft(p["draft_id"])        # the agent can no longer continue from it or offer to publish it
        st.session_state.proposal, st.session_state.pending = None, None
        st.session_state.messages.append({"role": "assistant",
                                          "content": agent.cancelled_text(st.session_state.draft_id)})
        st.rerun()


def sent_html(staff: list[dict], sent: dict, x_set: set) -> str:
    """Who already sent their X's, when, and how many."""
    rows = []
    for e in staff:
        eid = e["employee_id"]
        n = sum(i == eid for (i, _d, _s) in x_set)
        when = f"הוגש ב-{core.time_text(sent[eid])}" if eid in sent else "עוד לא הוגש"
        pill = (f'<span class="pill">{icon("check")}הוגש</span>' if eid in sent
                else f'<span class="pill warn">{icon("hourglass_empty")}ממתין</span>')
        rows.append(f'<div>{avatar(e)}<span class="n"><b>{html.escape(e["name"])}</b><small>{when} · {n} X\'ים</small>'
                    f'</span>{pill}</div>')
    return '<div class="people two">' + "".join(rows) + "</div>"


def availability_page() -> None:
    week = st.session_state.week
    x_set = core.unavailable(week)
    week_header("זמינות")
    st.caption(f"כל עובד מגיש עד {core.MAX_X_PER_WEEK} X'ים מהנייד, עד {core.deadline_text(week)}")
    if core.published(week):        # who sent and when matters only until the schedule is out
        tiles([("event_busy", "סימוני X", len(x_set))])
    else:
        sent = core.submissions(week)
        staff = core.employees()
        missing = [e["name"] for e in staff if e["employee_id"] not in sent]
        tiles([("how_to_reg", "הגישו X'ים", f"{len(sent)}/{len(staff)}", "good" if not missing else "warn",
                len(sent) / len(staff)),
               ("event_busy", "סימוני X", len(x_set))])
        if missing:
            st.warning("עוד לא הגישו: " + ", ".join(missing)
                       + ". אם בונים סידור עכשיו, הם ייחשבו פנויים בכל המשמרות.")
        with st.container(key="panel_sent"):
            panel_title("fact_check", "מי הגיש")
            st.markdown(sent_html(staff, sent, x_set), unsafe_allow_html=True)
    st.markdown("<div class=\"section\">ה-X'ים של כל העובדים</div>", unsafe_allow_html=True)
    st.markdown(x_grid_html(week, x_set), unsafe_allow_html=True)
    st.caption("עובד שלא יכול ברגע האחרון? כותבים את זה בצ'אט בדף הסידור.")


def fairness_page() -> None:
    week = st.session_state.week
    page_header("הוגנות לאורך זמן", f"שלושה חודשים ({tools.HISTORY_WEEKS} שבועות) לפני {week_label(week)}")
    hist = tools.history(week)
    df = pd.DataFrame([{"עובד": e["name"], "משמרות": hist[e["employee_id"]]["shifts"],
                        "לילות": hist[e["employee_id"]]["nights"],
                        "סופי שבוע": hist[e["employee_id"]]["weekend_shifts"]} for e in core.employees()])
    top = df.sort_values("לילות", ascending=False).iloc[0]
    tiles([("work_history", "משמרות בסך הכול", int(df["משמרות"].sum())),
           ("bedtime", "משמרות לילה", int(df["לילות"].sum())),
           ("leaderboard", "הכי הרבה לילות", f"{html.escape(top['עובד'])} · {top['לילות']}", "names")])
    df["אחוז לילות"] = (df["לילות"] / df["משמרות"].where(df["משמרות"] > 0)).fillna(0).map("{:.0%}".format)
    table(df)
    chart = (alt.Chart(df).mark_bar(color="#09436D", cornerRadiusEnd=4, height=16).encode(
        y=alt.Y("עובד:N", sort="-x", title=None), x=alt.X("לילות:Q", title=None, axis=alt.Axis(tickCount=5)),
        tooltip=["עובד", "לילות", "משמרות"]).properties(height=280)
             .configure(background="#FEFEFE").configure_view(stroke=None))
    with st.container(key="panel_nights"):
        panel_title("bedtime", "משמרות לילה לפי עובד")
        st.altair_chart(chart, use_container_width=True)
    st.caption("הפותר מאזן משמרות ולילות בתוך כל שבוע. את האיזון בין השבועות המנהל רואה כאן, ויכול לבקש בצ'אט.")


def requests_page() -> None:
    """Employees' requests to be let off a published shift. The manager checks who would replace
    them (the solver, as few changes as possible), then approves and publishes, or rejects. The
    employee gets the answer as an alert in their app."""
    page_header("בקשות שינוי מעובדים", "עובד יכול לבקש שינוי במשמרת עד יומיים לפניה")
    staff = core.employee_by_id()
    reqs = core.change_requests()
    pending = [r for r in reqs if r["status"] == core.PENDING]
    if not pending:
        st.info("אין בקשות שממתינות לתשובה.")
    previews = st.session_state.setdefault("req_preview", {})
    for r in pending:
        rid, week = r["request_id"], core.parse_week(r["week"])
        name = staff[int(r["employee_id"])]["name"]
        when = f"{core.DAY_HE[r['day']]} {core.day_date(week, r['day']):%d.%m} {core.SHIFT_HE[r['shift']]}"
        with st.container(border=True, key=f"request_{rid}"):
            c_who, c_text = st.columns([1, 14], vertical_alignment="center")
            c_who.markdown(avatar(staff[int(r["employee_id"])]), unsafe_allow_html=True)
            c_text.markdown(f"**{name}** מבקש/ת להשתחרר מ**{when}** ({core.POST_HE[r['post']]})")
            c_text.caption((f"סיבה: {r['reason']} · " if r["reason"] else "")
                       + f"נשלחה {core.time_text(r['created_at'])}")
            locked = core.is_locked(week, r["day"], r["shift"])
            if locked:
                st.warning("המשמרת מתחילה בעוד פחות מיומיים, אז אי אפשר לשנות אותה בסידור. "
                           "אפשר לדחות, או לסגור את זה בטלפון.")
            note = st.text_input("הערה לעובד (לא חובה)", key=f"note_{rid}", max_chars=200)
            c1, c2, c3 = st.columns(3)
            if not locked and c1.button("מי יחליף?", key=f"check_{rid}", use_container_width=True,
                                        type="secondary" if rid in previews else "primary"):
                previews[rid] = tools.solve_schedule(week=r["week"], unavailable=[
                    {"employee": name, "day": r["day"], "shift": r["shift"]}])
            if c3.button("דחייה", key=f"reject_{rid}", icon=":material/close:", use_container_width=True):
                core.answer_request(rid, False, note)
                previews.pop(rid, None)
                st.toast(f"הבקשה של {name} נדחתה. {name.split()[0]} יקבל/תקבל התראה.")
                st.rerun()
            pv = previews.get(rid)
            if pv and pv.get("draft_id"):
                st.caption("ככה ישתנה הסידור (כל הכללים נשמרים, כמה שפחות שינויים):")
                change_table(pv["changes_vs_published"])
                if c2.button("אישור ופרסום", key=f"approve_{rid}", icon=":material/check:", type="primary",
                             use_container_width=True):
                    out = tools.publish_draft(pv["draft_id"], f"בקשת שינוי של {name}", rid, note)
                    if out.get("published"):
                        previews.pop(rid, None)
                        if st.session_state.week == week:
                            st.session_state.draft_id = None
                        st.toast(f"אושר ופורסם. {name.split()[0]} יקבל/תקבל התראה.", icon=":material/check_circle:")
                        st.rerun()
                    st.error(f'הפרסום נכשל: {out.get("error", "שגיאה")}')
                    if out.get("stale"):      # this preview can no longer be published
                        previews.pop(rid, None)
                        st.caption("כדי לראות הצעה מעודכנת, לוחצים שוב על \"מי יחליף?\".")
            elif pv and pv.get("status") == "infeasible":
                show_infeasible(pv)
            elif pv and pv.get("error"):
                st.error(pv["error"])
    done = [r for r in reqs if r["status"] != core.PENDING]
    if done:
        st.markdown('<div class="section">בקשות שנענו</div>', unsafe_allow_html=True)
        table([{
            "עובד": staff[int(r["employee_id"])]["name"],
            "משמרת": f"{core.DAY_HE[r['day']]} {core.day_date(core.parse_week(r['week']), r['day']):%d.%m} "
                     f"{core.SHIFT_HE[r['shift']]}",
            "תשובה": core.STATUS_HE[r["status"]], "הערה": r["answer_note"],
            "העובד ראה": "כן" if r["seen"] == "1" else "עוד לא"} for r in done])


def week_stats(week: dt.date, assign: dict) -> pd.DataFrame:
    """Per employee in one week: shifts, nights, weekend shifts, against their target."""
    rows = []
    for e in core.employees():
        mine = [c for c, x in assign.items() if x == e["employee_id"]]
        rows.append({"עובד": e["name"], "משמרות": len(mine), "יעד": core.target(e, week),
                     "לילות": sum(c[1] == "night" for c in mine),
                     "סוף שבוע": sum(core.is_weekend(c[0]) for c in mine)})
    return pd.DataFrame(rows)


def history_page() -> None:
    """The weeks already worked, as they were published, newest first."""
    weeks = core.past_weeks()
    page_header("היסטוריה", f"הסידורים שפורסמו ב-{len(weeks)} השבועות האחרונים")
    if not weeks:
        st.info("עוד אין שבועות קודמים.")
        return
    week = st.selectbox("שבוע", weeks, format_func=week_label, key="hist_week")
    assign = core.published(week)
    x_set = core.unavailable(week)
    tiles([weekend_tile(week), ("task_alt", "משבצות", f"{len(assign)}/42", "good", len(assign) / 42),
           ("event_busy", "סימוני X", len(x_set))])
    by_post, by_employee = st.tabs(["לפי עמדה", "לפי עובד"])
    with by_post:
        st.markdown(board_html(week, assign, notes={}), unsafe_allow_html=True)
    with by_employee:
        st.markdown(grid_html(week, assign, x_set), unsafe_allow_html=True)
    st.markdown('<div class="section">סיכום השבוע</div>', unsafe_allow_html=True)
    table(week_stats(week, assign))
    with st.container(horizontal=True):
        download_buttons(week, assign)


def run(logout) -> None:
    _init_state()
    _sidebar(logout)
    if st.session_state.page == AVAIL:
        availability_page()
    elif st.session_state.page == REQ:
        requests_page()
    elif st.session_state.page == HIST:
        history_page()
    elif st.session_state.page == FAIR:
        fairness_page()
    else:
        home_page()
