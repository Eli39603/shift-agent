"""The look shared by both apps: Hebrew, right to left, the teal work-tool style
(assignment UI requirement 8), and the renderers both apps use."""

from __future__ import annotations

import datetime as dt
import html

import pandas as pd
import streamlit as st

import core

CSS = """<style>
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
.stMarkdown ul, .stMarkdown ol, .stMarkdown li {text-align: right;}
.stMarkdown li {margin: .2em 1.2em .2em 0; padding: 0;}
.stButton button, .stDownloadButton button {border-radius: 8px; font-weight: 600;}
/* Streamlit cuts a long button text with "..."; the example questions must be readable in full. */
.stButton button [data-testid="stMarkdownContainer"], .stButton button [data-testid="stMarkdownContainer"] p {
    white-space: normal; overflow: visible; text-overflow: clip;}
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
.tile.names .v {font-size: 1rem;}
.tile.good {background: var(--teal-light); border-color: #9FE1CB;} .tile.good .v {color: var(--teal-dark);}
.tile.warn {background: #FAEEDA; border-color: #FAC775;} .tile.warn .v {color: #633806;}
.tile.bad {background: #FCEBEB; border-color: #F7C1C1;} .tile.bad .v {color: #791F1F;}
.login-brand {background: var(--teal-dark); color: #E1F5EE; border-radius: 12px; padding: 22px; margin: 10px auto 18px;
               max-width: 460px; text-align: center;}
.login-brand b {display: block; font-size: 1.6rem; color: #fff;}
.login-brand small {font-size: .9rem;}
/* the employee's X sheet: a picked shift is an X, in red */
[data-testid="stButtonGroup"] button[data-variant="pills"] {min-width: 70px; min-height: 40px;}
[data-testid="stButtonGroup"] button[data-variant="pills"][aria-pressed="true"] {
  background: #FCEBEB !important; border-color: #E24B4A !important; color: #A32D2D !important; font-weight: 700;}
[data-testid="stButtonGroup"] button[data-variant="pills"][aria-pressed="true"]::before {content: "✕ ";}
/* phone: the employee app; the tables scroll sideways instead of squeezing */
@media (max-width: 640px) {
  .pagebar b {font-size: 1.05rem;}
  table.grid {font-size: .78rem;}
  table.board td.shift {min-width: 72px; padding-right: 6px;}
  table.board td.name {padding: 7px 3px;}
}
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
.chip.off {background: #FCEBEB; color: #A32D2D;}
.chip.x {background: transparent; color: #A9B4BE; font-weight: 500; text-decoration: line-through;}
.legend {color: var(--muted); font-size: .8rem; margin: 6px 2px 0 0;}

/* the schedule as it is posted: one table per post, a name in each of the 21 shifts */
.post-title {font-weight: 700; color: var(--navy); margin: 14px 0 6px 0; font-size: 1.05rem;}
.post-title .chip {font-size: .9rem;}
table.board td.name {font-weight: 600; color: var(--navy); white-space: nowrap; padding: 9px 4px;}
table.board td.name.chg {background: #FFF4E0; box-shadow: inset 0 0 0 2px #EF9F27;}
table.board td.name.me {background: var(--teal); color: #fff;}
table.board td.name.lock {background: #EEF0EF; color: #6B7280;}
table.board td.name small {display: block; font-weight: 500; font-size: .75rem; border-radius: 6px; margin-top: 3px;
                           padding: 1px 4px;}
table.board small.b0 {background: #FCEBEB; color: #791F1F;} table.board small.b1 {background: #FAEEDA; color: #633806;}
table.board small.b2 {color: var(--teal-dark);}
table.board td.name.empty {color: #A9B4BE; font-weight: 400;}
table.board td.shift {text-align: right; padding-right: 12px; white-space: nowrap; min-width: 110px;}
table.board td.shift small {display: block; color: var(--muted);}
.legend .chip {font-size: .75rem;}
[data-testid="stTable"] table {direction: rtl; font-size: .9rem; background: #fff;}
[data-testid="stTable"] th, [data-testid="stTable"] td {text-align: right !important; vertical-align: top;}
[data-testid="stTable"] th {color: var(--navy); font-weight: 700;}
[data-testid="stTable"] td:first-child {white-space: nowrap;}
.okbox {background: var(--teal-light); border: 1px solid #9FE1CB; color: var(--teal-dark); border-radius: 10px;
        padding: 8px 14px; font-weight: 600;}
.app-footer {margin-top: 40px; padding: 14px 0 6px 0; border-top: 1px solid var(--line); color: var(--muted);
             font-size: .8rem; text-align: center; line-height: 1.7;}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def week_label(w: dt.date) -> str:
    end = w + dt.timedelta(days=6)
    tag = " · השבוע הבא" if w == core.parse_week("next") else ""
    return f"{w:%d.%m} עד {end:%d.%m.%Y}{tag}"


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f'<div class="pagebar"><b>{title}</b><small>{subtitle}</small></div>', unsafe_allow_html=True)


def tiles(items: list[tuple]) -> None:
    """(label, value) or (label, value, "good" / "warn" / "bad")."""
    st.markdown('<div class="tiles">' + "".join(
        f'<div class="tile {t[2] if len(t) > 2 else ""}"><div class="l">{t[0]}</div><div class="v">{t[1]}</div></div>'
        for t in items) + "</div>", unsafe_allow_html=True)


def board_html(week: dt.date, assign: dict, changed: set | None = None, me: int | None = None,
               locked: set | None = None, notes: dict | None = None) -> str:
    """The schedule as it is posted on the wall: one table per post, 3 shifts x 7 days = 21 cells,
    the employee's name in each cell. Cells changed by the last request are outlined; with `me`,
    that employee's shifts are highlighted (the employee app). `notes` {cell: (text, css class)}
    adds a small line under the name (the backup map)."""
    changed, locked = changed or set(), locked or set()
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
                       "" if e else "empty", "me" if me is not None and e == me else "",
                       "lock" if (d, s, p) in locked else ""]
                text, note_cls = (notes or {}).get((d, s, p), ("", ""))
                small = f'<small class="{note_cls}">{html.escape(text)}</small>' if text else ""
                cells.append(f'<td class="{" ".join(c for c in cls if c)}">'
                             f'{html.escape(staff[e]["name"]) if e in staff else "—"}{small}</td>')
            rows.append(f'<tr><td class="shift"><b>{core.SHIFT_HE[s]}</b><small>{core.SHIFT_HOURS[s]}</small></td>'
                        f'{"".join(cells)}</tr>')
        out.append(f'<div class="post-title"><span class="chip {p}">{html.escape(core.POST_HE[p])}</span></div>'
                   f'<div class="grid-wrap"><table class="grid board"><tr><th>משמרת</th>{head}</tr>'
                   + "".join(rows) + "</table></div>")
    if notes is not None:
        return "".join(out)
    note = "המשמרות שלך מודגשות" if me is not None else "משבצת מסומנת: השתנתה בבקשה האחרונה"
    if locked and me is None:
        note += " · משבצת אפורה: פחות מיומיים עד המשמרת, נעולה לשינויים"
    return "".join(out) + f'<div class="legend">{note}</div>'


def table(rows: pd.DataFrame | list[dict]) -> None:
    """A small table, right to left, long text wrapped (st.dataframe draws it left to right and cuts it)."""
    st.table(pd.DataFrame(rows), hide_index=True, border="horizontal")


def footer() -> None:
    st.markdown('<div class="app-footer">נתונים סינתטיים: המבנה לפי חברת אבטחה אמיתית, האנשים והסימונים בדויים.<br>'
                'פרויקט בקורס מודלי שפה וסוכנים ממוחשבים, אוניברסיטת אריאל</div>', unsafe_allow_html=True)
