"""Application entry point: logging, Qt application setup, and the main loop."""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__
from .config import default_data_dir, migrate_legacy_config
from .ui import MainWindow

LOG_NAME = "file_teleporter"


def configure_logging(log_dir: Path) -> None:
    """Log to a rotating file in the data folder, and to stderr."""
    logger = logging.getLogger(LOG_NAME)
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    stderr = logging.StreamHandler()
    stderr.setFormatter(formatter)
    logger.addHandler(stderr)

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / "file_teleporter.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("File logging unavailable: %s", exc)
        return
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)


def legacy_config_candidates() -> List[Path]:
    """Places where pre-0.2 versions may have written config.json."""
    package_root = Path(__file__).resolve().parent.parent
    return [Path.cwd() / "config.json", package_root / "config.json"]


def install_exception_hook(log_dir: Path) -> None:
    """Log uncaught errors and show them, so windowed builds never fail silently."""

    def hook(exc_type, exc, tb):  # type: ignore[no-untyped-def]
        logging.getLogger(LOG_NAME).critical(
            "Uncaught exception", exc_info=(exc_type, exc, tb)
        )
        try:
            QMessageBox.critical(
                None,
                "File Teleporter",
                f"Unexpected error:\n{exc}\n\nDetails were written to:\n{log_dir}",
            )
        except Exception:  # noqa: BLE001 - last resort, never raise from the hook
            pass

    sys.excepthook = hook


def main(argv: Optional[List[str]] = None) -> int:
    data_dir = default_data_dir()
    configure_logging(data_dir / "logs")
    install_exception_hook(data_dir / "logs")
    logging.getLogger(LOG_NAME).info("Starting File Teleporter %s", __version__)
    migrate_legacy_config(data_dir, legacy_config_candidates())

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("File Teleporter")
    app.setApplicationVersion(__version__)

    window = MainWindow(data_dir)
    window.show()
    return app.exec()
