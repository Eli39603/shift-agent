"""Every test runs on a private copy of data/, so a write (publish) never touches the real files."""

import shutil

import pytest

import core
import tools


@pytest.fixture(autouse=True)
def data_copy(tmp_path, monkeypatch):
    shutil.copytree(core.DATA_DIR, tmp_path / "data", ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    monkeypatch.setattr(core, "DATA_DIR", tmp_path / "data")
    tools._DRAFTS.clear()
    return tmp_path / "data"
