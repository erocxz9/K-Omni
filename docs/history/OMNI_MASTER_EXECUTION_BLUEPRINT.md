OMNI
Master Execution Blueprint
Superseded instructions (2026-12-06): all Pi CLI / Pi coding-agent instructions in this blueprint are superseded by DECISIONS.md D-039 and must not be followed. Claude Code does the work directly. The rest of the blueprint is unchanged.
Multi-session development · Subagentic orchestration · Roadmap v0.5c → v1.0
Document purpose: establish one durable source of truth for OMNI's product goal, remaining phases, engineering boundaries, independent Claude Code sessions, Git isolation, integration governance, quality gates and release acceptance. Every development session must use this blueprint and its task-specific handoff as its scope boundary.
Document control and authority
0. Terminal-first development operating model
All OMNI engineering, agent coordination, worktree management, testing, reviews, integration and release preparation are performed through terminal-based workflows. Claude Code CLI is the primary orchestrator. The already-installed Pi CLI is an available collaborating engineering agent and reviewer. OMNI itself remains a native desktop product; terminal-first describes how we build and operate the development process, not a requirement to remove OMNI's desktop UI.
0.1 Roles and authority
Claude Code CLI — Lead Orchestrator: owns task decomposition, approved architecture contracts, specialist-session briefs, integration queue, test gates, documentation and final handoffs.
Pi CLI — Collaborating Engineering Agent: provides independent architecture analysis, design critique, worktree/task planning, bounded implementation assistance and independent review. Pi does not automatically inherit Claude's conversation, credentials, permissions or context.
Git — source of truth: branches, commits, worktrees and reviewable diffs define the actual work completed. Chat transcripts and agent claims are not substitutes for repository evidence.
Human project owner — final authority: approves changes to product scope, shared contracts, security posture, destructive operations, merges to main, tags, releases and deployment.
OMNI runtime — separate product capability: Claude/Pi collaboration in the development process does not mean OMNI's own v0.8 multi-agent runtime is already implemented.
0.2 Terminal-only development requirements
Use terminal commands for launching Claude Code and Pi, inspecting repository state, creating worktrees, running tests, building packages, reviewing diffs and managing integration.
Do not require a browser-based IDE, web dashboard or GUI agent manager for the engineering workflow. GitHub web UI may be optional for viewing remote CI/release status, but terminal commands remain the primary control path.
Keep OMNI's end-user native desktop experience in scope for v0.6 and beyond; do not reinterpret terminal-first development as a CLI-only OMNI product.
Use separate terminal sessions and fresh agent contexts for independent workstreams. Prefer new sessions with concise task briefs over forking the long main conversation.
Use `tmux` or separate terminal tabs/windows if available, but do not make tmux a hard dependency. Record each session's working directory, branch and assigned task.
0.3 Pi capability discovery and safe integration
Before relying on Pi, inspect the installed executable, version, help output, configured models/providers, available extensions/skills and local configuration paths. Do not print or expose API keys, tokens or secrets.
Confirm Pi can access the intended repository/worktree and determine whether it supports the required read/edit/test tools. Report capability gaps instead of inventing commands or features.
Do not assume Pi can read Claude's session context or memory. Pass only a curated task brief, relevant architecture contracts and specific file references.
Use Pi first for independent review and bounded design work. Allow code edits only in its assigned worktree and file ownership boundary.
Do not let Claude and Pi edit the same working tree or shared files concurrently. Use separate worktrees/branches and integrate through reviewed commits.
Treat Pi output as untrusted engineering input: verify all claims, inspect diffs, run tests and apply the same security gates as human-written code.
If Pi requires a remote provider, disclose the provider and data-sharing implications. Prefer a configured local model when available; never assume a subscription grants API access.
1. Product north star
OMNI is intended to become a local-first, privacy-conscious, extensible AI desktop engineering environment. It should help a user understand a project, plan work, propose and review code changes, execute approved tools, validate results, retain useful project knowledge and coordinate specialist agents/models through transparent, permissioned workflows.
The product must remain useful on modest hardware, support optional remote providers without making them mandatory, and keep the user in control of consequential actions. It is not merely a chat wrapper, a collection of agents, or an unrestricted autonomous shell.
1.1 Product principles
Local-first by default; remote inference is optional, explicit and clearly identified.
Supervised autonomy: planning and low-risk analysis may be automated; consequential actions require policy checks and approval.
Evidence over claims: every completed task must show changed files, tests, outcomes and known limitations.
One consistent permission model across chat, tasks, companion, agents, tools and integrations.
Portable architecture: Kali Linux is a development environment, not a hard-coded runtime requirement; target Windows/Linux portability.
Resource-aware execution: support CPU fallback and avoid loading multiple large local models on constrained hardware.
Modular but not fragmented: stable interfaces, explicit ownership and a single integration authority.
User trust: visible activity, provenance, approvals, audit history, cancellation and recoverability.
2. Existing baseline and verification rules
Historical project material described v0.4.0 as a desktop app with a Next.js UI, Python agent backend, local/remote model providers, SQLite history, safe test runners, workspace jail, loopback API protections and Windows/Linux packaging. A later Claude report supplied by the owner claimed v0.5.0 introduced schema versioning, interrupted-task recovery, approval before test execution, append-only audit events and 149 passing tests. The owner subsequently confirmed v0.5b is already complete. These are reported facts, not independently verified repository facts.
Before work begins, each session must inspect the actual repository and record the branch, commit, tag, dirty state, tests, build status and release status. Never assume a milestone is unfinished merely because it appears in this roadmap.
3. Target product architecture
Desktop shell: native-feeling Windows/Linux app, first-run setup, tray, notifications, diagnostics and update path.
Experience layer: separate Chat and Task experiences; optional desktop companion; persistent sessions and history.
Orchestration layer: task manager, workflow engine, planner, bounded specialist agents, handoffs and model routing.
Agent execution layer: tool registry, policy enforcement, workspace boundaries, approvals, cancellation, timeouts and audit events.
Model layer: local providers and optional remote providers; resource-aware routing and inference strategies.
Knowledge layer: project memory, retrieval, provenance, context distillation and controlled feedback/learning.
Integration layer: skills/MCP and provider adapters with explicit schemas, permissions, timeouts and untrusted-output handling.
Persistence layer: versioned SQLite or other justified stores for tasks, sessions, workflow state, agent state, events and knowledge metadata.
4. User experience requirements
4.1 Chat and Task separation
Chat is for Q&A, planning, explanation and brainstorming. It must not execute tools or modify project files implicitly.
A user may explicitly promote a reviewed chat outcome into a task with a visible task specification.
Tasks show plan, scope, status, proposed changes, approvals, tool activity, tests and completion evidence.
Sessions are persistent, searchable and recoverable. Interrupted tasks must not silently replay side-effecting operations.
4.2 Desktop companion
Optional, movable, hideable and configurable companion with original visual identity.
States include idle, listening, thinking, working, awaiting approval, completed and error.
Quick chat and notifications use the same backend, task manager and permission model.
No silent microphone, screenshot, keystroke or window monitoring. Voice and other sensors require explicit activation and visible status.
Companion must not bypass approval, policy or workspace boundaries.
4.3 Native desktop and onboarding
Do not require users to manually open localhost pages or start backend servers; internal loopback APIs may remain implementation details if protected.
First-run wizard discovers hardware, offers model choices and user-approved downloads, explains local/remote privacy implications and runs diagnostics.
Windows installer and portable distribution; Linux AppImage and/or .deb where practical, retaining a portable archive where useful.
Updates must be verifiable, user-approved where appropriate, preserve data and support rollback.
5. Roadmap and phase acceptance
v0.5c — Execution reliability and trust foundation
Close remaining reliability gaps discovered by repository audit: crash during an individual tool operation, exact-action approval binding, audit-log integrity/tamper evidence, migration failure recovery, cancellation/timeouts and safe rollback.
Confirm approval is bound to task identity, exact command/action, arguments, working directory and relevant execution context; changed actions require fresh approval.
Distinguish append-only application behavior from tamper detection: define integrity verification, event chaining/signatures or another proportionate mechanism and test it.
Define crash semantics for operations with external side effects; never automatically replay uncertain side effects.
Acceptance: failure-injection tests, migration backup/restore tests, interrupted operation tests, approval-scope tests, audit verification/tamper tests, cancellation tests and documented recovery behavior.
v0.6 — Desktop experience and user interaction
Deliver separate Chat and Task experiences with explicit promotion from chat to task.
Deliver companion, tray integration, notifications, session/history UX, first-run setup, diagnostics and native desktop polish.
Maintain accessibility, low resource overhead, user-controlled visibility and clear activity/approval states.
Acceptance: chat produces no implicit side effects; task promotion is explicit; companion respects policy; persistence works across restart; supported platform package smoke tests pass.
v0.7 — Workflow and methodology engine
Inspect the repository's existing ten methodology definitions and preserve their exact names, semantics and intent. Do not replace them with invented examples or silently consolidate them.
Represent workflows as versioned definitions with IDs, stages, roles, dependencies, tools, permission levels, context policy, approval gates, validation and completion criteria.
Allow users to inspect and customize workflows within safe boundaries.
Support workflow transition during a task through a transition plan; preserve state and record the change.
Acceptance: all ten original definitions mapped; schema/version validation; workflow execution and transition tests; permission inheritance tests; UI inspectability; traceability.
v0.8 — Multi-agent and LLM orchestration
Implement bounded agent identities, lifecycle/state, scoped assignments, task graph, handoffs, shared state, conflict detection and auditable outputs.
Define roles such as planner/orchestrator, repository researcher, architect, implementer, test engineer, security reviewer and independent verifier.
Use parallel work for independent/read-only tasks; serialize conflicting writes. Bound retries, recursion, time, tool permissions and resource consumption.
Implement model coordination strategies: intelligent routing, sequential cascade, parallel inference where resources permit, critique-and-revise and evidence-based ensemble.
Treat LLM fusion as orchestration/coordination, not literal merging of model weights.
Integrate skills/MCP with explicit schemas, least privilege, timeouts, logging and untrusted-output treatment.
Acceptance: agent isolation, permission inheritance, concurrency/locking, bounded retry, cancellation, handoff provenance, model routing and failure recovery tests.
v0.9 — RACD, memory and controlled learning
Implement Retrieval-Augmented Context Distillation over approved project docs, architecture decisions, verified code facts and task history.
Track provenance, freshness, conflicts, relevance, retention and context budgets. Distilled context must retain source references and uncertainty.
Capture explicit user approvals, rejections, corrections and validation outcomes as feedback signals; do not assume every interaction is a training label.
Keep RACD distinct from RLHF, DPO, fine-tuning and model-weight updates.
Optional local/remote training must be curated, permissioned, evaluated on held-out data, versioned and reversible; no autonomous deployment of unvalidated weights.
Acceptance: retrieval provenance tests, stale/conflicting memory tests, context-quality evaluation, privacy controls, feedback dataset governance and rollback evidence.
v1.0 — Integrated platform, security and release
Integrate all accepted capabilities against stable contracts and resolve cross-feature regressions.
Complete threat model, security testing, privacy review, performance and resource testing, accessibility and supported hardware validation.
Validate clean install, upgrade, migration, data preservation, update integrity and rollback on supported Windows/Linux targets.
Complete documentation, support boundaries, known limitations, release checklist and requirements traceability.
Acceptance: every requirement has evidence or an approved disposition; release-blocking security issues closed; full test/build/package checks pass; owner approves release.
6. Cross-cutting requirements (apply to every phase)
7. Multi-session Claude Code development model
Use independent Claude Code sessions with fresh context windows for substantial workstreams. Do not fork the long main conversation if that copies its history. Each session receives a self-contained task brief and only the relevant project context.
7.1 Main integration orchestrator
Owns the canonical product goal, roadmap, task board, shared contracts and architecture decisions.
Verifies repository baseline and requirement status before assigning work.
Decomposes work, creates task briefs, assigns module/file ownership and manages dependencies.
Reviews agent evidence, resolves conflicts, runs integration tests and proposes merges.
Maintains the authoritative status of requirements and prevents scope drift.
Does not approve its own security-sensitive work without independent review; does not release without owner approval.
7.2 Specialist sessions
7.3 Parallelism and dependency rules
Can start in parallel: read-only architecture mapping, requirements traceability, threat modelling, test design, UX discovery and RACD research.
Can implement in parallel after contracts are approved: isolated UI components, workflow editor, independent test harnesses, documentation and provider adapters.
Must be serialized/centrally owned: database migrations, shared task/session models, execution engine, permission policy, audit schema, core API contracts and release/version changes.
v0.8 can be researched early, but implementation depends on stable task, workflow, agent-state and permission contracts.
v1.0 integration is a coordinated sequential gate, not a parallel coding stream.
7A. Terminal operating procedure and command templates
The following are illustrative templates. The orchestrator must first verify the actual repository path, default branch, installed commands and clean/understood worktree state. Replace placeholders with verified values; do not blindly execute commands against an unknown repository.
7A.1 Baseline inspection
pwd
git status --short --branch
git branch --show-current
git log -1 --oneline --decorate
git remote -v
claude --version && claude --help
pi --version && pi --help
7A.2 Worktree creation template
# Run from the verified repository; preserve any existing user changes.
git worktree list
git worktree add ../K-Omni-desktop -b feature/v06-desktop <verified-base-branch>
git worktree add ../K-Omni-workflows -b feature/v07-workflows <verified-base-branch>
git worktree add ../K-Omni-racd -b feature/v09-racd <verified-base-branch>
git worktree add ../K-Omni-security -b review/security-qa <verified-base-branch>

# Launch independent fresh sessions in their own worktrees.
cd ../K-Omni-desktop && claude
# In another terminal:
cd ../K-Omni-workflows && claude
# In another terminal:
cd ../K-Omni-racd && pi
# Security review can be read-only in its own worktree:
cd ../K-Omni-security && pi
7A.3 Review and integration template
# In each worktree:
git status --short
git diff --check
git diff --stat
git diff

# Commit only task-scoped, reviewed changes:
git add <explicit-reviewed-paths>
git commit -m "<scope>: <summary>"

# Main orchestrator reviews branch and integrates only after approval:
git log --oneline <verified-base-branch>..feature/<workstream>
git diff --merge-base <verified-base-branch> feature/<workstream>
# Merge/cherry-pick only after owner-approved integration plan and passing tests.
8. Git branch and worktree governance
Record the verified base commit and ensure the working tree is understood before creating worktrees. Never discard uncommitted user changes.
Create one branch and worktree per coding session; use read-only sessions for review wherever possible.
Assign explicit file/module ownership and list protected shared files in each task brief.
Do not have two sessions edit the same file or shared schema concurrently.
Every session reports branch, commit SHA, changed files, tests and handoff instructions.
Integrate via reviewed commits or pull requests. The orchestrator checks base divergence, migrations, API compatibility and test results.
Do not force-push, rewrite shared history, merge directly to release/main or publish tags/releases without owner approval.
After merge, update other workstreams' base references and require controlled rebase/merge; do not merge stale branches blindly.
8.1 Suggested branch naming
feature/v06-desktop-experience
feature/v07-workflow-engine
feature/v09-racd
review/security-qa
feature/v05c-reliability
8A. Claude–Pi collaboration protocol
Step 1 — Claude decomposes a roadmap milestone into bounded tasks and identifies shared contracts, dependencies and protected files.
Step 2 — Pi independently critiques the design or investigates a clearly scoped module using a concise brief, not the full Claude conversation.
Step 3 — Claude reconciles Pi's findings against repository evidence and approved requirements; disagreements become explicit decision items.
Step 4 — A designated implementation session works in its own worktree. Pi may implement only if explicitly assigned and the worktree is isolated.
Step 5 — The independent reviewer (Claude or Pi, not the implementer) reviews the diff and test evidence.
Step 6 — The main orchestrator integrates one workstream at a time, runs integration tests and updates traceability/task board.
Step 7 — The owner approves shared-contract changes, main-branch merges and releases.
8A.1 Standard brief to Pi
You are a collaborating engineering agent on OMNI.
Read only the task brief and the specific architecture references listed below.
Do not assume access to Claude's conversation or memory.
Task ID: <ID>
Milestone: <VERSION>
Objective: <ONE CLEAR OUTCOME>
Scope: <OWNED MODULES/PATHS>
Non-goals: <EXPLICIT EXCLUSIONS>
Base commit: <SHA>
Branch/worktree: <PATH AND BRANCH>
Contracts: <RELEVANT REFERENCES>
Permissions: <READ-ONLY / EDIT / TEST>
Acceptance criteria: <TESTABLE CONDITIONS>
Required handoff: findings, files changed, commit SHA, exact tests/results, risks, gaps and integration notes.
Do not edit outside assigned paths. Do not change shared contracts, security policy, dependencies or schemas without escalation.
Do not merge, tag, publish or release.
9. Standard task brief and handoff contract
9.1 Required task brief fields
Task ID, milestone and owner.
Objective, user value, scope and explicit non-goals.
Requirement IDs and acceptance criteria.
Current implementation status and evidence.
Relevant architecture contracts and decisions.
Relevant source paths and files.
Owned files/modules and protected/prohibited paths.
Prerequisites, dependencies and integration assumptions.
Allowed tools and permissions.
Required tests, commands and expected evidence.
Documentation updates and handoff format.
Stop conditions and escalation triggers.
9.2 Required completion report
Branch name and base commit; final commit SHA.
Summary of actual implementation.
Requirements completed, partially completed, deferred or unverified.
Files added/modified/deleted with rationale.
Tests executed, exact commands and actual results.
Build/package/security scan results.
Known defects, limitations and residual risks.
Schema/API/configuration compatibility notes.
Manual validation steps and screenshots/logs where useful.
Merge instructions and post-merge checks.
10. Integration and quality gates
11. Token, context and cost governance
Fresh sessions avoid carrying the main conversation history, but they still consume tokens reading their own task briefs, instructions, source files and tool outputs.
Subagents/sessions can lower the main session's context pressure while increasing aggregate token usage and duplicate exploration.
Do not assume separate sessions share context or usage budgets; check the active Claude plan and usage indicators.
Provide concise task briefs and load detailed references only when needed. Avoid copying full chat history into every session.
Use one shared baseline/architecture document and focused module briefs rather than repeated repository-wide summaries.
Ask agents to return concise evidence-based handoffs and store durable results in the repository.
Measure main-session context, each session's usage where visible, total usage, wall-clock time, rework and integration conflicts.
Use concurrency only when independent work and available usage/resources justify it. More sessions do not automatically mean faster or cheaper delivery.
12. Scope-drift prevention
Every task must reference one or more requirement IDs from the master traceability matrix.
Every task brief must state the product outcome and explicit non-goals.
Agents may recommend scope changes but cannot silently implement them.
Any change to the north star, phase scope, ten methodologies, security posture, data model, core API or platform support requires an architecture decision and owner approval.
Do not add frameworks, services, dependencies or abstractions without a documented need and trade-off.
Do not mark a requirement complete based only on code presence; acceptance evidence is required.
Keep a deferred-items register so postponed requirements are not lost.
At every milestone close, reconcile the task board, traceability matrix, ADRs, tests and release notes.
13. Architecture decision records and change control
Maintain an append-only or version-controlled ADR sequence. Each decision records context, options, decision, consequences, affected requirements, owner approval and superseded decisions. Agents must not overwrite historical decisions; create a new ADR when a decision changes.
Core data model, migrations and event/audit schema.
Task lifecycle, agent lifecycle and workflow contracts.
Permission model and approval semantics.
Model routing, concurrency and hardware/resource policy.
Memory/RACD provenance, retention and learning governance.
Supported OS, packaging, update and credential-storage strategy.
14. Required project documentation
README and installation/first-run guide.
Product requirements and roadmap.
Architecture overview and component/module map.
Architecture decision records.
Requirements traceability matrix.
Security architecture, threat model and permission matrix.
Agent/workflow contract specifications.
Data model and migration guide.
Model/provider configuration and resource guide.
RACD and memory provenance/retention specification.
Testing strategy and test evidence.
Developer contribution and multi-session worktree guide.
Operations, diagnostics, backup/recovery and troubleshooting.
Release checklist, changelog and known limitations.
15. Explicit non-goals and prohibited shortcuts
Do not turn OMNI into an unrestricted autonomous shell or remove approval gates for convenience.
Do not require paid remote APIs for core local-first functionality.
Do not merge model weights under the label of LLM fusion; initial fusion means orchestration.
Do not equate RACD with RLHF or autonomous fine-tuning.
Do not let companion, chat, subagents or MCP bypass the same policy engine.
Do not launch all phases as simultaneous independent implementations.
Do not optimize for agent count at the expense of correctness, security or integration quality.
Do not claim platform compatibility without actual test evidence.
16. Milestone exit dashboard
17. Immediate execution sequence
Main session verifies current repository baseline and v0.5b/v0.5c status.
Main session creates/updates CURRENT_BASELINE.md, ARCHITECTURE_CONTRACTS.md, REQUIREMENTS_TRACEABILITY.md, TASK_BOARD.md and ADR index.
Main session prepares self-contained briefs for Desktop, Workflow, RACD and Security/QA sessions.
Create separate worktrees only after verifying no user changes will be lost.
Launch two or three independent sessions first; do not launch every stream before dependencies are understood.
Keep v0.5c reliability and shared contracts under central ownership.
Review each session's evidence, integrate one branch at a time and update the task board.
Expand concurrency only after measuring the pilot's quality, total usage and integration cost.
At each phase closure, update traceability and obtain owner approval before moving to release-critical work.
18. Master instruction to every Claude Code session
You are working on OMNI, a local-first, privacy-conscious, supervised-autonomy AI desktop engineering environment targeting an integrated v1.0 release. This Master Execution Blueprint is the product-goal and governance source. Your task-specific brief defines your assigned scope. Do not infer authority from access to the repository. Do not expand scope, modify protected contracts, weaken security, overwrite another session's work, merge, tag, publish or release without explicit approval. Verify the actual repository state, preserve the ten methodology definitions, implement only assigned requirements, run and report real tests, document gaps, and return an evidence-based handoff. If a requirement conflicts with the current architecture or another approved requirement, stop and escalate with options and consequences.
Appendix A — Relationship between two kinds of agents
Terminal-first Claude Code CLI multi-session development is the engineering process used to build OMNI. OMNI's own v0.8 multi-agent runtime is a product capability. They are separate systems. Using multiple Claude Code sessions does not mean OMNI's runtime orchestration is implemented.
Appendix B — Open decisions to verify, not assume
Actual status and release commit of v0.5b and any v0.5c work.
Exact ten methodology names and definitions in the repository.
Current Claude Code support for worktrees, subagents, background sessions and any team orchestration features.
Credential storage implementation across Windows and Linux.
Code signing and update distribution strategy.
Exact minimum hardware support and model-specific resource profiles.
Final platform support matrix and packaging formats.
END — MASTER EXECUTION BLUEPRINT
Appendix C — First terminal-only setup run
From the existing OMNI repository, inspect `pwd`, `git status`, branch, latest commit and remotes. Do not reset, clean or stash without understanding the user's changes.
Verify `claude` and `pi` commands, versions and help output. Record available features; do not assume undocumented flags.
Inspect Pi configuration safely, redacting secrets. Determine whether its configured provider is local or remote.
Ask Claude to create/update the baseline, contracts, traceability matrix, task board and focused session briefs.
Start with a two-session pilot plus the main orchestrator: one implementation workstream and one independent reviewer. Add more sessions only after contracts and resource limits are clear.
Use separate worktrees and terminal tabs. Record session-to-branch mapping in TASK_BOARD.md.
After the pilot, compare main-session context, per-session context where visible, total usage, elapsed time, rework and integration conflicts.
Field | Value
Document | OMNI Master Execution Blueprint
Planning baseline | Project owner reports v0.5b completed; repository state must be verified.
Target | Integrated OMNI v1.0
Authority | This blueprint defines intent and guardrails; repository evidence defines implementation status.
Change control | Changes to product goal, phase scope, core contracts or security posture require owner approval.
Status vocabulary | Implemented / Partially Implemented / Not Implemented / Unverified / Deferred / Rejected.
Status | Meaning
Implemented | Code exists and relevant acceptance tests/evidence pass.
Partially Implemented | Some scope exists, but acceptance criteria remain unmet.
Not Implemented | No implementation found after relevant inspection.
Unverified | Claimed or observed but lacks sufficient code/test evidence.
Deferred | Intentionally postponed with owner-approved rationale.
Rejected | Explicitly removed from scope through an approved decision.
Domain | Mandatory requirements
Security and safe autonomy | Least privilege; explicit approvals; no silent privilege escalation; safe shell/tool policy; workspace boundaries; loopback/API protections; secret hygiene; prompt-injection resistance; auditability; safe handling of untrusted outputs.
Reliability | Timeouts, cancellation, crash recovery, deterministic state transitions, idempotency where possible, safe handling of uncertain external side effects, backups and rollback.
Resource management | Hardware detection, CPU fallback, context limits, model load/unload, bounded concurrency, VRAM/RAM monitoring and graceful degradation.
Portability | Avoid hard-coded Kali paths or assumptions. Keep OS-specific behavior behind adapters and test supported Windows/Linux paths.
Observability | Task/agent status, model/provider identity, tool activity, approvals, errors, timings and evidence; expose useful diagnostics without leaking secrets.
Privacy | Explicit local/remote choice, no undisclosed telemetry or sensor capture, clear retention and deletion controls.
Quality | Unit, integration, contract, regression, security, packaging and real-environment tests appropriate to each change.
Documentation | Update architecture, ADRs, requirements traceability, setup, security model, testing and release notes with each accepted milestone.
Session | Primary scope | Initial permissions | Boundary
A — Desktop | v0.6 experience | Read/edit in owned UI/desktop modules; tests | No shared task API/schema changes without approval.
B — Workflow | v0.7 methodology/workflow engine | Read/design first; edit isolated workflow modules after contract approval | Must preserve all ten existing methodologies.
C — RACD | v0.9 retrieval and learning design/components | Research/design; isolated implementation after memory contract approval | No model-weight training/deployment without separate approval.
D — Security/QA | Cross-cutting independent review | Read-only initially; tests only in approved isolated test branch | Cannot approve own implementation or alter production policy.
Main — Orchestrator | v0.5c, contracts, integration | Central implementation and integration authority | No automatic merge/release.
Gate | Exit criteria
G0 — Baseline | Correct base commit; clean/understood worktree; tests/build state recorded.
G1 — Scope | Task maps to approved requirements; non-goals and ownership clear.
G2 — Contract | Shared interfaces, schema and permission impact reviewed before implementation.
G3 — Implementation | Code stays within assigned scope; no unrelated refactor or weakened security.
G4 — Verification | Targeted tests, regression tests, static/security checks and build evidence pass.
G5 — Independent review | Reviewer other than implementer examines high-risk changes.
G6 — Integration | Orchestrator resolves conflicts, verifies base compatibility and runs integration suite.
G7 — Acceptance | Requirement traceability updated; owner approval for merge/release where required.
Milestone | Must be true before closure
v0.5c | Crash/approval/audit/migration/cancellation reliability verified; shared execution contracts stable.
v0.6 | Chat/task separation, companion, history, onboarding and desktop UX accepted.
v0.7 | Ten methodologies preserved; workflow definitions, execution, gates and transitions verified.
v0.8 | Bounded multi-agent runtime, LLM orchestration, MCP/skills and isolation verified.
v0.9 | RACD provenance, context distillation, feedback governance and controlled learning verified.
v1.0 | Integrated requirements traceability, security/reliability/performance/platform tests, docs and owner release approval.