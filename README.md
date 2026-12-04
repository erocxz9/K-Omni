# OMNI (`K-Omni`)

## Download (Windows)

**[Download omni-windows-x64.zip](https://github.com/erocxz9/K-Omni/releases/latest/download/omni-windows-x64.zip)**. No Python, Node or cloning needed.

1. Install [Ollama](https://ollama.com) and pull a model, e.g. `ollama pull qwen3:4b`.
2. Unzip the download anywhere, open the `omni` folder and run **`omni.exe`**. It opens as a normal Windows window.
3. Pick your project folder and model in Settings, then describe a task.

Windows SmartScreen may warn because the app is not code-signed: choose *More info → Run anyway*. Linux builds (`omni-linux-x64.tar.gz`, per-user `install.sh`, no sudo) are on the same [Releases page](https://github.com/erocxz9/K-Omni/releases/latest). All versions: [Releases](https://github.com/erocxz9/K-Omni/releases).

A local coding agent that runs on your own Ollama models, plus the original Docker-tool generator. Runs on Windows 10/11 and Linux. No paid APIs are required.

> **Status: early prototype (v0.3.1).** OMNI contains the *desktop app* (Next.js UI + Python agent backend), the *agent engine* (`agent/`, also usable from the command line) and the original *Docker-tool generator with a web control plane*. Requirements and plan: [`docs/OMNI_SPEC.md`](docs/OMNI_SPEC.md). Everything below describes what the code in this repository does today.

## Desktop app

A minimal, Codex/Claude-Code-style window: describe a task, watch the agent read and search your project, review each edit as a diff and approve or deny it, then undo the whole run with one click if you want.

```powershell
.\scripts\bootstrap.ps1     # once: Python env (uv, Python 3.12) + UI dependencies and build
.\scripts\doctor.ps1        # checks Python/uv/Node/Ollama/models and tells you what is missing
.\scripts\start.ps1         # starts OMNI and opens its window (--no-window uses your browser)
```
On Linux use `./scripts/bootstrap.sh`, `./scripts/doctor.sh`, `./scripts/start.sh`. Requirements: [uv](https://docs.astral.sh/uv/), Node.js 20+, [Ollama](https://ollama.com).

- **Choose any base model.** Settings lists every model in your local Ollama (size, parameters, quantization); pick one, or type a name to download it with live progress. Context size, temperature, step limit and tool-calling mode (native, JSON fallback, auto) are adjustable. Settings are saved in `%APPDATA%\OMNI\settings.json` (Linux: `~/.config/omni/`).
- **Approvals.** *Ask first* (every edit and command waits for you), *Auto* (allowed actions run; dangerous ones stay blocked), *Read-only*.
- **Safety.** The agent is jailed to the project folder you choose (drive roots and your home folder are refused). Commands never run through a shell; shells, deletion, network and package tools, `git push/reset/clean` are always blocked. One model run at a time.
- **Local only.** The backend (`127.0.0.1:8090`) and UI (`127.0.0.1:3210`) listen on loopback. Each launch creates a random token that only the UI server holds, and requests from other origins or hosts are refused, so web pages cannot drive the agent.
- How it fits together (architecture, API, security): [`docs/OMNI_SPEC.md`](docs/OMNI_SPEC.md) §5.6 and §6.

## Coding agent preview (`agent/`)

A tool-calling loop for working in an existing project folder, using only Python 3.11+ and Ollama (no extra packages):

```bash
scripts\omni-agent.cmd check                       # Windows: is Ollama up and the model installed?
scripts\omni-agent.cmd demo                        # fix a sample project with failing tests
scripts\omni-agent.cmd run "add a test for parse()" -w C:\path\to\project
python3 -m agent.cli run "explain main.py" -w ~/project --readonly    # Linux/Kali
```
The model can list, read and search files, make exact-match edits, write files, run commands (no shell) and use git status/diff/commit. Edits must match the file exactly once or they are rejected; every changed file is backed up under `.omni/backups/`. Edits and commands are shown and need approval (`--yes` approves everything not blocked, `--readonly` allows questions only). All paths are jailed to the project folder. See [`docs/DEMO.md`](docs/DEMO.md). It has been tested with scripted replies and a fake Ollama server, not yet benchmarked on a real model.

## What it does today

- **Plan, approve, execute.** `POST /api/plan` asks the model for a 3-5 step plan and stores it as `AWAITING_APPROVAL`. Nothing runs until `POST /api/approve/{task_id}`. Progress is streamed over Server-Sent Events.
- **Self-healing Docker builds.** A LangGraph pipeline (`core/orchestrator/graph.py`) asks the model for a `Dockerfile`, builds it, runs a smoke test inside a memory-capped container (2.5 GB), and on failure feeds the error back to the model (up to 5 retries). On success it writes a CI workflow (GitHub Actions or GitLab CI) and commits the result.
- **Self-builder (experimental).** `core/orchestrator/self_builder.py` asks the model for whole-file patches to files you name, using only the first 2,500 characters of each file as context. Patches need `approved=true`, and are rolled back if `pytest` fails afterwards.
- **MCP tool servers** (`mcp_servers/`):
  - `filesystem`: read/write/list files inside `OMNI_WORKSPACE` (the model cannot choose another root).
  - `kali_shell`: runs commands as an argument list (`shell=False`) inside the workspace, with the agent's deny rules. Docker build/verify is off unless `OMNI_ENABLE_DOCKER=1`, and runs containers without network.
  - `git_ops`: writes CI workflows, creates branches, commits.
  - `desktop_ops`: read-only CPU/RAM/disk/port/session diagnostics plus approval-gated actions.
- **Model gateway** (`core/gateway/`): resolves a model per role (`planner`, `coder`, `executor`) from `litellm_config.yaml`, environment variables, or per-request overrides. All three roles currently use the same model, `qwen3.5:2b`.
- **Learning data.** Build traces are stored in SQLite; passing-vs-failing runs are distilled into DPO preference pairs and can be exported as a bundle for training elsewhere. A model registry with a promotion gate and automatic rollback exists in `evolution/registry/`.
- **Control plane.** A single-page web UI served by FastAPI on `http://127.0.0.1:8090`. `omni_app.py` starts the server and opens it in a `pywebview` window, falling back to your browser.

## What it does not do yet

- No measured accuracy for the agent yet (no benchmark).
- The desktop window is a local web UI in a pywebview window (falls back to the browser), not a native Qt app.
- Sessions live in memory: closing OMNI forgets the session list (file backups in .omni/backups/ remain).
- No benchmark of coding accuracy. `learning/eval/benchmark.py` only scores model-promotion checks.
- No resumable sessions; undo is limited to restoring backups within a run.

## Quick start

Requirements are in [`PREREQUISITES.md`](PREREQUISITES.md): Python 3.12, [`uv`](https://docs.astral.sh/uv/), Ollama (`ollama pull qwen3.5:2b`), and Docker (only needed for live container builds).

**Linux / Kali**
```bash
git clone https://github.com/<your-username>/K-Omni.git
cd K-Omni
uv sync --python 3.12
./scripts/launch_gui.sh
```

**Windows 10/11 (PowerShell)**
```powershell
git clone https://github.com/<your-username>/K-Omni.git
cd K-Omni
uv sync --python 3.12
.\scripts\launch_gui.ps1
```

Then open `http://127.0.0.1:8090`. To use a different model: `OMNI_MODEL=qwen3.5:4b` (or `OMNI_MODEL_PLANNER`, `OMNI_MODEL_CODER`, `OMNI_MODEL_EXECUTOR` for one role). `OMNI_WORKSPACE` changes the directory shell commands may run in (default: `workspace/`).

## Standalone build (PyInstaller `--onedir`)

```bash
./scripts/build_onedir.sh      # Linux:   dist/omni/omni, dist/omni-<version>-linux-x64.tar.gz
.\scripts\build_onedir.ps1     # Windows: dist\omni\omni.exe, dist\omni-<version>-windows-x64.zip
```
These scripts bundle the gateway config and the `skills/` folder. The packaged build has not been smoke-tested in CI yet.

## API (served on `127.0.0.1:8090`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Web UI |
| `POST` | `/api/plan` | Generate a plan (`AWAITING_APPROVAL`) |
| `POST` | `/api/approve/{task_id}` | Approve or reject a plan; approval starts execution |
| `GET` | `/api/stream/{task_id}` | SSE progress events |
| `POST` | `/api/build` | Run the Docker-tool pipeline directly, without the approval step |
| `POST` | `/api/self-build` | Run the self-builder (`agentic`, `subagentic`, `deep`) |
| `GET` | `/api/status` | Active model and recent traces |
| `GET` | `/api/workspace` | List files in the workspace |
| `GET` | `/api/desktop` | Host CPU, RAM, disk, ports, session |
| `POST` | `/api/feedback` | Record an explicit preference pair |
| `POST` | `/api/distill` | Distill DPO pairs and write the training bundle |
| `GET`/`POST` | `/api/skills` | List or save skill files |
| `GET`/`POST` | `/api/connectors` | List, add or toggle connectors |
| `GET` | `/api/models` | List models from the gateway config |
| `POST` | `/api/models/select` | Select the active model |

The server binds to localhost only. Several endpoints accept directory or database paths as query parameters; do not expose the port beyond your machine.

## Tests

All tests run offline with mocks for the LLM and Docker:
```bash
uv run --python 3.12 pytest -v
```
Tests are grouped by area in `tests/`: `test_gateway_registry`, `test_mcp_servers`, `test_orchestrator`, `test_control_plane_api`, `test_learning`, `test_security`, `test_packaging_launchers`, `test_agent`. CI runs them on Ubuntu and Windows (`.github/workflows/omni-ci.yml`).
