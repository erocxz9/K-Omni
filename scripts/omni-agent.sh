#!/usr/bin/env bash
# OMNI agent launcher (Linux/Kali). Needs only Python 3.11+ and Ollama; no pip install.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec python3 -m agent.cli "$@"
