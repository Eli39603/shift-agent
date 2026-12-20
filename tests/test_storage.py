"""storage.py: the CSV backend (default) and the Supabase backend against an in-memory fake of
its REST API (no network, no key)."""

import datetime as dt
import urllib.parse

import pytest

import core
import storage
import tools

WEEK = dt.date(2026, 12, 20)
INT_COLUMNS = {"employee_id"}


class FakeSupabase:
    """Minimal PostgREST: GET a table, POST insert, DELETE with eq / gte / lt filters.
    Integers come back as JSON numbers, as from Postgres."""

    def __init__(self):
        self.tables = {"availability": [], "submissions": [], "schedules": [], "requests": []}
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path))
        table, _, query = path.partition("?")
        if method == "GET":
            return [dict(r) for r in self.tables[table]]
        if method == "POST":
            self.tables[table] += [{k: int(v) if k in INT_COLUMNS else v for k, v in r.items()} for r in body]
            return []
        if method == "DELETE":
            conds = [(k, *v.split(".", 1)) for k, v in urllib.parse.parse_qsl(query)]
            assert conds, "PostgREST refuses a DELETE without a filter"
            self.tables[table] = [r for r in self.tables[table] if not all(_match(r[c], op, x) for c, op, x in conds)]
            return []
        raise AssertionError(method)


def _match(value, op, x):
    value = str(value)
    return {"eq": value == x, "gte": value >= x, "lt": value < x}[op]


@pytest.fixture
def remote(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setenv("STORAGE", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    monkeypatch.setattr(storage, "_request", fake.request)
    monkeypatch.setattr(storage, "CACHE_SECONDS", 0)
    storage._cache.clear()
    for name in storage.REMOTE_TABLES:      # what supabase/seed.py does
        monkeypatch.setenv("STORAGE", "")
        rows = core.read_csv(name)
        monkeypatch.setenv("STORAGE", "supabase")
        core.write_csv(name, rows, list(rows[0]))
    return fake


def local(monkeypatch, fn):
    monkeypatch.setenv("STORAGE", "")
    try:
        return fn()
    finally:
        monkeypatch.setenv("STORAGE", "supabase")


def test_csv_is_the_default():
    assert not storage.remote_enabled() and storage.backend() == "CSV"


def test_only_runtime_tables_go_remote(remote):
    assert storage.is_remote("availability.csv") and storage.is_remote("schedules.csv")
    assert storage.is_remote("requests.csv")
    assert not storage.is_remote("employees.csv") and not storage.is_remote("accounts.csv")


def test_remote_reads_match_local(remote, monkeypatch):
    assert core.unavailable(WEEK) == local(monkeypatch, lambda: core.unavailable(WEEK))
    prev = WEEK - dt.timedelta(weeks=1)
    assert core.published(prev) == local(monkeypatch, lambda: core.published(prev))
    assert tools.history(WEEK) == local(monkeypatch, lambda: tools.history(WEEK))
    assert core.submissions(WEEK) == local(monkeypatch, lambda: core.submissions(WEEK))


def test_x_sheet_writes_only_that_employee_and_week(remote, monkeypatch):
    before = len(remote.tables["availability"])
    r = core.save_x_marks(WEEK, 8, {("sun", "morning"), ("fri", "night")})
    assert r["saved"]
    deletes = [p for m, p in remote.calls if m == "DELETE" and p.startswith("availability")]
    assert deletes[-1] == "availability?employee_id=eq.8&date=gte.2026-12-20&date=lt.2026-12-27"
    assert len(remote.tables["availability"]) == before + 2       # Omer had no X's this week
    assert {(8, "sun", "morning"), (8, "fri", "night")} <= core.unavailable(WEEK)
    assert 8 in core.submissions(WEEK)
    assert local(monkeypatch, lambda: 8 not in core.submissions(WEEK))   # the CSV is untouched


def test_two_employees_saving_keep_each_others_marks(remote):
    core.save_x_marks(WEEK, 8, {("sun", "morning")})
    core.save_x_marks(WEEK, 1, {("sat", "night")})
    x = core.unavailable(WEEK)
    assert (8, "sun", "morning") in x and (1, "sat", "night") in x
    assert (1, "wed", "night") not in x                 # employee 1's old X's were replaced


def test_publish_on_remote(remote):
    draft = tools.solve_schedule("next")
    out = tools.publish_schedule(draft["draft_id"])
    assert out["published"]
    assert len(core.published(WEEK)) == len(core.CELLS)
    assert core.save_x_marks(WEEK, 8, {("sun", "morning")})["error"].startswith("הסידור לשבוע הזה כבר יצא")


def test_unreachable_store_raises_storage_error(remote, monkeypatch):
    """app.py catches StorageError and shows a message instead of a traceback."""
    def down(*_a, **_k):
        raise storage.StorageError("Supabase is not reachable")
    monkeypatch.setattr(storage, "_request", down)
    with pytest.raises(storage.StorageError):
        core.unavailable(WEEK)


def test_failed_write_is_reported(remote, monkeypatch):
    real = remote.request

    def no_writes(method, path, body=None):
        if method != "GET":
            raise storage.StorageError("HTTP 503")
        return real(method, path, body)
    monkeypatch.setattr(storage, "_request", no_writes)
    r = core.save_x_marks(WEEK, 8, {("sun", "morning")})
    assert "לא נשמרה" in r["error"]


def test_scope_filter():
    assert storage.in_scope({"employee_id": "8", "date": "2026-12-21"},
                            {"employee_id": 8, "date": ("2026-12-20", "2026-12-27")})
    assert not storage.in_scope({"employee_id": "8", "date": "2026-12-27"},
                                {"employee_id": 8, "date": ("2026-12-20", "2026-12-27")})
