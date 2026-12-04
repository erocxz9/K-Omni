# OMNI — Handover Document

Date: 2026-12-04 · Version: v0.2 (commit `2646ce9` on `main`) · Next work: Phase 2 (`docs/PHASE2_PLAN.md`)

## 1. What OMNI is
A local coding agent for Windows 10/11 and Linux. The user describes a task. The agent reads, searches and edits a
project folder using a model the user chooses from their local Ollama. Every edit or command is shown and approved
before it runs, and a whole run can be undone. Inference is local only: there are no paid APIs and no API keys.

Two layers of instructions govern the project:
- **Building OMNI**: `CLAUDE.md` (short) and `docs/MASTER_ENGINEERING_DIRECTIVE.md` (complete; Claude Code is the primary engineer).
- **The OMNI app**: `OMNI_Project_Plan_v2.docx` is the design source. The owner decided the app does **not** follow the
  Claude/Qwen routing workflow; any local model can be the base model (`docs/DECISIONS.md` D-003).

## 2. Current state (verified 2026-12-04, Windows 11)
| Area | State |
|---|---|
| Desktop app | Working: Next.js UI + Python backend; sessions, live transcript, diff approvals, stop, undo, model picker, model pull |
| Agent engine | Working: tool loop with native Ollama tool calls and a JSON fallback; read/list/grep/edit/write/run/git tools |
| Security | Workspace jail, command deny rules, approval modes, per-launch API token, loopback/Origin checks |
| Tests | `uv run --python 3.12 pytest -q` → **99 passed, 1 skipped**; `npm run build` OK; CI covers Windows and Ubuntu |
| Live check | Full task in the UI against a scripted fake Ollama: edit approved → applied → undone |
| **Not verified** | A task with a **real model** (no Ollama model installed yet); Linux/WSL2 runs; packaged `.exe` |

## 3. Machine facts (this PC)
Windows 11 · i5-12500H, 16 threads · 7.7 GB RAM · RTX 3050 Laptop, **4 GB VRAM** · Ollama 0.20.2 (no models installed) ·
Node 22.23 · uv 0.13 (Python 3.12 for the project; the 3.15 default fails to build `zstandard`) · Git 2.56 · no Docker, no WSL.

## 4. How to run
```powershell
cd K-Omni-main
.\scripts\bootstrap.ps1        # Python env + UI install/build (user space only)
.\scripts\doctor.ps1           # read-only diagnostics, [OK]/[WARN]/[ERR]
.\scripts\start.ps1            # backend :8090 + UI :3210, opens a window (--no-window = browser, --dev = hot reload)
```
First launch: in Settings, pick or pull a model (e.g. `qwen3.5:4b`), set the project folder, choose an approval mode.
Command-line agent: `python -m agent.cli run "<task>" -w <folder>` (see `K-Omni-main/docs/DEMO.md`).

## 5. Repository map
```
CLAUDE.md, CHANGELOG.md                     instructions (short) / change history
docs/                                        directive, HANDOVER, PHASE0_AUDIT, PHASE2_PLAN, DECISIONS, TASK_STATE
K-Omni-main/                                 the application (nested folder; flattening is still undecided)
  agent/        loop.py tools.py policy.py commands.py schema.py llm.py   ← agent engine
                api.py service.py settings.py ollama_admin.py             ← desktop backend (/api/agent)
                cli.py demo.py                                            ← command line
  ui/           app/page.tsx components/ lib/api.ts app/api/[...path]/route.ts (token proxy)
  core/         workspace/jail.py (path jail) · gateway/ (LiteLLM roles) · orchestrator/ (legacy Docker pipeline, self-builder)
  mcp_servers/  filesystem · kali_shell (restricted) · git_ops · desktop_ops
  learning/     traces/ (SQLite) · racd/distiller.py (DPO pairs) · rlhf/ (training bundle) · eval/ (promotion checks)
  evolution/    registry/ store + DeploymentGate (promote/rollback models)
  dashboard/app.py   FastAPI app (mounts /api/agent + legacy control plane)
  scripts/      bootstrap|doctor|start (.py + .ps1/.sh), legacy launch/install/build scripts
  tests/        8 modules; test_agent_api.py covers the desktop backend
```
Architecture and API detail: `K-Omni-main/docs/DESKTOP_APP.md`.

## 6. Security model (do not weaken)
- All tool paths go through `core/workspace/jail.py`; drive roots and the home folder can't be chosen as the project folder.
- Commands never run through a shell. Always denied: shells, deletion, network and package tools, `git push/reset/clean/...`.
- Modes: *ask* (default), *auto*, *readonly*. Writes are backed up in `<project>/.omni/backups/<session>/`.
- Backend and UI listen on 127.0.0.1 only. A random token is created per launch; only the UI server holds it. Requests with
  a non-loopback Host or a foreign Origin are refused.
- MCP: the filesystem root comes from `OMNI_WORKSPACE`; Docker needs `OMNI_ENABLE_DOCKER=1`.
- Model output, repository files and retrieved text are untrusted input.

## 7. Decisions to know
D-001 adopted the reviewed phase-1 agent core · D-002 Next.js UI run locally (not deployed to Vercel) ·
D-003 local Ollama only, user-selectable model · D-004 plan v2 is the design source · D-005 localhost API protection ·
D-006 LangGraph kept only for the legacy Docker pipeline. Full text: `docs/DECISIONS.md`.

## 8. Known issues and limits
1. No real-model run yet, and no accuracy number exists. Phase 2 addresses this.
2. Sessions are kept in memory and lost when OMNI restarts (backups on disk remain).
3. Force-killing `start.py` can leave the Node server holding port 3210/3211 (Ctrl+C or closing the window is clean).
4. The legacy Docker pipeline still depends on LangGraph and Kali-specific prompts.
5. Inside `K-Omni-main/`, `AGENTS.md` and `PREREQUISITES.md` still partly describe the older Kali/CLI focus.
6. Linux and WSL2 are untested on a real machine (CI only).
7. One model run at a time (deliberate, for 8 GB RAM).

## 9. Owner actions pending
- Pull `qwen3.5:4b` (chosen baseline, D-007) and `qwen3.5:2b`, then run a real task.
- Decide whether to flatten `K-Omni-main/K-Omni-main/`.
- Approve the Phase 2 plan (`docs/PHASE2_PLAN.md`, rev. 2: multi-language benchmark, neural controls via llama.cpp, capability-based fine-tuning).
- Optional for neural controls: install llama.cpp (`llama-server`, `cvector-generator`) yourself; OMNI only detects it.

## 10. Working conventions
- One phase at a time, with a commit per phase; the baseline commit `3045c78` holds the original import.
- Never claim tests passed without running them; record results in `docs/TASK_STATE.md`.
- Repo-local git identity is set; commits carry the Claude co-author line.
- Run Python with `uv run --python 3.12`; run tests from `K-Omni-main/`.
