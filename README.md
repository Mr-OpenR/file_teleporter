# File Teleporter

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![PySide6](https://img.shields.io/badge/GUI-PySide6-green.svg)](https://pypi.org/project/PySide6/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](https://github.com/khrehankashmiri/file_teleporter)

**File Teleporter** is a desktop app for sending files and folders to predefined destinations. Each tab is a destination with its own folder and operation. Drag items onto a tab, or use the choose buttons, and they are copied or moved according to that tab's settings.

## Features

- **Drag and drop, or pick files** from the tab itself, so the app works without a mouse drag.
- **Four operations per tab**
  - *Copy & Replace*: copy, replacing existing items. Old versions are backed up.
  - *Copy New Only*: copy only items that don't already exist at the destination.
  - *Move & Replace*: move, replacing existing items. Old versions are backed up.
  - *Move New Only*: move only items that don't already exist.
- **Preview before anything is overwritten or deleted.** A confirmation dialog lists each planned action, with the size and modified date of the existing and incoming versions.
- **Keep both** as an alternative to replacing: the new copy is saved as `name (2).ext`.
- **Safe by design**
  - Copies are staged and then swapped into place, so a failed copy never leaves a half-written item.
  - Dropping an item that is already in the destination is a no-op, never a delete.
  - A folder can't be dropped into itself.
  - Symlinks are copied as links, and moving one removes only the link.
- **Undo**: every replaced item is backed up. The History window can restore any backed-up item.
- **Responsive**: copies run on a background thread with a progress dialog and a Cancel button.
- **History**: a per-tab log of every operation, with status and reason.
- **Import and export** of tab configurations.
- **Logging**: errors go to a rotating log file in the data folder.

## Quick start

No Python knowledge needed.

**macOS**
1. Either download and extract `FileTeleporter-darwin-*.tar.gz` from the [latest release](https://github.com/khrehankashmiri/file_teleporter/releases) and open the `FileTeleporter` program inside the folder (no Python needed), or clone this repository.
2. In a cloned repository, double-click **`FileTeleporter.command`**. If macOS blocks it, right-click the file and choose *Open*.

**Windows**
1. Download and unzip `FileTeleporter-windows-*.zip` from the [latest release](https://github.com/khrehankashmiri/file_teleporter/releases), or clone this repository.
2. Double-click **`FileTeleporter.bat`**.

**Linux**
1. Either download and extract `FileTeleporter-linux-*.tar.gz` from the [latest release](https://github.com/khrehankashmiri/file_teleporter/releases) and open the `FileTeleporter` program inside the folder (no Python needed), or clone this repository.
2. In a cloned repository, double-click **`FileTeleporter.sh`** and choose *Run*. Or run `./FileTeleporter.sh` in a terminal. A ZIP download from GitHub loses the executable bit, so run `sh FileTeleporter.sh` instead.

The launchers start the app in this order, using the first option that is available:

1. A standalone `FileTeleporter/` folder next to the launcher. No Python and no internet needed.
2. A private `.venv` folder from an earlier run. No internet needed.
3. A `wheels/` folder next to the launcher. The launcher installs PySide6 from it with no internet access. Create this folder once on a machine with internet by running `python packaging/vendor_wheels.py` on the same operating system.
4. Otherwise, the launcher downloads PySide6 on the first run, which needs internet once.

Want an icon on your desktop? Run `FileTeleporter.bat --create-shortcut` (Windows) or `./FileTeleporter.sh --create-shortcut` (Linux).

### Fully portable build (no Python needed)

Each release also includes a standalone archive, `FileTeleporter-<os>-<arch>`, with the app bundled. Unzip it anywhere, including a USB drive, and run the `FileTeleporter` program inside. It needs neither Python nor internet access. Put the extracted `FileTeleporter` folder next to `FileTeleporter.sh` or `FileTeleporter.bat` and the launchers will use it automatically.

### Where your data lives

Everything is kept in a `data/` folder beside the launchers or the program, so the whole folder is portable:

- `data/config.json`: tabs and settings
- `data/history.jsonl`: operation history
- `data/backups/`: replaced items, restorable from History
- `data/logs/file_teleporter.log`: application log

Copy the folder to another computer and your tabs come with it. The `.venv` folder is rebuilt automatically if it doesn't work on the new machine.

To keep data elsewhere, set the `FILE_TELEPORTER_HOME` environment variable before launching.

## Install from source (developers)

Requires Python 3.9 or newer.

```bash
git clone https://github.com/khrehankashmiri/file_teleporter.git
cd file_teleporter
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m file_teleporter        # or: file-teleporter
```

## Usage

1. Click **Set Destination Folder** on a tab.
2. Choose an operation with the radio buttons.
3. Drag files or folders onto the drop zone, or click **Choose Files…** / **Choose Folder…**.
4. Confirm the plan if the dialog asks. Overwrites and moves always ask first.
5. Watch the status bar. Failures and rejected items are listed at the end.

### Restoring a replaced item

Open **History** on a tab, select an entry marked *success* with a backed-up item, and click **Restore selected**. The item currently at that location is itself backed up first, so a restore can be reversed too.

### Keyboard and screen readers

All actions are reachable from the keyboard. The drop zone has an accessible name and description, and the choose buttons provide a file-picker alternative to drag and drop.

## Where data is stored

Portable launchers and standalone builds keep data in `data/` beside the app (see Quick start). Running from source uses the per-user location below, unless `FILE_TELEPORTER_HOME` is set.

| Platform | Default data folder (source runs) |
| --- | --- |
| Windows | `%APPDATA%\FileTeleporter` |
| macOS | `~/Library/Application Support/FileTeleporter` |
| Linux | `$XDG_CONFIG_HOME/file_teleporter` (default `~/.config/file_teleporter`) |

Inside the data folder:

- `config.json`: written atomically. If it can't be read it is moved aside as `config.json.corrupt-<time>` and defaults are used, so your old file is never silently overwritten.
- `history.jsonl`: operation history, one JSON object per line.
- `backups/`: replaced items, grouped by operation. The newest 20 batches are kept.
- `logs/file_teleporter.log`: application log.

Versions before 0.2 stored `config.json` in the directory the app was started from. If the data folder has no config yet, 0.2 copies that file automatically and leaves the original untouched.

## Configuration format

```json
{
  "tabs": [
    {
      "id": "3f1c2a2e-0b7a-4c1e-9c7e-6f1d2a9b8c10",
      "name": "Documents",
      "path": "/path/to/destination",
      "operation": "copy_replace"
    }
  ]
}
```

`operation` is one of `copy_replace`, `copy_new`, `move_replace`, or `move_new`. Unknown values fall back to `copy_replace`, and the legacy values `copy` and `move` are accepted.

## Development

```bash
pip install -e ".[dev]"
pytest                      # tests; the Qt tests use the offscreen platform
black file_teleporter tests packaging
isort --profile black file_teleporter tests packaging
flake8 file_teleporter tests packaging
mypy file_teleporter
```

Build the portable bundle for your OS:

```bash
python packaging/build.py   # writes dist/FileTeleporter/ and an archive in dist/
```

The build leaves out Qt modules and plugins the app does not use, and on Linux it removes native libraries nothing references. It then starts the bundle to confirm it works. On Linux, install `libxcb-cursor0` (Debian and Ubuntu package name) before building so the bundle includes it.

To create the `wheels/` folder for offline source installs, run `python packaging/vendor_wheels.py` once on a machine with internet access.

The file operations live in `file_teleporter/core.py` and have no Qt dependency, so they are covered by fast unit tests. See [CONTRIBUTING.md](CONTRIBUTING.md) for the architecture overview.

## Platform support

Tested in CI on Ubuntu, Windows, and macOS across Python 3.9 to 3.13. Standalone bundles are built for all three systems on each release. CI checks the launcher scripts for syntax and line endings. The Linux launcher is also exercised end to end; the Windows launcher should be tried on a real Windows machine before a release.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## License

MIT. See [LICENSE](LICENSE).

## Bug reports and feature requests

Open an issue on [GitHub Issues](https://github.com/khrehankashmiri/file_teleporter/issues) and include your operating system, Python version, the steps to reproduce, and what you expected to happen.
