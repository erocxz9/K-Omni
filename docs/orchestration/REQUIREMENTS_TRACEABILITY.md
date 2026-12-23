# Requirements traceability (v0.5c → v1.0)

The full register (about 100 OMNI-* requirements with evidence) is in [../AUDIT_2026-12-05.md](../history/AUDIT_2026-12-05.md) §4, and
it stays the master matrix. This file maps the **Master Execution Blueprint** phase criteria onto those IDs, using the
blueprint's status vocabulary: Implemented / Partially Implemented / Not Implemented / Unverified / Deferred / Rejected.

## v0.5c: Execution reliability and trust
All rows below are implemented and merged into `main` (`04a3998`). Tests: `tests/test_v05c_reliability.py` (23). The evidence/gap column is kept as written at planning time.
| Blueprint criterion | OMNI IDs | Status | Evidence / gap | Planned item |
|---|---|---|---|---|
| Crash during an individual tool operation | TASK-002, SEC-010 | Implemented (v0.5c, merged 2026-12-05) | Restart marks the task interrupted (v0.5.0); no per-operation journal, so the outcome of an in-flight command is unknown | P-3 |
| Approval bound to task, exact action, args, workdir; changed action needs fresh approval | SEC-004 | Implemented (v0.5c, merged 2026-12-05) | Approval answers the session's current request only; no id/hash binding; test approval covers any test command | P-1 |
| Audit integrity / tamper evidence | SEC-010 | Implemented (v0.5c, merged 2026-12-05) | Append-only triggers (v0.5.0); a raw-file edit or dropped trigger is undetectable | P-2 |
| Uncertain external side effects never auto-replayed | TASK-002 | Implemented (v0.5c, merged 2026-12-05) | `interrupt_unfinished`; tested | P-3 adds per-operation reporting |
| Migration failure recovery | DATA-001 | Implemented (v0.5c, merged 2026-12-05) | Backup and rollback tested; no restore function or in-app recovery | P-5 |
| Cancellation and timeouts | RES-003, TASK-001 | Implemented (v0.5c, merged 2026-12-05) | Stop takes effect between steps; time limit per task; command timeouts; a model call in flight is not interrupted | P-4 |
| Safe rollback | DATA-001 | Implemented (v0.5c, merged 2026-12-05) | Undo of edits per session; DB backup | P-5 |
| Acceptance: failure-injection, migration backup/restore, interrupted-operation, approval-scope, audit tamper, cancellation tests, documented recovery | — | Implemented (v0.5c, merged 2026-12-05) | — | Task V05C-1 |

## v0.6 – v1.0 (summary; detail in the audit)
| Milestone | Main OMNI IDs | Status |
|---|---|---|
| v0.6 Desktop | CHAT-001..007, DESK-002/003/006/010/011, COMP-001..008 | Partially Implemented: CHAT-001/002/003/004/007 done (part 1, tests in `tests/test_v06_chat.py`); CHAT-005/006, DESK-*, COMP-* not started |
| v0.7 Workflow | WF-001..008 (ten methodologies per C8) | Not Implemented (WF-002 names fixed) |
| v0.8 Multi-agent + LLM | AGENT-001..008, LLM-002..005, EXT-002/003 | Not Implemented (LLM-001 adapters exist) |
| v0.9 RACD | RACD-001..009 | Not Implemented |
| v1.0 Platform | DESK-007/008/012/013, SEC-011/013, all | Not Implemented |

## Deferred register
| Item | Reason | Owner decision |
|---|---|---|
| No-network sandbox for test runs | OS-specific; approval closes the immediate gap | D-033 (provisional) |
| Keychain storage of API keys | Owner decision pending | N10 |
| Code signing | Cost; owner decision pending | N11 |
