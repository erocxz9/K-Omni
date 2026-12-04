#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update && sudo apt-get install -y python3 python3-venv curl git
elif command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y python3 curl git
elif command -v pacman >/dev/null 2>&1; then
  sudo pacman -Sy --noconfirm python curl git
elif command -v zypper >/dev/null 2>&1; then
  sudo zypper install -y python3 curl git
elif command -v apk >/dev/null 2>&1; then
  sudo apk add --no-cache python3 curl git bash
fi

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

cd "$REPO_DIR"
uv sync
mkdir -p "$HOME/.local/share/applications"
cp -f scripts/omni-gui.desktop "$HOME/.local/share/applications/omni-gui.desktop" 2>/dev/null || true
echo "OMNI installed cleanly in $REPO_DIR"
