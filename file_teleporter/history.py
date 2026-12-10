"""Append-only operation history, stored as JSON Lines.

Keeping history out of ``config.json`` means the config stays small and a busy
tab cannot make every save slower. Each line is one operation result. The file
is compacted when it grows, keeping the newest entries for each tab.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping

log = logging.getLogger(__name__)

MAX_PER_TAB = 200
COMPACT_THRESHOLD = 2000


class HistoryStore:
    def __init__(self, path: Path, max_per_tab: int = MAX_PER_TAB) -> None:
        self.path = Path(path)
        self.max_per_tab = max_per_tab
        self._line_count: int | None = None

    def append(self, entry: Dict[str, Any]) -> None:
        """Record one entry. ``entry`` must include ``tab_id``."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._line_count is None:  # count lines written by earlier sessions
            self._read()
        entry = {"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._line_count = (self._line_count or 0) + 1
        if self._line_count > COMPACT_THRESHOLD:
            self.compact()

    def for_tab(self, tab_id: str) -> List[Dict[str, Any]]:
        """Return the newest entries for a tab, oldest first."""
        entries = [e for e in self._read() if e.get("tab_id") == tab_id]
        return entries[-self.max_per_tab :]

    def import_legacy(self, legacy: Mapping[str, Iterable[Dict[str, Any]]]) -> int:
        """Store history migrated from an old config file. Returns entries written."""
        written = 0
        for tab_id, entries in legacy.items():
            for old in entries:
                self.append(
                    {
                        "tab_id": tab_id,
                        "timestamp": str(old.get("timestamp", "")),
                        "operation": str(old.get("operation", "")),
                        "source": str(old.get("source", "")),
                        "destination": str(old.get("destination", "")),
                        "result": str(old.get("result", "")),
                        "backup": None,
                    }
                )
                written += 1
        return written

    def compact(self) -> None:
        """Rewrite the file keeping the newest ``max_per_tab`` entries per tab."""
        kept: Dict[str, List[Dict[str, Any]]] = {}
        for entry in self._read():
            kept.setdefault(str(entry.get("tab_id", "")), []).append(entry)

        lines = []
        for entries in kept.values():
            for entry in entries[-self.max_per_tab :]:
                lines.append(json.dumps(entry, ensure_ascii=False))

        fd, tmp_name = tempfile.mkstemp(
            prefix=".history-", suffix=".tmp", dir=str(self.path.parent)
        )
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + ("\n" if lines else ""))
        os.replace(tmp_name, self.path)
        self._line_count = len(lines)

    def _read(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            self._line_count = 0
            return []
        entries: List[Dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except ValueError:
                    log.warning("Skipping unreadable history line %d", line_no)
                    continue
                if isinstance(value, dict):
                    entries.append(value)
        self._line_count = len(entries)
        return entries
