# OMNI next-phase delivery plan

**Updated:** 2026-12-06  
**Delivery target:** Sunday, 6 December 2026, EOD  
**Authority:** `docs/TASK_STATE.md`, `docs/IMPLEMENTATION_ROADMAP.md`, `docs/history/DIRECTIVE_REUSE_GAP_MATRIX.md`, and the owner's OMNI operating directive.

This plan describes the next work; planned items below are not implemented merely because they appear here. Work stays cloud-first. Local LLM and hardware validation remains deferred until the cloud-first foundation is complete and handed over for user testing.

## Current checkpoint and evidence

| Area | Evidence and status | Review state |
|---|---|---|
| v0.6 chat/task foundation | CHAT-001..007, promotion flow, diagnostics, first-run wizard, SEC-01/02 and D-038 are documented across the branch chain; release/merge gates remain owner-controlled. | Existing work; use the stated task-specific verification, do not infer release readiness. |
| OMNI-DIR-01 contracts | Provider/agent registry and companion event contract are at `917c293`; documented as reviewed and committed on `omni-dir-01-contracts`. | Reuse. |
| OMNI-V06-COMP-02 | Read-only companion status API, off by default, current session status only; no UI, notification, persistence or telemetry. | Codex accepted backend/API and tests; later UI build is not part of that acceptance. |
| OMNI-CHAT-005 | Access summary captured at task start, policy-derived and display-only; transcript UI added. Focused tests previously passed 32/32. Claude's full run: 308 passed, 1 skipped, exit 0. Codex's independent full run: 305 passed, 3 legacy Git-init tests failed, 1 skipped; those exact three passed 3/3 in isolation. | Backend/API/tests accepted. UI build remains **unverified** because Node/npm were unavailable. Preserve the divergent test evidence; do not describe the Codex full-suite run as green. |
| OMNI-DIR-02 | Claude added `GET /api/agent/registry`, a new API test module and task-state notes. Claude reports 77 focused tests passed and 4 route tests passed. Candidate has 14 uncommitted paths. | **In review / paused.** Codex has not independently reviewed or rerun the 77-test set. |
| Candidate isolation | Branch `omni-v06-comp-02` is based on `917c293`. Claude reports `K-Omni-main` remains untouched with 14 dirty paths; confirm status before resuming work. | No commit, push, merge, tag, release or deployment is authorized by this plan. |
| Automation | The ten-minute Claude status heartbeat was deleted at the owner's request on 2026-12-06. | No scheduled polling until the owner resumes it. |

## Prioritized delivery sequence

### P0 — Close the current review checkpoint

| Task | Owner | Dependencies | Scope and boundaries | Completion criteria | Verification | Status |
|---|---|---|---|---|---|---|
| DIR-02-REV: review registry API | Codex | Claude checkpoint; candidate stable | Inspect the exact diff for `agent/api.py`, `tests/test_dir02_registry_api.py` and `docs/TASK_STATE.md`; check auth, serialization, key handling, response compatibility and registry truthfulness. No edits while reviewing. | Decision recorded as accepted or revision required, with exact evidence; candidate paths and `K-Omni-main` status recorded. | Independently run focused registry/API/security tests; inspect API schema and full diff. | Ready to resume |
| V06-UI-VERIFY: verify CHAT-005 UI | Codex/Claude | Approved Node/npm environment and existing UI dependencies | Run the existing UI build and a focused UI check. Do not install runtimes/dependencies or change lockfiles without the separate permission required for that operation. | Build/typecheck result recorded; transcript panel renders with live and historical task records and makes no permission changes. | `npm run build` in `ui/`; UI smoke check; preserve output and environment. | Blocked: Node/npm unavailable |
| EOD-REPORT: finalize evidence | Codex | Review checkpoint results | Update the EOD report with actual branch states, test outputs, review decisions, permission gates, incomplete work and next steps. Do not convert pending work to complete. | Report distinguishes verified, reported, unverified, blocked and deferred work. | Cross-check every claim against Git status, test output and accepted review notes. | In progress |

### P1 — Complete the v0.6 desktop foundation, without releasing it

| Task | Owner | Dependencies | Scope and boundaries | Completion criteria | Verification | Status |
|---|---|---|---|---|---|---|
| V06-RELEASE-CANDIDATE | Owner + Codex reviewer | Separate branch chain and working-tree inventory | Reconcile wizard → SEC-01 → SEC-02 → D-038 with the v0.6 candidate. Keep `K-Omni-main` and `omni-v06-comp-02` changes isolated until owner chooses integration. | One reviewable candidate with documented ancestry, no lost dirty work and a fresh full-suite result. | Diff review, full tests, UI/package build, source or packaged smoke test. | Owner gate; not authorized here |
| V06-SHELL | Claude implementer, Codex reviewer | Candidate integration decision | App icon/menu and single-instance behavior. Reuse existing desktop launcher and diagnostics; avoid touching session/schema/security contracts unless a scoped design change is approved. | Second launch focuses the running instance; menu actions have keyboard/accessibility labels; failures have a safe fallback. | Unit tests and Windows app smoke test; Linux behavior remains separately reported. | Planned |
| V06-TRAY | Claude implementer, Codex reviewer | V06-SHELL; status API | Tray controls and notifications for task state. Notifications must not expose task text or sensitive paths by default; approval remains in the main workbench. | Opt-in/off defaults are clear; permission-needed state is reliable; stop/open actions route to the existing app; no background agent or network access is added. | State-transition tests, privacy tests, manual Windows smoke test. | Planned |
| COMP-03: companion presentation | Claude implementer, Codex reviewer | V06-UI-VERIFY; V06-TRAY; approved UI contract | Add a small presentation layer over existing task/companion APIs. No tools, model, filesystem, microphone, screenshots or activity inference in the companion. | Shows idle/working/approval/completed/error states; links to main app; disabled by default; reduced-motion/static fallback and accessible labels. | Component tests, privacy/security review, manual app smoke test. | Planned |

### P2 — Build the permission and workflow foundation before autonomous execution

| Task | Owner | Dependencies | Scope and boundaries | Completion criteria | Verification | Status |
|---|---|---|---|---|---|---|
| PB-01: Permission Broker contract | Codex design/reviewer; Claude implementation after contract review | Current policy, approval IDs, jail and audit behavior inspected | Specify task-scoped grants, exact file/directory boundaries, approved command categories, session/agent identity, expiry, revocation, approval reason, audit history, denial/escalation, inheritance and non-self-approval. Reuse current `agent/policy.py`, `agent/commands.py`, `core/workspace/jail.py` and D-038 safeguards where suitable. | Contract names the authority source, deny-by-default rules, lifecycle and stable interfaces; no agent can approve its own request; no host-wide grant. | Threat model and contract tests first; negative tests for scope escape, expired/revoked grants, identity mismatch, inheritance and audit failure. | Planned; architecture gate |
| WF-01: workflow schema and validator | Claude implementer; Codex independent reviewer | PB-01 contract; task/session lifecycle contract; existing methodology source | Define versioned workflow/stage schema, input/output links, required capabilities, approvals, timeout, failure/rollback behavior and audit fields. Preserve all ten authoritative methodologies exactly. | Valid examples and invalid examples are specified; unknown fields, invalid references, unsafe permissions and invalid stage graphs fail closed. | Schema/validator unit tests, malformed-input and injection fixtures, compatibility/version tests. | Planned |
| WF-02: bounded workflow execution | Claude implementer; Codex reviewer | WF-01 accepted; permission broker implementation | Execute stages through existing task/session services. Pause for approvals; record stage transitions; honor cancellation, budgets and rollback; do not add hidden tools or bypass current approval gates. | A demo workflow runs end-to-end with a recorded plan, gated action, test stage, failure path and final review. | Offline integration tests with fake model and no Docker/network; audit assertions; UI/API smoke test. | Planned |
| WF-03: methodology selection surface | Claude implementer; Codex reviewer | WF-02 stable API | Let a user select/edit a methodology before task start; show its stages and required permissions. | User can inspect and confirm the workflow before execution; changes do not silently widen grants. | UI tests and end-to-end manual smoke test. | Planned |

### P3 — Expand orchestration and learning only after workflow evidence

| Task | Owner | Dependencies | Scope and boundaries | Completion criteria | Verification | Status |
|---|---|---|---|---|---|---|
| ORCH-01: agent roles and task graph | Claude implementer; Codex reviewer | Permission Broker, WF-02, registry API | Model roles, dependencies, budgets, verifier and handoffs. Reuse the provider/agent registry as a discovery inventory; unknown routes stay unavailable until independently verified. | One bounded multi-role workflow produces traceable evidence and enforces budgets, cancellation and scoped permissions. | Fake-provider integration tests, role-isolation tests, budget and failure tests; no live provider claims without a real test. | Planned |
| RACD-01: memory provenance and retrieval | Claude design first; Codex approves contract before implementation | Existing memory/retrieval audit; task and workflow evidence | Design source provenance, consent/retention, retrieval scope, corrections and deletion. Reuse existing FTS5/RACD components if they meet the contract. | A retrieval result can be traced to source and task; deletion removes indexed artifacts and is testable. | Provenance, access-boundary, deletion and held-out retrieval tests. | Planned |
| LEARN-01: feedback and evaluation | Claude design first; Codex reviewer | RACD-01 provenance; evaluation/benchmark harness | Add configurable preference/feedback workflows and evaluation records. RLHF, RLAIF, DPO/preference optimization, RL, SFT, distillation, RACD and workflow optimization remain distinct strategies with provenance and opt-in controls. | No strategy is claimed implemented by a selector or document alone; datasets have provenance/consent; held-out evaluation blocks promotion on regression. | Dataset lineage tests, leakage checks, held-out metrics, deletion and rollback tests. | Planned |

### P4 — Platform and release hardening

| Task | Owner | Dependencies | Scope and boundaries | Completion criteria | Verification | Status |
|---|---|---|---|---|---|---|
| PLAT-01: install/update/recovery | Claude implementer; Codex reviewer | v0.6 candidate integration; CI and security review | Installer, verified updates, rollback and recovery. Signing remains blocked on N11 certificate availability. | Clean-machine install/update/recovery documented and passes on supported targets. | Windows and Linux clean-VM checklist; signatures and update integrity verified; failure rollback tested. | Planned |
| PLAT-02: connectors and provider expansion | Claude implementer; Codex reviewer | Registry API; permission broker; official auth routes | Add connectors only for measurable demand; use official API/account authentication and least privilege. Provider lists remain discovery inventories. | Each connector has exact auth route, permissions, capabilities, verification evidence and revocation path. | Contract tests plus live integration only where credentials and authorization exist; no secrets in logs or registry. | Planned |

## Delivery constraints and risk controls

- The EOD goal is a verified vertical slice, not all v0.6 or the long-term OMNI vision. Current useful progress: chat/task separation, safeguards, companion status backend, task access summary and provider registry contract/API candidate.
- The v0.7 workflow engine is not a same-day release commitment. Permission scope and workflow contracts are architectural gates; execution comes only after those contracts and tests are accepted.
- Do not merge or release the v0.6 branch chain, commit candidate work, install Node/npm, change security permissions or use live cloud credentials without the corresponding owner authorization.
- Do not claim providers, learning strategies, REA-assisted engineering, app connectors or companion UI are verified based on catalogue/docs/scaffolding.
- Keep the registry, auth routes, agent/session/task interfaces, Permission Broker, audit schema and release/version work serialized. Parallel design/review is allowed only where file ownership is separate.
- When work resumes, review the paused DIR-02 diff first. Keep the current 14-path candidate intact; do not mix docs planning with an unreviewed code revision.

## Resume order

1. Review OMNI-DIR-02 independently and record a decision.
2. Resolve CHAT-005 UI build verification in an authorized Node/npm environment.
3. Finalize the EOD report with actual independent and implementer test evidence.
4. Ask the owner to choose whether to integrate the branch chain; no integration is implied by this plan.
5. After v0.6 integration and verification, start PB-01 design, then WF-01; defer workflow execution until both are accepted.