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
    st.markdown(f'<div class="section">סימון X לשבוע {week_label(week)}</div>', unsafe_allow_html=True)
    if core.published(week):
        mine = sorted((d, s) for (e, d, s) in core.unavailable(week) if e == eid)
        st.info("הסידור של השבוע הזה כבר פורסם, ולכן אי אפשר לשנות X'ים. לשינוי יש לפנות למנהל המשמרות.")
        if mine:
            st.caption("ה-X'ים שלך: " + ", ".join(f"{core.DAY_HE[d]} {core.SHIFT_HE[s]}" for d, s in mine))
        return

    sent = core.submissions(week).get(eid)
    current = {(d, s) for (e, d, s) in core.unavailable(week) if e == eid}
    if sent:
        st.success(f"נשלח למנהל ב-{dt.datetime.fromisoformat(sent):%d.%m בשעה %H:%M}. אפשר לעדכן ולשלוח שוב.")
    else:
        st.warning("עוד לא שלחת X'ים לשבוע הזה.")
    st.caption(f"לחצו על המשמרות שאתם לא יכולים לעבוד בהן (עד {core.MAX_X_PER_WEEK}). "
               "משמרת מסומנת = X.")

    marks = set()
    for d in core.DAYS:
        picked = st.pills(f"{core.DAY_HE[d]} {core.day_date(week, d):%d.%m}", SHIFT_OPTIONS,
                          selection_mode="multi", format_func=core.SHIFT_HE.get,
                          default=[s for s in core.SHIFTS if (d, s) in current], key=f"x_{week}_{eid}_{d}")
        marks |= {(d, s) for s in picked or []}

    n = len(marks)
    over = n > core.MAX_X_PER_WEEK
    (st.error if over else st.caption)(f"סומנו {n} מתוך {core.MAX_X_PER_WEEK} X'ים"
                                       + (": יש להסיר חלק לפני השליחה." if over else ""))
    if st.button("שליחה למנהל", type="primary", icon=":material/send:", disabled=over, use_container_width=True):
        r = core.save_x_marks(week, eid, marks)
        if r.get("saved"):
            st.toast("ה-X'ים נשלחו למנהל המשמרות", icon="✅")
            st.rerun()
        st.error(r.get("error", "השליחה נכשלה"))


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
    st.markdown(f'<div class="section">הסידור המפורסם · {week_label(shown)}</div>', unsafe_allow_html=True)
    if mine:
        st.markdown("**המשמרות שלך:** " + " · ".join(
            f"{core.DAY_HE[d]} {core.SHIFT_HE[s]} ({core.POST_HE[p]})" for d, s, p in mine))
    else:
        st.caption("אין לך משמרות בשבוע הזה.")
    st.markdown(board_html(shown, assign, me=eid), unsafe_allow_html=True)


def run(emp: dict, logout, today: dt.date | None = None) -> None:
    page_header(f"שלום {emp['name'].split()[0]}", "סידור עבודה · חברת האבטחה")
    _x_sheet(emp, core.parse_week("next"))
    _my_schedule(emp, today or dt.date.today())
    logout()
