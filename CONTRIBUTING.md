# Contributing to File Teleporter

Thank you for your interest in contributing to File Teleporter! This document provides guidelines and instructions for contributing.

## How to Contribute

### Reporting Bugs

If you find a bug, please open an issue on GitHub with:

* **Clear title** describing the issue
* **Operating system** and version (Windows 11, macOS 14, Ubuntu 22.04, etc.)
* **Python version** (`python --version`)
* **Steps to reproduce** the bug
* **Expected behavior** vs. **actual behavior**
* **Screenshots** if applicable
* **Error messages** from console or dialogs

### Suggesting Features

Feature requests are welcome! Please open an issue with:

* **Clear description** of the feature
* **Use case** – why would this be useful?
* **Proposed implementation** (if you have ideas)
* **Mockups or examples** (optional but helpful)

### Code Contributions

#### Getting Started

1. **Fork the repository** on GitHub

2. **Clone your fork** locally:

```bash
git clone https://github.com/YOUR_USERNAME/file_teleporter.git
cd file_teleporter
```

3. **Create a virtual environment**:

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# or
.venv\Scripts\activate     # Windows
```

4. **Install dependencies**:

```bash
pip install -r requirements.txt
```

#### Making Changes

1. **Create a feature branch**:

```bash
git checkout -b feature/your-feature-name
```

2. **Make your changes** following the code style guidelines below

3. **Test your changes** thoroughly on your platform

4. **Commit your changes**:

```bash
git add .
git commit -m "Add feature: brief description"
```

5. **Push to your fork**:

```bash
git push origin feature/your-feature-name
```

6. **Open a Pull Request** on GitHub

#### Pull Request Guidelines

* **One feature per PR** – keep changes focused
* **Clear description** of what the PR does
* **Reference related issues** (e.g., "Fixes #123")
* **Test on your platform** before submitting
* **Update documentation** if needed (README, comments, etc.)
* **Follow code style** guidelines below

## Code Style Guidelines

### Python Style

* Follow **PEP 8** style guide
* Use **4 spaces** for indentation (no tabs)
* Maximum line length: **88 characters** (Black formatter standard)
* Use **descriptive variable names**
* Add **docstrings** for classes and non-trivial functions

### Code Organization

* Keep functions **focused and small**
* Use **type hints** where appropriate
* Add **comments** for complex logic
* Group related functionality together
* Maintain **consistent naming conventions**

### Qt/PySide6 Conventions

* Use **snake_case** for method names
* Use **CamelCase** for class names
* Connect signals properly and avoid memory leaks
* Use layouts instead of absolute positioning
* Follow platform-specific design guidelines

### Example Code Style

```python
def destination_for(source: str, dest_root: str) -> str:
    """Return where ``source`` lands when dropped onto ``dest_root``.

    Args:
        source: Path to the dropped file or folder.
        dest_root: The tab's destination folder.

    Returns:
        The full target path. The name is kept, so duplicates are a planning
        concern (see ``core.plan``), not a path-building one.
    """
    name = os.path.basename(os.path.abspath(source).rstrip(os.sep))
    return os.path.join(dest_root, name)
```

## Testing

Run the full check suite before opening a PR. CI runs the same commands.

```bash
pip install -e ".[dev]"
black --check file_teleporter tests
isort --check-only --profile black file_teleporter tests
flake8 file_teleporter tests
mypy file_teleporter
pytest
```

The tests are in `tests/`:

* `test_core.py`: planning and execution of copy, move, replace, keep-both, restore, cancel and symlink behaviour. Run against real temporary directories.
* `test_config.py`: loading, validation, corrupt-file recovery, atomic saves, import and merge.
* `test_history.py`: the JSON Lines history store.
* `test_ui.py`: Qt smoke tests on the offscreen platform.

When you fix a bug, add a test that fails without the fix.

### Manual Testing

Before submitting a PR, also check by hand:

* Each operation mode, including replace, keep-both and cancel
* Tab management (add, rename, delete)
* Import and export
* History and restore
* Behaviour with a missing or unreadable destination folder

### Platform Testing

If possible, test on:

* **Windows 10/11**
* **macOS** (Intel and/or Apple Silicon)
* **Linux** (Ubuntu, Fedora, or similar)

If you can only test on one platform, mention this in your PR.

## Architecture

```
file_teleporter/
  core.py      File operations (plan, execute, restore, prune). No Qt.
  config.py    Config model, validation, atomic save, import/merge, data folder. No Qt.
  history.py   Operation history as JSON Lines. No Qt.
  theme.py     Palettes and the stylesheet builder. No behaviour.
  worker.py    QObject that runs a plan on a QThread, with progress and cancel.
  ui.py        Main window and dialogs. Owns all widgets.
  app.py       Entry point: logging, Qt application, legacy config migration.
```

Rules that keep the code easy to change:

* **Logic stays out of widgets.** Anything that decides what happens to a file belongs in `core.py`, where it can be tested without a display.
* **Plan, then execute.** `core.plan` never touches disk. Confirmation is based on the plan, so what the user sees is what runs.
* **Nothing overwrites without a backup.** Replacements move the old item into `backups/` first.
* **Never follow symlinks implicitly.** Use `os.path.lexists`, `os.path.islink`, and `follow_symlinks=False` where a link might be involved.
* **Background work reports through signals.** Workers never touch widgets directly. Keep a reference to a worker until its thread has finished.

## Packaging and launchers

* `FileTeleporter.bat` (Windows, CRLF) and `FileTeleporter.sh` (Linux, LF) create a private `.venv`, install `requirements.txt`, and start the app with `FILE_TELEPORTER_HOME` pointing at `data/`. Keep their logic identical in spirit: a `.venv` that fails `import PySide6.QtWidgets` is rebuilt, so a moved folder recovers on its own.
* `packaging/build.py` builds a standalone folder with PyInstaller (`--onedir`). It excludes unused Qt modules, prunes unused Qt plugins and platform backends, removes native libraries nothing references (Linux), strips symbols and optimises bytecode. It then runs the bundle as a smoke test. Standalone builds keep `data/` beside the executable when that folder is writable.
* The app depends on `PySide6-Essentials`, which omits the Qt modules the app does not use. Don't add the full `PySide6` package unless a feature needs it.
* `packaging/vendor_wheels.py` downloads the wheels in `requirements.txt` into `wheels/` so the launchers can install offline. Run it on the target OS and architecture.
* `packaging/launch.py` is the PyInstaller entry point. Use it rather than `file_teleporter/__main__.py`, because PyInstaller can't import relative modules from a script.
* The release workflow builds the Windows and Linux bundles on version tags.

## Documentation

### Code Comments

* Add comments for **non-obvious logic**
* Explain **why**, not just **what**
* Keep comments **up to date** with code changes

### README Updates

If your changes affect:

* **Installation** process
* **Usage** instructions
* **Features** or capabilities
* **Configuration** format

Please update the README.md accordingly, and add an entry under *Unreleased* in CHANGELOG.md.

## Commit Message Guidelines

Use clear, descriptive commit messages:

### Format

```
<type>: <short summary>

<optional detailed description>

<optional footer>
```

### Types

* `feat:` – New feature
* `fix:` – Bug fix
* `docs:` – Documentation changes
* `style:` – Code style/formatting (no logic change)
* `refactor:` – Code restructuring (no behavior change)
* `test:` – Adding or updating tests
* `chore:` – Maintenance tasks

### Examples

```
feat: Add file filtering by extension

Users can now filter which files are routed based on file extensions.
Adds include/exclude patterns to each tab.

Closes #42
```

```
fix: Prevent crash when dropping invalid paths

Added validation before processing dropped URLs to handle edge cases
where the path doesn't exist or isn't accessible.

Fixes #56
```

## Questions?

If you have questions about contributing:

* Open a **Discussion** on GitHub
* Check existing **Issues** and **Pull Requests**
* Review the **README**, this guide, and the code comments

Thank you for contributing to File Teleporter! 🎉
