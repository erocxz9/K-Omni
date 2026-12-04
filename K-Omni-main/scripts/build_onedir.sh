#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

uv run --with pyinstaller pyinstaller \
  --noconfirm --clean --onedir \
  --name omni \
  --add-data "core/gateway/litellm_config.yaml:core/gateway" \
  --add-data "skills:skills" \
  omni_app.py

mkdir -p dist
tar -czf dist/omni-linux-x64.tar.gz -C dist omni
echo "Built dist/omni-linux-x64.tar.gz"
