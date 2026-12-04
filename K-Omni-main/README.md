# OMNI (`K-Omni`)

**100% Local, Zero-Subscription, Cross-Platform (Windows 10/11 & Linux/Kali) Autonomous AI & DevSecOps Engineering Platform.**

OMNI combines a local LLM gateway (Ollama / Hugging Face / OpenAI-compatible endpoints), a human-in-the-loop **Plan → Approve → Stream** LangGraph orchestrator, sandboxed MCP tool servers, live system telemetry, and automated DPO trace distillation—all inside a single lightweight dark control plane on **`http://127.0.0.1:8090`**.

---

## Key Features
- **Zero Cloud Cost & Offline-First:** Runs locally against Ollama (`http://127.0.0.1:11434`) with flexible **Qwen 3.5** model selection (`qwen3.5:2b`, `qwen3.5:4b`, `qwen3.5:9b`, or any custom endpoint via `OMNI_MODEL`).
- **Plan → Approve → Execute + Live SSE:** Generates a structured 3–5 step execution plan (`POST /api/plan` in `AWAITING_APPROVAL`), gates execution behind explicit operator approval (`POST /api/approve/{task_id}`), and streams per-node progress over Server-Sent Events (`GET /api/stream/{task_id}`).
- **Self-Healing Container Builds:** Automatically builds and smoke-tests generated `Dockerfile`s inside memory-capped (`2.5 GB`) containers with dangling-image pruning and CI workflow generation (`.github/workflows/omni-build.yml` or `.gitlab-ci.yml`).
- **Sandboxed MCP Servers:**
  - `mcp_servers/filesystem/server.py` — Workspace-jailed file I/O (`workspace/`).
  - `mcp_servers/kali_shell/server.py` — Argument-list command runner (`shell=False`) and Docker verifier.
  - `mcp_servers/git_ops/server.py` — Branch creation, CI pipeline generation, and commits.
  - `mcp_servers/desktop_ops/server.py` — Cross-platform CPU/RAM/disk/port diagnostics and approval-gated desktop actions.
- **Automated RACD & RLHF Export:** Distills passing vs. failing self-healing runs into `(prompt, chosen, rejected)` DPO preference pairs (`POST /api/distill`) ready for remote GPU LoRA fine-tuning, governed by a SQLite rolling canary rollback gate.
- **Standalone `--onedir` App:** Packages into a single self-contained folder (`dist/omni/omni` on Linux, `dist\omni\omni.exe` on Windows) with zero runtime extraction overhead.

---

## Quick Start

### 1. Prerequisites
See [`PREREQUISITES.md`](PREREQUISITES.md) for full details:
- **Python 3.12+** and [`uv`](https://astral.sh)
- **Ollama** running locally on `http://127.0.0.1:11434` (`ollama pull qwen3.5:2b`)
- **Docker** (optional, required for live container builds)

### 2. Install & Run from Source

**Linux / Kali:**
```bash
git clone https://github.com
cd K-Omni
uv sync --python 3.12
./scripts/launch_gui.sh
```

**Windows 10/11 (PowerShell):**
```powershell
git clone https://github.com
cd K-Omni
uv sync --python 3.12
.\scripts\launch_gui.ps1
```

Open **`http://127.0.0.1:8090`** in your browser.

---

## Building the Standalone `--onedir` Binary (`omni` / `omni.exe`)

- **Linux / Kali:**
  ```bash
  ./scripts/build_onedir.sh
  # Output: dist/omni/omni and dist/omni-linux-x64.tar.gz
  ```
- **Windows 10/11 (PowerShell):**
  ```powershell
  .\scripts\build_onedir.ps1
  # Output: dist\omni\omni.exe and dist\omni-windows-x64.zip
  ```

---

## Control Plane API Endpoints (`127.0.0.1:8090`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Single-file Codex-style dark interactive GUI |
| `POST` | `/api/plan` | Generate a 3–5 step JSON plan (`AWAITING_APPROVAL`) |
| `POST` | `/api/approve/{task_id}` | Approve or reject a pending plan and start background execution |
| `GET` | `/api/stream/{task_id}` | Stream live SSE events (`plan_ready`, `step`, `done`) |
| `GET` | `/api/status` | Inspect active model registry entry and recent build traces |
| `GET` | `/api/workspace` | List generated artifacts inside `workspace/` |
| `GET` | `/api/desktop` | Read-only host CPU, RAM, disk, listening ports, and session info |
| `POST` | `/api/distill` | Distill DPO preference pairs and package remote GPU training bundle |

---

## Running Tests

All unit and security tests run offline with deterministic mocks:
```bash
uv run --python 3.12 pytest -v
```
