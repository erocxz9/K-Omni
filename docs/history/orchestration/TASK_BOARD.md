# Task board

> **Superseded (2026-12-06):** all Pi CLI / Pi coding-agent instructions here are superseded by [DECISIONS.md](../../DECISIONS.md) D-039 and must not be followed. Claude Code does the work directly.

Status vocabulary: Implemented / Partially Implemented / Not Implemented / Unverified / Deferred / Rejected.
Gates G0–G7 follow the blueprint §10. This board is updated by the orchestrator only.

## Sessions (pilot: orchestrator + one implementer + one independent reviewer)
| Session | Agent | Worktree | Branch | Base | Task | Permissions | State |
|---|---|---|---|---|---|---|---|
| Main | Claude (desktop app) | `$env:USERPROFILE\Downloads\K-Omni-main` | `main` | `18021e4` | Orchestration, contracts, integration; v0.5b benchmark | Central | Active |
| P2 | **Pi** | `$env:USERPROFILE\Downloads\K-Omni-review` | `review/security-qa` | `18021e4` | [P2 v0.5c design review](briefs/P2-pi-v05c-design-review.md) | Read only (`--tools read`) | Not run (no Pi model chosen; the end-of-branch review stood in for it) |
| P1 | Claude Code (CLI or app session) | `$env:USERPROFILE\Downloads\K-Omni-v05c` | `feature/v05c-reliability` | `18021e4` | [V05C-1 implementation](briefs/P1-claude-v05c-implementation.md) | Edit owned paths, test | **Done on branch** (`d749455`, done inline by the orchestrator); not merged |

## Work items
| ID | Milestone | Item | Gate reached | State |
|---|---|---|---|---|
| V05B-2 | v0.5b | qwen3:4b real benchmark (full + held-out) | G4 | Partially Implemented: stopped by the owner at 9/12 (6 of 7 passed); held-out not run |
| V05B-3 | v0.5b | Plan context against free VRAM | G4 | Implemented (156 passed, 1 skipped on main) |
| P2-V05C-REVIEW | v0.5c | Pi design critique of P-1..P-5 | — | Deferred (no Pi model chosen) |
| V05C-1 | v0.5c | Implement P-1..P-5 with acceptance tests | G5 (independent review done, 3 important fixed) | Implemented on `feature/v05c-reliability`; awaiting owner approval to merge (G7) |
| A, B, C, D | v0.6 / v0.7 / v0.9 / QA | See [LATER_SESSIONS.md](LATER_SESSIONS.md) | — | Not launched (after pilot) |

## Pilot measurement (filled after the pilot; blueprint Appendix C)
| Measure | P2 (Pi) | P1 (Claude) | Main |
|---|---|---|---|
| Elapsed time | | | |
| Usage / context (where visible) | | | |
| Findings accepted / rejected | | — | |
| Rework and integration conflicts | | | |
