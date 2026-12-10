"""Download the wheels the app needs into ``wheels/`` for offline installs.

Run this once on a machine with internet access, on the same operating system
and architecture as the computers that will run the app. Copy the whole folder
next to ``FileTeleporter.sh`` or ``FileTeleporter.bat``. The launchers then
install from it with ``pip --no-index`` and never contact the internet.

Usage (from the repository root)::

    python packaging/vendor_wheels.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "requirements.txt"
WHEELS = ROOT / "wheels"


def main() -> int:
    WHEELS.mkdir(exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "--only-binary=:all:",
        "--dest",
        str(WHEELS),
        "-r",
        str(REQUIREMENTS),
    ]
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(
            "Downloading wheels failed. Check your internet connection.",
            file=sys.stderr,
        )
        return result.returncode
    count = len(list(WHEELS.glob("*.whl")))
    print(f"{count} wheel(s) saved to {WHEELS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
