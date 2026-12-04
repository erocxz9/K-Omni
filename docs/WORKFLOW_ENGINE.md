# Workflow engine

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

Status: **Proposed** (v0.7). Today every task uses one fixed flow: the agent loop with a test re-run before "done".

## Workflow definition (versioned, validated data)
```yaml
id: test-driven-verify-retry        # stable
version: 1.0.0
name: Test-driven verify & retry
methodology: 4                      # index into LEARNING_METHODOLOGIES.md
use_when: [bug fix, small feature]
requires: [project test command detected]
stages:
  - id: understand   role: researcher   tools: [read, search]            outputs: [findings]
  - id: implement    role: implementer  tools: [read, search, edit]      needs: [understand]
  - id: verify       role: verifier     tools: [run_tests]               needs: [implement]
gates: [edit: per-change approval in Ask mode, run_tests: once per task]
context_policy: {racd: optional, budget_tokens: 800}
completion: [project tests pass, diff reviewed]
failure: {retries: 2, on_exhausted: blocked}
budgets: {max_steps: 25, wall_clock_s: 1800}
```

## Execution
- The engine runs stages in dependency order.
- Each stage runs the existing `Agent` loop with only that stage's tools, and every tool call passes through the existing policy and approval path.
- The task record stores the workflow ID, version, stage states and evidence.
- A validator rejects definitions with unknown tools, missing gates, cycles or permissions above the task profile.

## Tests (required)
- Every built-in definition must validate.
- A run test for each definition.
- Failure paths: a stage fails, retries are exhausted, the user cancels.
- Changing methodology mid-task produces a transition plan and asks before continuing.
