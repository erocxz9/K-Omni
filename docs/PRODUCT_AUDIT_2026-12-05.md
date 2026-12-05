# OMNI: Product architecture audit and engineering roadmap

> 2026-12-05. A read-only audit: **no application code changed**.
>
> **Evidence labels**
> - **[V]** verified in this session from the repository or by running it
> - **[R]** reported in earlier docs, not re-checked here
> - **[A]** assumption
> - **[Rec]** recommendation
>
> **Status labels:** Implemented · Partial · UI Missing · Backend Missing · Unverified · Deferred.
>
> **Authoritative inputs:**
> - OMNI_SPEC §5.4: the ten methodologies, quoted verbatim below
> - the owner's Master Product Requirements, via AUDIT_2026-12-05.md
> - this brief
>
> This document reconciles those inputs against the code. It does not replace them.

---

## 1. Current baseline (verified)

### Git

| Item | State |
|---|---|
| `main` | `b4fc786`, 1 commit ahead of `origin/main` (`d843bc4`). Not pushed. [V] |
| `v0.6-first-run-wizard` | `f9a8018` = `b4fc786` + 1 commit (fast-forwardable). Not merged. Checked out in the main folder. [V] |
| `feature/v05c-reliability` | `d749455`, worktree `../K-Omni-v05c`, clean, **already merged into main** [V] |
| `review/security-qa` | `18021e4`, worktree `../K-Omni-review`, clean, **already merged into main** [V] |
| Untracked local folders | `_handoff/`, `build/`, `dist/`, `build_win.log`, `memory/`: not tracked (git-ignored or empty) [V] |

### Tests

- Full suite: **200 passed, 1 skipped** on the wizard branch, with a real Python on PATH [V].
- Without a real Python on PATH, 3 tests fail. This is environmental [V].
- `test_api_reports_history_error_and_restores` failed once. It then passed in 4 full runs and repeated isolated runs. **The cause is unexplained** [V].
  - **Leading hypothesis [A]:** backup and kept-file names have one-second resolution (`int(time.time())` in `agent/store.py:132,169`), and the Windows file lock timing is not deterministic. Not proven.

### Shipped application

- The exe entry point is `omni_desktop.py`.
- PyInstaller collects only `agent/`, `benchmarks/`, `uvicorn` and `webview` (`omni.spec:4-12`) [V].
- From the older tree it uses only `core/workspace/jail.py`, via `agent/tools.py:13` [V].
- **API surface:** 35 routes in `agent/api.py` [V].
- **UI:** a single page (`ui/app/page.tsx`) with seven components [V]:
  - Chats/Tasks sidebar
  - SettingsDrawer
  - DiagnosticsDrawer
  - SetupWizard
  - PromoteDialog
  - Transcript
  - MetricsBar

### The key structural finding

The repository holds **two products**:

1. **The shipped OMNI** (`agent/` + `ui/` + `omni_desktop.py`): a supervised single-agent coding assistant with chat. It is local-first and reliability-hardened.
2. **An unshipped older "control plane"** (`core/`, `learning/`, `evolution/`, `mcp_servers/`, `dashboard/`, `omni_app.py`, `skills/`; about 2,000 lines). It contains:
   - a LangGraph planner → builder/verifier → CI pipeline (`core/orchestrator/graph.py`)
   - a self-builder (`core/orchestrator/self_builder.py`)
   - a LiteLLM gateway (`core/gateway/router.py`)
   - skills and connectors CRUD (`core/workspace/extensions.py`)
   - a DPO preference-pair "distiller" (`learning/racd/distiller.py`)
   - a QLoRA DPO bundle generator (`learning/rlhf/dpo_trainer.py`)
   - a model registry with a deployment gate and canary (`evolution/registry/*`)
   - four MCP-style tool servers, including `kali_shell` (runs commands, optionally via Docker)
   - a separate HTML dashboard on port 8090 (`dashboard/app.py`)

   It has tests (`tests/test_orchestrator.py`, `test_learning.py`, `test_mcp_servers.py`, `test_gateway_registry.py`, `test_control_plane_api.py`). It is **not reachable from the shipped app**, has no UI in it, and depends on LangGraph and LiteLLM. CLAUDE.md says to avoid LangGraph "without demonstrated need" [V].

Much of what the vision asks for (orchestration, RACD, learning, model registry, connectors, skills, MCP) therefore exists **only as unshipped backend modules**. By the rule in this brief, those are **not application features**.

---

## 2. Capability audit by area

| # | Area | What exists (evidence) | Status |
|---|---|---|---|
| 1 | Desktop application | See 2.1 | **Partial** |
| 2 | AI companion | See 2.2 | **Backend Missing / UI Missing** |
| 3 | Agent orchestration | See 2.3 | **Backend Missing** (shipped); prototype only (unshipped) |
| 4 | Agent and model fusion | See 2.4 | **Backend Missing** |
| 5 | Learning methodologies (10) | See 2.5 | **Partial**: 1 of 10 working, others missing |
| 6 | RACD and controlled learning | See 2.6 | **Backend Missing** (shipped); prototype pieces unshipped |
| 7 | Connectors and skills | See 2.7 | **UI Missing**; shipped backend missing |
| 8 | Model management | See 2.8 | **Partial** |
| 9 | Performance and intelligence metrics | See 2.9 | **Partial** |
| 10 | Workflow deployment | See 2.10 | **Backend Missing** |

### 2.1 Desktop application [V]

**What exists:**
- pywebview window (`omni_desktop.py:242`)
- a token-protected loopback server: users never manage localhost
- a WebView2 check
- a native folder picker
- the first-run wizard (branch)
- Diagnostics
- packaged as Windows onedir zip / Linux tar.gz through CI on a `v*` tag

**What's missing:**
- installer: Inno/WiX and AppImage/deb are only *Proposed* in `PACKAGING_AND_DISTRIBUTION.md:29-36`
- code signing (N11)
- update check and verification
- tray
- notifications
- single instance
- app icon and menu

### 2.2 AI companion [V]

- Design only: `docs/COMPANION_DESIGN.md`.
- `grep companion|tray|notif` over `agent/` and `ui/` finds only an unrelated string.
- No event or notification bus for other surfaces: events are per-session, polled over SSE.

### 2.3 Agent orchestration [V]

**Shipped:**
- one agent loop (`agent/loop.py`) with one model at a time, a global lock (`service.py` `_lock`) and queued tasks
- no sub-agents, roles, decomposition or parallelism

**Unshipped:** the LangGraph planner/builder/verifier/CI graph. It is a fixed pipeline, not user-defined agents, and has no approval gates matching the shipped policy model.

### 2.4 Agent and model fusion [V]

- **Shipped:** one model per task. The provider abstraction (`agent/providers.py`, 16 presets) is the right foundation.
- **Missing:** routing, cascade, critique, consensus, synthesis and disagreement tracking. `core/gateway/router.py` only resolves LiteLLM parameters.
- No model-weight fusion exists. None should be claimed.

### 2.5 The ten methodologies [V]

The definitions in OMNI_SPEC §5.4 are authoritative. Names are quoted exactly below (section 4.5).

- **#4 (test-driven verify and retry)** exists in the shipped app:
  - `_may_verify`, project verifier and `tests_approved` in `agent/loop.py` and `agent/service.py`
- `grep` finds nothing for best-of-N, reflexion, tree search, retrieval or methodology in `agent/` or `ui/`.
- There is no methodology selector (LM-15).

### 2.6 RACD and controlled learning [V]

**Shipped:**
- the SQLite store has sessions, events, conversations, audit and benchmark tables
- no FTS5, retrieval, distillation, feedback capture, datasets, experiments or rollback

**Unshipped:**
- DPO pair recording and "distillation" (actually trace → DPO pairs, not RACD as spec'd)
- QLoRA bundle export
- registry gate with canary

None of this is wired to approvals or undo in the shipped app.

### 2.7 Connectors and skills [V]

**Shipped:** none.
- `skills/` holds six markdown skill files, unused by `agent/`.
- No MCP client exists in `agent/`.

**Unshipped:**
- skills and connectors CRUD router (`core/workspace/extensions.py`)
- four MCP-style servers, one of which runs shell commands (`mcp_servers/kali_shell`)

### 2.8 Model management [V]

**Implemented:**
- Ollama plus OpenAI-compatible local servers and remote presets; remote is opt-in (`allow_remote`, D-016)
- keys come from environment variables only
- model list and pull
- GPU, VRAM, RAM and disk-aware context planning (`agent/gpu.py`)
- low-memory warnings

**Missing:**
- capability registry
- capability-based routing
- fallback between models or providers
- keychain (N10)

### 2.9 Performance and intelligence metrics [V]

**Implemented:**
- per-task MetricsBar: tokens, tok/s and estimated context
- benchmark harness: CLI `python -m benchmarks`, quick/full/heldout sets, results stored in `bench_runs` / `bench_results`
- CI runs the fake-model benchmark

**Missing:**
- any API or UI for benchmark history, pass rates, regression tracking or cost
- per-methodology and per-agent attribution
- latency percentiles

**Reasoning quality:** there is no ground-truth measure. Only tests passing.

### 2.10 Workflow deployment [V]

- No templates, saved agent configurations, workflow designer or deployment.
- `WORKFLOW_ENGINE.md` is Proposed only.

---

## 3. Requirements traceability matrix

Columns:
- **ID:** existing IDs where they exist; new `OMNI-*` IDs are **[Rec]**
- **P:** priority, P0 (blocking) to P3
- **Evidence:** file:line or test
- **Milestone:** target milestone

Status and acceptance criteria are given for each row.

### Desktop (DESK)

| ID | Requirement | P | Evidence | Status | Missing | Acceptance criteria | Milestone |
|---|---|---|---|---|---|---|---|
| DESK-001 | Native window, no manual localhost | P0 | `omni_desktop.py`; exe test 2026-12-05 | Implemented | — | Launch the exe; the window opens; the API rejects requests without the token | v0.6 ✔ |
| DESK-010 | First-run wizard | P1 | `ui/components/SetupWizard.tsx`; 3 tests; click-through | Implemented (branch, unmerged) | Runtime detection beyond Ollama | Fresh config shows the wizard; configured users don't; Finish persists | v0.6 |
| DESK-011 | Diagnostics plus restore | P1 | `/diagnostics`; smoke test | Implemented | Restore path not clicked end-to-end in the UI | A forced migration failure shows Restore; restore works; a restart is requested | v0.6 |
| DESK-012 | Single instance, icon, menu | P2 | none | Backend Missing | Instance lock, icon asset, menu | A second launch focuses the first window | v0.6 |
| DESK-013 | Tray and notifications | P1 | none | Backend Missing | Event bus, tray (pystray or webview), OS toasts, quiet hours | A task finishes in the background → one toast; an approval request → a toast with Open | v0.6 |
| DESK-020 | Installer, Windows | P1 | PACKAGING doc (Proposed) | Backend Missing | Inno Setup script; WebView2 bootstrap; uninstall | Clean VM: install → run → uninstall leaves only user data (on request) | v1.0 |
| DESK-021 | AppImage | P2 | Proposed | Backend Missing | Build recipe | Runs on Ubuntu 22.04 clean VM | v1.0 |
| DESK-022 | Update check, verified, user-approved | P2 | `UPDATE_AND_RECOVERY.md` (Proposed) | Backend Missing | Release manifest, SHA-256 or signature check | A tampered asset is refused; no update without a click | v1.0 |

### Companion (COMP)

| ID | Requirement | P | Status | Missing | Acceptance criteria | Milestone |
|---|---|---|---|---|---|---|
| COMP-001 | Optional companion window showing idle/working/waiting/done/error | P2 | Backend Missing + UI Missing | Shared event bus, second window, state mapping | Off by default; state matches tasks within 1 s; uses under 50 MB RAM | v0.6 (prototype) |
| COMP-002 | Approvals and quick actions from the companion | P2 | Missing | Same approval endpoint and binding (approval_id) | No new permission; approving there equals approving in the app; audit shows the surface | v0.7 |
| COMP-003 | Privacy: no screen or keyboard capture; quiet hours | P1 | Design only | Settings | Code review plus test: no capture APIs imported | v0.6 |

### Orchestration (ORCH)

| ID | Requirement | P | Evidence | Status | Missing | Acceptance criteria | Milestone |
|---|---|---|---|---|---|---|---|
| ORCH-001 | Role-defined agents (planner, implementer, tester, reviewer, verifier) | P1 | Unshipped `core/orchestrator/graph.py` | Backend Missing | Role registry in `agent/`, using the shipped loop and policy | Each role has tools, model and budget; a role cannot exceed the task's permission mode | v0.8 |
| ORCH-002 | Task decomposition and task graph | P1 | none (shipped) | Backend Missing | Plan schema, persisted graph, UI | A plan is shown and editable before run; each node has a status and audit entry | v0.8 |
| ORCH-003 | Handoffs with structured state | P1 | none | Backend Missing | Handoff schema | Handoffs saved and replay-inspectable; no free-text-only handoff | v0.8 |
| ORCH-004 | Parallel sub-agents | P2 | none | Deferred on 8 GB | Scheduler aware of one model | On 8 GB: serialised, with no concurrent model loads; parallel only when the resource plan allows | v0.8 |
| ORCH-005 | File-conflict control between agents | P0 (when ORCH ships) | none | Backend Missing | File lease or lock per node | Two agents cannot edit the same file concurrently (test) | v0.8 |
| ORCH-006 | Cancellation and recovery across the graph | P0 | Single-task Stop and interrupt [V] | Partial | Graph-level | Stop cancels all nodes in ≤1 s; restart marks the graph interrupted | v0.8 |

### Fusion (FUSE)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| FUSE-001 | Model registry: capabilities, context, locality, hardware, latency | P1 | Backend Missing (unshipped `evolution/registry` covers versions, not capabilities) | Registry populated from providers plus measured runs; visible in UI | v0.8 |
| FUSE-002 | Routing by role and capability | P1 | Missing | Route decision logged with reason; the user can override | v0.8 |
| FUSE-003 | Cascade (small → large on failure) | P2 | Missing | Escalation only on a measurable failure (tests or schema); logged | v0.8 |
| FUSE-004 | Critique and revise | P2 | Missing | Critic output stored; revision kept only if tests don't regress | v0.8 |
| FUSE-005 | Consensus or synthesis with disagreement record | P3 | Missing | Disagreements shown; synthesis cites sources | v0.8+ |
| FUSE-006 | No weight-fusion claims | P0 | Holds today | Docs and UI say "orchestration" | always |

### Methodologies (LM)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| LM-15 | Methodology selector (the 10 below) | P1 | Backend Missing + UI Missing | Per task: selection shown, cost estimate, incompatibility warnings; every run records the methodologies used | v0.7 |
| LM-01..14 | Per section 4.5 | — | See section 4.5 | Each measured on the evaluation dashboard (AC-17) | v0.7–v0.9 |

### RACD and learning (RACD)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| RACD-001 | Retrieval over approved sessions and decisions (FTS5) with provenance | P1 | Backend Missing | Each retrieved item shows source id and date; stale or contradictory items flagged | v0.9 |
| RACD-002 | Distil to a bounded context package | P1 | Missing | Package within its token budget; the run records which memories were used | v0.9 |
| RACD-003 | Feedback capture from approve/deny/undo/correction | P1 | Unshipped prototype (`learning/racd/distiller.py`) | Every record is reviewable and deletable in the UI | v0.9 |
| RACD-004 | Datasets, experiments, versions, rollback | P2 | Unshipped prototype (`evolution/registry`) | Promotion only through the evaluation gate (LM-08); one-click rollback; audit entry | v0.9 |
| RACD-005 | No autonomous weight updates | P0 | Holds (training never runs automatically) | Training requires an explicit owner action plus gate pass | always |

### Connectors, skills and MCP (CONN)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| CONN-001 | Skills registry (load, list, enable per task) | P1 | UI Missing; shipped backend missing (`skills/*.md` exist; unshipped CRUD) | Skills listed; enabled skills shown in the task's access summary; token budget respected | v0.7 |
| CONN-002 | MCP client for user-configured servers | P1 | Backend Missing | Each MCP tool goes through the same policy (allow/ask/deny) and the audit; off by default | v0.8 |
| CONN-003 | Connector auth | P1 | Missing | Secrets in env or keychain (N10) only; never in SQLite or logs (test) | v0.8 |
| CONN-004 | Tool execution monitoring | P1 | Partial (op journal plus audit for built-in tools) [V] | MCP and connector calls appear in the same journal | v0.8 |
| CONN-005 | Decide the fate of `mcp_servers/kali_shell` | P0 | Unshipped; runs shell commands | Removed or quarantined behind policy before any MCP work ships | v0.7 |

### Models (MODEL)

| ID | Requirement | P | Evidence | Status | Milestone |
|---|---|---|---|---|---|
| MODEL-001 | Local and remote providers; remote opt-in | P0 | `providers.py`, `settings.allow_remote` | Implemented | ✔ |
| MODEL-002 | Resource-aware execution | P0 | `gpu.py`, low-memory errors | Implemented | ✔ |
| MODEL-003 | Fallback provider or model | P2 | none | Backend Missing | v0.8 |
| MODEL-004 | Keychain credentials | P2 | N10 open | Deferred (owner decision) | v1.0 |

### Metrics (METR)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| METR-001 | Benchmark history API and dashboard | P1 | UI Missing (harness and tables exist [V]) | Pass rate per set, model, methodology and date; held-out shown separately | v0.7 |
| METR-002 | Task success, latency and token dashboards | P1 | Partial (per-task only) | Aggregates over history; p50/p95 latency | v0.7 |
| METR-003 | Regression tracking | P1 | Missing | A drop larger than the noise threshold on the same seed set is flagged | v0.7 |
| METR-004 | Cost (remote providers) | P2 | Missing | Uses provider usage fields; local cost shown as 0 | v0.8 |
| METR-005 | Agent and methodology contribution | P2 | Missing | Per-node attribution in multi-agent runs | v0.8 |
| METR-006 | Accuracy from ground truth only | P0 | Holds (tests decide) | No model-reported confidence used as accuracy | always |

### Workflows (WF)

| ID | Requirement | P | Status | Acceptance criteria | Milestone |
|---|---|---|---|---|---|
| WF-001 | Saved agent configurations and templates | P1 | Backend Missing | Save, load and duplicate; versioned | v0.7 |
| WF-002 | Workflow definition (stages, gates, validation) | P1 | Backend Missing | YAML or JSON schema validated; the user can inspect it before run | v0.7 |
| WF-003 | Supervised deployment | P2 | Missing | A deployed workflow still asks per the permission mode; can be stopped | v0.8 |

### Chat (carry-over, v0.6)

| ID | Requirement | P | Status |
|---|---|---|---|
| CHAT-001..004, 006, 007 | Chat without tools, saved, promote, ask about a task | P0 | Implemented [V] |
| CHAT-005 | Access summary inside running tasks | P1 | UI Missing |

---

## 4. Interface and navigation proposal [Rec]

Today the app has one screen with two tabs plus drawers. Proposed: a **left navigation rail** with nine destinations. Each page talks only to `agent/api.py` services, and every page shows *what is running, why, and with what permission*.

```
┌──────┬──────────────────────────────────────────────────────┐
│ ◉    │ Overview: running/waiting tasks, approvals queue,    │
│Overview  recent results, model in use, resource meter       │
│ 💬   │ Chat: conversations (exists)                         │
│ ⚒    │ Tasks: transcript, diffs, approvals, metrics (exists)│
│ ⛓    │ Agents & Workflows: templates, roles, plan graph,    │
│      │   methodology picker, run monitor                    │
│ 📚   │ Knowledge & Learning: RACD sources, feedback review, │
│      │   datasets, experiments, gate/rollback               │
│ 🧠   │ Models: providers, registry, routing rules, hardware │
│ 🔌   │ Connectors & Skills: skills, MCP servers, per-tool   │
│      │   permissions, call log                              │
│ 📈   │ Evaluation: benchmarks, pass rates, regressions,     │
│      │   latency/tokens/cost, methodology comparison        │
│ ⚙    │ Settings · Diagnostics · Security & audit · Companion│
└──────┴──────────────────────────────────────────────────────┘
```

**Rules:**
- **One permission model everywhere.** Every surface (chat, task, agent node, connector call, companion) shows the same "access summary" chip, built from one backend function.
- **Pages appear when their backend ships.** No placeholder pages that pretend to work.
- **Overview's approvals queue is the single place to act** on pending approvals. The companion and tray only link to it.
- **Order of build:**
  1. Overview and Evaluation: data exists today
  2. Agents & Workflows
  3. Models
  4. Connectors
  5. Knowledge

---

## 4.5 The ten methodologies: authoritative names and status

Names are from OMNI_SPEC §5.4, unchanged.

| # | Methodology (exact name) | Built from | Status | Note |
|---|---|---|---|---|
| 1 | RLHF (preference learning) | LM-06, LM-07, LM-09 | Backend Missing (unshipped DPO bundle prototype) | Training is never automatic; tier depends on hardware |
| 2 | RACD (retrieval-augmented context distillation) | LM-02 | Backend Missing | The unshipped "distiller" makes DPO pairs. It is **not** LM-02; rename it to avoid confusion [Rec] |
| 3 | In-context learning & skills | LM-01, PL-02 | Backend Missing (skill files exist, unused) | |
| 4 | Test-driven verify & retry | LM-03 | **Partial**: verify and retry exist; best-of-N (N≤3) does not | Only methodology working today |
| 5 | Self-consistency / best-of-N | LM-10 | Backend Missing | RAM-limited: serial generations on 8 GB |
| 6 | Reflexion (lessons from failures) | LM-11 | Backend Missing | Needs per-project memory (RACD storage) |
| 7 | Plan-and-execute / modular decomposition | LM-12, §5.9 | Backend Missing | Shares the plan schema with ORCH-002 |
| 8 | Tree search over solutions | LM-13 | Backend Missing | High cost; behind a hardware check |
| 9 | Prompt & profile optimisation | LM-04 | Backend Missing | Needs METR-001 and held-out separation |
| 10 | Teacher→student distillation | LM-14 | Backend Missing | Needs a remote opt-in or a larger local model |

LM-05 (steering) and LM-08 (evaluation gate) apply on top of any combination. No definition was invented here.

---

## 5. Target architecture and dependencies [Rec]

```
UI (Next static) ── token-protected loopback ── agent/api.py
                                                   │
   ┌──────────────── shared services in agent/ ────┴────────────────┐
   │ policy (allow/ask/deny) · approvals (id+hash) · audit chain ·  │
   │ op journal · event bus (NEW) · resource scheduler (one model)  │
   ├────────────┬───────────────┬──────────────┬────────────────────┤
   │ chat       │ task loop     │ workflow     │ model registry +   │
   │ (exists)   │ (exists)      │ engine (NEW) │ router (NEW)       │
   │            │               │ → agents/    │ → providers.py     │
   │            │               │   roles (NEW)│   (exists)         │
   ├────────────┴───────────────┴──────────────┴────────────────────┤
   │ store (SQLite: sessions, events, audit, conversations,         │
   │   + workflows, plans, feedback, memories/FTS5, experiments)    │
   ├────────────────────────────────────────────────────────────────┤
   │ tool layer: built-in tools (exists) + skills + MCP client (NEW)│
   │   all through policy + journal + audit                         │
   └────────────────────────────────────────────────────────────────┘
   companion / tray (NEW) subscribe to the event bus; no own permissions
```

**Decision needed (D-037) [Rec]: what happens to the older control plane.**

| Option | Summary | Recommendation |
|---|---|---|
| (a) Port useful pieces into `agent/`, then remove the old tree | Pieces worth porting: registry gate logic, DPO pair format, skill loader, extensions schema. Drop LangGraph, LiteLLM and `kali_shell`. | **Recommended.** One architecture, one policy model. LangGraph/LiteLLM add weight with no demonstrated need. |
| (b) Ship it as is | — | Rejected: a second server, a second permission model, and a shell server |
| (c) Leave it in place | — | Keeps confusing "exists" with "works" |

Option (a) is reversible through git history.

**Critical path:**

1. Event bus
2. Workflow engine with plan schema
3. Role agents and model registry/router
4. Store extensions, FTS5 and RACD

Tray, companion, the Overview page and the methodology selector depend on step 1. Orchestration, methodologies 7 and 8, and the Agents page depend on step 2. Fusion depends on step 3. Learning depends on step 4.

**Independent of those:** METR-001 (evaluation dashboard) needs only an API over existing tables.

---

## 6. Milestone roadmap [Rec]

**v0.6 (finish): desktop.**
1. Merge the wizard (approval).
2. CHAT-005 access summary, built on a shared `access_summary()` function.
3. Event bus (internal publish/subscribe over existing session events plus SSE `/events`).
4. Tray and notifications.
5. Single instance, icon and menu.
6. Companion prototype (read-only status window, off by default).
7. CONN-005: quarantine `kali_shell`.

**v0.7: workflow and methodology engine.**
1. D-037 port, then a workflow schema (stages, gates, validation) and saved templates (WF-001/002).
2. Methodology selector LM-15. Ship #4 complete with best-of-N, #3 with skills and #6 Reflexion first: these are low cost on 8 GB.
3. Evaluation API and page (METR-001..003).
4. Navigation rail with Overview.

**v0.8: orchestration and fusion.**
1. Roles and task graph with file leases (ORCH-001..006).
2. Model registry and router, then cascade and critique (FUSE-001..004).
3. MCP client through policy (CONN-002..004).
4. Methodology #7.

**v0.9: RACD and learning.**
1. FTS5 memories with provenance (RACD-001/002).
2. Feedback review UI (RACD-003).
3. Evaluation gate and rollback (RACD-004, LM-08).
4. Methodologies #1, #2, #9 and #10; #8 behind a hardware check.

**v1.0: release.**
1. Installer and AppImage.
2. Signed or verified updates.
3. Keychain.
4. Clean-VM install, upgrade and uninstall tests.
5. Security review.
6. Comparative evaluation before any competitiveness claim.

**Deferred on current hardware:**
- real Qwen3 4b/8b benchmarks
- GPU saturation, large-context and multi-model stress tests
- parallel sub-agents beyond one loaded model

---

## 7. Acceptance and quality gates (every milestone)

- **Tests stay active:** fake-model, mocked-provider, security, integration, UI build and packaging (CI), plus a source-runtime smoke test of new UI.
- **No feature is "Implemented" until:**
  - it is reachable in the shipped app
  - it is covered by tests
  - it is documented
  - it is checked in a smoke test
- **For every agentic feature:**
  - a bounded budget
  - Stop works within 1 s
  - restart marks it interrupted, never replays it
  - every action has an audit entry
  - no permission escalation (test: the action is denied under Read-only)
- **Evaluation:** ground truth (tests, held-out sets) only.
  - Report the pass rate with run count and seed.
  - Compare against a baseline before claiming an improvement.

---

## 8. Risks, technical debt and owner decisions

**Risks and technical debt:**
1. **Two architectures.** The unshipped tree is tested and listed in `pyproject.toml`, which inflates the dependency set and makes it look like features exist. Decision D-037.
2. **`kali_shell` MCP server runs shell commands** outside the shipped policy. Unshipped, but present.
3. **Approval-time model lock:** a waiting task blocks chat and other tasks (exe test 2026-12-05). Needs a decision before multi-agent work.
4. **Unexplained flaky restore test:** one failure in about 6 full runs.
5. **Tests depend on a real Python on PATH:** 3 tests fail in a shell without one. CI is fine.
6. **Chat keeps a user message without a reply** when the model call fails.
7. **Stale worktrees:** two branches already merged, folders still present.
8. **Single-page UI** will not scale. The navigation rail must come before more features.

**Owner decisions:**

| ID | Decision |
|---|---|
| D-037 | Port then remove the older control plane (recommended), ship it, or keep it |
| D-038 | Release the model lock while a task waits for approval (recommended: yes, re-acquire on resume) |
| N10 | Keychain |
| N11 | Code signing |
| — | Pi model choice and Claude Code CLI install (Pi 1.8.0 is installed; its default `ollama/qwen3.5:2b` model is not, so Pi review is unverified) |
| — | Git integration sequence (below) |

---

## 9. Immediate next steps (all Git operations need approval)

1. **[Approval]** Fast-forward `main` to `f9a8018` (wizard). History is linear; nothing is rewritten.
2. **[Approval]** Push `main` (2 commits).
3. **[Approval]** Remove the two merged worktrees (`../K-Omni-v05c`, `../K-Omni-review`) and delete their local branches. Remote branches stay.
4. **[Approval]** Commit this audit on a `docs/product-audit` branch, or straight to `main`.
5. Owner decides D-037 and D-038.
6. Next work on separate branches, in this order:
   1. CONN-005 quarantine
   2. event bus
   3. CHAT-005
   4. tray and notifications
   5. evaluation API (METR-001)
   6. navigation rail

   Each gets tests, a smoke test and a review before asking to merge.
7. Optional: Pi independent review of this document once a Pi model is chosen and verified.
