"""Build a standalone, portable folder for the current OS.

The result runs without any Python installed. Settings and logs are written to a
``data`` folder beside the executable, so the folder can be copied anywhere.

Usage (from the repository root)::

    python packaging/build.py

Output:

* ``dist/FileTeleporter/``: the application folder
* ``dist/FileTeleporter-<os>-<arch>.zip`` on Windows,
  ``dist/FileTeleporter-<os>-<arch>.tar.gz`` on Linux and macOS
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "FileTeleporter"


def run_pyinstaller() -> Path:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--paths",
        str(ROOT),
        "--collect-submodules",
        "file_teleporter",
        str(ROOT / "packaging" / "launch.py"),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    return ROOT / "dist" / APP_NAME


def add_docs(app_dir: Path) -> None:
    for name in ("README.md", "LICENSE", "CHANGELOG.md"):
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, app_dir / name)
    (app_dir / "data").mkdir(exist_ok=True)


def archive(app_dir: Path) -> Path:
    system = platform.system().lower()
    arch = platform.machine().lower() or "unknown"
    base = ROOT / "dist" / f"{APP_NAME}-{system}-{arch}"
    if system == "windows":
        result = shutil.make_archive(
            str(base), "zip", root_dir=app_dir.parent, base_dir=app_dir.name
        )
    else:
        # tar keeps the executable bit, which zip archives do not on Linux and macOS.
        result = shutil.make_archive(
            str(base), "gztar", root_dir=app_dir.parent, base_dir=app_dir.name
        )
    return Path(result)


def main() -> int:
    app_dir = run_pyinstaller()
    add_docs(app_dir)
    print(f"Application folder: {app_dir}")
    print(f"Archive: {archive(app_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
