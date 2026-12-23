# Product vision

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

OMNI is a local-first, hybrid-capable AI desktop work environment. Its centre is a coding agent that understands a chosen
project, proposes changes as reviewable diffs, runs approved tests and keeps a human approval loop. Over time it adds
separate chat, selectable methodologies, bounded specialist agents, coordinated use of several models, retrieval-augmented
context distillation (RACD) and an optional desktop companion.

## Principles
1. **Local-first, hybrid-capable.** Local models are first-class; remote inference is optional, visible and user-controlled.
2. **Native desktop experience.** An installable app; no localhost URL for the user.
3. **Human-supervised autonomy.** Plan and propose by default; consequential actions need permission.
4. **Evidence over confidence.** Show files, diffs, tests and tool output.
5. **Composable workflows.** Versioned, inspectable methodologies.
6. **Model independence.** Providers behind adapters.
7. **Resource awareness.** Adapt to RAM, VRAM, context and latency.
8. **Recoverability.** Reviewable, backed-up, reversible, auditable changes.
9. **Privacy by design.** No silent surveillance or undisclosed transmission.

## Audience
Developers working on their own projects, including on constrained laptops (8 GB RAM / 4 GB GPU), who want a private,
offline-capable assistant, with the option to use stronger remote models.

## Scope
- **In scope:** coding tasks in a chosen folder, chat, methodologies, multi-model orchestration, project memory and a companion.
- **Out of scope (master Appendix B):**
  - unrestricted OS control
  - surveillance or ambient recording
  - mandatory cloud
  - concurrent heavyweight models on the minimum tier
  - claiming orchestration is weight merging, or that RACD is training

## Where we are
v0.4.0 delivers the coding agent, the desktop shell, providers, history and the GPU planner. Everything else is proposed;
see [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md).
