#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="http://127.0.0.1:8090"

if ! python3 -c "import socket; s=socket.socket(); exit(0 if s.connect_ex(('127.0.0.1', 8090))==0 else 1)" 2>/dev/null; then
  cd "$REPO_DIR"
  nohup uv run uvicorn dashboard.app:app --host 127.0.0.1 --port 8090 >/tmp/omni-gui.log 2>&1 &
  sleep 2
fi

if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 || true
fi
echo "OMNI Control Plane available at $URL"
