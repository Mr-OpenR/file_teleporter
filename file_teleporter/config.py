"""Configuration storage for File Teleporter.

Qt-free. Responsibilities:

* locate the per-user data folder (config, history, backups, log),
* load and validate ``config.json``, recovering from corrupt files,
* save atomically so a crash mid-write cannot corrupt the file,
* merge imported configurations without creating duplicate tab IDs.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .core import Mode

log = logging.getLogger(__name__)

APP_DIR_NAME = "FileTeleporter"
CONFIG_FILENAME = "config.json"
DATA_DIR_ENV = "FILE_TELEPORTER_HOME"
DEFAULT_TAB_COUNT = 5
LEGACY_OPERATIONS = {"copy": Mode.COPY_REPLACE, "move": Mode.MOVE_REPLACE}


class ConfigError(ValueError):
    """Raised when imported data is not a usable configuration."""


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def portable_root() -> Optional[Path]:
    """Return the app folder when running as a standalone build, else None.

    Standalone builds keep their data beside the executable so the whole folder
    can be copied to a USB drive. Source launchers set ``FILE_TELEPORTER_HOME``
    themselves; see the ``FileTeleporter`` launcher scripts.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def default_data_dir() -> Path:
    """Return the folder for configuration, history, backups and logs.

    Resolution order:

    1. ``FILE_TELEPORTER_HOME`` if set (used by the launchers and tests).
    2. ``data/`` beside a standalone executable, if that folder is writable.
    3. The per-user location for the current platform.
    """
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override)

    root = portable_root()
    if root is not None and _is_writable_dir(root):
        return root / "data"

    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / APP_DIR_NAME
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "file_teleporter"


@dataclass
class Tab:
    id: str
    name: str
    path: str = ""
    operation: Mode = Mode.COPY_REPLACE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "operation": self.operation.value,
        }


@dataclass
class AppConfig:
    tabs: List[Tab] = field(default_factory=list)
    # History found in pre-1.x config files, migrated into the history log.
    legacy_history: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)

    def tab(self, tab_id: str) -> Optional[Tab]:
        return next((t for t in self.tabs if t.id == tab_id), None)

    def to_dict(self) -> Dict[str, Any]:
        return {"tabs": [t.to_dict() for t in self.tabs]}


def default_config() -> AppConfig:
    return AppConfig(
        tabs=[
            Tab(id=str(uuid.uuid4()), name=f"L{i}")
            for i in range(1, DEFAULT_TAB_COUNT + 1)
        ]
    )


def parse_tabs(raw_tabs: Any) -> AppConfig:
    """Validate a ``tabs`` list, skipping entries that are unusable.

    Unknown or malformed entries are dropped rather than failing the whole load.
    Duplicate IDs are replaced with fresh ones.
    """
    if not isinstance(raw_tabs, list):
        raise ConfigError("'tabs' must be a list")

    config = AppConfig()
    seen_ids = set()
    for index, raw in enumerate(raw_tabs):
        if not isinstance(raw, dict):
            log.warning("Skipping config entry %d: not an object", index)
            continue

        tab_id = raw.get("id")
        if not isinstance(tab_id, str) or not tab_id or tab_id in seen_ids:
            tab_id = str(uuid.uuid4())
        seen_ids.add(tab_id)

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            name = f"Tab {index + 1}"

        path = raw.get("path")
        if not isinstance(path, str):
            path = ""

        op_raw = raw.get("operation", Mode.COPY_REPLACE.value)
        operation = LEGACY_OPERATIONS.get(op_raw)
        if operation is None:
            try:
                operation = Mode(op_raw)
            except ValueError:
                operation = Mode.COPY_REPLACE

        config.tabs.append(Tab(tab_id, name.strip(), path, operation))

        history = raw.get("history")
        if isinstance(history, list) and history:
            config.legacy_history[tab_id] = [h for h in history if isinstance(h, dict)]

    return config


class ConfigStore:
    """Reads and writes ``config.json`` in the data folder."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        # Set when an unreadable file was moved aside during load().
        self.recovered_from: Optional[Path] = None

    def load(self) -> AppConfig:
        if not self.path.exists():
            return default_config()

        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ConfigError("top level must be an object")
            config = parse_tabs(data.get("tabs"))
        except (OSError, ValueError) as exc:
            self._quarantine(exc)
            return default_config()

        if not config.tabs:
            return default_config()
        return config

    def save(self, config: AppConfig) -> None:
        """Write atomically: temp file in the same folder, then ``os.replace``."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".config-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(config.to_dict(), fh, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _quarantine(self, reason: Exception) -> None:
        """Move an unreadable config aside so the next save cannot overwrite it."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        try:
            os.replace(self.path, backup)
            self.recovered_from = backup
            log.error("Config unreadable (%s); moved to %s", reason, backup)
        except OSError:
            log.exception("Config unreadable (%s) and could not be moved aside", reason)


def merge_imported(current: AppConfig, imported: AppConfig, replace: bool) -> AppConfig:
    """Combine an imported configuration with the current one.

    Imported tabs always receive IDs that do not already exist, so importing the
    same file twice creates two independent tabs.
    """
    if replace:
        base: List[Tab] = []
    else:
        base = list(current.tabs)

    known = {t.id for t in base}
    for tab in imported.tabs:
        if tab.id in known:
            tab = Tab(str(uuid.uuid4()), tab.name, tab.path, tab.operation)
        known.add(tab.id)
        base.append(tab)

    legacy = dict(current.legacy_history) if not replace else {}
    legacy.update(imported.legacy_history)
    return AppConfig(tabs=base, legacy_history=legacy)


def load_import_file(path: str) -> AppConfig:
    """Read and validate a configuration exported from File Teleporter."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError(f"could not read file: {exc}") from exc

    if not isinstance(data, dict) or "tabs" not in data:
        raise ConfigError("no 'tabs' list found in this file")

    config = parse_tabs(data["tabs"])
    if not config.tabs:
        raise ConfigError("the file contains no usable tabs")
    return config


def migrate_legacy_config(data_dir: Path, candidates: Sequence[Path]) -> Optional[Path]:
    """Copy a configuration from the pre-0.2 location into the data folder.

    Older versions read ``config.json`` from the current working directory. If the
    new location has no config yet and one of ``candidates`` exists, it is copied
    (the original is left untouched). Returns the source path if copied.
    """
    target = data_dir / CONFIG_FILENAME
    if target.exists():
        return None
    for source in candidates:
        if source.is_file():
            data_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            log.info("Migrated configuration from %s", source)
            return source
    return None
