# OMNI v0.3.3 — Packing list

Everything below is in this git repository. Repository: https://github.com/erocxz9/K-Omni. Ready-to-run apps are on the [Releases page](https://github.com/erocxz9/K-Omni/releases), built by CI; binaries are not stored in git.

## Top level
| Path | What |
|---|---|
| `CLAUDE.md` | Project instructions for Claude Code |
| `CHANGELOG.md` | Release notes (v0.3 – v0.3.3) |
| `PACKING_LIST.md` | This file |
| `docs/MASTER_ENGINEERING_DIRECTIVE.md` | Authoritative engineering spec |
| `docs/OMNI_SPEC.md` | Requirements, status, plan, decisions (D-001..D-022), benchmark history |
| `docs/benchmarks/qwen3-4b/` | Raw results + logs of the four qwen3:4b runs |

## Application (repository root)
| Path | What | State |
|---|---|---|
| `agent/` | Coding agent: loop, tools, policy, Ollama client, providers (local + remote), store, languages, API | Implemented, tested |
| `omni_desktop.py` | Desktop app entry (exe/tar.gz) | Implemented, tested |
| `omni_app.py`, `dashboard/` | Legacy dashboard | Kept, not packaged |
| `ui/` | Next.js UI (dev proxy + static export for desktop) | Implemented |
| `benchmarks/` | Harness, CLI, 9 tasks (Python, JS/TS, Java, Rust, C#) | Implemented |
| `skills/` | 6 skill guides (cross-platform CLI, Kali container ×2, pytest TDD, FastAPI, security hardening) | Present |
| `mcp_servers/` | Connectors: filesystem, git_ops, desktop_ops, kali_shell | Present (legacy, not wired into the v0.3 agent) |
| `core/`, `learning/`, `evolution/` | Earlier modules (workspace jail used by agent) | Kept |
| `scripts/` | install/bootstrap/doctor/start launchers (ps1 + sh), `build_app.py` packager | Implemented |
| `tests/` | 124 tests (pytest) | 124 pass, 1 skipped |
| `.github/workflows/omni-ci.yml` | CI: tests, fake benchmark, Windows + Linux packaging, Release publishing on `v*` tags | Runs on GitHub |
| `README.md`, `PREREQUISITES.md`, `AGENTS.md`, `docs/DEMO.md` | User docs | Present |

## Specified but not yet built (see OMNI_SPEC.md)
Sub-agents, plugin/connector framework (incl. paid connectors), 10 methodologies, calibration dashboard,
phase 2.2 speed work (GPU-fit planner, prefix reuse, time budgets).

## Not in git (by design)
API keys (environment variables only), built binaries (`ui/out`, `dist/`), `.venv`, `node_modules`, local logs.

## Releasing a new version
1. Set `VERSION` in `scripts/build_app.py` and add a `CHANGELOG.md` entry; commit and push `main`.
2. Push a tag on its own: `git tag -a vX.Y.Z -m "OMNI vX.Y.Z"` then `git push origin vX.Y.Z`.
3. CI runs the tests, builds Windows and Linux packages and publishes them on the Releases page.
