# Implementation roadmap

> **Superseded for planning (2026-12-11):** the owner's Project Bible roadmap R0–R12 in
> [OMNI_PROJECT_BIBLE.md](OMNI_PROJECT_BIBLE.md) now sets the order. This table is kept as history (D-046).

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

Dependency rule (master §15): build shared session and task state, permissions, workflow execution and observability
first. Every new surface consumes those services.

| Milestone | Focus | Exit criteria | Status |
|---|---|---|---|
| v0.4.0 | Provider picker, speed bar, folder picker, GPU plan, WebView2 check | Released and checked | ✅ |
| **v0.5a Foundations** | DB migrations; persisted task lifecycle; restart never replays; test-command approval (+ sandbox where available); audit log; threat-model tests | Old DB migrates with history intact; restart mid-task → Blocked + resume prompt; Ask mode asks before tests; injection fixtures can't trigger denied tools | ✅ v0.5.0 (sandbox split out, D-033) |
| v0.5b Performance | Prompt reuse, fewer calls, time budgets, cap-doubling measurement, qwen3:8b, more tasks + held-out set, RAM/disk detection | Benchmark report vs 3/6 in 58 min, no regression | Part 1 ✅ v0.5.1; part 2 partial real-model run (stopped by owner; Qwen deferred) |
| v0.6 Desktop experience | Separate chat + promote-to-task; app icon/menu, readiness, single instance; diagnostics export; companion prototype; notifications | Chat can't use tools; companion reads state only; redacted export | ✅ Released as v0.6.0-beta (pre-release, 2026-12-09). Left: icon/menu/single instance, tray/notifications, companion UI |
| v0.6.x Terminal app | Interactive TUI over the shared core; honest needs_review status | Real-model task verified on Linux | ✅ TUI on branch `omni-tui` (D-040, D-041). Next: Textual full-screen redesign (owner choice 2026-12-10), worktree service |
| v0.7 Workflow engine | Schema, validator, stage execution, methodology selector with the ten authoritative methodologies | Each definition validated with run and failure tests | Planned |
| v0.8 Multi-agent + model orchestration | Roles, task graph, budgets, verifier; model registry; routing, cascade, critique | Demonstrated multi-role task with evidence and limits | Planned |
| v0.9 RACD + learning | FTS5 memory with provenance, distillation, memory UI, feedback labels, evaluation dashboard | Traceable retrieval; held-out eval; deletion works | Planned |
| v1.0 Platform | Installer, AppImage/deb, signing, verified updates, recovery, MCP connectors with permissions, CI scans | Clean-VM checklist on Windows and Linux | Planned |

Risks:
- Small local models are slow, and multi-agent strategies multiply the cost.
- Code signing needs a paid certificate (N11).
- The sandbox technology differs per OS (N12).
- Every milestone keeps a rollback path (feature flags, DB backup before migration).
