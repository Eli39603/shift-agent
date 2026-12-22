"""supabase/atomic_writes.sql on a real PostgreSQL: one transaction per save, and writers that run
at the same time. The app code is the real one; only the HTTP hop is replaced by a connection.

Needs an empty throwaway server, never the live database (every test drops the app's tables):
    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest tests/test_postgres.py
Without it these tests are skipped locally; in CI they must run.
"""

import datetime as dt
import json
import os
import threading
import urllib.parse
from pathlib import Path

import pytest

import core
import storage
import tools

URL = os.getenv("TEST_DATABASE_URL")
if not URL and not os.getenv("CI"):
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)
psycopg = pytest.importorskip("psycopg") if not os.getenv("CI") else __import__("psycopg")

SQL = Path(__file__).resolve().parent.parent / "supabase"
WEEK, WEEK13 = dt.date(2026, 12, 20), dt.date(2026, 12, 13)
TYPES = {"p_op": "uuid", "p_week": "date", "p_base": "jsonb", "p_x_base": "jsonb", "p_rows": "jsonb",
         "p_x_rows": "jsonb", "p_row": "jsonb", "p_now": "timestamp", "p_lock_hours": "integer",
         "p_employee": "integer"}


def connect(role="service_role"):
    con = psycopg.connect(URL)
    con.execute(f"set role {role}")
    con.commit()
    return con


def call(con, function, args):
    params = ", ".join(f"{k} => %({k})s::{TYPES.get(k, 'text')}" for k in args)
    values = {k: json.dumps(v) if TYPES.get(k) == "jsonb" else v for k, v in args.items()}
    return con.execute(f"select {function}({params})", values).fetchone()[0]


def request(method, path, body=None):
    """What PostgREST does with the app's requests: each one is its own transaction."""
    name, _, _query = path.partition("?")
    try:
        with connect() as con:
            if method == "GET":
                return [r[0] for r in con.execute(f"select to_jsonb(t) from {name} t")]
            assert method == "POST" and name.startswith("rpc/"), f"not an atomic write: {method} {path}"
            return call(con, urllib.parse.unquote(name[4:]), body)
    except psycopg.Error as e:
        raise storage.StorageError(str(e)) from e


def admin(*statements):
    with psycopg.connect(URL, autocommit=True) as con:
        for s in statements:
            con.execute(s)


@pytest.fixture
def pg(monkeypatch):
    admin("""do $$ declare r text; begin
               foreach r in array array['anon', 'authenticated', 'service_role'] loop
                 if not exists (select 1 from pg_roles where rolname = r) then execute 'create role ' || r; end if;
               end loop; end $$""",
          "alter role service_role bypassrls",
          "drop table if exists availability, submissions, schedules, requests, publications",
          (SQL / "schema.sql").read_text(encoding="utf-8"),
          (SQL / "atomic_writes.sql").read_text(encoding="utf-8"),
          (SQL / "atomic_writes.sql").read_text(encoding="utf-8"))      # safe to run twice
    with psycopg.connect(URL) as con:
        for name, (table, *_rest) in storage.REMOTE_TABLES.items():
            rows = [{k: v or None for k, v in r.items()} for r in core.read_csv(name)]
            con.execute(f"insert into {table} select * from jsonb_populate_recordset(null::{table}, %s::jsonb)",
                        [json.dumps(rows)])
    monkeypatch.setenv("STORAGE", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "http://not-used.invalid")
    monkeypatch.setenv("SUPABASE_KEY", "not-used")
    monkeypatch.setattr(storage, "_request", request)
    monkeypatch.setattr(storage, "CACHE_SECONDS", 0)
    storage._cache.clear()
    yield
    storage._cache.clear()


def everything():
    """All that is stored, to check that a refused or failed save changed nothing."""
    return {t: sorted(map(str, request("GET", t))) for t in ("availability", "submissions", "schedules",
                                                             "requests", "publications")}


def noa():
    """The pending request in the demo data, and a draft that answers it."""
    r = next(r for r in core.change_requests() if r["status"] == core.PENDING)
    name = core.employee_by_id()[int(r["employee_id"])]["name"]
    d = tools.solve_schedule(week=r["week"], unavailable=[{"employee": name, "day": r["day"], "shift": r["shift"]}])
    return r, d["draft_id"]


def break_inserts(table):
    admin("create or replace function boom() returns trigger language plpgsql as "
          "$$ begin raise exception 'disk full'; end $$",
          f"create trigger boom before insert on {table} execute function boom()")


# ---------- publishing ----------

def test_publish_saves_the_week_and_leaves_the_others(pg):
    before = {w: core.published(w) for w in core.published_weeks()}
    d = tools.solve_schedule("next", unavailable=[{"employee": "דנה", "day": "tue"}])
    assert tools.publish_schedule(d["draft_id"])["published"]
    assert core.published(WEEK) == tools.draft(d["draft_id"])["assign"] and len(core.published(WEEK)) == 42
    assert core.unavailable(WEEK) == tools.draft(d["draft_id"])["x_set"]
    assert {w: core.published(w) for w in before} == before


@pytest.mark.parametrize("table", ["schedules", "availability", "publications"])
def test_a_failure_in_the_middle_changes_nothing(pg, table):
    r, draft = noa()
    before = everything()
    break_inserts(table)
    out = tools.publish_draft(draft, request_id=r["request_id"])
    assert "לא נמחק" in out["error"] and everything() == before


def test_a_partial_week_is_never_saved(pg):
    before = everything()
    assign = dict(core.published(WEEK13))
    assign.pop(("sat", "night", "patrol"))
    with pytest.raises(storage.StorageError):
        core.save_week(WEEK13, assign, core.unavailable(WEEK13), core.published(WEEK13),
                       core.unavailable(WEEK13), "00000000-0000-0000-0000-000000000001")
    assert everything() == before


def test_double_click_and_retry_after_a_lost_answer(pg, monkeypatch):
    d = tools.solve_schedule("next")["draft_id"]

    def answer_lost(method, path, body=None):
        out = request(method, path, body)
        if method == "POST":
            raise storage.StorageError("timed out")
        return out
    monkeypatch.setattr(storage, "_request", answer_lost)
    assert tools.publish_schedule(d)["retry"]               # it was saved, but the app cannot know
    monkeypatch.setattr(storage, "_request", request)
    saved = everything()
    assert tools.publish_schedule(d)["published"] and tools.publish_schedule(d)["published"]
    assert everything() == saved and len(saved["publications"]) == 1


def test_a_retry_does_not_overwrite_a_newer_version(pg):
    """A -> B (this draft) -> someone goes back to A -> the first click arrives again: still A."""
    base = core.published(WEEK13)
    x = core.unavailable(WEEK13)
    _r, draft = noa()
    assert tools.publish_schedule(draft)["published"]
    back = core.save_week(WEEK13, base, x, core.published(WEEK13), core.unavailable(WEEK13),
                          "00000000-0000-0000-0000-000000000002")
    assert back["status"] == "ok"
    assert tools.publish_schedule(draft)["published"] and core.published(WEEK13) == base


def test_x_changed_after_the_draft(pg):
    d = tools.solve_schedule("next")["draft_id"]
    assert core.save_x_marks(WEEK, 8, {("sat", "night")})["saved"]
    before = everything()
    out = tools.publish_schedule(d)
    assert out["stale"] and "X" in out["error"] and everything() == before


def test_shift_became_locked(pg, monkeypatch):
    thu = core.published(WEEK13)[("thu", "evening", "control")]
    d = tools.solve_schedule(week="2026-12-13", unavailable=[
        {"employee": core.employee_by_id()[thu]["name"], "day": "thu", "shift": "evening"}])
    before = everything()
    monkeypatch.setenv("DEMO_NOW", "2026-12-16T08:00")
    out = tools.publish_schedule(d["draft_id"])
    assert out["locked"] and "פחות מיומיים" in out["error"] and everything() == before


@pytest.mark.parametrize("now, locked", [("2026-12-15T14:00", False), ("2026-12-15T14:01", True)])
def test_lock_starts_exactly_48_hours_before(pg, monkeypatch, now, locked):
    """The database and core.is_locked agree on the boundary."""
    thu = core.published(WEEK13)[("thu", "evening", "control")]
    d = tools.solve_schedule(week="2026-12-13", unavailable=[
        {"employee": core.employee_by_id()[thu]["name"], "day": "thu", "shift": "evening"}])
    # change only that shift's cell, so nothing earlier in the week decides the result
    base, assign = core.published(WEEK13), dict(core.published(WEEK13))
    assign[("thu", "evening", "control")] = tools.draft(d["draft_id"])["assign"][("thu", "evening", "control")]
    monkeypatch.setenv("DEMO_NOW", now)
    assert core.is_locked(WEEK13, "thu", "evening") is locked
    x = core.unavailable(WEEK13)
    r = core.save_week(WEEK13, assign, x, base, x, "00000000-0000-0000-0000-000000000004")
    assert r["status"] == ("locked" if locked else "ok")


def test_rest_against_a_neighbour_week_changed_meanwhile(pg):
    assign = tools.draft(tools.solve_schedule("next")["draft_id"])["assign"]
    worker = assign[("sun", "morning", "control")]
    admin(f"update schedules set employee_id = {worker} "
          "where date = '2026-12-19' and shift = 'night' and post = 'control'")
    r = core.save_week(WEEK, assign, core.unavailable(WEEK), {}, core.unavailable(WEEK),
                       "00000000-0000-0000-0000-000000000003")
    assert r["status"] == "rest" and core.published(WEEK) == {}


# ---------- at the same time ----------

def race(first, second):
    """`first` saves but has not committed; `second` starts, must wait, and then sees the result."""
    con = connect()
    a = call(con, *first)
    out, done = {}, threading.Event()

    def other():
        with connect() as c2:
            out.update(call(c2, *second))
        done.set()
    t = threading.Thread(target=other)
    t.start()
    assert not done.wait(0.5), "the second writer did not wait for the first"
    con.commit()
    con.close()
    t.join(10)
    assert done.is_set()
    return a["status"], out["status"]


def publish_args(draft_id):
    """The arguments the app sends for this draft."""
    sent = []

    def spy(method, path, body=None):
        if method == "GET":
            return request(method, path)
        sent.append((path[4:], body))
        return {"status": "ok"}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(storage, "_request", spy)
        tools.publish_schedule(draft_id)
    return sent[0]


def test_two_managers_only_the_first_publishes(pg):
    a = tools.solve_schedule("next")["draft_id"]
    b = tools.solve_schedule("next", unavailable=[{"employee": "דנה", "day": "tue"}])["draft_id"]
    assert race(publish_args(a), publish_args(b)) == ("ok", "stale_schedule")
    assert core.published(WEEK) == tools.draft(a)["assign"]


def test_double_click_at_the_same_moment(pg):
    args = publish_args(tools.solve_schedule("next")["draft_id"])
    assert race(args, args) == ("ok", "duplicate")


SHEET = ("save_x_sheet", {"p_employee": 8, "p_week": "2026-12-20", "p_submitted_at": "2026-12-10T20:00",
                          "p_rows": [{"date": "2026-12-26", "shift": "night"}]})


def test_x_sheet_and_publish_at_the_same_time(pg):
    args = publish_args(tools.solve_schedule("next")["draft_id"])
    assert race(SHEET, args) == ("ok", "stale_x")
    assert core.published(WEEK) == {} and (8, "sat", "night") in core.unavailable(WEEK)


def test_publish_and_x_sheet_at_the_same_time(pg):
    args = publish_args(tools.solve_schedule("next")["draft_id"])
    assert race(args, SHEET) == ("ok", "published")
    assert (8, "sat", "night") not in core.unavailable(WEEK)


# ---------- X sheets and requests ----------

def test_failed_x_sheet_keeps_the_old_marks(pg):
    before = everything()
    break_inserts("submissions")
    assert "error" in core.save_x_marks(WEEK, 1, {("sun", "night")})
    assert everything() == before


def test_approval_and_schedule_are_saved_together(pg):
    r, draft = noa()
    out = tools.publish_draft(draft, "בקשת שינוי", r["request_id"], "אושר, תרגישי טוב")
    assert out["published"]
    alert = core.unseen_answers(int(r["employee_id"]))[0]
    assert alert["status"] == core.APPROVED and alert["answer_note"] == "אושר, תרגישי טוב"
    core.mark_seen(r["request_id"])
    assert core.unseen_answers(int(r["employee_id"])) == []


def test_a_request_is_answered_once(pg):
    r, draft = noa()
    assert core.answer_request(r["request_id"], False, "אין מחליף")["saved"]
    before = everything()
    assert "כבר ענו" in tools.publish_draft(draft, request_id=r["request_id"])["error"]
    assert everything() == before
    assert not core._save_request({**r, "status": core.APPROVED}, expected=core.PENDING)


def test_a_new_request_is_saved(pg):
    cell = next(c for c, e in core.published(WEEK13).items() if e == 8 and not core.is_locked(WEEK13, *c[:2]))
    assert core.request_change(WEEK13, 8, cell, "חתונה")["saved"]
    assert core.change_requests(WEEK13, 8)[0]["reason"] == "חתונה"


# ---------- permissions, undo ----------

@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_only_the_server_key_can_write(pg, role):
    args = publish_args(tools.solve_schedule("next")["draft_id"])
    before = everything()
    for function, body in (args, SHEET, ("save_request", {"p_row": {}, "p_expected": None})):
        with connect(role) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
            call(con, function, body)
    with connect(role) as con, pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("delete from schedules")
    assert everything() == before


def test_undo_keeps_the_data(pg):
    assert tools.publish_schedule(tools.solve_schedule("next")["draft_id"])["published"]
    before = {k: v for k, v in everything().items() if k != "publications"}
    admin((SQL / "atomic_writes_down.sql").read_text(encoding="utf-8"))
    assert {t: sorted(map(str, request("GET", t))) for t in before} == before
