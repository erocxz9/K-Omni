#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Starts OMNI from source through scripts/start.py, which creates the per-launch token and serves only the
# token-protected agent API (SEC-01). The legacy control plane is no longer started.
cd "$REPO_DIR"
exec uv run --python 3.12 python scripts/start.py "$@"
