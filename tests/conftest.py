"""Every test runs on a private copy of data/ with the CSV backend, so a write (publish) never
touches the real files or Supabase."""

import shutil

import pytest

import core
import tools


@pytest.fixture(autouse=True)
def data_copy(tmp_path, monkeypatch):
    shutil.copytree(core.DATA_DIR, tmp_path / "data", ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    monkeypatch.setattr(core, "DATA_DIR", tmp_path / "data")
    monkeypatch.delenv("STORAGE", raising=False)   # tests never reach Supabase, even with it in .env
    tools._DRAFTS.clear()
    return tmp_path / "data"
