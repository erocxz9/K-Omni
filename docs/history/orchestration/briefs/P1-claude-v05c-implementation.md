# Brief P1: v0.5c reliability implementation (Claude Code session)

> **Gate:** do not start until the owner has approved the P-1..P-5 contract changes, as amended after the P2 review.
> The orchestrator will update this brief with the approved version and the date.

You are working on OMNI. The Master Execution Blueprint (`docs/OMNI_MASTER_EXECUTION_BLUEPRINT.md`) is the product-goal and
governance source; this brief is your scope. Do not infer authority from access to the repository.

> In a worktree, the orchestration files are in `.session/orchestration/` (git-ignored copies), and the blueprint is
> `.session/OMNI_MASTER_EXECUTION_BLUEPRINT.md`. Paths below written as `docs/orchestration/...` mean those copies.

| Field | Value |
|---|---|
| Task ID | V05C-1 |
| Milestone | v0.5c Execution reliability and trust |
| Owner | Main orchestrator (central ownership: this work touches shared contracts C1–C5) |
| Base commit | `18021e4` (v0.5.1), or the base the orchestrator states when the gate opens |
| Branch / worktree | `feature/v05c-reliability` at `..\K-Omni-v05c` |
| Requirement IDs | SEC-004, SEC-010, TASK-002, DATA-001, RES-003 (see `docs/orchestration/REQUIREMENTS_TRACEABILITY.md`) |
| Permissions | Read, edit and test in owned paths; run `uv run --python 3.12 pytest -q` and `cd ui; npm run build` |

## Objective
Implement the approved contract changes P-1..P-5 (`docs/orchestration/ARCHITECTURE_CONTRACTS.md`), so that:
- approvals bind to the exact action,
- the audit log is tamper-evident,
- crashes during an operation are reported honestly and never replayed,
- Stop interrupts a model call,
- a failed migration can be restored.

## Owned paths
`agent/store.py`, `agent/service.py`, `agent/loop.py`, `agent/policy.py`, `agent/api.py`, `agent/llm.py`,
`agent/providers.py` (cancellation only), `ui/lib/api.ts`, `ui/components/Transcript.tsx` (approval id), new
`tests/test_v05c_reliability.py`, `docs/SECURITY_MODEL.md`, `docs/UPDATE_AND_RECOVERY.md`.

## Protected (do not edit)
- `scripts/build_app.py` VERSION, `CHANGELOG.md`, `.github/`, tags (C9: orchestrator only).
- `docs/LEARNING_METHODOLOGIES.md`, `docs/OMNI_SPEC.md`, `docs/orchestration/*` (orchestrator).
- Everything under `benchmarks/tasks/`.

## Non-goals
v0.6 UI features, the sandbox (D-033), workflow engine, multi-agent, RACD, dependency changes.

## Acceptance (all must pass; report exact commands and output)
1. **Approval scope:**
   - an approval with a stale or mismatched `approval_id` is rejected (409) and the action does not run
   - a changed test command asks again
2. **Audit:**
   - `verify_audit()` passes on a clean log
   - it reports the first broken row after a raw edit (test drops the trigger and edits via sqlite)
   - a v2 database migrates to v3 with existing rows marked `legacy`
3. **Failure injection:** simulate a crash after `op_started` (no `op_finished`). On restart, the task is `interrupted`
   and shows "outcome unknown" for that operation, and the operation is not re-run.
4. **Cancellation:** Stop during a slow fake model call ends the session within 2 s with status `stopped`.
5. **Migration recovery:** a failed migration can be restored from its backup with `restore_backup`, and data is identical.
6. The full suite passes: `uv run --python 3.12 pytest -q` (155+ tests), plus the UI build.

## Handoff (blueprint §9.2)
- branch, base and final SHA
- summary
- requirement status
- files changed with reasons
- exact test commands and results
- risks and limitations
- compatibility notes (schema v3, API change)
- manual check steps

Commit only task-scoped files with explicit paths. Do not merge, push to main, tag or release. Stop and escalate if a
contract needs to change beyond the approved version.
