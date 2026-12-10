"""Tests for configuration loading, saving, validation and import."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from file_teleporter import config as cfg
from file_teleporter.core import Mode


def test_missing_file_gives_default_tabs(tmp_path):
    store = cfg.ConfigStore(tmp_path / "config.json")
    loaded = store.load()
    assert [t.name for t in loaded.tabs] == ["L1", "L2", "L3", "L4", "L5"]
    assert store.recovered_from is None


def test_round_trip_preserves_tabs(tmp_path):
    store = cfg.ConfigStore(tmp_path / "config.json")
    original = cfg.AppConfig(
        tabs=[cfg.Tab("id-1", "Docs", str(tmp_path), Mode.MOVE_NEW)]
    )
    store.save(original)
    loaded = store.load()
    assert loaded.tabs == original.tabs


def test_save_leaves_no_temp_files(tmp_path):
    store = cfg.ConfigStore(tmp_path / "config.json")
    store.save(cfg.default_config())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.json"]


def test_corrupt_json_is_quarantined_not_overwritten(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ not json", encoding="utf-8")
    store = cfg.ConfigStore(path)
    loaded = store.load()
    assert len(loaded.tabs) == 5
    assert store.recovered_from is not None
    assert store.recovered_from.read_text(encoding="utf-8") == "{ not json"
    assert not path.exists()


def test_wrong_shape_is_quarantined(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"tabs": "oops"}), encoding="utf-8")
    store = cfg.ConfigStore(path)
    store.load()
    assert store.recovered_from is not None


def test_bad_entries_are_skipped_and_values_normalised(tmp_path):
    data = {
        "tabs": [
            "not a dict",
            {"id": "a", "name": "  Good  ", "path": "/x", "operation": "move"},
            {"id": "b", "name": "", "path": 5, "operation": "bogus"},
            {"name": "NoId", "operation": "copy_new"},
        ]
    }
    parsed = cfg.parse_tabs(data["tabs"])
    names = [t.name for t in parsed.tabs]
    assert names == ["Good", "Tab 3", "NoId"]
    assert parsed.tabs[0].operation == Mode.MOVE_REPLACE
    assert parsed.tabs[1].path == ""
    assert parsed.tabs[1].operation == Mode.COPY_REPLACE
    assert parsed.tabs[2].operation == Mode.COPY_NEW


def test_duplicate_ids_get_fresh_ids(tmp_path):
    parsed = cfg.parse_tabs([{"id": "same", "name": "A"}, {"id": "same", "name": "B"}])
    assert parsed.tabs[0].id == "same"
    assert parsed.tabs[1].id != "same"


def test_legacy_history_is_collected_for_migration(tmp_path):
    parsed = cfg.parse_tabs(
        [{"id": "t", "name": "A", "history": [{"source": "/a", "result": "success"}]}]
    )
    assert parsed.legacy_history["t"][0]["source"] == "/a"


def test_merge_replace_discards_current_tabs():
    current = cfg.AppConfig(tabs=[cfg.Tab("1", "Old")])
    imported = cfg.AppConfig(tabs=[cfg.Tab("2", "New")])
    merged = cfg.merge_imported(current, imported, replace=True)
    assert [t.name for t in merged.tabs] == ["New"]


def test_importing_same_file_twice_creates_distinct_tabs():
    current = cfg.AppConfig(tabs=[cfg.Tab("1", "Docs")])
    imported = cfg.AppConfig(tabs=[cfg.Tab("1", "Docs")])
    merged = cfg.merge_imported(current, imported, replace=False)
    ids = [t.id for t in merged.tabs]
    assert len(ids) == len(set(ids)) == 2


def test_load_import_file_rejects_missing_tabs(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"nope": 1}), encoding="utf-8")
    with pytest.raises(cfg.ConfigError):
        cfg.load_import_file(str(path))


def test_load_import_file_rejects_unreadable(tmp_path):
    with pytest.raises(cfg.ConfigError):
        cfg.load_import_file(str(tmp_path / "missing.json"))


def test_load_import_file_rejects_empty_tabs(tmp_path):
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"tabs": [42]}), encoding="utf-8")
    with pytest.raises(cfg.ConfigError):
        cfg.load_import_file(str(path))


def test_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FILE_TELEPORTER_HOME", str(tmp_path / "x"))
    assert cfg.default_data_dir() == Path(tmp_path / "x")


def test_migrate_legacy_config_copies_once(tmp_path):
    legacy = tmp_path / "old" / "config.json"
    legacy.parent.mkdir()
    legacy.write_text(json.dumps({"tabs": [{"name": "Old"}]}), encoding="utf-8")
    data_dir = tmp_path / "new"
    copied = cfg.migrate_legacy_config(data_dir, [legacy])
    assert copied == legacy
    assert legacy.exists()  # original left untouched
    assert cfg.ConfigStore(data_dir / "config.json").load().tabs[0].name == "Old"
    # Second call does nothing because the new config now exists.
    assert cfg.migrate_legacy_config(data_dir, [legacy]) is None


def test_migrate_skips_when_no_legacy_file(tmp_path):
    assert (
        cfg.migrate_legacy_config(tmp_path / "new", [tmp_path / "missing.json"]) is None
    )


def test_frozen_build_uses_data_folder_beside_executable(monkeypatch, tmp_path):
    monkeypatch.delenv("FILE_TELEPORTER_HOME", raising=False)
    app_dir = tmp_path / "FileTeleporter"
    app_dir.mkdir()
    monkeypatch.setattr(cfg.sys, "frozen", True, raising=False)
    monkeypatch.setattr(cfg.sys, "executable", str(app_dir / "FileTeleporter"))
    assert cfg.portable_root() == app_dir
    assert cfg.default_data_dir() == app_dir / "data"


def test_source_run_without_override_uses_user_location(monkeypatch):
    monkeypatch.delenv("FILE_TELEPORTER_HOME", raising=False)
    monkeypatch.delattr(cfg.sys, "frozen", raising=False)
    assert cfg.portable_root() is None
    assert cfg.default_data_dir().name in {"FileTeleporter", "file_teleporter"}
