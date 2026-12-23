# Product requirements

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

The requirement register is the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md) §4. It has about
100 requirements, each with an ID, status, evidence, gap and priority (P0/P1/P2), in these groups:

| Prefix | Area | Source (master document) |
|---|---|---|
| OMNI-DESK | Native app, packaging, first run, updates | §4 |
| OMNI-CHAT / OMNI-TASK | Chat, workspace, task lifecycle | §3 |
| OMNI-COMP | Desktop companion | §5 |
| OMNI-WF | Methodologies and workflow engine | §6 |
| OMNI-AGENT | Multi-agent orchestration | §7 |
| OMNI-LLM | Model registry, routing, "fusion" | §8 |
| OMNI-RACD | Memory, RACD, feedback, learning | §9 |
| OMNI-SEC | Security and privacy | §10 |
| OMNI-RES | Resource management | §11 |
| OMNI-EXT | Skills, tools, MCP | §12 |
| OMNI-DATA / OMNI-OBS / OMNI-DOC | Persistence, observability, documentation | §13, §14, §16 |

Earlier functional requirements (FR-, PR-, PF-, LM-, AC-, SR- IDs) remain in [OMNI_SPEC.md](OMNI_SPEC.md) §5. Where both
exist, the master document's intent and the OMNI-* ID are used for new work.

## Minimum acceptance principles (master §17.1)
- A feature is complete only when its end-to-end behaviour works and has been tested.
- Every consequential action has permission and approval tests.
- Every workflow has validation and failure-path tests.
- Every model strategy records the models it used and handles providers being unavailable.
- Every handoff is bounded, persisted and observable.
- Every memory item has provenance and a retention or deletion policy.
- Every package is tested on a clean machine.
- Every migration preserves history.
- Every documentation claim matches shipped behaviour.
