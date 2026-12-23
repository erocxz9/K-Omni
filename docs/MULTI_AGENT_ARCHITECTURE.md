# Multi-agent architecture

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

Status: **Proposed** (v0.8). Today there is one agent per task, and one model run at a time across the app.

## Roles (logical; may share one model)
| Role | Does | Outputs |
|---|---|---|
| Orchestrator / Planner | Plans the work, assigns it, tracks state | Task graph and status |
| Repository Researcher | Maps the relevant code | Findings with file references |
| Architect | Weighs design options and sets boundaries | Design and trade-offs |
| Implementer | Makes scoped changes | Diffs |
| Test Engineer | Designs and runs tests | Commands and results |
| Security Reviewer | Reviews permissions and inputs | Findings with severity |
| Independent Verifier | Checks the requirements against diffs and tests | Acceptance checklist |

## Rules
- **Task graph:** explicit dependencies.
- **Agent scope:** each agent has a brief, allowed tools, a workspace scope, an output schema and a budget (steps, tokens, wall clock).
- **Parallelism:** read-only research may run in parallel only where resources allow (remote providers or higher tiers).
  Writes are serialized.
- **Changes:** every change goes through the same diff, policy and approval path. No agent can widen its own permissions.
- **Untrusted content:** agent messages, files and tool output are data, never instructions.
- **Recovery:** intermediate outputs are persisted.
- **Final check:** a verifier role plus deterministic tests decide acceptance, not the orchestrator's confidence.
- **Disagreements:** compare evidence and testability, never majority vote. If evidence is insufficient, ask the user.

## Constrained tier
On 8 GB / 4 GB, roles run sequentially through the single resident model. Expect roughly linear time growth, so the
default workflow stays single-agent.
