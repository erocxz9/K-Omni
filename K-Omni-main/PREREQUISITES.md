# OMNI Prerequisites & Cross-Platform Installation Guide

OMNI is a **100% local, zero-paid-API** autonomous DevSecOps and AI engineering platform designed for **Windows 10/11** and **Linux/Kali**.

## 1. System & Hardware Prerequisites
- **OS:** Windows 10/11 (x64) or Linux (Kali / Debian / Ubuntu / Fedora / Arch / Alpine)
- **Python:** Python 3.12 (`cp312`, pinned in `.python-version` for 100% prebuilt wheels—no MSVC/C++ compiler required)
- **RAM / Disk:** 4.0 GB+ RAM (with 2 GB swap on VMs) and 15 GB+ free disk space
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
- **Standalone Python App:** `uv run --python 3.12 python omni_app.py`
- **Web Control Plane:** `http://127.0.0.1:8090`
