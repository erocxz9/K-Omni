# OMNI — Task State

Last updated: 2026-12-04

## Current phase
Phase 0 audit complete — see `docs/PHASE0_AUDIT.md`. Phase 1 blocked on owner actions (audit §7).

## Phase tracker
| Phase | Name | Status |
|---|---|---|
| 0 | Repository and environment audit | Done 2026-12-04 |
| 1 | Portable project foundation | Not started |
| 2 | Local inference provider | Not started |
| 3 | MCP integration | Not started |
| 4 | Task orchestration and routing | Not started |
| 5 | Restricted execution and validation | Not started |
| 6 | Persistent memory | Not started |
| 7 | RACD | Not started |
| 8 | Feedback and evaluation | Not started |
| 9 | Advanced agents and GPU support | Not started |

## Completed work
- 2026-12-04: Split project instructions. Full directive preserved verbatim in
  `docs/MASTER_ENGINEERING_DIRECTIVE.md`; `CLAUDE.md` reduced to identity, principles,
  security, platform rules and a pointer to the directive. No application code changed.

## Initial observations (to confirm in Phase 0)
- Existing code lives in a nested folder `K-Omni-main/K-Omni-main/` (core, dashboard, evolution,
  learning, mcp_servers, memory, scripts, skills, tests, workspace; ~82 files). Workspace root holds
  only `CLAUDE.md` and `docs/`. Not a Git repository yet.
- Existing `K-Omni-main/AGENTS.md` (OMNI v0.2 rules) conflicts with the directive: Kali-specific
  base images/launchers and `~/omni` paths, 4.5 GB VM baseline, "never use cloud APIs", LiteLLM
  gateway, `graph.py` orchestration. Needs a migration decision in Phase 0, not silent removal.
- Source archives in Downloads (files.zip, files (1).zip, K-Omni-main.zip, two .docx plans) not yet reviewed.

- 2026-12-04: Phase 0 audit. Baseline tests (Python 3.12 via uv): 35 passed, 5 failed (Windows path/command
  portability). No Qwen model installed; Docker/WSL absent; repo not under Git. 4 security defects logged.

## Open decisions
- `ollama pull qwen3.5:2b` (owner).
- Approve `git init` + baseline commit before Phase 1.
- Flatten the nested `K-Omni-main/` folder or keep it as the project root?
- Reconcile `AGENTS.md`/`PREREQUISITES.md` ("no cloud", Kali-only) with the directive.

## Next step
Phase 1 (portable foundation + filesystem jail fix), per `docs/PHASE0_AUDIT.md` §6, after Git baseline.
