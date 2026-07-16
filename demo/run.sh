#!/usr/bin/env bash
# Thin wrapper — the demo lives in demo/run.py (portable: Linux/macOS/Windows).
exec "${PYTHON:-python3}" "$(dirname "$0")/run.py" "$@"
