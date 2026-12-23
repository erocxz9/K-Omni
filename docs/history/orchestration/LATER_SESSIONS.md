# Later sessions (prepared, not launched)

Launch these only after the pilot has been measured and the v0.5c contracts are approved (blueprint §17, steps 5–8).
Each gets its own worktree, branch and full brief at launch time.

| Session | Scope | Worktree / branch | First permissions | Boundary | Depends on |
|---|---|---|---|---|---|
| A Desktop | v0.6: chat/task separation, promote-to-task, companion, tray, notifications, first-run, diagnostics | `..\K-Omni-desktop` / `feature/v06-desktop-experience` | Read; edit `ui/` components and new desktop modules; tests | No changes to the shared task API or schema without approval (C1–C5) | v0.5c contracts stable |
| B Workflow | v0.7: workflow schema, validator, engine, selector | `..\K-Omni-workflows` / `feature/v07-workflow-engine` | Read and design first; edit isolated `agent/workflows/` after contract approval | Preserve the ten methodologies exactly (C8) | Task lifecycle contract (C2) |
| C RACD | v0.9: memory provenance and retrieval design, FTS5 prototype | `..\K-Omni-racd` / `feature/v09-racd` | Research and design; isolated implementation after the memory contract is approved | No training or weight deployment | Memory contract (new ADR) |
| D Security/QA | Cross-cutting independent review and test design | `..\K-Omni-review` / `review/security-qa` (shared with P2) | Read only; tests only on an approved test branch | Cannot approve its own work or change policy | — |

Must stay serialized and central: migrations, the task/session model, the execution engine, the permission policy, the
audit schema, core API contracts, and release/version changes (blueprint §7.3).
