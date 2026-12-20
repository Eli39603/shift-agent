"""Copy the local synthetic data (data/availability.csv, submissions.csv, schedules.csv) to
Supabase, replacing what is there. Run after supabase/schema.sql, and again to reset the demo,
with STORAGE=supabase, SUPABASE_URL and SUPABASE_KEY in .env:

    python supabase/seed.py
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agent  # noqa: E402,F401  (loads .env)
import core  # noqa: E402
import storage  # noqa: E402


def main() -> None:
    if not storage.remote_enabled():
        sys.exit("Set STORAGE=supabase, SUPABASE_URL and SUPABASE_KEY in .env first.")
    for name in storage.REMOTE_TABLES:
        with open(core.DATA_DIR / name, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        storage.write_rows(core.DATA_DIR, name, rows, reader.fieldnames)
        print(f"{name}: {len(rows)} rows -> Supabase, now {len(storage.read_rows(core.DATA_DIR, name))}")


if __name__ == "__main__":
    main()
