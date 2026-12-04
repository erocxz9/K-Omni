#!/bin/sh
# Thin launcher: runs the shared Python logic with uv-managed Python 3.12. Usage: ./scripts/start.sh [args]
set -e
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
if ! command -v uv >/dev/null 2>&1; then
  echo "[ERR] uv is required: https://docs.astral.sh/uv/getting-started/installation/"
  exit 1
fi
exec uv run --project "$root" --frozen --python 3.12 python "$here/start.py" "$@"