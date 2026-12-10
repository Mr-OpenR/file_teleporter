#!/bin/sh
# File Teleporter - one-click launcher for Linux.
#
#   Run:              double-click this file (or: ./FileTeleporter.sh)
#   Desktop shortcut: ./FileTeleporter.sh --create-shortcut
#
# First run creates a private virtual environment in .venv/ and installs
# PySide6 into it (needs internet once). Settings, history, backups and logs are
# kept in data/ next to this script, so the whole folder is portable.
set -eu

ROOT=$(cd "$(dirname "$0")" && pwd)
VENV="$ROOT/.venv"
export FILE_TELEPORTER_HOME="$ROOT/data"
cd "$ROOT"

show_error() {
    echo "File Teleporter: $1" >&2
    if command -v zenity >/dev/null 2>&1; then
        zenity --error --title="File Teleporter" --text="$1" 2>/dev/null || true
    elif command -v kdialog >/dev/null 2>&1; then
        kdialog --error "$1" 2>/dev/null || true
    fi
    if [ -t 0 ]; then
        printf 'Press Enter to close... '
        read -r _ || true
    fi
    exit 1
}

find_python() {
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
            command -v "$candidate"
            return 0
        fi
    done
    return 1
}

create_shortcut() {
    apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$apps"
    entry="$apps/file-teleporter.desktop"
    cat > "$entry" <<DESKTOP
[Desktop Entry]
Type=Application
Name=File Teleporter
Comment=Send files and folders to predefined destinations
Exec="$ROOT/FileTeleporter.sh"
Path=$ROOT
Terminal=false
Categories=Utility;FileTools;
DESKTOP
    chmod +x "$entry"
    desktop_dir=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
    if [ -d "$desktop_dir" ]; then
        cp "$entry" "$desktop_dir/file-teleporter.desktop"
        chmod +x "$desktop_dir/file-teleporter.desktop"
        echo "Shortcut created on your desktop and in the application menu."
    else
        echo "Application menu entry created. No Desktop folder was found."
    fi
    exit 0
}

venv_ready() {
    [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c 'import PySide6.QtWidgets' >/dev/null 2>&1
}

if [ "${1:-}" = "--create-shortcut" ]; then
    create_shortcut
fi

if ! venv_ready; then
    PY=$(find_python) || show_error "Python 3.9 or newer was not found. Install it, and on Debian or Ubuntu also run: sudo apt install python3-venv"
    echo "Setting up File Teleporter (first run, needs internet)..."
    rm -rf "$VENV"
    "$PY" -m venv "$VENV" || show_error "Could not create a virtual environment. On Debian or Ubuntu run: sudo apt install python3-venv"
    "$VENV/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
    "$VENV/bin/python" -m pip install --quiet -r "$ROOT/requirements.txt" ||
        show_error "Installing PySide6 failed. Check your internet connection and run this again."
fi

exec "$VENV/bin/python" -m file_teleporter "$@"
