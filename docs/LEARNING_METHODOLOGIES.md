# Learning and working methodologies (authoritative)

> **State:** two of the ten exist as built-in workflows. Checked against `main` at `2ff47c3` (24 December 2026). **Proposed** means not built. Requirement IDs: [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

These are the **ten selectable methodologies** defined in [OMNI_SPEC.md](OMNI_SPEC.md) §5.4 (LM-15), copied verbatim (the status column is current). They
must not be renamed or replaced. The illustrative patterns in the master document §6.1 (standard, plan-first,
research-first, …) are **not** this set. If wanted, they can become workflow presets that combine these methodologies,
but only after an owner decision.

| # | Methodology | Kind | Built from | Relative cost | Status |
|---|---|---|---|---|---|
| 1 | RLHF (preference learning) | learning, changes weights | LM-06, LM-07, LM-09 | high (training) | ⬜ |
| 2 | RACD (retrieval-augmented context distillation) | learning, context | LM-02 | low | ⬜ |
| 3 | In-context learning & skills | working, context | LM-01, PL-02 | low | ⬜ |
| 4 | Test-driven verify & retry | working | LM-03 | medium | 🟡 built-in workflow; its test runs are switched off (D-048) |
| 5 | Self-consistency / best-of-N | working | LM-10 | medium–high | ⬜ |
| 6 | Reflexion (lessons from failures) | learning, memory | LM-11 | low | ⬜ |
| 7 | Plan-and-execute / modular decomposition | working | LM-12, §5.9 | medium | 🟡 built-in workflow: plan, then execute |
| 8 | Tree search over solutions | working | LM-13 | high | ⬜ |
| 9 | Prompt & profile optimisation | learning, offline | LM-04 | medium (offline) | ⬜ |
| 10 | Teacher→student distillation | learning | LM-14 | high (offline) | ⬜ |

Steering from feedback (LM-05) and the evaluation gate (LM-08) apply on top of any combination.

## Terminology (master §9.4)
| Term | Meaning |
|---|---|
| RACD | Retrieval and compression of context. Not training. |
| RLHF | Human feedback → preference optimisation (DPO/ORPO/KTO) → LoRA → evaluation gate |
| DPO | One preference-optimisation algorithm |
| LoRA | Adapter weights |
| Evaluation | Measuring, never training |

Methodologies 1, 9 and 10 need offline pipelines. Model weights are never deployed without the evaluation gate and owner approval.

## Planned delivery
- Each working methodology becomes a validated workflow definition ([WORKFLOW_ENGINE.md](design/WORKFLOW_ENGINE.md)).
- Methodologies that need training are shown as "offline pipeline required" until R10 and R11.
