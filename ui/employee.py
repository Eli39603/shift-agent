"""The employee's app, built for a phone: mark the X's for next week and send them to the
manager, and see the published schedule with your own shifts highlighted."""

from __future__ import annotations

import datetime as dt

import streamlit as st

import core
from ui.style import board_html, page_header, week_label

SHIFT_OPTIONS = list(core.SHIFTS)


def _x_sheet(emp: dict, week: dt.date) -> None:
    eid = emp["employee_id"]
    st.markdown(f'<div class="section">הגשת X\'ים · {week_label(week)}</div>', unsafe_allow_html=True)
    if core.published(week):
        mine = sorted((d, s) for (e, d, s) in core.unavailable(week) if e == eid)
        st.info("הסידור לשבוע הזה כבר יצא. לשינוי צריך לדבר עם מנהל המשמרות.")
        if mine:
            st.caption("ה-X'ים שלך: " + ", ".join(f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" for d, s in mine))
        return

    sent = core.submissions(week).get(eid)
    current = {(d, s) for (e, d, s) in core.unavailable(week) if e == eid}
    deadline, out = core.deadline_text(week), core.publish_text(week)
    if not core.submission_open(week):
        st.info(f"ההגשה לשבוע הזה נסגרה ב{deadline}. הסידור יוצא ב{out}.")
        if current:
            st.caption("ה-X'ים שלך: " + ", ".join(
                f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" for d, s in sorted(current, key=core.SLOT_INDEX.get)))
        return
    if sent:
        st.success(f"הוגש ב-{dt.datetime.fromisoformat(sent):%d.%m, %H:%M}. אפשר לשנות ולהגיש שוב עד {deadline}.")
    else:
        st.warning(f"עוד לא הגשת X'ים לשבוע הזה. ההגשה פתוחה עד {deadline}.")
    st.caption(f"סמנו X על המשמרות שאתם לא יכולים לעבוד בהן. עד {core.MAX_X_PER_WEEK} בשבוע. "
               f"הסידור יוצא ב{out}.")

    marks = set()
    for d in core.DAYS:
        picked = st.pills(f"{core.DAY_HE[d]} {core.day_date(week, d):%d.%m}", SHIFT_OPTIONS,
                          selection_mode="multi", format_func=core.SHIFT_HE.get,
                          default=[s for s in core.SHIFTS if (d, s) in current], key=f"x_{week}_{eid}_{d}")
        marks |= {(d, s) for s in picked or []}

    n = len(marks)
    over = n > core.MAX_X_PER_WEEK
    (st.error if over else st.caption)(f"{n} מתוך {core.MAX_X_PER_WEEK} X'ים"
                                       + (". צריך להוריד כמה לפני ההגשה." if over else ""))
    if st.button("הגשה", type="primary", icon=":material/send:", disabled=over, use_container_width=True):
        r = core.save_x_marks(week, eid, marks)
        if r.get("saved"):
            st.toast("הוגש. מנהל המשמרות רואה את ה-X'ים שלך.", icon="✅")
            st.rerun()
        st.error(r.get("error", "ההגשה לא עברה. נסו שוב."))


def _my_schedule(emp: dict, today: dt.date) -> None:
    eid = emp["employee_id"]
    weeks = sorted({core.parse_week(r["date"]) for r in core.read_csv("schedules.csv")})
    if not weeks:
        return
    this_week = core.parse_week(today)
    shown = max((w for w in weeks if w <= max(this_week, weeks[0])), default=weeks[-1])
    later = [w for w in weeks if w > shown]
    if later:   # a published week ahead of today (the manager published next week): show it
        shown = later[-1]
    assign = core.published(shown)
    mine = sorted(((d, s, p) for (d, s, p), e in assign.items() if e == eid), key=lambda k: core.SLOT_INDEX[k[:2]])
    st.markdown(f'<div class="section">הסידור · {week_label(shown)}</div>', unsafe_allow_html=True)
    if mine:
        st.markdown("**המשמרות שלך:** " + " · ".join(
            f"{core.DAY_HE[d]} {core.SHIFT_HE[s]} ({core.POST_HE[p]})" for d, s, p in mine))
    else:
        st.caption("אין לך משמרות בשבוע הזה.")
    st.markdown(board_html(shown, assign, me=eid), unsafe_allow_html=True)
    if mine:
        _change_request(emp, shown, mine)


def _cell_label(r: dict) -> str:
    return f"{core.DAY_HE[r['day']]} {core.SHIFT_HE[r['shift']]} ({core.POST_HE[r['post']]})"


def _change_request(emp: dict, week: dt.date, mine: list) -> None:
    """Ask the manager to be let off one of your shifts, until 2 days before it."""
    eid = emp["employee_id"]
    st.markdown('<div class="section">בקשה לשינוי במשמרת</div>', unsafe_allow_html=True)
    open_cells = [c for c in mine if not core.is_locked(week, c[0], c[1])]
    if open_cells:
        label = lambda c: f"{core.DAY_HE[c[0]]} {core.day_date(week, c[0]):%d.%m} {core.SHIFT_HE[c[1]]} ({core.POST_HE[c[2]]})"  # noqa: E731,E501
        cell = st.selectbox("איזו משמרת", open_cells, format_func=label, key=f"rq_cell_{week}")
        reason = st.text_input("סיבה (לא חובה)", max_chars=200, key=f"rq_reason_{week}",
                               placeholder="למשל: תור לרופא")
        if st.button("שליחת בקשה למנהל", icon=":material/outgoing_mail:", use_container_width=True):
            r = core.request_change(week, eid, cell, reason)
            if r.get("saved"):
                st.toast("הבקשה נשלחה למנהל המשמרות. התשובה תופיע כאן.", icon="📨")
                st.rerun()
            st.error(r["error"])
    st.caption(f"אפשר לבקש שינוי עד יומיים לפני המשמרת (כרגע: משמרות מ{core.lock_text()} והלאה). "
               "אחרי זה מתקשרים למנהל.")
    mine_req = core.change_requests(week, eid)
    if mine_req:
        st.dataframe([{"משמרת": _cell_label(r), "סטטוס": core.STATUS_HE[r["status"]],
                       "הערת המנהל": r["answer_note"]} for r in mine_req], hide_index=True, use_container_width=True)


@st.fragment(run_every="10s")
def _alerts(eid: int) -> None:
    """The manager's answers, checked every 10 seconds while the app is open. A new answer reloads
    the page (so the schedule below is current) and pops up once; a banner stays until the employee
    taps "הבנתי"."""
    for text, icon in st.session_state.pop("toasts", []):
        st.toast(text, icon=icon)
    shown = st.session_state.setdefault("alerted", set())
    answers = core.unseen_answers(eid)
    new = [r for r in answers if r["request_id"] not in shown]
    if new:
        shown.update(r["request_id"] for r in new)
        st.session_state.toasts = [(_answer_text(r), "✅" if r["status"] == core.APPROVED else "❌") for r in new]
        st.rerun(scope="app")
    for r in answers:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        (c1.success if r["status"] == core.APPROVED else c1.error)(_answer_text(r))
        if c2.button("הבנתי", key=f"seen_{r['request_id']}"):
            core.mark_seen(r["request_id"])
            st.rerun(scope="app")


def _answer_text(r: dict) -> str:
    ok = r["status"] == core.APPROVED
    return (f"הבקשה שלך על {_cell_label(r)} {'אושרה' if ok else 'נדחתה'}"
            + (f": {r['answer_note']}" if r["answer_note"] else ".")
            + (" הסידור עודכן." if ok else ""))


def _history(emp: dict) -> None:
    """My past weeks: which shifts I worked, and the whole board of that week."""
    eid = emp["employee_id"]
    weeks = core.past_weeks()
    if not weeks:
        st.info("עוד אין שבועות קודמים.")
        return
    worked = {w: sorted((c for c, e in core.published(w).items() if e == eid), key=lambda c: core.SLOT_INDEX[c[:2]])
              for w in weeks}
    total = sum(len(v) for v in worked.values())
    nights = sum(c[1] == "night" for v in worked.values() for c in v)
    st.caption(f"ב-{len(weeks)} השבועות האחרונים: {total} משמרות, מתוכן {nights} לילות.")
    week = st.selectbox("שבוע", weeks, format_func=week_label, key="emp_hist_week")
    mine = worked[week]
    if mine:
        st.markdown(f"**המשמרות שלך ({len(mine)}):** " + " · ".join(
            f"{core.DAY_HE[d]} {core.SHIFT_HE[s]} ({core.POST_HE[p]})" for d, s, p in mine))
    else:
        st.caption("לא עבדת בשבוע הזה.")
    st.markdown(board_html(week, core.published(week), me=eid), unsafe_allow_html=True)


def run(emp: dict, logout, today: dt.date | None = None) -> None:
    page_header(f"שלום {emp['name'].split()[0]}", "סידור עבודה · חברת האבטחה")
    _alerts(emp["employee_id"])
    now_tab, history_tab = st.tabs(["השבוע", "היסטוריה"])
    with now_tab:
        _x_sheet(emp, core.parse_week("next"))
        _my_schedule(emp, today or core.current_time().date())
    with history_tab:
        _history(emp)
    logout()
