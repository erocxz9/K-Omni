# OMNI directive: reuse and gap matrix (OMNI-DIR-01)

> 2026-12-06. Branch `omni-dir-01-contracts` (worktree `K-Omni-directive`), cut from `4a938df`.
> Maps each area of the owner-authorized *Claude Code Operating Directive* to what the repository already has.
> **Labels:** reuse / adapt / extend / compose / build / reject. **Evidence:** [V] inspected or run today; [D] from an existing report.
> Approvals stay with the owner. There is no Codex channel in this session.

| # | Directive area | What exists today | Evidence | Decision | Gap |
|---|---|---|---|---|---|
| 1 | Verified baseline | Candidate on `d038-approval-safeguards`. Python suite 255 passed, 1 skipped; `uv lock --check` passes. | [V] | Reuse | Packaged-app build not run: no Node.js/npm in the build shell (release gate) |
| 2 | Reuse and gap analysis | `ARCHITECTURE_INTEGRATION_ASSESSMENT.md`, `PRODUCT_AUDIT_2026-12-05.md`, this file | [V] | Extend | Keep this matrix current as areas land |
| 3 | Provider and agent registry | `agent/providers.py` `PRESETS`: 16 sources (9 local, 7 remote) through 3 adapters (`openai`, `anthropic`, `ollama`). New `agent/registry.py` builds on it: 7 kinds kept apart; typed access routes, each with its own access type (local, API key, subscription, unknown), verification status and capabilities (tool use, streaming, headless, platforms, evidence); and 37 catalogue entries with no adapter (53 entries in all: 16 unit-tested, 36 unverified, 1 rejected). | [V] | Extend (done today) | No live provider test recorded, so nothing is marked "verified". Subscription sign-in for agent apps not designed. Catalogue access types unconfirmed. |
| 4 | Agent-to-agent task and review flow | One agent loop (`agent/loop.py`) with an independent final verifier (`project_verifier`). Older `core/orchestrator/graph.py` uses LangGraph planner and builder nodes. | [V] | Adapt later | No role or task-graph model in `agent/`. v0.8 work, not started. |
| 5 | Approval and permission automation | Policy (`agent/policy.py`), bound single-use approvals, D-038 folder lease, audit log, SEC-01/02 auth | [V][D] | Reuse | Delegating approvals to another agent is **not** built, and would cross a security boundary (owner gate) |
| 6 | SDLC engine | `docs/WORKFLOW_ENGINE.md` (proposed), 10 methodologies in `OMNI_SPEC` §5.4 | [V] | Build (v0.7) | No workflow schema or validator in code |
| 7 | Configurable learning | `learning/` (trace collector, DPO dataset distiller, a DPO "trainer" that only prepares a bundle and leaves a hook for TRL/unsloth), `evolution/registry` (model gate) | [V] | Adapt with care | Not connected to `agent/`. No TRL installed. No evaluation gate on `agent/`. Training stays opt-in and never automatic. |
| 8 | REA assessment | The REA plugin is installed in Claude Code and its MCP tools are listed in this session | [V] | Compose (analysis tool) | Not run on any target. Proprietary agent apps: public docs and interfaces only, no decompiling, no copying. Pi: not analysed or used (D-039). |
| 9 | Companion | `docs/COMPANION_DESIGN.md` (proposed). New `agent/companion.py`: events derived from `store.LIFECYCLE`, read-only state, persistence boundary, import guard | [V] | Build (contract done today) | Not wired into the service or the UI. No event bus yet. |
| 10 | Tests and docs | 255 tests on the candidate. This branch adds 32 contract tests. | [V] | Extend | — |
| 11 | Provider and feature backlog | Catalogue entries in `agent/registry.py` | [V] | Document | Adapters, live tests, OAuth and subscription flows |

## Not built today, and why

- **Live provider or agent calls:** excluded by the task scope. No keys are used, and nothing is billed.
- **New dependencies** (TRL, agent SDKs): each needs owner approval. TRL is only useful once training hardware and an evaluation gate exist.
- **Approval delegation to another agent:** a permission-boundary change, so it is an owner decision first.
- **Wiring the companion and registry into the UI and API:** next step, after review of the contracts.
