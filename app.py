"""ShiftPlanner: two apps behind one login.

- The shift manager builds and fixes the weekly schedule with the agent (ui/manager.py).
- Each employee marks their X's for next week from the phone and sees the published schedule
  (ui/employee.py). The X's go straight to the manager's dashboard (data/availability.csv).

Run:  streamlit run app.py
Demo login codes are synthetic (data/accounts.csv; manager: MANAGER_PIN, default 0000).
"""

from __future__ import annotations

import os

import streamlit as st

import core
import storage
from ui import employee, manager, style

st.set_page_config(page_title="סידור משמרות", page_icon="🛡️", layout="wide")
style.inject()

MANAGER_PIN = os.getenv("MANAGER_PIN", "0000")


def logout_button() -> None:
    if st.button("יציאה", icon=":material/logout:", key="logout"):
        st.session_state.clear()
        st.rerun()


def login() -> None:
    st.markdown('<div class="login-brand"><b>ShiftPlanner</b><small>סידור עבודה · חברת האבטחה</small></div>',
                unsafe_allow_html=True)
    as_employee, as_manager = st.tabs(["כניסת עובד", "כניסת מנהל משמרות"])
    with as_employee, st.form("employee_login"):
        staff = core.employees()
        who = st.selectbox("שם", staff, format_func=lambda e: e["name"], index=None, placeholder="בחרו את שמכם")
        pin = st.text_input("קוד כניסה", type="password", max_chars=4)
        if st.form_submit_button("כניסה", type="primary", use_container_width=True):
            if who and core.check_pin(who["employee_id"], pin):
                st.session_state.user = {"role": "employee", "employee_id": who["employee_id"]}
                st.rerun()
            st.error("שם או קוד לא נכונים")
    with as_manager, st.form("manager_login"):
        pin = st.text_input("קוד מנהל", type="password")
        if st.form_submit_button("כניסה", type="primary", use_container_width=True):
            if pin == MANAGER_PIN:
                st.session_state.user = {"role": "manager"}
                st.rerun()
            st.error("קוד לא נכון")
    st.caption("גרסת הדגמה עם נתונים סינתטיים. קודים: מנהל 0000; עובדים 1111 (דנה), 1222 (יוסי לוי) "
               "וכך הלאה עד 1999 (תומר). או כניסה מהירה:")
    demo_manager, demo_employee = st.columns(2)
    if demo_manager.button("הדגמה: מנהל המשמרות", icon=":material/dashboard:", use_container_width=True):
        st.session_state.user = {"role": "manager"}
        st.rerun()
    if demo_employee.button("הדגמה: עובד (עומר)", icon=":material/smartphone:", use_container_width=True):
        st.session_state.user = {"role": "employee", "employee_id": 8}
        st.rerun()


user = st.session_state.get("user")
try:
    if user is None:
        login()
    elif user["role"] == "manager":
        manager.run(logout_button)
    else:
        employee.run(core.employee_by_id()[user["employee_id"]], logout_button)
except storage.StorageError:
    st.error("אין חיבור למאגר הנתונים (Supabase) כרגע. כדאי לרענן את הדף בעוד דקה.")
style.footer()
