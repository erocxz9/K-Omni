# Product vision

> **This page is the product definition of OMNI** (owner, 24 December 2026, D-058). Status words describe `main` at `2ff47c3`; the code and tests decide what is built. Older descriptions ("a coding agent", "AI coding and orchestration platform") name one part of it.
> The [Project Bible](OMNI_PROJECT_BIBLE.md) stays authoritative for architecture decisions, contracts and the roadmap R0-R12. This page changes none of them.

## What OMNI is
**OMNI is a general-purpose, adaptive, autonomous AI operating environment. It integrates intelligence, reasoning, memory, development, execution, multi-agent orchestration, learning, automation and human-computer interaction.**

"Operating environment" means a place where AI work is planned, carried out, checked and remembered. It runs on Windows and Linux; it does not replace them.

**What it is today:** a local-first coding assistant with a native desktop app and a terminal app. It chats, plans and edits files in a copy of your project, and you merge the result. The rest of this page is where it is going, with the state of each part.

## Capability model
✅ built and tested · 🟡 partly built · 🔒 built, switched off · ⬜ planned

| Capability | State | Today | Still missing | Roadmap |
|---|---|---|---|---|
| Intelligence, planning and reasoning | 🟡 | An agent loop that reads, plans, edits and answers; time and step limits | Plans kept between tasks, reflection, following up on its own | R9 |
| Context, memory and knowledge | 🟡 | Saved chats and tasks, search, chat about a finished task | Project memory, knowledge sources, retrieval | R11 for RACD; project memory has no milestone |
| Software engineering | 🟡 | Edits in a copy, review, merge by file, undo; language detection | Running tests and builds, Git for the user | R3, R4; Git has no milestone |
| Workflows | 🟡 | Two built-in workflows with tools limited per stage | User-defined workflows, the other methodologies | R9 |
| Multi-agent orchestration | ⬜ | One agent at a time; several tasks wait in turn | Agent profiles, delegation, parallel work | R9 |
| Multi-model use | 🟡 | 16 local and online sources, one model per task | Routing, cascade, critique | R7, R8, R9 |
| RACD, feedback and evaluation | 🟡 | A benchmark with a scripted and a real-model mode | Feedback, retrieval and distillation, evaluation gate | R10, R11 |
| Model lifecycle | ⬜ | Download through Ollama, model details, memory planning | Registry with origin, licence and checksum; training; supervised promotion | R7, R10, R11 |
| Tools | ✅ | Read, search and edit files inside the project | – | – |
| Commands and tests by a task | 🔒 | Sandbox on Windows and Linux; nothing is run (D-048) | Limits, project packages, the owner's decision to turn it on | – |
| MCP, skills, connectors, APIs | ⬜ | Five guides in `skills/` that the app does not read | A loader, permissions, key storage | ADR-011; no milestone |
| Execution: local | 🔒 | The sandbox above | One contract for all ways to run programs | prepares R2, R8 |
| Execution: containers, remote, cloud, hybrid | ⬜ | Online *models* can be used, if allowed | Everything about running *programs* elsewhere | R2 for a worker; the others have no milestone |
| Adaptive preferences and response behaviour | 🟡 | Preferred language for new code | Response profiles, learned preferences | no milestone |
| Native desktop workspace | ✅ | Qt 6 window, approvals, review, tray, notifications | Dockable panels, layouts, themes | R3, R4 |
| Companion | 🟡 | A read-only status service in the core, off; a small text pet in the terminal app | The companion itself | R5 |
| Voice | ⬜ | – | Everything | R6 |
| Configuration, diagnostics, resources | ✅ | Settings, first-run setup, health checks, report export, memory advice | One setup page | R3, R4 |
| Security and permissions | ✅ | Path checks, policy, approvals bound to a window, audit log | Finer permissions per project and tool | part of every milestone |
| Cross-platform and capability discovery | 🟡 | Windows and Linux; hardware, languages and sandbox are detected | Other systems; detection of all tools and execution options | R12 for clean-install matrix |

"No milestone" means that the Bible's roadmap does not name it. Such work needs the owner's decision first; this page does not place it.

## Autonomy
**OMNI is autonomous by design. Human involvement is a setting, not a building block that every operation depends on.** Where its capabilities and your permissions allow, OMNI should start, continue and finish a workflow by itself.

Four questions stay separate, in the code, in the documents and on the screen:

| Question | Who answers | Example |
|---|---|---|
| **Capability:** can OMNI do this at all? | The product | "OMNI can edit files" |
| **Availability:** does it work here, now? | Detection on this computer, with the reason if not | "Ollama is not running" |
| **Permission and autonomy:** may OMNI do it, and how far without asking? | You | Ask first, Automatic, Read-only |
| **Security boundary:** what is never possible for a task? | The core and the operating system | Leaving the project folder; approving its own action |

A permission never creates a capability, a missing capability is never hidden behind a permission, and more autonomy never moves a security boundary. **Autonomy is not unrestricted execution.** A task cannot change any of the four answers.

**Today:** in *Automatic*, a task runs from start to end without a question, in its own copy. Three things always need a person: merging into your folder, which is how the copy protects it (D-056), promoting a model (ADR-012), and turning commands on (D-048). Changing any of them is a separate owner decision, not a consequence of this page.

## Principles
1. **Local first, hybrid by choice.** Essential use needs no account, no payment and no online service. Remote use is chosen, visible and never a silent fallback.
2. **Autonomous within limits you set.**
3. **Evidence over confidence.** Show files, changes, tests and tool output. "Done" is never taken from the model's words.
4. **One core.** Desktop, terminal and later voice or companion are clients of the same core and get no extra rights.
5. **Model and system independence.** Providers sit behind adapters. Limits come from detection, never from one developer's computer.
6. **Recoverable.** Changes can be reviewed, undone and traced.
7. **Private.** No hidden observation or transmission.
8. **Composable.** Workflows, skills and agents are versioned and can be inspected.

## Who it is for
First, developers working on their own projects, also on small laptops. The definition is wider than that: research, security work, automation and everyday knowledge work follow as capabilities arrive. Personal use comes first, teams later (R12).

## Not intended
- unrestricted control of the operating system
- surveillance or recording in the background
- a mandatory cloud service or paid API
- several large models at once on small computers
- calling orchestration "merging models", or RACD "training"

## How the roadmap serves this vision
The milestones and their order are in the [Bible](OMNI_PROJECT_BIBLE.md); what is done and open is in [TASK_STATE.md](TASK_STATE.md).

| Milestones | What they add to the vision |
|---|---|
| R0, R1 | A reliable base: shared contracts, one core |
| R2 | Work on a second computer |
| R3, R4 | The native workspace, and the same abilities in the terminal |
| R5, R6 | Companion and voice |
| R7, R8 | Models: origin, checks, choice, engines |
| R9 | Agents and larger workflows |
| R10, R11 | Learning, under supervision |
| R12 | Teams |

## Current, legacy, planned
- **Current:** `agent/` with the desktop and terminal apps. Which module does what: [ARCHITECTURE.md](ARCHITECTURE.md).
- **Legacy, still in the source:** the earlier web window (`ui/`, `--web`), the first terminal app (`agent/tui.py`) and a few old scripts.
- **Legacy, removed:** `core/`, `dashboard/`, `learning/`, `evolution/`, `mcp_servers/`, `omni_app.py` (D-049). They stay in the Git history. What they were worth: [LEGACY_REVIEW_2026-12-24.md](history/LEGACY_REVIEW_2026-12-24.md).
- **Planned:** everything marked ⬜ above. A plan is never described as working.
