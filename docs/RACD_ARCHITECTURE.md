# RACD architecture

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

**RACD = Retrieval-Augmented Context Distillation.** It retrieves relevant prior knowledge and compresses it into a short,
traceable context for a task. It does not change model weights and is not reinforcement learning.

Status: **Proposed** (v0.9; methodology #2, LM-02). Raw material exists today: session events in SQLite, including tool
calls, approvals, undo and test results.

## Layers
| Layer | Changes weights | Priority |
|---|---|---|
| Session memory | No | High |
| Project memory (conventions, decisions, verified facts) | No | High |
| RACD retrieval and distillation | No | High, after core orchestration |
| Feedback / evaluation | No | High |
| Offline training preparation | Not until a training run | Later |
| LoRA / DPO / RLHF experiments | Yes, in controlled experiments | Future |

## Pipeline
1. **Capture** from approved sources only: project docs, verified decisions, task summaries, accepted patches, test outcomes.
2. **Classify:** source, scope (workspace), time, provenance, confidence, sensitivity.
3. **Index** with SQLite FTS5 (lexical). Semantic search only if a measured need exists.
4. **Retrieve** within the workspace and privacy scope.
5. **Distil** to a token budget (small on 4096-token contexts), with links to source records.
6. **Flag** stale or conflicting facts instead of merging them.
7. **Record** what was retrieved and whether the task succeeded.

## User control
Memory can be inspected, edited and deleted per project, retention is configurable, and nothing is captured from outside the workspace.
