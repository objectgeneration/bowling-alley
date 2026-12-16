#!/usr/bin/env bash
# Start the server on http://localhost:${PORT:-8000}/, setting up the venv and the GUI build first if missing.
set -euo pipefail
cd "$(dirname "$0")"

supported() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; }

if ! { [ -x .venv/bin/uvicorn ] && supported .venv/bin/python; }; then
    for py in python3 python3.15 python3.14 python3.13 python3.12; do
        if command -v "$py" >/dev/null && supported "$py"; then break; fi
        py=
    done
    [ -n "$py" ] || { echo "Python 3.12+ is required" >&2; exit 1; }
    "$py" -m venv --clear .venv
    .venv/bin/pip install -r requirements.txt
fi

# Build the GUI when it is missing or older than its sources, so a pull is never served stale.
if [ ! -f gui/dist/index.html ] || [ -n "$(find gui/src gui/index.html gui/package.json gui/vite.config.ts -newer gui/dist/index.html -print -quit)" ]; then
    (cd gui && npm install && npm run build)
fi

echo "Open http://localhost:${PORT:-8000}/"
exec .venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --timeout-graceful-shutdown 3 "$@"
