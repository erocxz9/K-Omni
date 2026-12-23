# Current baseline

> **Superseded (2026-12-06):** all Pi CLI / Pi coding-agent instructions here are superseded by [DECISIONS.md](../../DECISIONS.md) D-039 and must not be followed. Claude Code does the work directly.

Recorded 2026-12-05 by the main orchestrator (Claude, desktop-app session). Gate **G0** of the Master Execution Blueprint.

## Repository
| Item | Value |
|---|---|
| Path | `$env:USERPROFILE\Downloads\K-Omni-main` |
| Remote | `origin` → `https://github.com/erocxz9/K-Omni.git` |
| Default branch | `main` (tracks `origin/main`, in sync) |
| HEAD | `18021e4` = tag **v0.5.1** (released on GitHub; downloaded exe passes `--check`) |
| Worktrees | One: the main checkout |
| Uncommitted (orchestrator's own work, not the owner's) | `agent/api.py`, `agent/gpu.py`, `tests/test_v051_speed.py` (plan context against VRAM that is actually free); `docs/TASK_STATE.md` (benchmark command fix) |
| Untracked | `bench_v051_full.json/.log` (benchmark in progress), this `docs/orchestration/` set, `docs/OMNI_MASTER_EXECUTION_BLUEPRINT.*` |

## Verified milestone status (repository evidence)
| Milestone | Status | Evidence |
|---|---|---|
| v0.5a Foundations (released as v0.5.0) | Implemented | `tests/test_v05_foundations.py` (11 tests); in-app restart check; `docs/TASK_STATE.md` |
| v0.5b part 1 (released as v0.5.1) | Implemented | `tests/test_v051_speed.py`; CHANGELOG v0.5.1 |
| v0.5b part 2 (real-model benchmark) | Partially implemented | qwen3:4b `--set full` run in progress (6/12 at baseline time); held-out set not run |
| v0.5c Reliability | Partially implemented | See [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) |
| v0.6–v1.0 | Not implemented | Audit: `docs/history/AUDIT_2026-12-05.md` |

The blueprint's planning note says "the owner reports v0.5b completed". The repository shows part 2 (the measurement) is
still running. It is recorded as **partially implemented** until the benchmark result is in.

## Tests and builds (last run)
- `uv run --python 3.12 pytest -q` → **155 passed, 1 skipped** at v0.5.1. Not re-run after the uncommitted VRAM change,
  to avoid disturbing the benchmark timing.
- `cd ui; npm run build` → OK. `python scripts/build_app.py` → OK, with self-check (v0.5.1).

## Development tools (capability discovery, blueprint §0.3)
| Tool | Found | Notes |
|---|---|---|
| Claude Code (desktop app) | Yes | This orchestrator session. Can start separate app sessions and worktrees |
| **Claude Code CLI (`claude`)** | **No** | Not on PATH and not in `~/.local/bin`, `%APPDATA%\npm` or `%LOCALAPPDATA%\Programs`. **Gap:** terminal Claude sessions need the owner to install it (see SESSION_GUIDE.md) |
| Pi CLI | Yes, **1.8.0** | `$env:USERPROFILE\.pi\agent\bin\pi.ps1`; tools: read, bash, edit, write; `--tools` allowlist; `-p` non-interactive; `--skill`, `--extension`; sessions per folder; no extensions installed |
| Pi providers ready | ollama (local), anthropic, openai, openai-codex, github-copilot (remote) | Readiness from `pi auth check`; no secrets printed |
| Pi default model | `ollama/qwen3.5:2b` | **Not installed in Ollama** (installed: qwen3:4b, qwen3:8b). Pi needs `--model` or a config change |
| Git | 2.x with worktree support | |
| tmux | Not on Windows | Use separate Windows Terminal tabs |

## Resource constraints for the pilot
8 GB RAM, 4 GB VRAM (RTX 3050, about 1.3 GB used by other programs). **Only one local model can run at a time**, so a Pi
session on a local model, OMNI tasks and benchmarks must not overlap. A Pi session on a remote provider has no local
model cost, but sends the brief and the files it reads to that provider.
