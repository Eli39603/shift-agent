"""Streamlit UI for the shift-scheduling agent (assignment section 6: the 8 UI requirements).

Run:  streamlit run app.py
"""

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

EXAMPLES = [
    "דנה לא זמינה ביום שלישי. תבנה את השבוע הבא.",
    "מי עובד בלילה ביום חמישי בשבוע הבא?",
    "יוסי לא יכול ביום ראשון בבוקר, תסדר מחליף.",
    "תבנה את השבוע של 27.12.",
    "מי עשה הכי הרבה לילות בחודשיים האחרונים?",
]
HOME, AVAIL, FAIR = "home", "avail", "fair"
NAV = [(HOME, "סידור השבוע", ":material/calendar_month:"), (AVAIL, "זמינות (X)", ":material/event_busy:"),
       (FAIR, "הוגנות לאורך זמן", ":material/balance:")]

st.set_page_config(page_title="סידור משמרות", page_icon="🛡️", layout="wide")

# Requirement 8: Hebrew, right to left. Same visual system as the earlier project: a work tool,
# sidebar on the right, a teal title bar per screen, summary tiles, dense tables.
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Hebrew:wght@400;500;700;800&display=swap');
:root {--teal: #0F6E56; --teal-dark: #085041; --teal-light: #E1F5EE; --navy: #1F2D3D; --muted: #5B6B7C; --line: #E1E6E4;
       --control: #1F4E79; --control-bg: #E3EDF7; --patrol: #0F6E56; --patrol-bg: #E1F5EE;}
html, body, .stApp, .stApp p, .stApp div, .stApp li, .stApp label, .stApp button, .stApp input, .stApp textarea,
.stApp h1, .stApp h2, .stApp h3, .stApp h4,
.stApp span:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded)
{font-family: 'Noto Sans Hebrew', 'Segoe UI', Arial, sans-serif !important;}
.stApp, .stMarkdown, .stChatMessage, .stButton, .stAlert, .stForm, [data-testid="stSidebar"]
{direction: rtl; text-align: right;}
[data-testid="stVegaLiteChart"], pre, code {direction: ltr;}
.stApp {background: #F3F5F4;}
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stStatusWidget"] {display: none !important;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 1.6rem; max-width: 1250px;}
[data-testid="stBottomBlockContainer"] {max-width: 1250px; margin: 0 auto;}
.stButton button, .stDownloadButton button {border-radius: 8px; font-weight: 600;}
[data-testid="stAppViewContainer"] {flex-direction: row-reverse;}
section[data-testid="stSidebar"] {background: #FFFFFF; border-left: 1px solid var(--line); border-right: none;}
[data-testid="stSidebarContent"], [data-testid="stSidebarUserContent"] {padding-top: 0;}
[data-testid="stSidebarHeader"] {height: 2.2rem; min-height: 0; padding-top: .4rem; padding-bottom: 0;}
.side-brand {background: var(--teal-dark); color: #E1F5EE; margin: 0 -1rem 10px -1rem; padding: 18px 18px 14px 18px;}
.side-brand b {font-size: 1.35rem; font-weight: 800; color: #FFFFFF;}
.side-brand small {display: block; color: #9FE1CB; font-size: .8rem;}
[class*="st-key-nav_"] button {width: 100%; justify-content: flex-start; background: transparent !important;
    border: none !important; box-shadow: none !important; color: var(--navy) !important; font-weight: 500 !important;
    padding: 8px 10px !important; border-radius: 8px !important;}
[class*="st-key-nav_"] button > div {justify-content: flex-start; width: 100%;}
[class*="st-key-nav_"] button:hover {background: #F1F5F3 !important; color: var(--teal) !important;}
.pagebar {background: var(--teal); color: #FFFFFF; border-radius: 10px; padding: 12px 18px; margin: 0 0 14px 0;
          display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap;}
.pagebar b {font-size: 1.25rem; font-weight: 700;} .pagebar small {color: #E1F5EE; font-size: .9rem;}
.tiles {display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 0 0 12px 0;}
.tile {background: #FFFFFF; border: 1px solid var(--line); border-radius: 10px; padding: 9px 14px;}
.tile .l {font-size: .8rem; color: var(--muted);} .tile .v {font-size: 1.3rem; font-weight: 700; color: var(--navy);}
.tile.good {background: var(--teal-light); border-color: #9FE1CB;} .tile.good .v {color: var(--teal-dark);}
.tile.warn {background: #FAEEDA; border-color: #FAC775;} .tile.warn .v {color: #633806;}
.tile.bad {background: #FCEBEB; border-color: #F7C1C1;} .tile.bad .v {color: #791F1F;}
.section {font-weight: 700; color: var(--navy); font-size: 1.1rem; margin: 18px 0 8px 0;}

/* the weekly schedule: one row per employee, one column per day */
.grid-wrap {overflow-x: auto; background: #fff; border: 1px solid var(--line); border-radius: 10px;}
table.grid {width: 100%; border-collapse: collapse; direction: rtl; font-size: .86rem;}
table.grid th {background: #F7F9F8; color: var(--navy); font-weight: 700; padding: 7px 6px;
               border-bottom: 1px solid var(--line); text-align: center; white-space: nowrap;}
table.grid th small {display: block; color: var(--muted); font-weight: 400;}
table.grid th.wk, table.grid td.wk {background: #FBF8F1;}
table.grid td {border-top: 1px solid #EEF2EF; padding: 5px 4px; text-align: center; vertical-align: middle;
               min-width: 86px;}
table.grid td.who {text-align: right; padding-right: 12px; white-space: nowrap; min-width: 120px;}
table.grid td.who b {color: var(--navy);} table.grid td.who small {color: var(--muted); display: block;}
table.grid td.cnt, table.grid th.cnt {font-weight: 700; color: var(--navy); white-space: nowrap; min-width: 70px;}
table.grid td.cnt.off {color: #854F0B;}
.chip {display: inline-block; border-radius: 6px; padding: 2px 7px; margin: 1px; font-weight: 600; white-space: nowrap;}
.chip.control {background: var(--control-bg); color: var(--control);}
.chip.patrol {background: var(--patrol-bg); color: var(--patrol);}
.chip.chg {outline: 2px solid #EF9F27; outline-offset: -1px;}
.chip.x {background: transparent; color: #A9B4BE; font-weight: 500; text-decoration: line-through;}
.legend {color: var(--muted); font-size: .8rem; margin: 6px 2px 0 0;}

/* the schedule as it is posted: one table per post, a name in each of the 21 shifts */
.post-title {font-weight: 700; color: var(--navy); margin: 14px 0 6px 0; font-size: 1.05rem;}
.post-title .chip {font-size: .9rem;}
table.board td.name {font-weight: 600; color: var(--navy); white-space: nowrap; padding: 9px 4px;}
table.board td.name.chg {background: #FFF4E0; box-shadow: inset 0 0 0 2px #EF9F27;}
table.board td.name.empty {color: #A9B4BE; font-weight: 400;}
table.board td.shift {text-align: right; padding-right: 12px; white-space: nowrap; min-width: 110px;}
table.board td.shift small {display: block; color: var(--muted);}
.legend .chip {font-size: .75rem;}
.okbox {background: var(--teal-light); border: 1px solid #9FE1CB; color: var(--teal-dark); border-radius: 10px;
        padding: 8px 14px; font-weight: 600;}
.app-footer {margin-top: 40px; padding: 14px 0 6px 0; border-top: 1px solid var(--line); color: var(--muted);
             font-size: .8rem; text-align: center; line-height: 1.7;}
</style>
""", unsafe_allow_html=True)


# ---------- state ----------

def new_conversation() -> None:
    st.session_state.messages = []
    st.session_state.pending = None
    st.session_state.queued = None
    st.session_state.draft_id = None
    st.session_state.changed = set()
    st.session_state.infeasible = None


if "messages" not in st.session_state:
    new_conversation()
    st.session_state.page = HOME
    st.session_state.model = agent.DEFAULT_MODEL if agent.DEFAULT_MODEL in agent.MODELS else next(iter(agent.MODELS))
    st.session_state.week = core.parse_week("next")
if st.session_state.get("goto_week"):
    st.session_state.week = st.session_state.pop("goto_week")


def week_options() -> list[dt.date]:
    weeks = {core.parse_week(r["date"]) for r in core.read_csv("schedules.csv")}
    planning = core.parse_week("next")
    weeks |= {planning, planning + dt.timedelta(weeks=1)}
    return sorted(weeks)


def week_label(w: dt.date) -> str:
    end = w + dt.timedelta(days=6)
    tag = " · השבוע הבא" if w == core.parse_week("next") else ""
    return f"{w:%d.%m} עד {end:%d.%m.%Y}{tag}"


# ---------- sidebar: navigation, model picker (req. 6), new conversation (req. 1) ----------

with st.sidebar:
    st.markdown('<div class="side-brand"><b>ShiftPlanner</b><small>כלי עבודה למנהל המשמרות</small></div>',
                unsafe_allow_html=True)
    st.markdown(f"<style>section[data-testid=\"stSidebar\"] .st-key-nav_{st.session_state.page} button "
                "{background: var(--teal-light) !important; color: var(--teal-dark) !important; "
                "font-weight: 700 !important;}"
                "</style>", unsafe_allow_html=True)
    for page, label, icon in NAV:
        if st.button(label, key=f"nav_{page}", icon=icon, type="tertiary", use_container_width=True):
            st.session_state.page = page
            st.rerun()
    st.divider()
    options = week_options()
    st.selectbox("שבוע", options, key="week", format_func=week_label)
    st.selectbox("מודל", list(agent.MODELS), key="model")
    if st.button("שיחה חדשה", icon=":material/refresh:", use_container_width=True):
        new_conversation()
        st.rerun()
    st.caption("אם המודל שנבחר הגיע למגבלת הבקשות, עונה אוטומטית המודל הבא ברשימה.")
    st.caption("האפליקציה רצה בשכבה חינמית: אחרי זמן ללא שימוש היא נרדמת, והטעינה הראשונה עשויה לקחת כדקה.")


# ---------- rendering helpers ----------

def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f'<div class="pagebar"><b>{title}</b><small>{subtitle}</small></div>', unsafe_allow_html=True)


def tiles(items: list[tuple]) -> None:
    """(label, value) or (label, value, "good" / "warn" / "bad")."""
    st.markdown('<div class="tiles">' + "".join(
        f'<div class="tile {t[2] if len(t) > 2 else ""}"><div class="l">{t[0]}</div><div class="v">{t[1]}</div></div>'
        for t in items) + "</div>", unsafe_allow_html=True)


def grid_html(week: dt.date, assign: dict, x_set: set, changed: set | None = None) -> str:
    """Requirement 4 + the project's UI: a weekly table, one row per employee; a chip per shift,
    colored by post; changed cells outlined; X's struck through."""
    changed = changed or set()
    head = "".join(f'<th class="{"wk" if core.is_weekend(d) else ""}">{core.DAY_HE[d]}'
                   f'<small>{core.day_date(week, d):%d.%m}</small></th>' for d in core.DAYS)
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
        rows.append(f'<tr><td class="who"><b>{html.escape(e["name"])}</b><small>{group}</small></td>{"".join(cells)}'
                    f'<td class="cnt{" off" if got != t else ""}">{got}/{t}</td></tr>')
    legend = ('<div class="legend"><span class="chip control">חמ"ל</span> <span class="chip patrol">סיור</span> '
              '<span class="chip x">X</span> לא זמין · '
              '<span class="chip patrol chg">שינוי</span> השתנה בבקשה האחרונה · '
              'משמרות: בפועל/יעד</div>')
    return (f'<div class="grid-wrap"><table class="grid"><tr><th>עובד</th>{head}<th class="cnt">משמרות</th></tr>'
            + "".join(rows) + "</table></div>" + legend)


def board_html(week: dt.date, assign: dict, changed: set | None = None) -> str:
    """The schedule as it is posted on the wall: one table per post, 3 shifts x 7 days = 21 cells,
    the employee's name in each cell. Cells changed by the last request are outlined."""
    changed = changed or set()
    staff = core.employee_by_id()
    head = "".join(f'<th class="{"wk" if core.is_weekend(d) else ""}">{core.DAY_HE[d]}'
                   f'<small>{core.day_date(week, d):%d.%m}</small></th>' for d in core.DAYS)
    out = []
    for p in core.POSTS:
        rows = []
        for s in core.SHIFTS:
            cells = []
            for d in core.DAYS:
                e = assign.get((d, s, p))
                cls = ["name", "wk" if core.is_weekend(d) else "", "chg" if (d, s, p) in changed else "",
                       "" if e else "empty"]
                cells.append(f'<td class="{" ".join(c for c in cls if c)}">'
                             f'{html.escape(staff[e]["name"]) if e in staff else "—"}</td>')
            rows.append(f'<tr><td class="shift"><b>{core.SHIFT_HE[s]}</b><small>{core.SHIFT_HOURS[s]}</small></td>'
                        f'{"".join(cells)}</tr>')
        out.append(f'<div class="post-title"><span class="chip {p}">{html.escape(core.POST_HE[p])}</span></div>'
                   f'<div class="grid-wrap"><table class="grid board"><tr><th>משמרת</th>{head}</tr>'
                   + "".join(rows) + "</table></div>")
    return "".join(out) + '<div class="legend">משבצת מסומנת: השתנתה בבקשה האחרונה</div>'


def changed_cells(changes: list[dict] | None) -> set:
    return {(c["day"], c["shift"], c["post"]) for c in changes or []}


def schedule_csv(week: dt.date, assign: dict) -> bytes:
    staff = core.employee_by_id()
    cells = sorted(assign.items(), key=lambda kv: (core.SLOT_INDEX[kv[0][:2]], kv[0][2]))
    df = pd.DataFrame([{"תאריך": core.day_date(week, d).isoformat(), "יום": core.DAY_HE[d], "משמרת": core.SHIFT_HE[s],
                        "שעות": core.SHIFT_HOURS[s], "עמדה": core.POST_HE[p], "עובד": staff[e]["name"]}
                       for (d, s, p), e in cells])
    return df.to_csv(index=False).encode("utf-8-sig")


def show_check(check: dict) -> None:
    """Requirement: violations and warnings; a green mark when there are none."""
    if check["valid"] and not check["warnings"]:
        st.markdown('<div class="okbox">✔ הסידור עומד בכל הכללים, וכל העובדים ביעד המשמרות שלהם</div>',
                    unsafe_allow_html=True)
        return
    for v in check["violations"]:
        st.error(v["text"])
    for w in check["warnings"]:
        st.warning(w["text"])


def show_infeasible(r: dict) -> None:
    st.error("אין סידור שעומד בכל הכללים עם ה-X'ים הנוכחיים.")
    st.dataframe(pd.DataFrame([{"משמרת": b["text"], "פנויים": ", ".join(b["available"]) or "אף אחד"}
                               for b in r["bottlenecks"]]), hide_index=True, use_container_width=True)
    for s in r["suggestions"]:
        st.info(f'💡 {s["text"]}')


def render_steps(steps: list[dict]) -> None:
    """Requirement 3: every tool call, its arguments and its result, behind an expander."""
    for s in steps:
        with st.expander(f'🔧 {s["tool"]}'):
            st.write("ארגומנטים:")
            st.code(json.dumps(s["args"], ensure_ascii=False, indent=2), language="json")
            st.write("תוצאה:")
            st.code(json.dumps(s["result"], ensure_ascii=False, indent=2)[:6000], language="json")
        r = s["result"]
        if r.get("candidates"):
            st.dataframe(pd.DataFrame(r["candidates"]).rename(columns={"employee_id": "מספר", "name": "שם"}),
                         hide_index=True)
        if r.get("status") == "infeasible":
            show_infeasible(r)
        changes = r.get("changes_vs_draft") or r.get("changes_vs_published") or r.get("changes")
        if changes and r.get("draft_id"):
            st.caption("שינויים בסידור:")
            st.dataframe(pd.DataFrame([{"יום": core.DAY_HE[c["day"]], "משמרת": core.SHIFT_HE[c["shift"]],
                                        "עמדה": core.POST_HE[c["post"]], "לפני": c["before"] or "-",
                                        "אחרי": c["after"] or "-"} for c in changes]),
                         hide_index=True, use_container_width=True)


def render_message(m: dict, msg_index: int) -> None:
    with st.chat_message(m["role"]):
        if m.get("steps"):
            render_steps(m["steps"])
        (st.warning if m.get("error") else st.markdown)(m["content"])
        if m.get("fallback_model"):
            st.caption(f'המודל שנבחר לא היה זמין. ענה: {m["fallback_model"]}')


def adopt_draft(steps: list[dict]) -> None:
    """The latest draft from an answer becomes the schedule shown at the top of the page."""
    for s in reversed(steps):
        r = s["result"]
        if r.get("draft_id"):
            st.session_state.draft_id = r["draft_id"]
            st.session_state.changed = changed_cells(r.get("changes_vs_draft") or r.get("changes_vs_published")
                                                     or r.get("changes"))
            st.session_state.infeasible = None
            st.session_state.goto_week = tools.draft(r["draft_id"])["week"]
            return
        if r.get("status") == "infeasible":
            st.session_state.infeasible = r
            st.session_state.goto_week = core.parse_week(r["week_start"])
            return


# ---------- pages ----------

def home_page() -> None:
    week = st.session_state.week
    pub = core.published(week)
    d = tools.draft(st.session_state.draft_id) if st.session_state.draft_id else None
    if d and d["week"] != week:
        d = None
    x_set = d["x_set"] if d else core.unavailable(week)
    assign = d["assign"] if d else pub
    state = "טיוטה, לא פורסמה" if d else ("מפורסם" if pub else "עוד לא נבנה")
    page_header(f"סידור משמרות · {week_label(week)}", f"סטטוס: {state}")

    check = core.validate(week, assign, x_set) if assign else None
    group = core.weekend_group(week)
    members = ", ".join(e["name"].split()[0] for e in core.employees() if e["weekend_group"] == group)
    tiles([("סוף שבוע בתורנות", f"קבוצה {group}"), ("משבצות מאוישות", f"{len(assign)}/42",
           "good" if len(assign) == 42 else "warn"), ("סימוני X", len(x_set)),
           ("חריגות מכללים", len(check["violations"]) if check else "-",
            "good" if check and check["valid"] else "bad" if check else ""),
           ("אזהרות", len(check["warnings"]) if check else "-",
            "good" if check and not check["warnings"] else "warn" if check else "")])
    st.caption(f"בסוף השבוע הזה עובדים: {members}")

    if st.session_state.infeasible and core.parse_week(st.session_state.infeasible["week_start"]) == week:
        show_infeasible(st.session_state.infeasible)
    if assign:
        changed = (changed_cells(tools.changes(pub, assign)) if pub else st.session_state.changed) if d else set()
        by_post, by_employee = st.tabs(["לפי עמדה", "לפי עובד (יעדים ו-X'ים)"])
        with by_post:
            st.markdown(board_html(week, assign, changed), unsafe_allow_html=True)
        with by_employee:
            st.markdown(grid_html(week, assign, x_set, changed), unsafe_allow_html=True)
        show_check(check)
    else:
        st.info("לשבוע הזה עוד אין סידור. אפשר לבנות אותו בלחיצה, או לבקש מהסוכן בצ'אט.")

    c1, c2, c3 = st.columns(3)
    if c1.button("בנה סידור עם הפותר", icon=":material/auto_fix_high:", use_container_width=True):
        r = tools.solve_schedule(week=week.isoformat())
        if r.get("draft_id"):
            st.session_state.draft_id, st.session_state.infeasible = r["draft_id"], None
            st.session_state.changed = set()
        else:
            st.session_state.infeasible = r if r.get("status") == "infeasible" else None
        st.rerun()
    if d and c2.button("אשר ופרסם סידור", icon=":material/check_circle:", type="primary", use_container_width=True):
        st.session_state.pending = {"tool": "publish_schedule", "args": {"draft_id": st.session_state.draft_id}}
    if assign:
        c3.download_button("הורד כ-CSV", schedule_csv(week, assign), f"schedule_{week}.csv", "text/csv",
                           icon=":material/download:", use_container_width=True)
    chat_section()


def chat_section() -> None:
    st.markdown('<div class="section">שיחה עם הסוכן</div>', unsafe_allow_html=True)
    for n, m in enumerate(st.session_state.messages):
        render_message(m, n)

    clicked = None
    if not st.session_state.messages and not st.session_state.queued:   # requirement 2
        st.caption("שאלות לדוגמה:")
        cols = st.columns(2)
        for i, q in enumerate(EXAMPLES):
            if cols[i % 2].button(q, key=f"ex{i}", use_container_width=True):
                clicked = q

    pending = st.session_state.pending                                   # requirement 5
    if pending:
        d = tools.draft(pending["args"].get("draft_id", ""))
        what = f"השבוע {week_label(d['week'])}" if d else "טיוטה שלא נמצאה"
        st.info(f"לפרסם את הסידור של {what}? הסידור הקודם של השבוע יוחלף, והעובדים יראו את החדש.")
        c1, c2 = st.columns(2)
        if c1.button("✅ אשר", use_container_width=True):
            out = agent.execute_pending(pending)
            text = "הסידור פורסם." if out.get("published") else f'הפרסום נכשל: {out.get("error", "שגיאה")}'
            step = {"tool": pending["tool"], "args": pending["args"], "result": out}
            st.session_state.messages.append({"role": "assistant", "content": text, "steps": [step]})
            if out.get("published"):
                st.session_state.draft_id = None
            st.session_state.pending = None
            st.rerun()
        if c2.button("❌ בטל", use_container_width=True):
            st.session_state.messages.append({"role": "assistant", "content": "הפרסום בוטל. לא נשמר דבר."})
            st.session_state.pending = None
            st.rerun()

    question = st.chat_input("כתבו בקשה לסוכן, למשל: דנה לא יכולה ביום שלישי...") or clicked or st.session_state.queued
    if question:                                                         # requirements 1 + 7
        st.session_state.queued = None
        st.session_state.messages.append({"role": "user", "content": question})
        history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
        earlier = [s for m in st.session_state.messages for s in m.get("steps", [])]
        if st.session_state.draft_id:   # the draft on screen (also one built with the button) is the latest
            on_screen = tools.draft(st.session_state.draft_id)
            if on_screen:
                earlier.append({"tool": "screen", "result": {"draft_id": st.session_state.draft_id,
                                                             "week_start": on_screen["week"].isoformat()}})
        with st.spinner("הסוכן עובד על הסידור..."):
            try:
                r = agent.run_agent(history, model=st.session_state.model, fallback=True, earlier_steps=earlier)
            except Exception:   # never show a traceback
                r = {"answer": "אירעה תקלה לא צפויה. נסו שוב או בחרו מודל אחר.", "steps": [],
                     "error": "unexpected", "pending_action": None}
        used = r.get("model")
        st.session_state.messages.append({"role": "assistant", "content": r["answer"], "steps": r["steps"],
                                          "error": r["error"],
                                          "fallback_model": used if used and used != st.session_state.model else None})
        st.session_state.pending = r["pending_action"]
        adopt_draft(r["steps"])
        st.rerun()


def availability_page() -> None:
    week = st.session_state.week
    x_set = core.unavailable(week)
    page_header(f"זמינות · {week_label(week)}", f"כל עובד מסמן עד {core.MAX_X_PER_WEEK} X'ים בשבוע")
    cols = [f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" for d, s in core.SLOTS]
    df = pd.DataFrame([[("X" if (e["employee_id"], d, s) in x_set else "") for d, s in core.SLOTS]
                       for e in core.employees()], columns=cols, index=[e["name"] for e in core.employees()])
    st.dataframe(df, use_container_width=True)
    per = pd.DataFrame([{"עובד": e["name"], "X'ים": sum(1 for (i, _d, _s) in x_set if i == e["employee_id"])}
                        for e in core.employees()])
    over = per[per["X'ים"] > core.MAX_X_PER_WEEK]
    if not over.empty:
        st.warning("מעל המכסה: " + ", ".join(over["עובד"]))
    st.caption("לבקשות שינוי (למשל עובד שלא יכול ברגע האחרון) משתמשים בצ'אט בדף הסידור.")


def fairness_page() -> None:
    week = st.session_state.week
    page_header("הוגנות לאורך זמן", f"{tools.HISTORY_WEEKS} השבועות שלפני {week_label(week)}")
    hist = tools.history(week)
    df = pd.DataFrame([{"עובד": e["name"], "משמרות": hist[e["employee_id"]]["shifts"],
                        "לילות": hist[e["employee_id"]]["nights"],
                        "סופי שבוע": hist[e["employee_id"]]["weekend_shifts"]} for e in core.employees()])
    df["אחוז לילות"] = (df["לילות"] / df["משמרות"].where(df["משמרות"] > 0)).fillna(0).map("{:.0%}".format)
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.altair_chart(alt.Chart(df).mark_bar(color="#1F4E79").encode(
        y=alt.Y("עובד:N", sort="-x", title=None), x=alt.X("לילות:Q", title="משמרות לילה"),
        tooltip=["עובד", "לילות", "משמרות"]).properties(height=280), use_container_width=True)
    st.caption("שלב ב': ציון לכל משמרת (לילה, שישי, שבת) ואיזון אוטומטי שלו בפותר לאורך זמן.")


if st.session_state.page == AVAIL:
    availability_page()
elif st.session_state.page == FAIR:
    fairness_page()
else:
    home_page()

st.markdown('<div class="app-footer">נתונים סינתטיים: המבנה לפי חברת אבטחה אמיתית, האנשים והסימונים בדויים.<br>'
            'פרויקט בקורס מודלי שפה וסוכנים ממוחשבים, אוניברסיטת אריאל</div>', unsafe_allow_html=True)
