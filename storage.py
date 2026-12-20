"""Where the data lives.

Default: the CSV files in data/ (tests, evaluation and data/generate.py always use them).
With STORAGE=supabase plus SUPABASE_URL and SUPABASE_KEY (the live app, from Streamlit
Secrets), the tables that change while the app runs - availability (the X's), submissions,
schedules and the employees' change requests - are read from and written to Supabase, so an employee's X's and a
published schedule survive app restarts. employees.csv and accounts.csv never change at run
time and stay in the repo.

Rows come back as CSV-like dicts of strings, so the rest of the code reads them the same way
whatever the backend. Supabase is reached through its REST API (PostgREST) with the standard
library: no extra dependency.

A write names its scope, the rows it owns (one employee's X's of one week, the schedule of one
week). On Supabase only that scope is deleted and written again, so two employees who send their
X sheets at the same time do not overwrite each other.
"""

from __future__ import annotations

import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# CSV file -> (Supabase table, a date column that every row has, read order)
REMOTE_TABLES = {
    "availability.csv": ("availability", "date", "date,employee_id,shift"),
    "submissions.csv": ("submissions", "week", "week,employee_id"),
    "schedules.csv": ("schedules", "date", "date,shift,post"),
    "requests.csv": ("requests", "week", "created_at,request_id"),
}
EVERYTHING = ("0001-01-01", "9999-12-31")
CACHE_SECONDS = 5      # a page reads the same table many times; a write clears the cache
TIMEOUT = 15

_cache: dict[str, tuple[float, list[dict]]] = {}

# A scope: column -> value (equal) or (low, high) (low <= value < high). Dates are ISO text,
# so comparing them as text is the same as comparing dates.
Scope = dict[str, object]


class StorageError(OSError):
    """The data store cannot be reached or refused the request."""


def remote_enabled() -> bool:
    return (os.getenv("STORAGE", "").lower() == "supabase"
            and bool(os.getenv("SUPABASE_URL")) and bool(os.getenv("SUPABASE_KEY")))


def is_remote(name: str) -> bool:
    return name in REMOTE_TABLES and remote_enabled()


def backend() -> str:
    return "Supabase" if remote_enabled() else "CSV"


# ---------- public API ----------

def read_rows(data_dir: Path, name: str) -> list[dict]:
    """All rows of a table, as dicts of strings."""
    if not is_remote(name):
        path = data_dir / name
        if not path.exists():
            return []
        with open(path, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    cached = _cache.get(name)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return [dict(r) for r in cached[1]]
    table, _col, order = REMOTE_TABLES[name]
    rows = [{k: _to_text(v) for k, v in r.items()}
            for r in _request("GET", f"{table}?select=*&order={order}")]
    _cache[name] = (time.monotonic(), rows)
    return [dict(r) for r in rows]


def write_rows(data_dir: Path, name: str, rows: list[dict], fields: list[str],
               scope: Scope | None = None) -> None:
    """Save a table. `rows` is the whole table as it should be. `scope` says which rows this
    write changed; without it the whole table is replaced. The CSV backend writes the file;
    Supabase deletes the rows in scope and inserts the new ones."""
    if is_remote(name):
        table, col, _order = REMOTE_TABLES[name]
        scope = scope or {col: EVERYTHING}
        _request("DELETE", f"{table}?{_filter(scope)}")
        new = [{k: _to_db(r.get(k, "")) for k in fields} for r in rows if in_scope(r, scope)]
        if new:
            _request("POST", table, new)
        _cache.pop(name, None)
        return
    with open(data_dir / name, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in rows)


def in_scope(row: dict, scope: Scope) -> bool:
    for col, want in scope.items():
        value = str(row.get(col, ""))
        if isinstance(want, tuple):
            if not (str(want[0]) <= value < str(want[1])):
                return False
        elif value != str(want):
            return False
    return True


# ---------- helpers ----------

def _filter(scope: Scope) -> str:
    parts = []
    for col, want in scope.items():
        if isinstance(want, tuple):
            parts += [f"{col}=gte.{urllib.parse.quote(str(want[0]))}",
                      f"{col}=lt.{urllib.parse.quote(str(want[1]))}"]
        else:
            parts.append(f"{col}=eq.{urllib.parse.quote(str(want))}")
    return "&".join(parts)


def _to_text(value) -> str:
    return "" if value is None else str(value)


def _to_db(value):
    """CSV text -> JSON value: empty -> null; Postgres casts '8' and '2026-12-20' itself."""
    return None if value is None or value == "" else value


def _request(method: str, path: str, body=None):
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + path
    key = os.environ["SUPABASE_KEY"]
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if method != "GET":
        headers["Prefer"] = "return=minimal"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:   # the message never includes the key
        raise StorageError(f"Supabase {method} {path.split('?')[0]}: HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise StorageError(f"Supabase is not reachable: {getattr(e, 'reason', e)}") from None
    return json.loads(raw) if raw else []
