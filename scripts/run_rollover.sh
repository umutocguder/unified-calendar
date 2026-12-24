#!/bin/bash
# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

set -euo pipefail

PROJECT_DIR="/Users/umut/Job/personal/unified-calendar"
cd "$PROJECT_DIR"
mkdir -p "$PROJECT_DIR/logs"

PYTHON_BIN=""
for candidate in \
    "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3" \
    "/opt/homebrew/bin/python3" \
    "/usr/local/bin/python3" \
    "$(command -v python3 || true)" \
    "/usr/bin/python3"; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
        if "$candidate" -c "import googleapiclient" >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Error: No python3 interpreter with googleapiclient installed was found." >&2
    exit 1
fi

# Wait briefly for Wi-Fi / network at boot or wake
for _ in 1 2 3 4 5 6; do
    if /usr/bin/curl -sI --max-time 3 https://www.googleapis.com >/dev/null 2>&1; then
        break
    fi
    sleep 5
done

exec "$PYTHON_BIN" "$PROJECT_DIR/scripts/rollover_calendar.py" "$@"
