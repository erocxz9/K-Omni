# OMNI documentation

Agents start with [AGENT_QUICK_START.md](AGENT_QUICK_START.md). The code and tests decide what is built; these pages describe it.

## Product
| Page | Holds |
|---|---|
| [PRODUCT_VISION.md](PRODUCT_VISION.md) | **What OMNI is and becomes:** the only product definition, every capability with its state, the autonomy model |
| [OMNI_PROJECT_BIBLE.md](OMNI_PROJECT_BIBLE.md) | Architecture decisions, contracts and the roadmap R0-R12. Only the owner changes it |
| [TASK_STATE.md](TASK_STATE.md) | What is done, open and next |
| [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md), [OMNI_SPEC.md](OMNI_SPEC.md) | Requirement IDs |

## Engineering
| Page | Holds |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How it is built, and which module does what |
| [CONTRACTS.md](CONTRACTS.md) | What every client can rely on: task states, events, approvals |
| [SECURITY_MODEL.md](SECURITY_MODEL.md) | Limits, approvals, sandbox, what is not covered |
| [TEST_STRATEGY.md](TEST_STRATEGY.md) | How it is tested, on each system by itself |
| [DECISIONS.md](DECISIONS.md) | Decisions from D-025 on; earlier ones in [OMNI_SPEC.md](OMNI_SPEC.md) §9 |
| [MASTER_ENGINEERING_DIRECTIVE.md](MASTER_ENGINEERING_DIRECTIVE.md) | The owner's engineering rules, word for word |

## Designs
Each page says what is built and what is proposed.

| Area | Page |
|---|---|
| Desktop, first run | [DESKTOP_APPLICATION.md](design/DESKTOP_APPLICATION.md), [FIRST_RUN_SETUP.md](design/FIRST_RUN_SETUP.md) |
| Chats and tasks | [CHAT_AND_WORKSPACE.md](design/CHAT_AND_WORKSPACE.md) |
| Workflows, methodologies, agents | [WORKFLOW_ENGINE.md](design/WORKFLOW_ENGINE.md), [LEARNING_METHODOLOGIES.md](LEARNING_METHODOLOGIES.md), [MULTI_AGENT_ARCHITECTURE.md](design/MULTI_AGENT_ARCHITECTURE.md) |
| Models and memory use | [LLM_FUSION.md](LLM_FUSION.md), [RESOURCE_MANAGEMENT.md](design/RESOURCE_MANAGEMENT.md) |
| Knowledge and learning | [RACD_ARCHITECTURE.md](design/RACD_ARCHITECTURE.md) |
| Companion | [COMPANION_DESIGN.md](design/COMPANION_DESIGN.md) |
| Packages, updates, recovery | [PACKAGING_AND_DISTRIBUTION.md](design/PACKAGING_AND_DISTRIBUTION.md), [UPDATE_AND_RECOVERY.md](design/UPDATE_AND_RECOVERY.md) |

`LLM_FUSION.md` and `LEARNING_METHODOLOGIES.md` stay in this folder because the app names them there.

## Other
- [DEMO.md](DEMO.md): a short demo of the terminal app · [benchmarks/](benchmarks/): stored results · [licenses/](licenses/): licence texts that ship with the app
- [history/](history/): old reports, plans and handovers. **Records of their date, never the current state.** Among them the [legacy review](history/LEGACY_REVIEW_2026-12-24.md), the [project history up to v0.4](history/PROJECT_HISTORY.md) and the [task log up to 22 December](history/TASK_LOG_TO_2026-12-22.md).
