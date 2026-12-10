"""Shared test helpers."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture
def tree(tmp_path: Path):
    """Return a factory that creates files with given text content."""

    def make(path: Path, content: str = "data") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    return make


@pytest.fixture
def dirs(tmp_path: Path):
    """Standard source, destination and backup folders inside tmp_path."""
    src = tmp_path / "src"
    dest = tmp_path / "dest"
    backups = tmp_path / "backups"
    for d in (src, dest):
        d.mkdir()
    return {"src": src, "dest": dest, "backups": backups}


@pytest.fixture
def data_home(tmp_path: Path, monkeypatch):
    """Point the app's data folder at a temp directory."""
    home = tmp_path / "home"
    monkeypatch.setenv("FILE_TELEPORTER_HOME", str(home))
    return home


def posix_only():
    return pytest.mark.skipif(
        os.name == "nt", reason="symlinks need extra rights on Windows"
    )
