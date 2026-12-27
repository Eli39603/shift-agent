"""The look shared by both apps: Hebrew, right to left (assignment UI requirement 8), the logo, and
the renderers both apps use. The base colors and the font are in .streamlit/config.toml."""

from __future__ import annotations

import base64
import datetime as dt
import html
from pathlib import Path

import pandas as pd
import streamlit as st

import core

CSS = """<style>
/* Five colors: two brand, two surfaces, one ink. Every tint below is one of them, lightened.
   Red and amber appear only where something is wrong or waiting. */
:root {--brand: #09436D; --accent: #0ACCFF; --card: #FEFEFE; --page: #F5F5F5; --ink: #0D222D;
       --muted: #53646E; --line: #DEE3E6; --brand-tint: #E6EDF2; --accent-tint: #DEF8FF;
       --bad: #A3262A; --bad-tint: #FCEDED; --warn: #7A4B00; --warn-tint: #FFF4DE;
       --shadow: 0 1px 2px rgba(13, 34, 45, .05), 0 10px 28px rgba(13, 34, 45, .08);
       --lift: 0 2px 4px rgba(13, 34, 45, .06), 0 16px 36px rgba(13, 34, 45, .13);}
.ms {font-family: "Material Symbols Rounded"; font-weight: 400; font-style: normal; line-height: 1; direction: ltr;
     display: inline-block; white-space: nowrap; font-feature-settings: "liga"; vertical-align: middle;}
.stApp, .stMarkdown, .stChatMessage, .stButton, .stAlert, .stForm, [data-testid="stSidebar"]
{direction: rtl; text-align: right;}
[data-testid="stVegaLiteChart"], pre, code {direction: ltr;}
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stStatusWidget"] {display: none !important;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding: 1.6rem 2rem 2rem 2rem; max-width: 1480px;}
[data-testid="stBottomBlockContainer"] {max-width: 1480px; margin: 0 auto; padding-bottom: 1.4rem;}
.stMarkdown ul, .stMarkdown ol, .stMarkdown li {text-align: right;}
.stMarkdown li {margin: .2em 1.2em .2em 0; padding: 0;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {color: var(--muted) !important; opacity: 1;}

/* controls */
.stButton button, .stDownloadButton button, .stLinkButton a, .stFormSubmitButton button {
    min-height: 42px; font-weight: 500; background: var(--card); border: 1px solid var(--line); color: var(--ink);
    transition: background .15s, border-color .15s;}
.stButton button:hover, .stDownloadButton button:hover, .stLinkButton a:hover {
    border-color: var(--brand); color: var(--brand); background: var(--card);}
.stApp button[kind^="primary"] {background: var(--brand); border-color: var(--brand); color: #FEFEFE;}
.stApp button[kind^="primary"]:hover {background: #0D5689; border-color: #0D5689; color: #FEFEFE;}
.stApp button[kind="tertiary"] {background: transparent; border-color: transparent; color: var(--muted);}
.stApp button[kind="tertiary"]:hover {color: var(--brand);}
.stApp button:disabled {opacity: .45;}
.stApp button:focus-visible, .stApp a:focus-visible, .stApp [role="tab"]:focus-visible {
    outline: 3px solid var(--accent) !important; outline-offset: 2px;}
/* Streamlit cuts a long button text with "..."; the example questions must be readable in full. */
.stButton button [data-testid="stMarkdownContainer"], .stButton button [data-testid="stMarkdownContainer"] p {
    white-space: normal; overflow: visible; text-overflow: clip;}
/* tabs as one segmented control */
.stTabs [role="tablist"] {gap: 4px; background: #E9ECEE; border-radius: 12px; padding: 4px; width: fit-content;
    max-width: 100%; border: none; box-shadow: none;}
.stTabs [role="tab"] {border-radius: 9px; padding: 6px 16px; min-height: 36px; height: auto; color: var(--muted);}
.stTabs [role="tab"][aria-selected="true"] {background: var(--card); color: var(--brand);
    box-shadow: 0 1px 2px rgba(13, 34, 45, .14);}
.stTabs [role="tab"][aria-selected="true"] p {font-weight: 600;}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"],
.stTabs .react-aria-SelectionIndicator {display: none;}
[data-testid="stExpander"] details {background: var(--card); border-color: var(--line); border-radius: 12px;}
[data-testid="stAlert"] [data-testid="stAlertContainer"] {border-radius: 12px;}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]),
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {
    background: var(--brand-tint); color: var(--ink);}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {background: var(--accent-tint);}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {
    background: var(--warn-tint); color: var(--warn);}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {
    background: var(--bad-tint); color: var(--bad);}

/* sidebar */
[data-testid="stAppViewContainer"] {flex-direction: row-reverse;}
section[data-testid="stSidebar"] {border: none; box-shadow: var(--shadow); width: 256px !important;
    min-width: 256px;}
section[data-testid="stSidebar"][aria-expanded="false"] {min-width: 0; width: 0 !important;}
.side-label {font-size: .8rem; color: var(--muted); margin: 6px 12px 0 0; padding-bottom: 18px;}
[data-testid="stSidebarContent"], [data-testid="stSidebarUserContent"] {padding-top: 0;}
[data-testid="stSidebarHeader"] {height: 2.2rem; min-height: 0; padding-top: .4rem; padding-bottom: 0;}
[data-testid="stSidebar"] hr {margin: 12px 0; border-color: var(--line);}
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] {gap: .55rem;}
[class*="st-key-nav_"] button {width: 100%; justify-content: flex-start; padding: 8px 12px !important;
    position: relative;}
[class*="st-key-nav_"] button > div {justify-content: flex-start; width: 100%;}
[class*="st-key-nav_"] button:hover {background: var(--page) !important;}
[class*="st-key-nav_"] button [data-testid="stIconMaterial"] {font-size: 1.35rem;}
[data-testid="stSidebar"] .st-key-logout button {width: 100%; background: var(--page); border: none;
    color: var(--muted);}
[data-testid="stSidebar"] .st-key-logout, [data-testid="stSidebar"] .st-key-logout .stButton {width: 100%;}

/* the logo, with the name under it */
.brand {display: flex; flex-direction: column; align-items: center; gap: 10px; color: var(--brand);}
.brand img {width: 84px; height: auto; display: block;}
.brand span {font-weight: 600; font-size: 1.12rem; letter-spacing: .2em; margin-left: -.2em; direction: ltr;
             white-space: nowrap;}
.brand.small {gap: 7px; padding: 2px 0 20px 0;} .brand.small img {width: 50px;}
.brand.small span {font-size: .78rem;}
.st-key-login {max-width: 460px; margin: 5vh auto 0 auto; background: var(--card); border-radius: 24px;
    box-shadow: var(--lift); padding: 38px 40px 26px 40px;}
.stApp:has(.st-key-login) {
    background: radial-gradient(circle at 100% 0, var(--accent-tint) 0 37.9vmin, transparent 38vmin),
    radial-gradient(circle at 0 100%, var(--brand) 0 29.9vmin, transparent 30vmin),
    radial-gradient(circle at 5% 104%, rgba(10, 204, 255, .35) 0 37.9vmin, transparent 38vmin), var(--page);}
.st-key-login .brand {margin-bottom: 20px;}
.st-key-login .stTabs [role="tablist"] {width: 100%;}
.st-key-login .stTabs [role="tab"] {flex: 1; justify-content: center;}
.st-key-login [data-testid="stForm"] {border: none; padding: 14px 0 0 0;}
.st-key-login [data-testid="stCaptionContainer"] {text-align: center;}

/* page title, with the state of the week next to it */
.pagebar {display: flex; align-items: center; gap: 6px 14px; flex-wrap: wrap; margin: 0 0 10px 0;}
.st-key-week_header .pagebar {margin: 0;}
.st-key-week_header [data-testid="stMarkdownContainer"] {margin-bottom: 0;}
.pagebar b {font-size: 1.65rem; font-weight: 600; line-height: 1.25; color: var(--ink);}
.pagebar small {font-size: .95rem; color: var(--muted);}
.pagebar .state {font-size: .85rem; font-weight: 500; border-radius: 99px; padding: 3px 12px;
                 background: var(--brand-tint); color: var(--brand);}
.pagebar .state.draft {background: var(--warn-tint); color: var(--warn);}
.pagebar .state.out {background: var(--accent-tint); color: var(--brand);}
.section {font-weight: 600; color: var(--ink); font-size: 1.15rem; margin: 22px 0 8px 0;}

/* white surfaces: a soft shadow, no outline */
[class*="st-key-panel_"], [class*="st-key-request_"] {background: var(--card); border: none; border-radius: 18px;
    box-shadow: var(--shadow); padding: 20px 22px;}
[class*="st-key-panel_"] .grid-wrap {box-shadow: none; border: 1px solid #EBEEF0;}
.panel-title {display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 1.1rem; color: var(--ink);
              padding-bottom: 14px; white-space: nowrap;}
.panel-title small {font-weight: 400; font-size: .85rem; color: var(--muted); margin-right: auto;}
.tile-icon {width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center; flex: none;
            background: var(--brand-tint); color: var(--brand);}
.tile-icon .ms {font-size: 24px;} .tile-icon.cyan {background: var(--accent-tint);}
.panel-title .tile-icon {width: 36px; height: 36px; border-radius: 10px;} .panel-title .ms {font-size: 20px;}
.tile-icon.warn {background: var(--warn-tint); color: var(--warn);}
.tile-icon.bad {background: var(--bad-tint); color: var(--bad);}

/* the numbers of the week */
.tiles {display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 16px; margin: 2px 0 18px 0;}
.tile {display: flex; align-items: center; gap: 14px; background: var(--card); border-radius: 16px;
       box-shadow: var(--shadow); padding: 16px 18px;}
.tile > div:last-child {flex: 1; min-width: 0;}
.tile .l {font-size: .82rem; color: var(--muted);}
.tile .v {font-size: 1.4rem; font-weight: 600; color: var(--ink); line-height: 1.3;}
.tile.names .v {font-size: .95rem; font-weight: 500;}
.bar {height: 5px; border-radius: 99px; background: #E9ECEE; overflow: hidden; margin-top: 7px;}
.bar i {display: block; height: 100%; border-radius: 99px; background: var(--accent);}
.bar.warn i {background: #E0A030;}

/* the banner: the state of the week in words, and what to do about it */
[class*="st-key-hero"] {position: relative; overflow: hidden; border-radius: 20px; padding: 26px 30px; gap: 14px;
    box-shadow: 0 14px 32px rgba(9, 67, 109, .26);
    background: radial-gradient(circle at 5% 112%, rgba(10, 204, 255, .3) 0 119px, transparent 120px),
                radial-gradient(circle at 19% 128%, rgba(10, 204, 255, .18) 0 179px, transparent 180px),
                radial-gradient(circle at 99% -30%, rgba(254, 254, 254, .09) 0 27%, transparent 27.3%), var(--brand);}
.hero b {display: block; font-size: 1.55rem; font-weight: 600; color: #FEFEFE; line-height: 1.3;}
.hero p {color: #E3EEF5; margin: 8px 0 0 0; max-width: 62ch; line-height: 1.6;}
.hero {padding-bottom: 14px;}
.hero .state {display: inline-block; font-size: .82rem; font-weight: 500; border-radius: 99px; padding: 3px 12px;
              background: rgba(254, 254, 254, .16); color: #FEFEFE; margin-bottom: 10px;}
.hero .state.draft {background: #FFE2A5; color: var(--ink);}
.hero .state.out {background: var(--accent); color: var(--ink);}
[class*="st-key-hero"] button, [class*="st-key-hero"] .stLinkButton a {
    background: #1B5279 !important; border-color: transparent !important; color: #FEFEFE !important;}
[class*="st-key-hero"] button:hover, [class*="st-key-hero"] .stLinkButton a:hover {background: #2A648E !important;}
[class*="st-key-hero"] button[kind="primary"] {background: var(--accent) !important; color: var(--ink) !important;}
[class*="st-key-hero"] button[kind="primary"]:hover {background: #5CDEFF !important;}

/* people */
.avatar {width: 36px; height: 36px; border-radius: 50%; display: inline-grid; place-items: center; flex: none;
         font-size: .84rem; font-weight: 600; background: var(--brand-tint); color: var(--brand);}
.avatar.a1 {background: var(--accent-tint); color: var(--ink);} .avatar.a2 {background: var(--brand); color: #FEFEFE;}
.avatar.a3 {background: var(--accent); color: var(--ink);}
.people {display: flex; flex-direction: column; padding-bottom: 14px;}
.people > div {display: flex; align-items: center; gap: 11px; padding: 8px 0; border-bottom: 1px solid #EBEEF0;}
.people > div:last-child {border-bottom: none; padding-bottom: 0;}
.people .n {flex: 1; min-width: 0;}
.people b {font-weight: 500; display: block; font-size: .94rem; white-space: nowrap;}
.people small {color: var(--muted); font-size: .8rem;} .people .s {width: 62px; text-align: left; font-weight: 600;}
.people .s.warn {color: var(--warn);}
.people.two {display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 0 36px;}
.people.two > div:last-child {padding-bottom: 10px;}
table.grid td.who .avatar {width: 30px; height: 30px; font-size: .72rem; margin-left: 9px;}
.pill {display: inline-flex; align-items: center; gap: 4px; border-radius: 99px; padding: 3px 10px; font-size: .8rem;
       font-weight: 500; background: var(--accent-tint); color: var(--brand); white-space: nowrap;}
.pill.warn {background: var(--warn-tint); color: var(--warn);} .pill .ms {font-size: 15px;}
.pill.bad {background: var(--bad-tint); color: var(--bad);}

/* the month, with the week on the screen marked */
.cal {background: var(--brand); color: #FEFEFE; border-radius: 18px; padding: 18px 16px 14px 16px; margin-bottom: 14px;
      box-shadow: 0 14px 32px rgba(9, 67, 109, .26);}
.cal .h {display: flex; justify-content: space-between; font-weight: 600; margin: 0 6px 10px 6px;}
.cal .h span {font-weight: 400; color: #C9DCE8;}
.cal .r {display: grid; grid-template-columns: repeat(7, 1fr); text-align: center; font-size: .86rem;
         border-radius: 10px;}
.cal .r.head {background: #1B5279; font-size: .76rem; padding: 6px 0; margin-bottom: 4px;}
.cal .r span {padding: 7px 0 9px 0; position: relative;} .cal .r.head span {padding: 0;}
.cal .out {color: #A9C3D4;} .cal .r.on {background: #FEFEFE; color: var(--ink); font-weight: 600;}
.cal .r.on .out {color: var(--muted);}
.cal .pub::after {content: ""; position: absolute; bottom: 3px; right: calc(50% - 2px); width: 4px; height: 4px;
                  border-radius: 50%; background: var(--accent);}
.cal .today {box-shadow: inset 0 0 0 2px var(--accent); border-radius: 9px;}
.st-key-side {gap: 20px;}
.cal .foot {font-size: .76rem; color: #C9DCE8; margin: 10px 6px 0 6px;}
.cal .foot i {display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--accent);
             margin-left: 5px;}

/* the strip above the page: title, week, alerts, clock */
.clock {display: flex; align-items: center; gap: 8px; color: var(--muted); font-size: .9rem; white-space: nowrap;}
.clock .ms {font-size: 20px;}
.st-key-bell {margin-right: auto;}
.st-key-bell button {border: none; box-shadow: var(--shadow); font-weight: 600;}
.st-key-bell button {color: var(--brand);}
[class*="st-key-week_prev"] button, [class*="st-key-week_next"] button {border: none; box-shadow: var(--shadow);}
/* not enough room for two columns: the side column goes under the schedule */
@media (max-width: 1180px) {
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-side) {flex-wrap: wrap;}
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-side) > [data-testid="stColumn"] {
      flex: 1 1 100%; width: 100%; min-width: 100%;}
}

/* the employee's X sheet: a picked shift is an X, in red */
[data-testid="stButtonGroup"] button[data-variant="pills"] {min-width: 78px; min-height: 44px; border-radius: 10px;
  background: var(--card);}
[data-testid="stButtonGroup"] button[data-variant="pills"][aria-pressed="true"] {
  background: var(--bad-tint) !important; border-color: var(--bad) !important; color: var(--bad) !important;
  font-weight: 600;}
[data-testid="stButtonGroup"] button[data-variant="pills"][aria-pressed="true"]::before {content: "✕ ";}

/* the employee's menu: each card is one tap target, with a line on where things stand */
[class*="st-key-card_"] {background: var(--card); border-radius: 18px; box-shadow: var(--shadow); gap: 0;
    padding: 14px 12px 16px 12px; position: relative; transition: box-shadow .15s;}
[class*="st-key-card_"]:hover {box-shadow: var(--lift);}
[class*="st-key-card_"] button {justify-content: flex-start; border: none !important; padding: 0 6px;
    background: transparent !important;}
[class*="st-key-card_"] button > div {justify-content: flex-start; width: 100%; gap: 14px;}
[class*="st-key-card_"] button p {font-size: 1.05rem; font-weight: 600;}
[class*="st-key-card_"] button [data-testid="stIconMaterial"] {color: var(--brand); background: var(--brand-tint);
    width: 46px; min-width: 46px; height: 46px; border-radius: 13px; display: grid; place-items: center;
    font-size: 24px;}
[class*="st-key-card_"] button span:has(> [data-testid="stIconMaterial"]) {width: 46px; flex: none;}
[class*="st-key-card_"]:nth-of-type(even) button [data-testid="stIconMaterial"] {background: var(--accent-tint);}
[class*="st-key-card_"] button::after {content: ""; position: absolute; inset: 0;}
[class*="st-key-card_"] .stButton {position: static;}
[class*="st-key-card_"] [data-testid="stCaptionContainer"] {padding: 0 66px 0 12px; margin-top: -6px;}

/* the employee's own shifts, one row per shift */
.mine {display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 8px; margin: 4px 0 18px 0;}
.mine div {display: flex; align-items: center; gap: 14px; background: var(--card); box-shadow: var(--shadow);
           border-radius: 14px; padding: 12px 16px;}
.mine .d {font-size: 1.5rem; font-weight: 600; color: var(--brand); min-width: 1.4em;
          text-align: center; line-height: 1;}
.mine .d small {display: block; font-size: .74rem; font-weight: 400; color: var(--muted); margin-top: 4px;}
.mine b {font-weight: 600; display: block;} .mine span small {color: var(--muted); font-size: .86rem;}

/* the weekly schedule: one row per employee, one column per day */
.grid-wrap {overflow-x: auto; background: var(--card); box-shadow: var(--shadow); border-radius: 14px;}
table.grid {width: 100%; border-collapse: collapse; direction: rtl; font-size: .9rem; margin: 0; color: var(--ink);}
table.grid th, table.grid td {border: none;}
table.grid th {color: var(--ink); font-weight: 600; padding: 11px 6px 9px 6px; text-align: center; white-space: nowrap;
               border-bottom: 1px solid var(--line);}
table.grid th small {display: block; color: var(--muted); font-weight: 400; font-size: .8rem;}
table.grid th.wk, table.grid:not(.board) td.wk {background: var(--page);}
table.grid td {border-top: 1px solid #EBEEF0; padding: 5px 4px; text-align: center; vertical-align: middle;
               min-width: 78px;}
table.grid td.who {text-align: right; padding-right: 16px; white-space: nowrap; min-width: 112px;}
table.grid td.who b {font-weight: 600;} table.grid td.who small {color: var(--muted); display: block;}
table.grid td.who small.cnt.off {color: var(--warn); font-weight: 600;}
.chip {display: inline-block; border-radius: 7px; padding: 3px 8px; margin: 1px; font-weight: 500; white-space: nowrap;}
.chip.control {background: var(--brand-tint); color: var(--brand);}
.chip.patrol {background: var(--accent-tint); color: var(--ink);}
.chip.chg {background: var(--accent); color: var(--ink); font-weight: 600;}
.chip.off {background: var(--bad-tint); color: var(--bad);}
.chip.x {background: transparent; color: var(--muted); font-weight: 400; text-decoration: line-through;}
.legend {color: var(--muted); font-size: .84rem; margin: 8px 2px 0 0;}
.legend .chip {font-size: .8rem;}

/* the schedule as it is posted: one table per post, a name in each of the 21 shifts */
.post-title {display: flex; align-items: center; gap: 8px; font-weight: 600; margin: 18px 2px 8px 0;
             font-size: 1.05rem;}
.post-title::before {content: ""; width: 10px; height: 10px; border-radius: 3px; background: var(--brand);}
.post-title.patrol::before {background: var(--accent);}
table.board td.name {white-space: nowrap; padding: 4px;}
table.board td.name > span {display: block; border-radius: 8px; padding: 9px 6px; font-weight: 500;}
table.board.control td.name > span {background: var(--brand-tint);}
table.board.patrol td.name > span {background: var(--accent-tint);}
table.board td.name.lock > span {background: #E9ECEE; color: var(--muted);}
table.board td.name.chg > span {background: var(--accent); color: var(--ink); font-weight: 600;}
table.board td.name.me > span {background: var(--brand); color: #FEFEFE; font-weight: 600;}
table.board td.name.empty > span {background: transparent; color: var(--muted); font-weight: 400;}
table.board td.name small {display: block; font-weight: 400; font-size: .78rem; margin-top: 2px; color: var(--muted);}
table.board small.b0 {color: var(--bad); font-weight: 600;} table.board small.b1 {color: var(--warn); font-weight: 600;}
table.board td.shift {text-align: right; padding-right: 16px; white-space: nowrap; min-width: 112px;}
table.board td.shift b {font-weight: 600;}
table.board td.shift .ms {font-size: 20px; color: var(--brand); margin-left: 8px; float: right; margin-top: 9px;}
table.board td.shift small {display: block; color: var(--muted); font-size: .8rem;}

/* small tables */
[data-testid="stTable"] {background: var(--card); box-shadow: var(--shadow); border-radius: 16px; overflow-x: auto;}
[data-testid="stTable"] table {direction: rtl; font-size: .92rem;}
[data-testid="stTable"] th, [data-testid="stTable"] td {text-align: right !important; vertical-align: top;
    padding: 9px 16px !important;}
[data-testid="stTable"] th {color: var(--muted) !important; font-weight: 500;}
[data-testid="stTable"] tr:last-child td {border-bottom: none;}
[data-testid="stTable"] td:first-child {white-space: nowrap;}
.okbox {color: var(--brand); font-weight: 500; padding: 8px 2px 10px 0;}

/* the chat */
[data-testid="stChatMessage"] {background: var(--card); border: 1px solid var(--line); border-radius: 14px;
    padding: 14px 16px;}
[data-testid="stChatMessage"]:has([data-testid="stIconMaterial"]):not(:has(img)) {
    background: var(--brand-tint); border-color: transparent;}
[data-testid="stChatInput"] > div {background: var(--card); border-radius: 14px;}
[class*="st-key-ex"] button, [class*="st-key-ex"] button > div {justify-content: flex-start; text-align: right;}
[class*="st-key-ex"] button > div {width: 100%;}

/* the agent's steps: the default syntax colors are too pale to read */
[data-testid="stCode"] code span {color: var(--ink) !important;}

.app-footer {margin-top: 48px; color: var(--muted); font-size: .8rem; text-align: center; line-height: 1.7;}
/* phone: the tables scroll sideways instead of squeezing */
@media (min-width: 1181px) and (max-width: 1360px) {    /* a small laptop: all seven days fit beside the side column */
  [class*="st-key-panel_schedule"] table.grid {font-size: .8rem;}
  [class*="st-key-panel_schedule"] table.grid td {min-width: 0; padding: 5px 2px;}
  [class*="st-key-panel_schedule"] table.grid th {padding: 11px 2px 9px 2px;}
  [class*="st-key-panel_schedule"] table.board td.name > * {padding-left: 4px; padding-right: 4px;}
  [class*="st-key-panel_schedule"] table.board td.shift {min-width: 106px; padding-right: 8px;}
  [class*="st-key-panel_schedule"] table.board td.shift small {font-size: .74rem;}
  [class*="st-key-panel_schedule"] table.board td.shift .ms {margin-left: 5px;}
}
@media (max-width: 640px) {
  .block-container {padding: 1.4rem 1rem 2rem 1rem;}
  .pagebar b {font-size: 1.4rem;}
  [class*="st-key-hero"] {padding: 20px 20px 34px 20px;
    background: radial-gradient(circle at 6% 108%, rgba(10, 204, 255, .3) 0 34px, transparent 35px),
                radial-gradient(circle at 20% 118%, rgba(10, 204, 255, .18) 0 48px, transparent 49px), var(--brand);}
  .hero b {font-size: 1.35rem;}
  .st-key-login {padding: 28px 20px 18px 20px; margin-top: 1vh;}
  .stApp:has(.st-key-login) {background: var(--page);}
  table.grid {font-size: .82rem;}
  table.board td.shift .ms {display: none;}
  table.board td.shift {min-width: 84px; padding-right: 10px;}
}
@media (prefers-reduced-motion: reduce) {* {transition: none !important;}}
</style>
"""

MONTHS = ("ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר",
          "דצמבר")
SHIFT_ICONS = {"morning": "wb_sunny", "evening": "wb_twilight", "night": "bedtime"}
ASSETS = Path(__file__).resolve().parent / "assets"
ICON = str(ASSETS / "icon.png")
_LOGO = "data:image/svg+xml;base64," + base64.b64encode((ASSETS / "logo.svg").read_bytes()).decode()


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def week_label(w: dt.date) -> str:
    end = w + dt.timedelta(days=6)
    tag = " · השבוע הבא" if w == core.parse_week("next") else ""
    return f"{w:%d.%m} עד {end:%d.%m.%Y}{tag}"


def brand(small: bool = False) -> None:
    st.markdown(f'<div class="brand{" small" if small else ""}"><img src="{_LOGO}" alt="">'
                '<span>SHIFT PLANNER</span></div>', unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "", state: tuple[str, str] | None = None) -> None:
    """`state` is (text, "draft" / "out" / ""): where the week stands."""
    badge = f'<span class="state {state[1]}">{state[0]}</span>' if state else ""
    st.markdown(f'<div class="pagebar"><b>{title}</b>{badge}<small>{subtitle}</small></div>', unsafe_allow_html=True)


def my_shifts_html(week: dt.date, cells: list[tuple]) -> str:
    """An employee's own shifts: the day, the shift and its hours, the post."""
    return '<div class="mine">' + "".join(
        f'<div><span class="d">{core.day_date(week, d).day}<small>{core.DAY_HE[d]}</small></span>'
        f'<span><b>{core.SHIFT_HE[s]} · {html.escape(core.POST_HE[p])}</b>'
        f'<small>{core.SHIFT_HOURS[s]}</small></span></div>'
        for d, s, p in cells) + "</div>"


def icon(name: str) -> str:
    """A Material Symbols icon; Streamlit already loads the font."""
    return f'<span class="ms" aria-hidden="true">{name}</span>'


def avatar(emp: dict) -> str:
    """The employee's initials in a circle; the same employee always gets the same color."""
    initials = "".join(w[0] for w in emp["name"].split()[:2])
    return f'<span class="avatar a{emp["employee_id"] % 4}" aria-hidden="true">{html.escape(initials)}</span>'


def panel_title(name: str, text: str, note: str = "") -> None:
    st.markdown(f'<div class="panel-title"><span class="tile-icon">{icon(name)}</span>{text}'
                + (f"<small>{note}</small>" if note else "") + "</div>", unsafe_allow_html=True)


def hero(title: str, text: str, state: tuple[str, str] | None = None) -> None:
    """The banner's words. Call it inside st.container(key="hero..."), with the buttons after it."""
    badge = f'<span class="state {state[1]}">{state[0]}</span>' if state else ""
    st.markdown(f'<div class="hero">{badge}<b>{title}</b><p>{text}</p></div>', unsafe_allow_html=True)


def tiles(items: list[tuple]) -> None:
    """(icon, label, value), then optionally "good" / "warn" / "bad" / "names" and a share (0 to 1) for a bar."""
    out = []
    for name, label, value, *rest in items:
        kind, share = rest[0] if rest else "", rest[1] if len(rest) > 1 else None
        bar = f'<div class="bar {kind}"><i style="width:{share:.0%}"></i></div>' if share is not None else ""
        out.append(f'<div class="tile {kind}"><span class="tile-icon {kind}">{icon(name)}</span>'
                   f'<div><div class="l">{label}</div><div class="v">{value}</div>{bar}</div></div>')
    st.markdown('<div class="tiles">' + "".join(out) + "</div>", unsafe_allow_html=True)


def month_html(week: dt.date, published: set[dt.date], today: dt.date) -> str:
    """The month of the week on the screen: that week is marked, and a dot is under every published day."""
    middle = week + dt.timedelta(days=3)
    first = core.parse_week(middle.replace(day=1))
    rows = []
    for i in range(6):
        start = first + dt.timedelta(weeks=i)
        days = [start + dt.timedelta(days=k) for k in range(7)]
        if i and start.month != middle.month:
            break
        cells = "".join(f'<span class="{"" if x.month == middle.month else "out"} '
                        f'{"pub" if start in published else ""} '
                        f'{"today" if x == today else ""}">{x.day}</span>' for x in days)
        rows.append(f'<div class="r{" on" if start == week else ""}">{cells}</div>')
    letters = "".join(f"<span>{x}'</span>" for x in "אבגדהוש")
    return (f'<div class="cal"><div class="h">לוח שנה<span>{MONTHS[middle.month - 1]} {middle.year}</span></div>'
            f'<div class="r head">{letters}</div>{"".join(rows)}<div class="foot"><i></i>סידור שפורסם</div></div>')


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
                             f'<span>{html.escape(staff[e]["name"]) if e in staff else "—"}{small}</span></td>')
            rows.append(f'<tr><td class="shift">{icon(SHIFT_ICONS[s])}<b>{core.SHIFT_HE[s]}</b>'
                        f'<small>{core.SHIFT_HOURS[s]}</small></td>'
                        f'{"".join(cells)}</tr>')
        out.append(f'<div class="post-title {p}">{html.escape(core.POST_HE[p])}</div>'
                   f'<div class="grid-wrap"><table class="grid board {p}"><tr><th>משמרת</th>{head}</tr>'
                   + "".join(rows) + "</table></div>")
    if notes is not None:
        return "".join(out)
    note = "המשמרות שלך מודגשות" if me is not None else "משבצת בתכלת חזק: השתנתה בבקשה האחרונה"
    if locked and me is None:
        note += " · משבצת אפורה: פחות מיומיים עד המשמרת, נעולה לשינויים"
    return "".join(out) + f'<div class="legend">{note}</div>'


def table(rows: pd.DataFrame | list[dict]) -> None:
    """A small table, right to left, long text wrapped (st.dataframe draws it left to right and cuts it)."""
    st.table(pd.DataFrame(rows), hide_index=True, border="horizontal")


def footer() -> None:
    st.markdown('<div class="app-footer">נתונים סינתטיים: המבנה לפי חברת אבטחה אמיתית, האנשים והסימונים בדויים.<br>'
                'פרויקט בקורס מודלי שפה וסוכנים ממוחשבים, אוניברסיטת אריאל</div>', unsafe_allow_html=True)
