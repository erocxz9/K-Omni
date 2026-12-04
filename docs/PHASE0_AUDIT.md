# OMNI — Phase 0 Audit Report

Date: 2026-12-04 · Scope: directive §15 · No application code changed.

## 1. Environment (measured)
| Item | Result |
|---|---|
| OS | Windows 11 Home 10.0.26300, PowerShell 5.1 + Git Bash |
| CPU / RAM | i5-12500H, 16 threads / 7.7 GiB usable (8 GB baseline holds) |
| GPU | NVIDIA RTX 3050 Laptop (optional accel. available) + Intel UHD |
| Python | No system Python (only the Store stub). uv 0.13.12 manages CPython 3.15.2 and 3.12 (downloaded for tests) |
| Git | 2.56.1 (Git for Windows) |
| Ollama | 0.20.2 installed, API reachable on 127.0.0.1:11434 |
| **Qwen model** | **None installed** — `ollama list` empty. `qwen3.5:2b` must be pulled (owner action) |
| Claude Code CLI | `claude` not on PATH in this shell (running via desktop app) |
| Docker | Not installed |
| WSL2 | Not installed |

## 2. Repository layout
- Code is nested at `K-Omni-main/K-Omni-main/` (≈82 files); workspace root holds only `CLAUDE.md`, `docs/`.
- **Not a Git repository** — no checkpoints/rollback possible yet (acceptance criterion 9).
- `K-Omni-main.zip` = same tree. `files.zip` contains `K-Omni-phase1.zip`, an **unapplied alternative** from another
  session (new `agent/` package, `core/workspace/jail.py`, 16 tests merged into 7). `files (1).zip` holds plan v2.
- The three .docx plans describe a PySide6 GUI and 6 consolidated test files that **do not exist** in this tree.

## 3. Existing components
| Component | Path | State |
|---|---|---|
| Model gateway (LiteLLM) | `core/gateway/` | Works; `OLLAMA_API_BASE` env override; default model `qwen3.5:2b` |
| Orchestrator (LangGraph) | `core/orchestrator/graph.py` | Kali-Dockerfile generation pipeline with self-heal retry |
| Plan/approve/stream API | `core/orchestrator/planner_api.py` | FastAPI plan → approve → SSE |
| Self-builder | `core/orchestrator/self_builder.py` | LLM patches repo files + runs pytest |
| Dashboard | `dashboard/app.py`, `omni_app.py` | FastAPI + single-file HTML on :8090, pywebview shell |
| MCP servers | `mcp_servers/{filesystem,git_ops,kali_shell,desktop_ops}` | MCP SDK v2 `MCPServer` |
| Learning | `learning/{traces,racd,rlhf,eval}` | SQLite traces, DPO pair distiller, trainer stub, benchmark |
| Model registry | `evolution/registry/` | Canary gate, GGUF importer |
| Tests | `tests/` (16 files) | see §5 |

## 4. Defects and gaps vs. the master directive
### Security (highest priority)
1. **`kali_shell.run_kali_command` is an unrestricted command-execution MCP tool**, `cwd` unchecked (any path).
   Violates §9 "no unrestricted shell execution by local workers".
2. **`build_and_verify_docker` uses `docker.from_env()`** (host Docker socket) to build/run model-generated
   Dockerfiles; `context_dir` unrestricted. Violates §9 Docker socket rule.
3. **Filesystem server jail is bypassable**: every tool accepts a caller-supplied `base_dir`, so the
   workspace root is model-controlled. Violates §9/§14.8.
4. **Self-builder** passes model-chosen `test_args` to pytest on the host and writes model patches into the
   repo; patch-path restriction needs verification. Approval flag exists but enforcement is in-process only.

### Architecture / spec drift
5. **LangGraph + langgraph-checkpoint-sqlite** are core dependencies — directive §5 excludes LangGraph without
   demonstrated need. Keep for now (working), assess replacement in Phase 4.
6. **Domain mismatch**: orchestrator is a "Kali security-tool Dockerfile generator", not a general coding
   workflow. Prompts hardcode `kalilinux/kali-rolling`.
7. **No Claude Code integration**; `AGENTS.md`, `PREREQUISITES.md` and prior plans state "100% local, never
   use cloud APIs" — conflicts with Claude Code as primary agent (directive §3). Supported CLI/MCP route only.
8. No complexity/risk-based router (§6); routing is per-role model choice only.
9. No persistent task manager, RACD retrieval (FTS5), or decision memory; `racd/distiller.py` builds DPO pairs,
   not retrieval context packages.
10. Missing directive files: `scripts/bootstrap.{py,ps1,sh}`, `scripts/doctor.py`, `scripts/start.py`,
    `ARCHITECTURE.md`, `CHANGELOG.md`, `docs/DECISIONS.md`.

### Portability / hygiene
11. Linux-only artifacts: `scripts/omni-gui.desktop` (`$HOME/omni`), `AGENTS.md` (`~/omni`, Kali VM 4.5 GB),
    `desktop_ops` (`ss -tulpn`, X11/Wayland).
12. `PREREQUISITES.md` references a `.python-version` pin that does not exist; under uv's default 3.15 the
    install fails (`zstandard` needs MSVC). Works with `--python 3.12`.
13. `memory/sqlite/checkpoints.db-wal/-shm` (≈240 KB) ship in the tree despite `.gitignore`.
14. `pytest` is a runtime dependency instead of a dev dependency.

## 5. Tests (executed)
Command: `uv sync --frozen --python 3.12` then `uv run --python 3.12 pytest -q -p no:cacheprovider`
Result: **35 passed, 5 failed** (97 s). All 5 failures are Windows portability defects, not logic:
| Test | Cause |
|---|---|
| `test_sdlc_security_audit::test_security_shell_injection_blocked_by_argument_list` | POSIX command assumed |
| `test_stage2_mcp::test_kali_shell_command_execution` | `echo` is not an executable on Windows (FileNotFound) |
| `test_stage2_mcp::test_filesystem_workspace_io_and_jail` | `/`-separator path assertion |
| `test_stage2_mcp::test_git_ops_ci_generation_and_commit` | `/`-separator path assertion |
| `test_stage3_graph::test_self_healing_build_retry_and_canary_logging` | asserts `.endswith(".github/workflows/...")` on a Windows path |
CI (`omni-ci.yml`) declares a windows-latest job, so it would fail too.

## 6. Proposed migration (preserves working parts)
- **Phase 1 – Portable foundation:** `git init` + baseline commit (owner OK); move WAL/SHM out; add
  `.python-version` 3.12; move pytest to dev group; add `scripts/bootstrap.*`, `doctor.py`, `start.py`;
  env/pathlib config module; fix the 5 portability test failures; add ARCHITECTURE/CHANGELOG/DECISIONS;
  reconcile `AGENTS.md`/`PREREQUISITES.md` with the directive (mark Kali content as an optional profile).
- **Security hardening (part of Phase 1/5):** fix filesystem `base_dir` bypass first; gate `kali_shell`
  behind an allowlist + workspace `cwd` + approval; Docker builds rootless/without host socket or disabled by default.
- **Phase 2:** Ollama provider with availability/model-tag checks once `qwen3.5:2b` is pulled.
- `K-Omni-phase1.zip`: treat as reference only; cherry-pick (e.g. `jail.py`, merged tests) after review.

## 7. Owner actions needed
1. `ollama pull qwen3.5:2b` (≈2 GB download) — or name the exact tag/quantization you want.
2. Approve `git init` + baseline commit of the current tree before any Phase 1 changes.
3. Decide whether to flatten `K-Omni-main/K-Omni-main/` into the workspace root.
4. Optional: install Docker Desktop / WSL2 if container execution or Linux validation on this machine is wanted.
