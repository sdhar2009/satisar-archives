#!/usr/bin/env bash
# Local development launcher for the Satisar Archives Flask app.
# Runs the Flask development server with debug OFF unless FLASK_DEBUG=1.
# For production, do NOT use this script — serve the WSGI object instead:
#   waitress-serve --listen=127.0.0.1:5000 app:app   # or: gunicorn app:app
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORTABLE="${PORTABLE_PYTHON:-$TEMP/portable-python/python.exe}"
if [ -x "$PORTABLE" ]; then
  PY="$PORTABLE"
else
  PY="${PYTHON:-python3}"
fi
export PYTHONPATH="$SCRIPT_DIR/.deps${PYTHONPATH:+:$PYTHONPATH}"
exec "$PY" "$SCRIPT_DIR/app.py"
