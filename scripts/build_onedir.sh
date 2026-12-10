#!/usr/bin/env sh
# Thin launcher: builds the OMNI desktop app (dist/omni/omni + tar.gz with install.sh). Logic lives in build_app.py.
# Linux needs a GUI backend for the app window (pywebview: GTK/WebKit2 or Qt); without one OMNI opens the browser.
set -eu
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"
exec uv run --frozen --python 3.12 python scripts/build_app.py "$@"
