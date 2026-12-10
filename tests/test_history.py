"""Tests for the JSON Lines history store."""

from __future__ import annotations

import json

from file_teleporter import history as hist


def entry(tab, n):
    return {
        "tab_id": tab,
        "operation": "copy_replace",
        "source": f"/s{n}",
        "status": "success",
    }


def test_append_and_read_per_tab(tmp_path):
    store = hist.HistoryStore(tmp_path / "h.jsonl")
    store.append(entry("a", 1))
    store.append(entry("b", 2))
    store.append(entry("a", 3))
    assert [e["source"] for e in store.for_tab("a")] == ["/s1", "/s3"]
    assert [e["source"] for e in store.for_tab("b")] == ["/s2"]


def test_per_tab_limit_keeps_newest(tmp_path):
    store = hist.HistoryStore(tmp_path / "h.jsonl", max_per_tab=3)
    for n in range(10):
        store.append(entry("a", n))
    assert [e["source"] for e in store.for_tab("a")] == ["/s7", "/s8", "/s9"]


def test_compaction_keeps_newest_per_tab(tmp_path, monkeypatch):
    monkeypatch.setattr(hist, "COMPACT_THRESHOLD", 5)
    store = hist.HistoryStore(tmp_path / "h.jsonl", max_per_tab=2)
    for n in range(8):
        store.append(entry("a", n))
    lines = (tmp_path / "h.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 5
    assert [e["source"] for e in store.for_tab("a")] == ["/s6", "/s7"]


def test_unreadable_lines_are_skipped(tmp_path):
    path = tmp_path / "h.jsonl"
    path.write_text(
        json.dumps(entry("a", 1)) + "\n{broken\n\n" + json.dumps(entry("a", 2)) + "\n",
        encoding="utf-8",
    )
    store = hist.HistoryStore(path)
    assert [e["source"] for e in store.for_tab("a")] == ["/s1", "/s2"]


def test_legacy_import(tmp_path):
    store = hist.HistoryStore(tmp_path / "h.jsonl")
    count = store.import_legacy(
        {
            "t": [
                {
                    "timestamp": "2024-01-01 00:00:00",
                    "source": "/x",
                    "result": "success",
                }
            ]
        }
    )
    assert count == 1
    migrated = store.for_tab("t")[0]
    assert migrated["source"] == "/x"
    assert migrated["result"] == "success"


def test_compaction_counts_lines_from_earlier_sessions(tmp_path, monkeypatch):
    path = tmp_path / "h.jsonl"
    monkeypatch.setattr(hist, "COMPACT_THRESHOLD", 10)
    first = hist.HistoryStore(path, max_per_tab=2)
    for n in range(9):
        first.append(entry("a", n))
    # A new session must count the 9 existing lines, so two appends compact.
    second = hist.HistoryStore(path, max_per_tab=2)
    second.append(entry("a", 9))
    second.append(entry("a", 10))  # 9 old + 2 new > threshold: must compact
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
