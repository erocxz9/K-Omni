# Decisions (ADR log)

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

Decisions D-001 to D-024 are recorded in [OMNI_SPEC.md](OMNI_SPEC.md) §9 and remain valid. New decisions are logged here.

| ID | Date | Decision | Status | Consequence |
|---|---|---|---|---|
| D-025 | 2026-12-05 | The master requirements document v1.0 is the product-intent target; the repository and tests are the authority on current state | Accepted (owner supplied) | Audit and traceability in AUDIT_2026-12-05.md |
| D-026 | 2026-12-05 | The ten methodologies in OMNI_SPEC §5.4 are authoritative; master §6.1 examples are not substituted | Accepted (master §6 instruction) | LEARNING_METHODOLOGIES.md |
| D-027 | 2026-12-05 | "LLM fusion" means orchestration (routing, cascade, critique, ensemble), not weight merging | Accepted | LLM_FUSION.md |
| D-028 | 2026-12-05 | Shared foundations first: migrations, persisted task lifecycle, audit log, threat-model tests (v0.5a) before chat, companion, workflows, agents, RACD | Accepted (owner, 2026-12-05) | IMPLEMENTATION_ROADMAP.md |
| D-029 | 2026-12-05 | Test commands in Ask mode require approval (once per task) | Accepted (owner) — implemented v0.5.0 | Closes the highest security gap |
| D-030 | 2026-12-05 | The §16 documentation set is the reference; OMNI_SPEC keeps status (§7) and decisions D-001..D-024; amends D-011 | Accepted (owner) | CLAUDE.md links both |
| D-031 | 2026-12-05 | Provisional defaults N1–N12 (AUDIT §8) | Provisional | Revisit when the owner decides |
| D-032 | 2026-12-05 | Read-only mode denies test commands (they execute project code); git read commands stay allowed | Accepted (master §10.2: read-only = no command execution) | v0.5.0 |
| D-033 | 2026-12-05 | Sandboxing test runs (no network) is split out of v0.5a: approval closes the gap now; OS sandboxes differ (N12) | Accepted (provisional) | Planned with v0.5b/v1.0 |
| D-034 | 2026-12-05 | Adopt the Master Execution Blueprint (v0.5c → v1.0): terminal-first development with Claude Code as orchestrator and the installed Pi CLI as collaborating agent/reviewer; OMNI stays a native desktop product | Accepted (owner) | docs/OMNI_MASTER_EXECUTION_BLUEPRINT.*, docs/orchestration/ |
| D-035 | 2026-12-05 | Controlled pilot: orchestrator + Pi read-only design review (P2) + one Claude implementation session (P1, gated on owner approval of v0.5c contracts P-1..P-5); worktrees `K-Omni-review` and `K-Omni-v05c` from `18021e4`; briefs in git-ignored `.session/` | Proposed (pilot running) | docs/orchestration/TASK_BOARD.md |
| D-036 | 2026-12-05 | Shared contracts C1–C9 are owned centrally; specialist sessions treat them as read-only | Accepted (blueprint §7.3) | docs/orchestration/ARCHITECTURE_CONTRACTS.md |
| D-037 | 2026-12-05 | Selective integration: `agent/` stays the product core; older modules are not deleted in bulk; legacy dependencies become optional | Accepted (owner); the deletion step needs separate approval | docs/ARCHITECTURE_INTEGRATION_ASSESSMENT.md |
| D-038 | 2026-12-05 | Release the model lock while a task waits for approval, only with pre-image binding, single-use approval ids and a per-folder write lease | Accepted (owner, conditional) — implemented `daf3a50` | docs/D038_APPROVAL_SAFEGUARDS_REPORT.md |
| D-039 | 2026-12-06 | Do not use the Pi CLI/coding agent; Claude Code does the work directly | Accepted (owner) — supersedes the Pi parts of D-034 and D-035 | Blueprint Pi sections are stale (flagged, not edited) |
