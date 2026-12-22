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
from ui import share
from ui.style import board_html, page_header, tiles, week_label

EXAMPLES = [
    "דנה לא זמינה ביום שלישי. תבנה את השבוע הבא.",
    "מי עובד בלילה ביום חמישי בשבוע הבא?",
    "יוסי לא יכול ביום ראשון בבוקר, תסדר מחליף.",
    "תבנה את השבוע של 27.12.",
    "מי עשה הכי הרבה לילות בשלושת החודשים האחרונים?",
]
HOME, AVAIL, REQ, HIST, FAIR = "home", "avail", "req", "hist", "fair"
NAV = [(HOME, "סידור השבוע", ":material/calendar_month:"), (AVAIL, "זמינות (X)", ":material/event_busy:"),
       (REQ, "בקשות שינוי", ":material/inbox:"), (HIST, "היסטוריה", ":material/history:"),
       (FAIR, "הוגנות לאורך זמן", ":material/balance:")]


# ---------- state ----------

def new_conversation() -> None:
    st.session_state.messages = []
    st.session_state.pending = None
    st.session_state.queued = None
    st.session_state.draft_id = None
    st.session_state.changed = set()
    st.session_state.infeasible = None
    st.session_state.build_error = None
    st.session_state.proposal = None


def _init_state() -> None:
    if "messages" not in st.session_state:
        new_conversation()
        st.session_state.page = HOME
        default = agent.DEFAULT_MODEL if agent.DEFAULT_MODEL in agent.MODELS else next(iter(agent.MODELS))
        st.session_state.model = default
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
        st.markdown('<div class="side-brand"><b>ShiftPlanner</b><small>כלי עבודה למנהל המשמרות</small></div>',
                    unsafe_allow_html=True)
        st.markdown(f"<style>section[data-testid=\"stSidebar\"] .st-key-nav_{st.session_state.page} button "
                    "{background: var(--teal-light) !important; color: var(--teal-dark) !important; "
                    "font-weight: 700 !important;}"
                    "</style>", unsafe_allow_html=True)
        waiting = sum(r["status"] == core.PENDING for r in core.change_requests())
        for page, label, icon in NAV:
            if page == REQ and waiting:
                label = f"{label} ({waiting})"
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
        logout()


# ---------- rendering helpers ----------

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
        st.markdown('<div class="okbox">✔ אין חריגות, וכל עובד קיבל את מספר המשמרות שלו</div>',
                    unsafe_allow_html=True)
        return
    for v in check["violations"]:
        st.error(v["text"])
    for w in check["warnings"]:
        st.warning(w["text"])


def change_table(changes: list[dict]) -> None:
    st.dataframe(pd.DataFrame([{"יום": core.DAY_HE[c["day"]], "משמרת": core.SHIFT_HE[c["shift"]],
                                "עמדה": core.POST_HE[c["post"]], "לפני": c["before"] or "-",
                                "אחרי": c["after"] or "-"} for c in changes]),
                 hide_index=True, use_container_width=True)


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
    st.dataframe(pd.DataFrame([{"משמרת": b["text"], "פנויים": ", ".join(b["available"]) or "אף אחד"}
                               for b in r["bottlenecks"]]), hide_index=True, use_container_width=True)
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
        r = s["result"]
        if r.get("candidates"):
            st.dataframe(pd.DataFrame(r["candidates"]).rename(columns={"employee_id": "מספר", "name": "שם"}),
                         hide_index=True)
        if r.get("status") == "infeasible":
            show_infeasible(r)
        changes = r.get("changes_vs_draft") or r.get("changes_vs_published") or r.get("changes")
        if changes and r.get("draft_id"):
            st.caption("שינויים בסידור:")
            change_table(changes)


def render_message(m: dict, msg_index: int) -> None:
    with st.chat_message(m["role"]):
        if m.get("steps"):
            render_steps(m["steps"])
        (st.warning if m.get("error") else st.markdown)(m["content"])
        if m.get("fallback_model"):
            st.caption(f'המודל שנבחר לא היה זמין. ענה: {m["fallback_model"]}')


def adopt_draft(steps: list[dict]) -> None:
    """The latest draft from an answer becomes a proposal. The schedule at the top of the page
    changes only when the manager approves it (approve_proposal)."""
    for s in reversed(steps):
        r = s["result"]
        if r.get("draft_id"):
            st.session_state.proposal = {"draft_id": r["draft_id"],
                                         "changes": r.get("changes_vs_draft") or r.get("changes_vs_published")
                                         or r.get("changes") or [],
                                         "new": not st.session_state.draft_id and not r.get("changes_vs_published")}
            st.session_state.infeasible = None
            st.session_state.goto_week = tools.draft(r["draft_id"])["week"]
            return
        if r.get("status") == "infeasible":
            st.session_state.infeasible = r
            st.session_state.goto_week = core.parse_week(r["week_start"])
            return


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
    return (f"עובדים בסוף השבוע ({fri:%d.%m}–{sat:%d.%m})", names, "names")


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

    if not pub:
        missing = [e["name"].split()[0] for e in core.employees() if e["employee_id"] not in core.submissions(week)]
        not_sent = f" עוד לא הגישו: {', '.join(missing)}." if missing else " כולם הגישו."
        if core.submission_open(week):
            st.info(f"הגשת X'ים פתוחה עד {core.deadline_text(week)}, והסידור יוצא ב{core.publish_text(week)}."
                    + not_sent)
        else:
            st.info(f"ההגשה נסגרה ב{core.deadline_text(week)}. הסידור צריך לצאת ב{core.publish_text(week)}."
                    + not_sent)
    check = core.validate(week, assign, x_set) if assign else None
    staff = core.employees()
    sent = sum(e["employee_id"] in core.submissions(week) for e in staff)
    pending = sum(r["status"] == core.PENDING for r in core.change_requests())
    items = [weekend_tile(week),
             ("הגישו X'ים", f"{sent}/{len(staff)}", "good" if sent == len(staff) else "warn"),
             ("בקשות שינוי ממתינות", pending, "warn" if pending else "good")]
    if check and not check["valid"]:     # only when there is something to fix
        items.append(("חריגות מכללים", len(check["violations"]), "bad"))
    tiles(items)

    if st.session_state.infeasible and core.parse_week(st.session_state.infeasible["week_start"]) == week:
        show_infeasible(st.session_state.infeasible)
    if assign:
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
    else:
        st.info("עוד אין סידור לשבוע הזה. אפשר לבנות אותו בכפתור למטה, או לבקש בצ'אט.")

    c1, c2, c3 = st.columns(3)
    if c1.button("בניית סידור", icon=":material/auto_fix_high:", use_container_width=True):
        r = tools.solve_schedule(week=week.isoformat())
        st.session_state.build_error = r.get("error")
        if r.get("draft_id"):
            st.session_state.draft_id, st.session_state.infeasible = r["draft_id"], None
            st.session_state.changed, st.session_state.move_result = set(), None
        else:
            st.session_state.infeasible = r if r.get("status") == "infeasible" else None
        st.rerun()
    if d and core.submission_open(week):
        st.caption(f"ההגשה לעובדים פתוחה עד {core.deadline_text(week)}. פרסום לפני כן סוגר אותה.")
    if d and c2.button("פרסום הסידור", icon=":material/check_circle:", type="primary", use_container_width=True):
        st.session_state.pending = {"tool": "publish_schedule", "args": {"draft_id": st.session_state.draft_id}}
    if pub and not d:          # only what the employees already see, never a draft
        c2.link_button("שיתוף בוואטסאפ", share.whatsapp_url(share.schedule_text(week, pub)), icon=":material/share:",
                       use_container_width=True)
    if assign:
        c3.download_button("הורדה (CSV)", schedule_csv(week, assign), f"schedule_{week}.csv", "text/csv",
                           icon=":material/download:", use_container_width=True)
    if st.session_state.get("build_error"):
        st.error(st.session_state.pop("build_error"))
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

    proposal_box()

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
            if out.get("published"):   # publishing is itself the manager's approval
                st.session_state.draft_id, st.session_state.proposal = None, None
            st.session_state.pending = None
            st.rerun()
        if c2.button("❌ בטל", use_container_width=True):
            st.session_state.messages.append({"role": "assistant", "content": "בוטל. שום דבר לא נשמר."})
            st.session_state.pending = None
            st.rerun()

    question = st.chat_input("כתבו בקשה לסוכן, למשל: דנה לא יכולה ביום שלישי...") or clicked or st.session_state.queued
    if question:                                                         # requirements 1 + 7
        st.session_state.queued = None
        st.session_state.messages.append({"role": "user", "content": question})
        history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
        earlier = [s for m in st.session_state.messages for s in m.get("steps", [])]
        # The agent continues from the proposal still waiting for approval, else from the draft on screen
        # (also one built with the button or moved by hand); a cancelled proposal is not used.
        base_id = (st.session_state.proposal or {}).get("draft_id") or st.session_state.draft_id
        if base_id:
            base = tools.draft(base_id)
            if base:
                earlier.append({"tool": "screen", "result": {"draft_id": base_id,
                                                             "week_start": base["week"].isoformat()}})
        with st.spinner("עובד על זה..."):
            try:
                r = agent.run_agent(history, model=st.session_state.model, fallback=True, earlier_steps=earlier)
            except Exception:   # never show a traceback
                r = {"answer": "משהו השתבש. נסו שוב, או בחרו מודל אחר בסרגל הצד.", "steps": [],
                     "error": "unexpected", "pending_action": None}
        used = r.get("model")
        st.session_state.messages.append({"role": "assistant", "content": r["answer"], "steps": r["steps"],
                                          "error": r["error"],
                                          "fallback_model": used if used and used != st.session_state.model else None})
        st.session_state.pending = r["pending_action"]
        adopt_draft(r["steps"])
        st.rerun()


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
    if c1.button("✅ אישור השינוי", key="approve_proposal", use_container_width=True, type="primary"):
        st.session_state.draft_id = p["draft_id"]
        st.session_state.changed = changed_cells(p["changes"])
        st.session_state.move_result, st.session_state.proposal = None, None
        st.session_state.messages.append({"role": "assistant", "content":
                                          "אושר. השינוי נכנס לסידור כטיוטה. העובדים יראו אותו רק אחרי פרסום."})
        st.rerun()
    if c2.button("❌ ביטול", key="cancel_proposal", use_container_width=True):
        st.session_state.proposal = None
        st.session_state.messages.append({"role": "assistant", "content": "ההצעה בוטלה. הסידור נשאר כמו שהיה."})
        st.rerun()


def availability_page() -> None:
    week = st.session_state.week
    x_set = core.unavailable(week)
    page_header(f"זמינות · {week_label(week)}",
                f"כל עובד מגיש עד {core.MAX_X_PER_WEEK} X'ים מהנייד, עד {core.deadline_text(week)}")
    sent = core.submissions(week)
    staff = core.employees()
    missing = [e["name"] for e in staff if e["employee_id"] not in sent]
    tiles([("הגישו X'ים", f"{len(sent)}/{len(staff)}", "good" if not missing else "warn"), ("סימוני X", len(x_set))])
    if missing and not core.published(week):
        st.warning("עוד לא הגישו: " + ", ".join(missing) + ". אם בונים סידור עכשיו, הם ייחשבו פנויים בכל המשמרות.")
    st.dataframe(pd.DataFrame([{
        "עובד": e["name"],
        "סטטוס": "הוגש" if e["employee_id"] in sent else "לא הוגש",
        "מועד הגשה": core.time_text(sent[e["employee_id"]]) if e["employee_id"] in sent else "",
        "X'ים": sum(1 for (i, _d, _s) in x_set if i == e["employee_id"]),
    } for e in staff]), hide_index=True, use_container_width=True)
    st.markdown("<div class=\"section\">ה-X'ים של כל העובדים</div>", unsafe_allow_html=True)
    cols = [f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" for d, s in core.SLOTS]
    df = pd.DataFrame([[("X" if (e["employee_id"], d, s) in x_set else "") for d, s in core.SLOTS]
                       for e in core.employees()], columns=cols, index=[e["name"] for e in core.employees()])
    st.dataframe(df, use_container_width=True)
    st.caption("עובד שלא יכול ברגע האחרון? כותבים את זה בצ'אט בדף הסידור.")


def fairness_page() -> None:
    week = st.session_state.week
    page_header("הוגנות לאורך זמן", f"שלושה חודשים ({tools.HISTORY_WEEKS} שבועות) לפני {week_label(week)}")
    hist = tools.history(week)
    df = pd.DataFrame([{"עובד": e["name"], "משמרות": hist[e["employee_id"]]["shifts"],
                        "לילות": hist[e["employee_id"]]["nights"],
                        "סופי שבוע": hist[e["employee_id"]]["weekend_shifts"]} for e in core.employees()])
    df["אחוז לילות"] = (df["לילות"] / df["משמרות"].where(df["משמרות"] > 0)).fillna(0).map("{:.0%}".format)
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.altair_chart(alt.Chart(df).mark_bar(color="#1F4E79").encode(
        y=alt.Y("עובד:N", sort="-x", title=None), x=alt.X("לילות:Q", title="משמרות לילה"),
        tooltip=["עובד", "לילות", "משמרות"]).properties(height=280), use_container_width=True)
    st.caption("כרגע זה רק מוצג. בשלב הבא הפותר יאזן לילות וסופי שבוע לאורך זמן.")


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
        with st.container(border=True):
            st.markdown(f"**{name}** מבקש/ת להשתחרר מ**{when}** ({core.POST_HE[r['post']]})")
            st.caption((f"סיבה: {r['reason']} · " if r["reason"] else "")
                       + f"נשלחה {core.time_text(r['created_at'])}")
            locked = core.is_locked(week, r["day"], r["shift"])
            if locked:
                st.warning("המשמרת מתחילה בעוד פחות מיומיים, אז אי אפשר לשנות אותה בסידור. "
                           "אפשר לדחות, או לסגור את זה בטלפון.")
            note = st.text_input("הערה לעובד (לא חובה)", key=f"note_{rid}", max_chars=200)
            c1, c2, c3 = st.columns(3)
            if not locked and c1.button("מי יחליף?", key=f"check_{rid}", use_container_width=True):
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
                        st.toast(f"אושר ופורסם. {name.split()[0]} יקבל/תקבל התראה.", icon="✅")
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
        st.dataframe(pd.DataFrame([{
            "עובד": staff[int(r["employee_id"])]["name"],
            "משמרת": f"{core.DAY_HE[r['day']]} {core.day_date(core.parse_week(r['week']), r['day']):%d.%m} "
                     f"{core.SHIFT_HE[r['shift']]}",
            "תשובה": core.STATUS_HE[r["status"]], "הערה": r["answer_note"],
            "העובד ראה": "כן" if r["seen"] == "1" else "עוד לא"} for r in done]),
            hide_index=True, use_container_width=True)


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
    tiles([weekend_tile(week), ("משבצות", f"{len(assign)}/42"),
           ("סימוני X", len(x_set))])
    by_post, by_employee = st.tabs(["לפי עמדה", "לפי עובד"])
    with by_post:
        st.markdown(board_html(week, assign), unsafe_allow_html=True)
    with by_employee:
        st.markdown(grid_html(week, assign, x_set), unsafe_allow_html=True)
    st.markdown('<div class="section">סיכום השבוע</div>', unsafe_allow_html=True)
    st.dataframe(week_stats(week, assign), hide_index=True, use_container_width=True)
    st.download_button("הורדה (CSV)", schedule_csv(week, assign), f"schedule_{week}.csv", "text/csv",
                       icon=":material/download:")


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
