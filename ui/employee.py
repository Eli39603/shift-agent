"""The employee's app, built for a phone. It opens on a short menu; each choice opens one page:
the X's for next week, a change request for a shift, the schedule, and past weeks."""

from __future__ import annotations

import datetime as dt

import streamlit as st

import core
from ui.style import board_html, brand, hero, my_shifts_html, table, week_label

SHIFT_OPTIONS = list(core.SHIFTS)
MENU, XS, CHANGE, SCHEDULE, HISTORY = "menu", "xs", "change", "schedule", "history"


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
        st.success(f"הוגש ב-{core.time_text(sent, '%d.%m, %H:%M')}. אפשר לשנות ולהגיש שוב עד {deadline}.")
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
            st.toast("הוגש. מנהל המשמרות רואה את ה-X'ים שלך.", icon=":material/check_circle:")
            st.rerun()
        st.error(r.get("error", "ההגשה לא עברה. נסו שוב."))


def _schedule_week(today: dt.date) -> dt.date | None:
    """The week the employee sees: the latest published one, ahead of today if the manager
    already published it, else the current one."""
    weeks = core.published_weeks()
    if not weeks:
        return None
    this_week = core.parse_week(today)
    shown = max((w for w in weeks if w <= max(this_week, weeks[0])), default=weeks[-1])
    later = [w for w in weeks if w > shown]
    return later[-1] if later else shown


def _my_cells(week: dt.date, eid: int) -> list:
    return sorted((c for c, e in core.published(week).items() if e == eid), key=lambda k: core.SLOT_INDEX[k[:2]])


def _my_schedule(emp: dict, shown: dt.date | None) -> None:
    eid = emp["employee_id"]
    if shown is None:
        st.info("עוד אין סידור שפורסם.")
        return
    mine = _my_cells(shown, eid)
    st.markdown(f'<div class="section">לוח משמרות · {week_label(shown)}</div>', unsafe_allow_html=True)
    if mine:
        st.markdown("**המשמרות שלך**")
        st.markdown(my_shifts_html(shown, mine), unsafe_allow_html=True)
    else:
        st.caption("אין לך משמרות בשבוע הזה.")
    st.markdown(board_html(shown, core.published(shown), me=eid), unsafe_allow_html=True)


def _cell_label(r: dict) -> str:
    return f"{core.DAY_HE[r['day']]} {core.SHIFT_HE[r['shift']]} ({core.POST_HE[r['post']]})"


def _change_request(emp: dict, week: dt.date | None) -> None:
    """Ask the manager to be let off one of your shifts, until 2 days before it."""
    eid = emp["employee_id"]
    st.markdown('<div class="section">בקשה לשינוי במשמרת</div>', unsafe_allow_html=True)
    mine = _my_cells(week, eid) if week else []
    if not mine:
        st.info("אין לך משמרות בסידור שפורסם, אז אין מה לשנות.")
        return
    st.caption(week_label(week))
    open_cells = [c for c in mine if not core.is_locked(week, c[0], c[1])]
    if open_cells:
        label = lambda c: f"{core.DAY_HE[c[0]]} {core.day_date(week, c[0]):%d.%m} {core.SHIFT_HE[c[1]]} ({core.POST_HE[c[2]]})"  # noqa: E731,E501
        cell = st.selectbox("איזו משמרת", open_cells, format_func=label, key=f"rq_cell_{week}")
        reason = st.text_input("סיבה (לא חובה)", max_chars=200, key=f"rq_reason_{week}",
                               placeholder="למשל: תור לרופא")
        if st.button("שליחת בקשה למנהל", icon=":material/outgoing_mail:", type="primary", use_container_width=True):
            r = core.request_change(week, eid, cell, reason)
            if r.get("saved"):
                st.toast("הבקשה נשלחה למנהל המשמרות. התשובה תופיע כאן.", icon=":material/outgoing_mail:")
                st.rerun()
            st.error(r["error"])
    st.caption(f"אפשר לבקש שינוי עד יומיים לפני המשמרת (כרגע: משמרות מ{core.lock_text()} והלאה). "
               "אחרי זה מתקשרים למנהל.")
    mine_req = core.change_requests(week, eid)
    if mine_req:
        table([{"משמרת": _cell_label(r), "סטטוס": core.STATUS_HE[r["status"]],
                "הערת המנהל": r["answer_note"]} for r in mine_req])


def _news(eid: int) -> tuple | None:
    """(week, my shifts) of a published week that has not started yet: what the employee should
    know about. Changes when a schedule comes out, and when their own shifts in it change."""
    now = core.current_time().date()
    week = _schedule_week(now)
    return (week, tuple(_my_cells(week, eid))) if week and week > core.parse_week(now) else None


def _news_text(news: tuple) -> str:
    """A new schedule, or a change since the employee last looked at it (in this visit)."""
    week, mine = news
    opened = st.session_state.get("news_opened")
    what = "הסידור שלך עודכן" if opened and opened[0] == week else "יצא סידור"
    count = "אין לך משמרות" if not mine else "יש לך משמרת אחת" if len(mine) == 1 else f"יש לך {len(mine)} משמרות"
    first = ""
    if mine:
        d, s, p = mine[0]
        first = f" הראשונה: {core.DAY_HE[d]} {core.day_date(week, d):%d.%m} {core.SHIFT_HE[s]} ({core.POST_HE[p]})."
    return f"{what} לשבוע {week_label(week)}. {count}.{first}"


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
    news = _news(eid)
    if news != st.session_state.setdefault("news_noticed", news):    # published while the app is open
        st.session_state.news_noticed = news
        if news and not new:              # an approved request already says that the schedule changed
            st.session_state.toasts = [(_news_text(news), ":material/calendar_month:")]
            st.rerun(scope="app")
    if new:
        shown.update(r["request_id"] for r in new)
        icons = {core.APPROVED: ":material/check_circle:", core.REJECTED: ":material/cancel:"}
        st.session_state.toasts = [(_answer_text(r), icons[r["status"]]) for r in new]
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
        st.markdown(f"**המשמרות שלך ({len(mine)})**")
        st.markdown(my_shifts_html(week, mine), unsafe_allow_html=True)
    else:
        st.caption("לא עבדת בשבוע הזה.")
    st.markdown(board_html(week, core.published(week), me=eid), unsafe_allow_html=True)


def _go(page: str) -> None:
    st.session_state.emp_page = page


def _menu(emp: dict, next_week: dt.date, shown: dt.date | None) -> None:
    """The home screen: one button per page, each with a line on where things stand."""
    eid = emp["employee_id"]
    news = _news(eid)
    if news and news != st.session_state.get("news_opened"):
        st.success(_news_text(news), icon=":material/calendar_month:")
        st.button("לצפייה בסידור", type="primary", on_click=_go, args=(SCHEDULE,), use_container_width=True,
                  key="open_news")
    if core.published(next_week):
        x_hint = "הסידור לשבוע הבא כבר יצא"
    elif not core.submission_open(next_week):
        x_hint = f"ההגשה נסגרה ב{core.deadline_text(next_week)}"
    elif core.submissions(next_week).get(eid):
        x_hint = f"הוגש · אפשר לשנות עד {core.deadline_text(next_week)}"
    else:
        x_hint = f"עוד לא הגשת · פתוח עד {core.deadline_text(next_week)}"
    pending = sum(r["status"] == core.PENDING for r in core.change_requests(employee_id=eid))
    change_hint = f"{pending} ממתינות לתשובה" if pending else "עד יומיים לפני המשמרת"
    n = len(_my_cells(shown, eid)) if shown else 0
    schedule_hint = f"{week_label(shown)} · {n} משמרות שלך" if shown else "עוד לא פורסם"
    items = [(XS, "בקשות לשבוע הבא", ":material/event_busy:", x_hint),
             (CHANGE, "בקשה לשינוי משמרת", ":material/swap_horiz:", change_hint),
             (SCHEDULE, "לוח משמרות", ":material/calendar_month:", schedule_hint),
             (HISTORY, "היסטוריה", ":material/history:", "השבועות הקודמים")]
    for page, label, icon, hint in items:
        with st.container(key=f"card_{page}"):
            st.button(label, icon=icon, on_click=_go, args=(page,), use_container_width=True, key=f"menu_{page}")
            st.caption(hint)


def _back(key: str, wide: bool = False) -> None:
    """Back to the menu: at the top of every page, and a wide one at the bottom (on a phone the
    top one is out of sight after scrolling)."""
    st.button("חזרה לתפריט", icon=":material/arrow_forward:", on_click=_go, args=(MENU,), key=key,
              use_container_width=wide)


def _next_shift_text(eid: int) -> str:
    """The employee's nearest shift that has not started yet, in a published week."""
    now = core.current_time()
    for week in core.published_weeks():
        for d, s, p in _my_cells(week, eid):
            if core.shift_start(week, d, s) > now:
                return (f"המשמרת הבאה שלך: יום {core.DAY_HE[d]} {core.day_date(week, d):%d.%m}, {core.SHIFT_HE[s]} "
                        f"({core.SHIFT_HOURS[s]}), {core.POST_HE[p]}.")
    return "אין לך משמרת קרובה בסידור שפורסם."


def run(emp: dict, logout, today: dt.date | None = None) -> None:
    if st.session_state.get("emp_page", MENU) == MENU:
        brand(small=True)
        with st.container(key="hero"):
            hero(f"שלום {emp['name'].split()[0]}", _next_shift_text(emp["employee_id"]))
    _alerts(emp["employee_id"])
    next_week = core.parse_week("next")
    shown = _schedule_week(today or core.current_time().date())
    page = st.session_state.setdefault("emp_page", MENU)
    if page == MENU:
        _menu(emp, next_week, shown)
        logout()
        return
    _back("back_top")
    if page == XS:
        _x_sheet(emp, next_week)
    elif page == CHANGE:
        _change_request(emp, shown)
    elif page == SCHEDULE:
        _my_schedule(emp, shown)
        st.session_state.news_opened = _news(emp["employee_id"])
    elif page == HISTORY:
        _history(emp)
    st.divider()
    _back("back_bottom", wide=True)
