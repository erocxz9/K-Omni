# OMNI Prerequisites & Installation Guide

OMNI runs fully locally (no paid APIs) on **Windows 10/11** and **Linux/Kali**. See `README.md` for what it currently does.

## 1. System & Hardware Prerequisites
- **OS:** Windows 10/11 (x64) or Linux (Kali / Debian / Ubuntu / Fedora / Arch / Alpine)
- **Python:** Python 3.12 (`requires-python >= 3.11` in `pyproject.toml`; CI uses 3.12 so prebuilt wheels are used and no C++ compiler is needed)
- **RAM / Disk:** about 4 GB RAM or more (a 2B model fits; larger models need more) and 15 GB+ free disk space
- **Local LLM:** [Ollama](https://ollama.com) running on `http://127.0.0.1:11434` (`ollama pull qwen3.5:2b`)
- **Container Engine:** Docker Engine (`docker.io` on Linux) or Docker Desktop (Windows)

## 2. Automated Installation
- **Windows (PowerShell):**
  ```powershell
  Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force
  .\scripts\install.ps1
  ```
- **Linux / Kali (`bash` / `zsh`):**
  ```bash
  chmod +x scripts/install.sh && ./scripts/install.sh
  ```
- **Manual `pip` Fallback:**
  ```bash
  python -m venv .venv && pip install --upgrade pip && pip install -r requirements.txt
  ```

## 3. Launching OMNI
- **Linux/Kali:** `./scripts/launch_gui.sh`
- **Windows:** `.\scripts\launch_gui.ps1`
- **Standalone Python App:** `uv run --python 3.12 python omni_app.py` (opens a pywebview window, or your browser)
- **Web UI address:** `http://127.0.0.1:8090`
