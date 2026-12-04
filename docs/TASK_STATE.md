# OMNI — Task State

Last updated: 2026-12-04

## Current state
Repository repaired and v0.2 desktop app built (Windows verified). See `CHANGELOG.md`, `docs/DECISIONS.md`,
`K-Omni-main/docs/DESKTOP_APP.md`. Phase 0 audit: `docs/PHASE0_AUDIT.md`.

## Phase tracker (master directive §11)
| Phase | Name | Status |
|---|---|---|
| 0 | Repository and environment audit | Done |
| 1 | Portable project foundation | Done for Windows: bootstrap/doctor/start, `.python-version`, CI matrix. Linux run not yet verified on a machine |
| 2 | Local inference provider | Done: `agent/llm.py` (native tools + JSON fallback), `agent/ollama_admin.py`. Not yet run on a real model here |
| 3 | MCP integration | Existing servers hardened; Claude Code ↔ MCP worker wiring not built |
| 4 | Task orchestration and routing | Agent sessions + approvals done; complexity/risk router not built |
| 5 | Restricted execution and validation | Jail, deny rules, approvals, undo done; OS-level sandbox not built |
| 6 | Persistent memory | Not started (sessions are in-memory) |
| 7 | RACD | Not started |
| 8 | Feedback and evaluation | Not started (no coding benchmark yet) |
| 9 | Advanced agents and GPU support | Not started |

## Verified (2026-12-04, Windows 11)
- `uv run --python 3.12 pytest -q` → 99 passed, 1 skipped.
- `npm run build` (ui) succeeds; `scripts/doctor.ps1` reports ready.
- Live UI run against a scripted fake Ollama: list → read → edit approval with diff → applied → Undo restored the file.

## Open items
- No Ollama model installed on this machine: owner to pull one (from Settings, or `ollama pull qwen3.5:4b`) and run a real task.
- Linux verification (Kali/Ubuntu) and WSL2 not run.
- Sessions not persisted (Phase 3 of plan v2 / directive Phase 6).
- Legacy Docker pipeline still depends on LangGraph (D-006).
- Code lives in nested `K-Omni-main/`; flattening not decided.
- `AGENTS.md`/`PREREQUISITES.md` inside the project still describe the older Kali/agent CLI focus in places.

## Phase 2 (app) — planned, awaiting approval
`docs/PHASE2_PLAN.md` rev. 2: multi-language benchmark (≥40 tasks, 7 languages), model profiles, neural controls
via optional llama.cpp (steering vectors, LoRA strength, KV cache, RoPE), right-side accuracy dashboard, learning
methods L1–L7 with capability-tiered fine-tuning and an evaluation gate. Owner decisions D-007..D-010. Handover: `docs/HANDOVER.md`.

## Next step
Owner runs a real task with a pulled model; then benchmark (plan v2 Phase 2) and persistent sessions.
