"""Smoke tests for the Qt window. Skipped when PySide6 is not installed."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from file_teleporter import core  # noqa: E402
from file_teleporter.core import Mode  # noqa: E402
from file_teleporter.ui import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def wait_until_idle(app, window, timeout=10.0):
    deadline = time.monotonic() + timeout
    while window._thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert window._thread is None, "operation did not finish"


def test_default_window_has_five_tabs(qapp, data_home):
    window = MainWindow(data_home)
    assert window.tab_widget.count() == 5
    window.close()


def test_changing_operation_is_saved(qapp, data_home):
    window = MainWindow(data_home)
    tab = window.config.tabs[0]
    view = window._views[tab.id]
    view.mode_buttons[Mode.MOVE_NEW].setChecked(True)
    assert window.config.tab(tab.id).operation == Mode.MOVE_NEW
    reloaded = window.store.load()
    assert reloaded.tabs[0].operation == Mode.MOVE_NEW
    window.close()


def test_drop_without_destination_reports_error(qapp, data_home, dirs):
    window = MainWindow(data_home)
    tab = window.config.tabs[0]
    window.handle_drop(tab.id, [str(dirs["src"])])
    assert window._thread is None
    assert window.history.for_tab(tab.id) == []
    window.close()


def test_copy_drop_runs_in_background_and_records_history(qapp, data_home, dirs):
    window = MainWindow(data_home)
    tab = window.config.tabs[0]
    tab.path = str(dirs["dest"])
    window._refresh_all_tabs()

    source = dirs["src"] / "note.txt"
    source.write_text("hi", encoding="utf-8")
    window.handle_drop(tab.id, [str(source)])
    wait_until_idle(qapp, window)

    assert (dirs["dest"] / "note.txt").read_text(encoding="utf-8") == "hi"
    assert source.exists()
    history = window.history.for_tab(tab.id)
    assert history and history[-1]["status"] == core.Status.SUCCESS.value
    window.close()


def test_keep_both_replan_is_used_when_chosen(qapp, data_home, dirs, monkeypatch):
    """Choosing 'keep both' in the confirm dialog copies alongside the existing file."""
    from file_teleporter import ui as ui_mod

    window = MainWindow(data_home)
    tab = window.config.tabs[0]
    tab.path = str(dirs["dest"])
    window._refresh_all_tabs()
    (dirs["dest"] / "a.txt").write_text("old", encoding="utf-8")
    source = dirs["src"] / "a.txt"
    source.write_text("new", encoding="utf-8")

    class AcceptKeepBoth:
        def __init__(self, *args, **kwargs):
            self.conflict = core.Conflict.KEEP_BOTH

        def exec(self):
            return QDialog.Accepted

    monkeypatch.setattr(ui_mod, "ConfirmDialog", AcceptKeepBoth)
    window.handle_drop(tab.id, [str(source)])
    wait_until_idle(qapp, window)

    assert (dirs["dest"] / "a.txt").read_text(encoding="utf-8") == "old"
    assert (dirs["dest"] / "a (2).txt").read_text(encoding="utf-8") == "new"
    window.close()
