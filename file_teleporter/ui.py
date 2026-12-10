"""Qt user interface for File Teleporter."""

from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from . import core
from .config import (
    AppConfig,
    ConfigError,
    ConfigStore,
    Tab,
    load_import_file,
    merge_imported,
)
from .history import HistoryStore
from .theme import Palette, build_stylesheet, drop_area_style, palette_for
from .worker import OperationWorker

log = logging.getLogger(__name__)

STATUS_TIMEOUT_MS = 8000


@dataclass
class AppPaths:
    """Locations inside the data folder."""

    root: Path

    @property
    def config(self) -> Path:
        return self.root / "config.json"

    @property
    def history(self) -> Path:
        return self.root / "history.jsonl"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------


class DropArea(QLabel):
    """Drop zone for one tab. Emits the dropped local paths."""

    dropped = Signal(list)

    def __init__(self, theme: Palette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._ready = False
        self._hint = ""
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumHeight(160)
        self.setAccessibleName("Drop zone")
        self.setAccessibleDescription(
            "Drag files or folders here, or use the choose buttons above."
        )

    def set_ready(self, ready: bool, hint: str) -> None:
        self._ready = ready
        self._hint = hint
        self._refresh("idle" if ready else "disabled")

    def _refresh(self, state: str) -> None:
        self.setStyleSheet(drop_area_style(self._theme, state))
        if self._ready:
            self.setText("📁 Drag files or folders here")
        else:
            self.setText(self._hint)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._ready and event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._refresh("active")
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._refresh("idle" if self._ready else "disabled")
        event.accept()

    def dropEvent(self, event) -> None:  # noqa: N802
        self._refresh("idle" if self._ready else "disabled")
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if self._ready and paths:
            event.acceptProposedAction()
            self.dropped.emit(paths)
        else:
            event.ignore()


class ConfirmDialog(QDialog):
    """Shows what a drop will do before anything is changed on disk.

    When the drop would overwrite items, the user can switch to keeping both
    copies. ``conflict`` holds the chosen policy after the dialog is accepted.
    """

    def __init__(
        self,
        tab_name: str,
        mode: core.Mode,
        items: Sequence[core.PlanItem],
        summary: core.Summary,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Confirm {mode.label} - {tab_name}")
        self.resize(680, 460)
        self.conflict = core.Conflict.REPLACE

        layout = QVBoxLayout(self)
        lines: List[str] = [f"{summary.copies} new item(s) will be copied."]
        if summary.replacements:
            lines.append(
                f"{summary.replacements} existing item(s) would be REPLACED. "
                "Old versions are kept in the backup folder and can be restored "
                "from History."
            )
        if summary.deletes_source:
            lines.append("The original items will be DELETED after copying.")
        if summary.skipped:
            lines.append(f"{summary.skipped} item(s) will be skipped.")
        if summary.rejected:
            lines.append(f"{summary.rejected} item(s) will NOT be processed.")

        message = QLabel("\n".join(lines))
        message.setWordWrap(True)
        layout.addWidget(message)

        self.replace_btn = QRadioButton("Replace existing items")
        self.keep_both_btn = QRadioButton("Keep both (save new copies as 'name (2)')")
        self.keep_both_btn.setAccessibleName("Keep both copies instead of replacing")
        self.replace_btn.setChecked(True)
        self.replace_btn.toggled.connect(self._sync_policy)
        if summary.replacements:
            layout.addWidget(self.replace_btn)
            layout.addWidget(self.keep_both_btn)

        details = QTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName("Planned actions")
        details.setPlainText(
            "\n".join(
                f"[{item.action.value.upper():8}] {item.source}"
                + (f"  ->  {item.target}" if item.target else "")
                + (f"\n            {item.detail}" if item.detail else "")
                + (f"\n            {item.reason}" if item.reason else "")
                for item in items
            )
        )
        layout.addWidget(details)

        buttons = QDialogButtonBox()
        buttons.addButton("Continue", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _sync_policy(self, replace_selected: bool) -> None:
        self.conflict = (
            core.Conflict.REPLACE if replace_selected else core.Conflict.KEEP_BOTH
        )


class HistoryDialog(QDialog):
    """Lists a tab's operations and offers restore for replaced items."""

    def __init__(
        self,
        tab_name: str,
        entries: List[dict],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"History - {tab_name}")
        self.resize(900, 520)
        self.restore_requested: Optional[dict] = None
        self._entries = list(reversed(entries))  # newest first

        layout = QVBoxLayout(self)
        title = QLabel(f"History for tab: {tab_name}")
        title.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(title)

        self.table = QTableWidget(len(self._entries), 5, self)
        self.table.setHorizontalHeaderLabels(
            ["Time", "Operation", "Source", "Destination", "Status"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.setAccessibleName("Operation history")
        for row, entry in enumerate(self._entries):
            values = [
                str(entry.get("timestamp", "")),
                str(entry.get("operation", "")),
                str(entry.get("source", "")),
                str(entry.get("destination", "")),
                self._status_text(entry),
            ]
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(value))
        self.table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.table)

        if not self._entries:
            self.table.setVisible(False)
            layout.addWidget(QLabel("No history entries yet for this tab."))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.restore_button = buttons.addButton(
            "Restore selected", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.restore_button.setEnabled(False)
        self.restore_button.clicked.connect(self._on_restore)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    @staticmethod
    def _status_text(entry: dict) -> str:
        status = str(entry.get("status", ""))
        message = str(entry.get("result", ""))
        if entry.get("backup"):
            status += " (replaced item backed up)"
        return f"{status}: {message}" if message and message != status else status

    def _selected_entry(self) -> Optional[dict]:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self._entries[rows[0].row()]

    def _update_buttons(self) -> None:
        entry = self._selected_entry()
        restorable = bool(
            entry
            and entry.get("status") == core.Status.SUCCESS.value
            and entry.get("backup")
            and os.path.lexists(str(entry["backup"]))
        )
        self.restore_button.setEnabled(restorable)

    def _on_restore(self) -> None:
        self.restore_requested = self._selected_entry()
        self.accept()


class ImportChoiceDialog(QMessageBox):
    """Asks whether an import should replace or merge with existing tabs."""

    def __init__(self, parent: QWidget, count: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Configuration")
        self.setText(f"The file contains {count} tab(s).\nHow should it be applied?")
        self.replace_btn = self.addButton(
            "Replace existing tabs", QMessageBox.ButtonRole.AcceptRole
        )
        self.merge_btn = self.addButton(
            "Merge with existing tabs", QMessageBox.ButtonRole.AcceptRole
        )
        self.addButton(QMessageBox.StandardButton.Cancel)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


@dataclass
class TabView:
    page: QWidget
    title: QLabel
    path_label: QLabel
    drop: DropArea
    mode_buttons: Dict[core.Mode, QRadioButton]
    choose_files: QPushButton
    choose_folder: QPushButton


OPERATION_LABELS = {
    core.Mode.COPY_REPLACE: "Copy (Replace existing)",
    core.Mode.COPY_NEW: "Copy (New only)",
    core.Mode.MOVE_REPLACE: "Move (Replace existing)",
    core.Mode.MOVE_NEW: "Move (New only)",
}


class MainWindow(QMainWindow):
    def __init__(self, data_dir: Path) -> None:
        super().__init__()
        self.setWindowTitle("File Teleporter")
        self.resize(1000, 640)
        self.setMinimumSize(800, 500)

        self.paths = AppPaths(data_dir)
        self.theme = palette_for()
        self.setStyleSheet(build_stylesheet(self.theme))

        self.store = ConfigStore(self.paths.config)
        self.history = HistoryStore(self.paths.history)
        self.config: AppConfig = self.store.load()
        self._migrate_legacy_history()

        self.tab_widget = QTabWidget()
        self.tab_widget.setMovable(True)
        self.setCentralWidget(self.tab_widget)
        self.setStatusBar(QStatusBar())

        self._views: Dict[str, TabView] = {}
        self._thread: Optional[QThread] = None
        self._worker: Optional[OperationWorker] = None
        self._progress: Optional[QProgressDialog] = None
        self._op_tab_id = ""
        self._op_mode = core.Mode.COPY_REPLACE

        self._build_menu()
        self._build_toolbar()
        self._rebuild_tabs()

        if self.store.recovered_from:
            QMessageBox.warning(
                self,
                "Configuration recovered",
                "Your configuration file could not be read. It was moved to:\n"
                f"{self.store.recovered_from}\n\nDefault tabs were created.",
            )
        self.show_status("Ready. Set a destination folder for each tab to begin.")

    # ----- setup -----------------------------------------------------------

    def _migrate_legacy_history(self) -> None:
        """Move history stored inside older config files into the history log."""
        if not self.config.legacy_history:
            return
        try:
            count = self.history.import_legacy(self.config.legacy_history)
            log.info("Migrated %d legacy history entries", count)
            self.config.legacy_history.clear()
            self._save_config()
        except OSError:
            log.exception("Could not migrate legacy history; will retry next start")

    def _build_menu(self) -> None:
        menu_bar = self.menuBar()

        file_menu = QMenu("&File", self)
        menu_bar.addMenu(file_menu)
        file_menu.addAction("Import Configuration…", self.import_config)
        file_menu.addAction("Export Configuration…", self.export_config)
        file_menu.addSeparator()
        file_menu.addAction("Open Data Folder", self.open_data_folder)
        file_menu.addSeparator()
        file_menu.addAction("Exit", self.close)

        tabs_menu = QMenu("&Tabs", self)
        menu_bar.addMenu(tabs_menu)
        tabs_menu.addAction("Add Tab…", self.add_tab)
        tabs_menu.addAction("Rename Current Tab…", self.rename_current_tab)
        tabs_menu.addAction("Delete Current Tab…", self.delete_current_tab)

        help_menu = QMenu("&Help", self)
        menu_bar.addMenu(help_menu)
        help_menu.addAction("About", self.show_about)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(toolbar)
        for text, slot in (
            ("Add Tab", self.add_tab),
            ("Rename", self.rename_current_tab),
            ("Delete", self.delete_current_tab),
        ):
            action = QAction(text, self)
            action.triggered.connect(slot)
            toolbar.addAction(action)
        toolbar.addSeparator()
        for text, slot in (
            ("Import", self.import_config),
            ("Export", self.export_config),
        ):
            action = QAction(text, self)
            action.triggered.connect(slot)
            toolbar.addAction(action)

    # ----- tabs ------------------------------------------------------------

    def _rebuild_tabs(self) -> None:
        self.tab_widget.clear()
        self._views.clear()
        for tab in self.config.tabs:
            self._create_tab(tab)

    def _create_tab(self, tab: Tab) -> None:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setSpacing(12)
        vbox.setContentsMargins(20, 20, 20, 20)

        title = QLabel(f"Destination for tab: {tab.name}")
        title.setStyleSheet("font-weight: bold; font-size: 15px;")
        vbox.addWidget(title)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        vbox.addWidget(line)

        path_row = QHBoxLayout()
        caption = QLabel("Folder:")
        caption.setStyleSheet("font-weight: 600;")
        path_row.addWidget(caption)
        path_label = QLabel()
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_label.setWordWrap(True)
        path_row.addWidget(path_label, stretch=1)
        for text, slot, secondary in (
            ("Set Destination Folder", self.assign_folder, False),
            ("Clear", self.clear_folder, True),
            ("History", self.show_history, True),
        ):
            button = QPushButton(text)
            if secondary:
                button.setObjectName("secondaryButton")
            button.clicked.connect(lambda _=False, tid=tab.id, fn=slot: fn(tid))
            path_row.addWidget(button)
        vbox.addLayout(path_row)

        op_row = QHBoxLayout()
        op_caption = QLabel("Operation:")
        op_caption.setStyleSheet("font-weight: 600;")
        op_row.addWidget(op_caption)
        group = QButtonGroup(page)
        mode_buttons: Dict[core.Mode, QRadioButton] = {}
        for mode, label in OPERATION_LABELS.items():
            radio = QRadioButton(label)
            group.addButton(radio)
            mode_buttons[mode] = radio
            op_row.addWidget(radio)
        op_row.addStretch(1)
        mode_buttons[tab.operation].setChecked(True)  # before connecting signals
        for mode, radio in mode_buttons.items():
            radio.toggled.connect(
                lambda checked, tid=tab.id, m=mode: self._on_mode_toggled(
                    tid, m, checked
                )
            )
        vbox.addLayout(op_row)

        choose_row = QHBoxLayout()
        choose_files = QPushButton("Choose Files…")
        choose_files.setAccessibleDescription("Pick files to send to this tab's folder")
        choose_files.clicked.connect(lambda _=False, tid=tab.id: self.choose_files(tid))
        choose_folder = QPushButton("Choose Folder…")
        choose_folder.setAccessibleDescription(
            "Pick a folder to send to this tab's folder"
        )
        choose_folder.clicked.connect(
            lambda _=False, tid=tab.id: self.choose_folder(tid)
        )
        choose_row.addWidget(choose_files)
        choose_row.addWidget(choose_folder)
        choose_row.addStretch(1)
        vbox.addLayout(choose_row)

        drop = DropArea(self.theme)
        drop.dropped.connect(lambda paths, tid=tab.id: self.handle_drop(tid, paths))
        vbox.addWidget(drop, stretch=1)

        self.tab_widget.addTab(page, tab.name)
        self._views[tab.id] = TabView(
            page, title, path_label, drop, mode_buttons, choose_files, choose_folder
        )
        self._update_tab_path_ui(tab)

    def _current_tab(self) -> Optional[Tab]:
        view_index = self.tab_widget.currentIndex()
        if view_index < 0:
            return None
        page = self.tab_widget.widget(view_index)
        for tab_id, view in self._views.items():
            if view.page is page:
                return self.config.tab(tab_id)
        return None

    def _update_tab_path_ui(self, tab: Tab) -> None:
        view = self._views.get(tab.id)
        if view is None:
            return
        if not tab.path:
            text, style = "No folder assigned", "color: #6C757D;"
        elif not os.path.isdir(tab.path):
            text, style = f"{tab.path}  (missing or invalid)", "color: #DC3545;"
        else:
            text, style = tab.path, "color: #198754;"
        view.path_label.setText(text)
        view.path_label.setStyleSheet(
            f"{style} padding: 5px; background-color: #F8F9FA; border-radius: 4px;"
        )
        valid = bool(tab.path) and os.path.isdir(tab.path)
        ready = valid and self._thread is None
        if self._thread is not None:
            hint = "Operation in progress…"
        elif not tab.path:
            hint = "No folder assigned. Click 'Set Destination Folder' to begin."
        else:
            hint = "Destination folder is missing or invalid. Please reassign it."
        view.drop.set_ready(ready, hint)
        view.choose_files.setEnabled(ready)
        view.choose_folder.setEnabled(ready)
        self.tab_widget.setTabToolTip(
            self.tab_widget.indexOf(view.page), tab.path or "No destination set"
        )

    def _save_config(self) -> bool:
        try:
            self.store.save(self.config)
            return True
        except OSError as exc:
            log.exception("Saving configuration failed")
            QMessageBox.critical(
                self, "Save failed", f"Could not save settings:\n{exc}"
            )
            return False

    # ----- tab actions -----------------------------------------------------

    def assign_folder(self, tab_id: str) -> None:
        tab = self.config.tab(tab_id)
        if tab is None:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Select Destination Folder", os.path.expanduser("~")
        )
        if not folder:
            return
        tab.path = folder
        self._update_tab_path_ui(tab)
        if self._save_config():
            self.show_status(f"Assigned folder for tab '{tab.name}'")

    def clear_folder(self, tab_id: str) -> None:
        tab = self.config.tab(tab_id)
        if tab is None:
            return
        tab.path = ""
        self._update_tab_path_ui(tab)
        if self._save_config():
            self.show_status(f"Cleared folder for tab '{tab.name}'")

    def _on_mode_toggled(self, tab_id: str, mode: core.Mode, checked: bool) -> None:
        if checked:
            self.set_operation(tab_id, mode)

    def set_operation(self, tab_id: str, mode: core.Mode) -> None:
        tab = self.config.tab(tab_id)
        if tab is None or tab.operation == mode:
            return
        tab.operation = mode
        if self._save_config():
            self.show_status(f"Set operation for '{tab.name}' to {mode.label}")

    def add_tab(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Add Tab", "Enter tab name:", text=f"L{len(self.config.tabs) + 1}"
        )
        name = name.strip()
        if not ok or not name:
            return
        tab = Tab(id=str(uuid.uuid4()), name=name)
        self.config.tabs.append(tab)
        self._create_tab(tab)
        self.tab_widget.setCurrentIndex(self.tab_widget.count() - 1)
        if self._save_config():
            self.show_status(f"Added tab '{name}'")

    def rename_current_tab(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        name, ok = QInputDialog.getText(
            self, "Rename Tab", "Enter new tab name:", text=tab.name
        )
        name = name.strip()
        if not ok or not name:
            return
        tab.name = name
        view = self._views[tab.id]
        view.title.setText(f"Destination for tab: {name}")
        self.tab_widget.setTabText(self.tab_widget.indexOf(view.page), name)
        if self._save_config():
            self.show_status(f"Renamed tab to '{name}'")

    def delete_current_tab(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        if self._thread is not None:
            self.show_status("Wait for the current operation to finish.", error=True)
            return
        answer = QMessageBox.question(
            self,
            "Delete Tab",
            f"Delete tab '{tab.name}'?\nFiles already teleported are not affected.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.config.tabs = [t for t in self.config.tabs if t.id != tab.id]
        view = self._views.pop(tab.id)
        self.tab_widget.removeTab(self.tab_widget.indexOf(view.page))
        if self._save_config():
            self.show_status(f"Deleted tab '{tab.name}'")

    # ----- teleporting -----------------------------------------------------

    def choose_files(self, tab_id: str) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to teleport")
        if files:
            self.handle_drop(tab_id, files)

    def choose_folder(self, tab_id: str) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder to teleport")
        if folder:
            self.handle_drop(tab_id, [folder])

    def handle_drop(self, tab_id: str, paths: List[str]) -> None:
        if self._thread is not None:
            self.show_status("An operation is already running.", error=True)
            return

        tab = self.config.tab(tab_id)
        if tab is None:
            return
        if not tab.path or not os.path.isdir(tab.path):
            self.show_status(
                f"No valid destination folder for '{tab.name}'", error=True
            )
            return

        items = core.plan(paths, tab.path, tab.operation)
        summary = core.summarize(items, tab.operation)

        if summary.copies + summary.replacements == 0:
            self._record_results(
                tab.id,
                tab.operation.value,
                [
                    core.Result(
                        i.source,
                        i.target,
                        (
                            core.Status.REJECTED
                            if i.action == core.Action.REJECT
                            else core.Status.SKIPPED
                        ),
                        i.reason,
                    )
                    for i in items
                ],
            )
            QMessageBox.information(
                self,
                tab.operation.label,
                "Nothing to copy or move.\n\n"
                + "\n".join(summary.notes or ["No items."]),
            )
            self.show_status("Nothing to do.")
            return

        if summary.needs_confirmation or summary.rejected:
            dialog = ConfirmDialog(tab.name, tab.operation, items, summary, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self.show_status("Cancelled.")
                return
            if dialog.conflict == core.Conflict.KEEP_BOTH:
                items = core.plan(
                    paths, tab.path, tab.operation, core.Conflict.KEEP_BOTH
                )

        self._start_operation(tab, items)

    def _start_operation(self, tab: Tab, items: Sequence[core.PlanItem]) -> None:
        backup_dir = core.new_backup_dir(str(self.paths.backups))
        self._op_tab_id = tab.id
        self._op_mode = tab.operation

        self._worker = OperationWorker(items, tab.operation, backup_dir)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.done.connect(self._on_operation_done)
        self._worker.done.connect(self._thread.quit)
        # The worker must outlive run(); release it only once the thread has stopped.
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.finished.connect(self._thread.deleteLater)

        progress = QProgressDialog(
            f"{tab.operation.label}: {len(items)} item(s)…",
            "Cancel",
            0,
            len(items),
            self,
        )
        progress.setWindowTitle("File Teleporter")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        progress.canceled.connect(self._worker.cancel)
        self._progress = progress

        self._refresh_all_tabs()
        self._thread.start()

    @Slot(int, int, object)
    def _on_progress(self, done: int, total: int, result: core.Result) -> None:
        if self._progress is not None:
            self._progress.setValue(done)
        self.show_status(
            f"{done}/{total}: {os.path.basename(result.source)} — {result.status.value}"
        )

    @Slot(object)
    def _on_operation_done(self, results: List[core.Result]) -> None:
        tab_id, mode = self._op_tab_id, self._op_mode
        self._record_results(tab_id, mode.value, results)

        if self._progress is not None:
            self._progress.close()
            self._progress = None
        self._thread = None
        self._refresh_all_tabs()

        try:
            core.prune_backups(str(self.paths.backups))
        except OSError:
            log.exception("Backup cleanup failed")

        counts = {s: 0 for s in core.Status}
        for result in results:
            counts[result.status] += 1
        summary = (
            f"{mode.label}: {counts[core.Status.SUCCESS]} done, "
            f"{counts[core.Status.SKIPPED]} skipped, "
            f"{counts[core.Status.REJECTED]} rejected, "
            f"{counts[core.Status.FAILED]} failed, "
            f"{counts[core.Status.CANCELLED]} cancelled"
        )
        if counts[core.Status.FAILED] or counts[core.Status.REJECTED]:
            self.show_status(summary, error=True)
            problems = [
                f"{r.source}: {r.message}"
                for r in results
                if r.status in (core.Status.FAILED, core.Status.REJECTED)
            ]
            QMessageBox.warning(
                self,
                f"{mode.label} - problems",
                "Some items were not processed:\n\n" + "\n".join(problems),
            )
        else:
            self.show_status(summary)

    @Slot()
    def _on_thread_finished(self) -> None:
        self._worker = None

    def _refresh_all_tabs(self) -> None:
        for tab in self.config.tabs:
            self._update_tab_path_ui(tab)

    def _record_results(
        self, tab_id: str, operation: str, results: Sequence[core.Result]
    ) -> None:
        for result in results:
            try:
                self.history.append(
                    {
                        "tab_id": tab_id,
                        "operation": operation,
                        "source": result.source,
                        "destination": result.target,
                        "status": result.status.value,
                        "result": result.message,
                        "backup": result.backup,
                    }
                )
            except OSError:
                log.exception("Could not write history entry")

    # ----- history and restore ---------------------------------------------

    def show_history(self, tab_id: str) -> None:
        tab = self.config.tab(tab_id)
        if tab is None:
            return
        dialog = HistoryDialog(tab.name, self.history.for_tab(tab_id), self)
        dialog.exec()
        if dialog.restore_requested:
            self._restore(tab_id, dialog.restore_requested)

    def _restore(self, tab_id: str, entry: dict) -> None:
        backup = str(entry["backup"])
        target = str(entry["destination"])
        answer = QMessageBox.question(
            self,
            "Restore item",
            f"Restore this item to:\n{target}\n\n"
            "Whatever is currently there will be moved into a new backup first.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = core.restore(backup, target, str(self.paths.backups))
        finally:
            QApplication.restoreOverrideCursor()
        self._record_results(tab_id, "restore", [result])
        self._refresh_all_tabs()
        if result.status == core.Status.SUCCESS:
            self.show_status(f"Restored {target}")
        else:
            QMessageBox.warning(self, "Restore failed", result.message)

    # ----- import / export -------------------------------------------------

    def export_config(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export Configuration",
            "file_teleporter_config.json",
            "JSON Files (*.json);;All Files (*)",
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as fh:
                json.dump(self.config.to_dict(), fh, indent=2)
            self.show_status(f"Exported configuration to {filename}")
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))

    def import_config(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Import Configuration", "", "JSON Files (*.json);;All Files (*)"
        )
        if not filename:
            return
        try:
            imported = load_import_file(filename)
        except ConfigError as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return

        if self._thread is not None:
            self.show_status("Wait for the current operation to finish.", error=True)
            return

        choice = ImportChoiceDialog(self, len(imported.tabs))
        choice.exec()
        clicked = choice.clickedButton()
        if clicked is choice.replace_btn:
            replace = True
        elif clicked is choice.merge_btn:
            replace = False
        else:
            return

        self.config = merge_imported(self.config, imported, replace=replace)
        self._migrate_legacy_history()
        if self._save_config():
            self._rebuild_tabs()
            self.show_status(f"Imported {len(imported.tabs)} tab(s)")

    def open_data_folder(self) -> None:
        self.paths.root.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.root)))

    # ----- misc ------------------------------------------------------------

    def show_status(self, message: str, error: bool = False) -> None:
        self.statusBar().showMessage(message, STATUS_TIMEOUT_MS)
        if error:
            log.warning(message)

    def show_about(self) -> None:
        QMessageBox.information(
            self,
            "About File Teleporter",
            "File Teleporter - send files and folders to predefined destinations.\n\n"
            "Operations: Copy or Move, each Replace or New only.\n"
            "Replaced items are backed up and can be restored from History.\n\n"
            f"Data folder: {self.paths.root}",
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._thread is not None:
            # Don't abandon a running operation: ask it to stop and close afterwards.
            if self._worker is not None:
                self._worker.cancel()
            self.show_status(
                "Stopping the current operation… close again when it finishes."
            )
            event.ignore()
            return
        event.accept()
