# Learning and working methodologies (authoritative)

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

These are the **ten selectable methodologies** defined in [OMNI_SPEC.md](OMNI_SPEC.md) §5.4 (LM-15), copied verbatim. They
must not be renamed or replaced. The illustrative patterns in the master document §6.1 (standard, plan-first,
research-first, …) are **not** this set. If wanted, they can become workflow presets that combine these methodologies,
but only after an owner decision.

| # | Methodology | Kind | Built from | Relative cost | Status |
|---|---|---|---|---|---|
| 1 | RLHF (preference learning) | learning, changes weights | LM-06, LM-07, LM-09 | high (training) | ⬜ |
| 2 | RACD (retrieval-augmented context distillation) | learning, context | LM-02 | low | ⬜ |
| 3 | In-context learning & skills | working, context | LM-01, PL-02 | low | ⬜ |
| 4 | Test-driven verify & retry | working | LM-03 | medium | 🟡 basic form always on (test re-run before "done", 2 retries) |
| 5 | Self-consistency / best-of-N | working | LM-10 | medium–high | ⬜ |
| 6 | Reflexion (lessons from failures) | learning, memory | LM-11 | low | ⬜ |
| 7 | Plan-and-execute / modular decomposition | working | LM-12, §5.9 | medium | ⬜ |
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
- v0.7: each methodology becomes a validated workflow definition ([WORKFLOW_ENGINE.md](WORKFLOW_ENGINE.md)).
- Methodologies that need training are shown as "offline pipeline required" until v0.9+.
