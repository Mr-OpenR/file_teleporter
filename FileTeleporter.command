#!/bin/sh
# File Teleporter - double-click launcher for macOS.
#
# Opens in Terminal and starts the same launcher as Linux (FileTeleporter.sh).
# If macOS blocks the file the first time, right-click it and choose Open.
cd "$(dirname "$0")" && exec ./FileTeleporter.sh "$@"
