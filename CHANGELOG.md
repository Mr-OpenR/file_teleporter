# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - 2026-12-15

### Fixed
- Dropping two items that would both be saved as `name (2)` no longer fails the second item silently. The clashing item is rejected with a clear reason.
- Same-volume moves are a rename instead of copy-then-delete, so moving a large folder on one disk no longer writes it twice.
- Read-only files can be replaced, moved and restored on Windows.
- Restoring an item no longer reports failure when only the leftover backup copy cannot be deleted.
- The macOS standalone bundle keeps its Cocoa platform plugin.
- The bundle smoke test uses the real window-system plugin on Windows and macOS, and checks the plugin is present.

### Added
- `FileTeleporter.command`, a double-click launcher for macOS.
- The release workflow builds the standalone bundle on macOS as well.
- `THIRD_PARTY_NOTICES.md`, shipped in the bundle (PySide6 and Qt, LGPL-3.0).

### Changed
- `LICENSE` adds `Copyright (c) 2026 Mr-OpenR` below the original copyright line.

### Changed
- The app depends on `PySide6-Essentials`. The Linux bundle is about 30% smaller, and the build removes Qt plugins and native libraries the app never loads.
- Launchers start from a bundled standalone app, then an existing `.venv`, then a `wheels/` folder with no internet access, and only then download PySide6.

### Fixed
- The Linux standalone bundle now includes `libxcb-cursor`, so the X11 (xcb) platform plugin loads without a system install.

### Added
- `packaging/vendor_wheels.py` downloads wheels for fully offline installs.
- The standalone build starts the bundle as a smoke test before archiving it.

### Added
- Initial project setup with professional open-source structure
- Comprehensive README with badges and documentation
- Contributing guidelines (CONTRIBUTING.md)
- GitHub Actions CI/CD workflow
- Pre-commit hooks configuration
- EditorConfig for consistent formatting
- Requirements.txt for easy dependency installation

### Changed
- Renamed configuration files to standard names (.gitignore, pyproject.toml)
- Updated author email in pyproject.toml
- Rebranded project from "File Router" to "File Teleporter"
- Updated all documentation and code references to new name
- Updated repository URLs to file_teleporter

## [0.2.0] - 2026-12-10

This release fixes data-loss bugs in drop handling and reworks the code for safety, testability and maintenance.

### Fixed
- Dropping a folder that is already in the destination no longer deletes it (Copy & Replace and Move & Replace). The item is now skipped.
- Replacing an item no longer deletes the old copy before the new one is complete. The new copy is staged, then swapped in, and the old item is kept as a backup.
- A failed copy no longer leaves a partial item in the destination.
- A folder can no longer be dropped into itself.
- An unreadable `config.json` is moved aside as `config.json.corrupt-<time>` instead of being silently overwritten on the next save.
- Importing the same configuration twice no longer creates tabs that share an ID.
- Malformed entries in imported or stored configurations are skipped, instead of crashing the import.
- Symlinks are copied as links and never followed. Moving a symlink removes only the link.
- Duplicate names within a single drop are reported instead of silently overwriting each other.
- Config location no longer depends on the working directory.

### Added
- Confirmation dialog before any overwrite or move, listing every planned action, with the size and modified date of existing and incoming items.
- *Keep both* option: saves the new copy as `name (2).ext`.
- Backups of replaced items, with **Restore** in the History window.
- Background copying with a progress dialog and Cancel.
- Choose Files and Choose Folder buttons on each tab (keyboard and assistive-technology friendly).
- Separate history log (`history.jsonl`) with per-tab limits and automatic compaction.
- Rotating application log in the data folder.
- Automatic migration of a `config.json` from the previous location.
- Test suite (`pytest`) covering core operations, configuration and history, plus Qt smoke tests.
- CI for linting, type checking and tests on Ubuntu, Windows and macOS across Python 3.9 to 3.13, and a release workflow that builds `FileTeleporter.exe` on version tags.

### Added (portable and one-click)
- `FileTeleporter.bat` (Windows) and `FileTeleporter.sh` (Linux): double-click to run. They set up their own environment on first run.
- `--create-shortcut` on both launchers creates a desktop shortcut (and an application-menu entry on Linux).
- Standalone builds for Windows and Linux (`packaging/build.py`), with data kept in `data/` beside the app.
- Portable data folder: `data/` beside the launchers or the app, so the whole folder can be moved.
- Uncaught errors are logged and shown in a dialog, so windowed builds never fail silently.

### Changed
- Package layout: the application is now the `file_teleporter` package, run with `file-teleporter` or `python -m file_teleporter`. `file_teleporter.py` and `file_teleporter_improved.py` were removed.
- Minimum Python version is 3.9.
- Per-platform stylesheets are generated from one builder.
- Configuration is saved atomically.
- Each tab's destination is shown as a tooltip on the tab.
- Replaced `setup_windows.bat`, `install_windows.bat`, `run_file_teleporter.bat`, `build_exe.bat` and `build_exe_advanced.bat` with `FileTeleporter.bat`, `FileTeleporter.sh` and `packaging/build.py`.

### Removed
- Tracked `config.json`, `INFO` and `info.txt` from the repository.
- Placeholder screenshot in the README.

## [0.1.0] - 2024-01-15

### Added
- Initial release of File Teleporter
- Drag and drop file teleporting interface
- Multiple operation modes (Copy/Move, Replace/New Only)
- Configurable tabs for different destinations
- Per-tab history tracking with timestamps
- Import/Export configuration functionality
- Platform-specific UI styling (Windows, macOS, Linux)
- Persistent configuration storage
- Status bar with real-time feedback
- Confirmation dialogs for destructive actions

### Features
- **Core Functionality**
  - Drag & drop interface for files and folders
  - 4 operation modes per tab
  - Unlimited tab creation
  - History viewer with detailed operation logs
  - Configuration persistence

- **User Interface**
  - Platform-native styling
  - Visual feedback for drag operations
  - Resizable history dialog
  - Intuitive tab management
  - Toolbar with quick actions

- **Configuration**
  - JSON-based configuration
  - Import/Export settings
  - Tab reordering support
  - Operation mode per tab

### Technical
- Built with PySide6 (Qt for Python)
- Python 3.8+ support
- Cross-platform compatibility
- MIT License

---

## Release Notes

### Version 0.1.0
This is the initial release of File Teleporter, a professional desktop application for organizing and teleporting files. The application provides an intuitive drag-and-drop interface with configurable tabs, multiple operation modes, and comprehensive history tracking.

**Key Features:**
- Drag & drop file teleporting
- Multiple operation modes
- Tab-based organization
- History tracking
- Cross-platform support

**Supported Platforms:**
- Windows 10/11
- macOS 12+
- Linux (Ubuntu 20.04+, Fedora, Debian)

---

[Unreleased]: https://github.com/khrehankashmiri/file_teleporter/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/khrehankashmiri/file_teleporter/releases/tag/v0.1.0
