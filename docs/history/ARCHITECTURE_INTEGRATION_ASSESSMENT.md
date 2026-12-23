# OMNI: Architecture and integration assessment

> 2026-12-05. Assessment only: no application code changed, nothing committed, pushed, merged or deleted.
>
> **Evidence labels**
> - **[V]** verified in this session by reading the code or running it
> - **[A]** assumption
> - **[Rec]** recommendation
>
> **Authority:** OMNI_SPEC (including the exact methodology definitions in §5.4) is unchanged. Where this report disagrees with `docs/history/PRODUCT_AUDIT_2026-12-05.md`, this report is newer and the reason is stated (§2.1).

---

## 1. Verified repository baseline [V]

### Git

| Item | Value |
|---|---|
| Current branch / HEAD | `v0.6-first-run-wizard` @ `f9a8018` |
| Working tree | Clean, except two untracked docs: `docs/history/PRODUCT_AUDIT_2026-12-05.md` and this file |
| Remote | `origin` → `github.com/erocxz9/K-Omni` |
| `main` | `b4fc786`, 1 ahead of `origin/main` (`d843bc4`) |
| `v0.6-first-run-wizard` | `f9a8018` = `main` + 1 commit, fast-forwardable |
| `feature/v05c-reliability` | `d749455`, worktree `../K-Omni-v05c`, clean, merged into `main`; also on origin |
| `review/security-qa` | `18021e4`, worktree `../K-Omni-review`, clean, merged into `main` |

### Entry points

There are **two runtimes**, and this was not fully stated before:

| Runtime | Entry | Backend app | Serves |
|---|---|---|---|
| **Packaged exe** | `omni_desktop.py` (`omni.spec:11-12`) | `agent.api.router`, behind the `DesktopApp` token proxy | Static UI export plus `/api/agent/*` only |
| **Source run** (documented: `python scripts/start.py`) | `scripts/start.py:38-44` → `uvicorn dashboard.app:app` on port 8090, plus a Next.js server | `dashboard/app.py`, which **includes `agent.api.router`** (`dashboard/app.py:36`) and all the older routes | `/api/agent/*` (token-checked) **and** 15 older routes (`/api/plan`, `/api/approve/{id}`, `/api/stream/{id}`, `/api/skills`, `/api/connectors`, `/api/models`, `/api/models/select`, `/api/workspace`, `/api/desktop`, `/api/feedback`, `/api/distill`, `/api/self-build`, `/api/status`, `/api/build`, `/`) |

`scripts/launch_gui.ps1/.sh` and `omni_app.py` also start `dashboard.app`.

### Packaging

- `omni.spec` bundles `agent`, `benchmarks`, `uvicorn` and `webview` submodules, with entry `omni_desktop.py`.
- CI (`.github/workflows/omni-ci.yml`):
  - `uv sync --frozen`
  - `pytest -q`
  - fake-model benchmark (`--set full`)
  - release job on `v*` tags

### Modules reachable from the exe

Measured by importing the exe's modules:
- `agent.*`: api, chat, commands, events, languages, llm, loop, ollama_admin, policy, schema, service, settings, store, tools; plus gpu, providers and desktop_bridge, imported lazily in routes
- `core.workspace` (only `jail.py`, from `agent/tools.py:13`)

**Nothing else** from `core`, `learning`, `evolution`, `mcp_servers` or `dashboard` is reachable from the exe.

### Tests

Latest run (wizard branch, real Python on PATH): **200 passed, 1 skipped** in 224 s. The skip is `test_agent.py:103`: symlinks need admin rights on Windows.

| Group | Files (test count) | Kind | What they prove |
|---|---|---|---|
| **Shipped app**: 148 tests | `test_agent` (36), `test_agent_api` (12), `test_agent_fixes` (6), `test_benchmarks` (9), `test_desktop` (5), `test_exe_fixes` (5), `test_providers` (5), `test_v04` (13), `test_v051_speed` (7), `test_v05_foundations` (11), `test_v05c_reliability` (23), `test_v06_chat` (9), `test_v06_ask_task` (7) | Unit, plus API integration through FastAPI `TestClient` with scripted fake models | Policy, jail, approval binding, journal, audit chain, migrations, Stop, chat isolation, wizard, diagnostics, token proxy (`test_desktop`) |
| **Older code**: 53 tests | `test_control_plane_api` (13), `test_mcp_servers` (18), `test_gateway_registry` (7), `test_orchestrator` (4), `test_learning` (2), `test_security` (5), `test_packaging_launchers` (4) | Unit, with mocked LLM, Docker and git | The prototypes behave as written in isolation. They prove **nothing** about the shipped app. |
| **End-to-end** | none automated | — | Only the manual smoke tests (exe test 2026-12-05; source-run smoke test of CHAT-006, Diagnostics and the wizard). No automated UI or packaged-exe test exists. |

Without a real Python on PATH, 3 shipped-app tests fail. This is environmental [V].

---

## 2. Module-by-module assessment

### 2.1 Correction to the previous audit

The 2026-12-05 product audit said the older tree is "not reachable from the shipped app". That is true for the **exe** only. In **source runs** (`scripts/start.py`) the backend process is `dashboard.app`, so the older routes are live on 127.0.0.1:8090 [V]. The Next UI calls only `/api/agent/*` (`ui/app/api/[...path]/route.ts:5`), so users never touch the older routes, but any local process can.

### 2.2 Assessment table

| Module | Purpose (actual) | Status | Integration | Dependencies | Overlap | Security | Tests prove | Recommendation |
|---|---|---|---|---|---|---|---|---|
| `agent/` | The product: task loop, tools, policy, approvals, journal, audit, store, chat, providers, GPU planner, API | **Working** | Exe and source | stdlib, FastAPI, pydantic, httpx (providers), `core.workspace.jail` | Overlaps every older module below | Token plus loopback API; deny-list; jail; approval_id + action_hash; hash-chained audit; op journal. Gaps: S-3, S-4, S-6 | Behaviour through unit and API tests with fake models | **Keep: the integration target** |
| `omni_desktop.py` | pywebview launcher, token proxy, static UI, WebView2 check | **Working** | It is the exe | `agent`, `webview`, `uvicorn` | `omni_app.py`, `scripts/start.py` | Per-launch token kept out of the page; loopback | `test_desktop` (5) | **Keep** |
| `ui/` | Next.js UI: chats, tasks, settings, diagnostics, wizard | **Working**, single page | Exe (static export) and source (Next server) | Next, React | Older `dashboard/app.py` inline HTML UI | Calls only `/api/agent` | No automated UI tests; `tsc` and build only | **Keep**; add navigation (§7) |
| `benchmarks/` | Benchmark harness, fake model, task sets quick/full/heldout | **Working** (CLI) | Bundled, CLI only, no API or UI | `agent` | `learning/eval/benchmark.py` | Runs fixtures in temp folders under the agent policy | `test_benchmarks`, `test_agent_fixes` | **Keep**; expose read-only results API |
| `core/workspace/jail.py` | `resolve_inside` path jail | **Working** | Used by `agent/tools.py` | stdlib | `agent.tools` has its own root checks too | Correct `resolve()` plus parents check | Indirect | **Move into `agent/`** (stop importing from the older tree) |
| `core/workspace/extensions.py` | Skills and connectors CRUD, model select | **Prototype** | Source run only, unauthenticated | FastAPI, sqlite | — | **Client-chosen `skills_dir` / `db_path` query parameters**: writes and reads where the caller says (S-1). `models/select` touches `os.environ` | CRUD works | **Redesign**: reuse the skill-file format, drop the endpoints |
| `core/orchestrator/graph.py` | LangGraph pipeline: LLM plan → write Dockerfile and files → Docker build → CI YAML → git init/commit | **Prototype** | Source run only (`/api/build`), unauthenticated | `langgraph`, `litellm`, `mcp_servers.*`, `learning.*`, `evolution.*` | `agent/loop.py` (execution), future workflow engine | **No approval, policy, audit or journal.** Writes LLM output to disk; git commits; Docker when enabled (S-1, S-2) | With mocks | **Retire**; keep the idea (role nodes) for the workflow engine |
| `core/orchestrator/planner_api.py` | Plan / approve / stream task store | **Prototype** | Source run only | FastAPI, sqlite, litellm | Agent sessions and approvals | Plan-level approve only; separate state machine; no token | API flow | **Retire**; reuse the plan JSON shape as input to the ORCH design |
| `core/orchestrator/self_builder.py` | LLM proposes patches to repo files, applies them, runs pytest | **Prototype** | Source run only (`/api/self-build`) | litellm via `core.gateway` | `agent` edit tools | **`approved` is a request-body flag**: the caller approves itself. Writes under the repo root. Sanitised pytest args are good | Sanitiser and write path | **Retire** |
| `core/gateway/router.py` + `litellm_config.yaml` | Resolves LiteLLM parameters for Ollama, HF and custom endpoints | **Prototype** | None in the exe | `litellm` | `agent/providers.py` (16 presets, no LiteLLM) | Keys from env (good) | Parameter resolution | **Retire** (`providers.py` supersedes it) |
| `learning/traces/collector.py` | SQLite trace log | **Prototype** | Source run only | sqlite | `agent/store` events plus audit | Stores raw prompts and outputs; no retention control | Insert and list | **Retire**; feedback comes from `agent/store` |
| `learning/racd/distiller.py` | Explicit-feedback JSONL plus trace→DPO pairs | **Prototype**. Misnamed: it is preference data (LM-06), **not** RACD (LM-02) | Source run only (`/api/feedback`, `/api/distill`) | collector | — | Writes to a client-chosen path parameter; raw code into JSONL | Pair format | **Refactor** later: keep the DPO pair schema for LM-06, sourced from approvals/denials/undos in `agent/store` |
| `learning/rlhf/dpo_trainer.py` | Writes a remote QLoRA DPO training bundle (script plus manifest) | **Prototype**, never runs training | Source run only (`/api/distill`) | — | — | Generates an executable script; must never auto-run | Bundle written | **Defer** to v0.9 (LM-07/09 tier A export) |
| `learning/eval/benchmark.py` | 3-tier scorer: schema, sandbox pytest, boundary | **Prototype** | None | litellm | `benchmarks/` (real harness) | Sandbox pytest on model code | Scoring | **Retire**; `benchmarks/` supersedes it |
| `evolution/registry/*` | Model-version registry, deployment gate (eval threshold), canary rollback, GGUF importer | **Prototype** | Source run only (`/api/status`) | sqlite, `learning.eval` | Nothing shipped | Writes `litellm_config` (gateway) atomically | Gate and canary logic | **Refactor** for LM-08 (evaluation gate) in v0.9: port the gate rules, not the code |
| `mcp_servers/filesystem` | Jailed read/write/list tools | **Prototype** | Not started by the app | `mcp`, jail | `agent/tools.py` | Jail only; no approval or audit when called through MCP | Jail | **Retire** (agent tools supersede it) |
| `mcp_servers/git_ops` | CI YAML writer; `git init` + checkout + add + commit | **Prototype** | Through `graph.py` | git | Agent git tools (status/diff only) | `git init` in any `repo_dir` given | With temp repos | **Retire** |
| `mcp_servers/kali_shell` | `run_kali_command`, `build_and_verify_docker` | **Prototype** | Through `graph.py`, or any MCP client launched against it | `mcp`, `agent.commands`, optional `docker` SDK | `agent` `run_command` | Reuses the agent deny rules and `shell=False` (good) but **no approval, audit, journal or cancel**. Docker test runs `/bin/sh -c <test_cmd>` and needs the host Docker socket (forbidden for workers by CLAUDE.md), gated by `OMNI_ENABLE_DOCKER=1`; network disabled; 2.5 GB memory cap (S-2) | Deny rules, Docker gate | **Retire.** Do not integrate. |
| `mcp_servers/desktop_ops` | System resources, listening ports, open dashboard URL | **Prototype** | Source run only (`/api/desktop`) | psutil-like ctypes | `agent/gpu.py` RAM/disk detection | "Approval token" = any task id in RUNNING/COMPLETED state, not bound to an action (S-5) | Resource read | **Retire**; `agent/gpu.py` supersedes it |
| `dashboard/app.py` | Older FastAPI app plus inline HTML UI; mounts the agent router and all older routers | **Obsolete** but **live in source runs** | Source-run backend | Everything above | `omni_desktop.py` + `ui/` | Loopback Host check only on the older routes, no token (S-1) | `test_control_plane_api` | **Retire**; point `scripts/start.py` at an `agent`-only app |
| `omni_app.py` | Older launcher for `dashboard.app` on 8090 | **Obsolete** | Not in the exe | uvicorn, dashboard | `omni_desktop.py` | Starts S-1 surface | `test_packaging_launchers` | **Retire** |
| `skills/` (6 `.md`) | Prompt snippets: TDD loop, FastAPI service, Kali container, security hardening, cross-platform CLI | **Content only** | Not loaded by `agent` | — | — | Untrusted text if injected into prompts: needs provenance and a budget | None | **Reuse** as seed content for methodology 3 (in-context learning & skills) |
| `memory/` | Empty `sqlite/` folder, the default location of older DBs | **Empty** | — | — | `agent/store` (user config dir) | — | — | **Retire** after D-037 |

---

## 3. Current architecture and dependency map [V]

```
EXE (shipped)                               SOURCE RUN (scripts/start.py)
omni_desktop.py ── token proxy              Next server ──► 127.0.0.1:8090 dashboard.app
   │                                                         ├─ /api/agent/*  (agent.api: token + loopback)
   ▼                                                         └─ 15 legacy routes (loopback only, NO token)
agent.api ── service ── loop ── tools ── core.workspace.jail        │
   │            │         │       └─ commands/policy                 ├─ core.orchestrator.graph ─ langgraph, litellm
   │            │         └─ llm / providers                         │     ├─ mcp_servers.filesystem / git_ops / kali_shell
   │            └─ store (sessions, events, audit chain,             │     ├─ learning.racd / traces / eval
   │                       conversations, bench tables)              │     └─ evolution.registry.gate
   └─ chat                                                           ├─ core.orchestrator.self_builder ─ core.gateway (litellm)
benchmarks (CLI) ── agent                                            ├─ core.workspace.extensions
                                                                     └─ mcp_servers.desktop_ops
```

**Dependency notes:**
- `pyproject.toml` requires `langgraph`, `langgraph-checkpoint-sqlite`, `litellm` and `mcp` for **every** install, though only the older tree uses them [V].
- `mcp_servers/kali_shell` imports `agent.commands`, so the dependency runs in both directions between the trees [V].

---

## 4. Six-boundary integration architecture [Rec]

Each boundary is a package-level interface inside `agent/`. Arrows show the only allowed calls.

```
Experience ─► Runtime API (agent.api)  ─► Execution ─► Runtime services
                                       ─► Orchestration ─► Execution
Intelligence ◄── Execution / Orchestration (asks for model + context)
Extensibility tools ──► registered INTO Execution's tool layer (never called directly)
```

### Boundary 1: Runtime

**Has today [V]:**
- config: `settings.py`
- persistence: `store.py` with migrations
- permissions: `policy.py`
- audit: hash chain
- op journal
- lifecycle (`service.py`)
- token and loopback

**Missing interfaces:**
1. **Event bus:** one publish/subscribe stream for all sessions and approvals. Today events are per session.
2. **`access_summary(context)`:** one function that every surface uses to show the permission mode, folder, tools and network.
3. **Resource scheduler:** today a single `threading.Lock` (D-038).
4. **Token check must not fail open:** S-3.

### Boundary 2: Execution

**Has today [V]:**
- agent loop
- approval binding
- tools
- Stop, which cancels a model call
- time and step limits
- interrupted (never replayed)

**Missing interfaces:**
1. **Tool registry:** a schema plus a policy class per tool, so skills and MCP tools can be registered through the same `Policy.decide`, approval, journal and audit path.
2. **Pre-image binding** for writes (D-038, S-4).
3. **Per-workspace write lease.**

### Boundary 3: Orchestration

**Has today:** nothing in the shipped app.

**Missing interfaces:**
1. Plan/graph schema: nodes, dependencies, role, budget, permission mode no higher than the parent's.
2. Graph store tables.
3. Scheduler that serialises on one model (8 GB).
4. Handoff record.
5. Graph-level Stop and recovery.
6. Synthesis step.

**Depends on:** Execution (each node runs the existing loop) and Runtime (event bus, scheduler).

### Boundary 4: Intelligence

**Has today [V]:**
- provider abstraction
- GPU, RAM and disk planner

**Missing interfaces:**
1. Model registry with capabilities.
2. Router.
3. Memory/FTS5 store with provenance (RACD, LM-02).
4. Feedback store (LM-06).
5. Evaluation gate (LM-08).
6. Methodology selector (LM-15).

**Depends on:** Runtime (store) and benchmarks (gate evidence).

### Boundary 5: Extensibility

**Has today:** nothing shipped.

**Missing interfaces:**
1. Skill loader (read-only content, budgeted, provenance shown).
2. MCP **client** whose tools register into Execution's tool registry: default **ask**, audited, journaled, cancellable, off by default.
3. Connector credential reference (env name or keychain N10, never stored values).

### Boundary 6: Experience

**Has today [V]:**
- single-page UI with chats and tasks
- settings
- diagnostics
- wizard
- metrics bar

**Missing interfaces:**
1. Navigation rail.
2. Overview with an approvals queue.
3. Evaluation page (reads benchmark tables).
4. Tray, notifications and companion: subscribers of the event bus with **no own permissions**. Approvals go through the same `/approval` endpoint with `approval_id`.

### Cross-boundary gaps

These block later work:
- **Event bus:** Runtime → Experience and Orchestration
- **Tool registry:** Execution → Extensibility
- **Resource scheduler:** Runtime → Orchestration and Intelligence
- **Plan schema:** Orchestration → Experience (inspection before run)

---

## 5. Security findings and blockers [V unless marked]

| ID | Severity | Finding | Evidence | Blocker for |
|---|---|---|---|---|
| **S-1** | **High** (local) | In source runs, `dashboard.app` exposes 15 older routes with only a loopback Host check, no token. Any local process can: run the LLM→disk→git pipeline (`/api/build`); self-approve repo patches and pytest (`/api/self-build` with `approved: true` in the body); write skills to a **caller-chosen directory** (`/api/skills?skills_dir=…`); list any directory (`/api/workspace?workspace_dir=…`). **Verified:** a POST without a token to `/api/skills` with `skills_dir=<temp>` returned 200 and created the file. **Mitigations verified:** a cross-site browser "simple" POST (`text/plain`) is rejected with 422; DNS rebinding is blocked by the Host check. The exe is **not** affected. | `dashboard/app.py:27-38,317-400`; `core/workspace/extensions.py:100-113`; `scripts/start.py:38-44` | Any further source-run use; D-037 |
| **S-2** | **High** (if integrated) | `kali_shell` runs commands without approval, audit, journal or cancel. Docker verification runs `/bin/sh -c` with a model-supplied `test_cmd` against the host Docker daemon (gated by `OMNI_ENABLE_DOCKER=1`). | `mcp_servers/kali_shell/server.py:32-71` | Integrating any MCP execution |
| **S-3** | Medium | `require_local_client` **fails open**: if `OMNI_API_TOKEN` is unset, no token is required. All current launchers set it, but `uvicorn agent...` or `dashboard.app` started by hand would serve the agent API, including task start and approvals, to any local process. | `agent/api.py:31-32` | Event bus or companion (more clients) |
| **S-4** | Medium (becomes High under D-038) | `action_hash` binds session, tool, args and workspace, but **not the file's content when the preview was shown**. `edit_file` fails safe (old_text must still match once); `write_file` would overwrite concurrent changes. Today concurrency is prevented only by the global lock. | `agent/loop.py:120-125`; `agent/tools.py:179-191` | D-038 |
| **S-5** | Low | `desktop_ops.run_desktop_action` treats any RUNNING or COMPLETED task id as an "approval token", not bound to an action. | `mcp_servers/desktop_ops/server.py:79-97` | Retire with D-037 |
| **S-6** | Low (stated limitation) | The audit chain is unkeyed SHA-256: it catches accidental or naive edits, not an attacker with file access who recomputes it. | `agent/store.py:67-70` | v1.0 (optional keyed HMAC or external anchor) |
| S-7 | Info | Secrets: shipped settings JSON holds no keys (env only, D-022/D-024) [V]. The older `models/select` writes into `os.environ`, and older traces/DPO JSONL store raw prompts and code with no retention control. | `core/workspace/extensions.py:150`; `learning/*` | D-037 |
| S-8 | Info | Remote exposure: remote providers are opt-in (`allow_remote`) [V]. No connector or MCP data path ships today. Any future one must be listed in the access summary before it runs. | `agent/settings.py`, `providers.py` | CONN work |

**Positive controls verified:**
- `shell=False` everywhere in the agent
- deny-list
- workspace jail
- approval_id + action_hash, with a mismatch returning 409
- op journal refuses actions it cannot record
- Stop cancels a model call (68 ms in the exe test)
- restart marks tasks interrupted, never replays them
- audit chain verified in the app

**Rule applied:** no execution pathway that bypasses policy, approval, journal and audit is recommended for integration. `kali_shell`, `graph.py`, `self_builder.py`, `git_ops` and `desktop_ops` actions are therefore **not** integrated.

---

## 6. Decisions

### D-037: the older backend

| Option | What it means | Pros | Cons |
|---|---|---|---|
| A. Wholesale port | Move the older modules into `agent/` and wire them to the UI | Fast "feature count" | Imports LangGraph/LiteLLM, a second state machine and S-1/S-2/S-5 patterns. Large audit surface. Contradicts the "no LangGraph without need" rule. |
| B. Selective integration (**recommended**) | Port **formats and rules**, not code: skill files, DPO pair schema, registry gate thresholds, plan JSON shape, `jail.py`. Rebuild each on `agent/` boundaries with tests. Then retire the rest. | Smallest safe path; one permission and audit model; keeps every useful idea | Some re-implementation effort |
| C. Retire everything now | Delete the older tree | Simplest | Loses useful designs and seed content |

**Recommendation: B, done in two safe steps.**

1. **Step 1, isolate.** No deletion.
   - `scripts/start.py` and `launch_gui.*` start an `agent`-only app.
   - The older routes are not served.
   - The older dependencies move to an optional extra (`[legacy]`).
   - The older tests run only with that extra.
2. **Step 2, port** (one PR per item, §7).
3. **Step 3, retire** the remaining older modules after the owner approves. Git history keeps everything, so this is reversible.

### D-038: model lock during approvals

**Today [V]:** `SessionManager._lock` is held for the whole task, including while it waits for an approval. Chat (1 s timeout) and other tasks wait.

**Risk if the lock is simply released:**
- (a) Another task edits the same files after the preview was shown, and the approved `write_file` overwrites it (S-4).
- (b) Two model runs at once on 8 GB.
- (c) The resumed task finds the model unloaded. This only costs latency.

**Recommendation: release the model lock while waiting, but only with all of the following.**
1. **Split locks:** a *model lock* held only during model calls, and a *workspace write lease* held by a task from its first proposed write until it ends. This blocks a second **writing** task in the same folder; read-only tasks and chat may still run.
2. **Pre-image binding:** `action_hash` also includes the SHA-256 of each target file's content when the preview was generated. Immediately before the write, the file is re-hashed. On mismatch the action is **refused** ("file changed since you approved; review again") and journaled. The approval_id is single-use.
3. **Context binding:** keep session, tool, args and workspace in the hash, and add the session's `pending_approval` id plus a monotonic step counter, so an approval cannot be replayed into a later step.
4. **Re-acquire the model lock** after approval with the same queued and Stop-aware wait as today (`service.py:122`). Stop while waiting stays immediate.
5. **One model call at a time stays global** (8 GB rule). Only the *idle wait* is released.

Reversible: a single setting, defaulting to the new behaviour, can restore the old lock.

---

## 7. Prioritized integration backlog [Rec]

Each item gets: tests written first, the full suite green, a source-run smoke test where there is UI, and an owner review before merge.

| # | Item | Source module | Boundary | Required changes | Depends on | Security requirements | Acceptance criteria | Evidence to mark complete |
|---|---|---|---|---|---|---|---|---|
| 1 | **Close S-1: agent-only source backend** | `dashboard/app.py`, `scripts/start.py`, `launch_gui.*`, `omni_app.py` | Runtime | New `agent/app.py` (FastAPI with only `agent.api.router`); launchers use it; older routes not served; `[legacy]` extra | — | No older route reachable in any shipped or documented launcher | `GET /api/skills` on the source backend → 404; the UI works unchanged | Test that enumerates served routes = `/api/agent/*` only; source-run smoke test |
| 2 | **Close S-3: token fail-closed** | `agent/api.py` | Runtime | Refuse every request when `OMNI_API_TOKEN` is unset, unless an explicit `OMNI_DEV_NO_TOKEN=1` is set (tests) | 1 | — | Unset token → 401/503 | Unit test plus `test_desktop` still green |
| 3 | Move `jail.py` into `agent/` | `core/workspace/jail.py` | Execution | Re-home the module; keep a shim for older tests | 1 | Same behaviour | Existing jail tests pass against the new location | Suite green; `grep` shows `agent` imports nothing from `core` |
| 4 | **Pre-image binding (S-4)** | `agent/loop.py`, `tools.py` | Execution | Add target-file hash to `action_hash`; re-check before write; refuse on mismatch | — | Single-use approval_id | A changed file after preview → refused and journaled; unchanged → applied | New tests for write_file and edit_file |
| 5 | **D-038 split locks** | `agent/service.py`, `chat.py` | Runtime / Execution | Model lock only around `client.chat`; workspace write lease; re-acquire with Stop | 4 | Lease blocks a second writer in the same folder | Chat answers while a task waits; a second writing task in the same folder queues; Stop still under 1 s | Concurrency tests with fake models; exe smoke test |
| 6 | Event bus | `agent/service.py` | Runtime | Global SSE `/events` (session status plus approvals) | 2 | Same token; no payload secrets | Two subscribers see the same ordered events | Tests plus UI smoke test |
| 7 | CHAT-005 access summary | new `agent/access.py` | Runtime / Experience | One function used by tasks, chat and the promote dialog | — | Reflects the real policy (generated from `Policy`, not hand-written) | Summary equals the policy decisions for each tool class | Test that compares the summary to `Policy.decide` |
| 8 | Tray and notifications | new | Experience | Subscribe to the event bus; OS toast; open the app on click | 6 | No approval from a toast; deep link only | Task done → one toast; approval → toast that opens the approval | Manual exe test on Windows; Linux deferred until tested |
| 9 | Benchmark results API and Evaluation page | `benchmarks/`, `agent/store` bench tables | Experience / Intelligence | Read-only `/bench/runs`; page with pass rate per set and model | — | Read-only | Shows the same numbers as the CLI for a fake run | Test against a stored fake run |
| 10 | Tool registry | `agent/tools.py`, `policy.py` | Execution | Declarative tool specs with a policy class, so later tools plug in | 3 | Every tool goes through decide, approval, journal and audit | Existing tools re-registered with no behaviour change | Full suite green; policy matrix test |
| 11 | Skills (methodology 3) | `skills/*.md` content only | Extensibility / Intelligence | Read-only loader; per-task selection; token budget; provenance in the transcript | 10 | Skill text treated as untrusted data; cannot change the permission mode | Selected skills appear in the prompt within budget and are listed in the access summary | Tests plus smoke test |
| 12 | MCP client (no older servers) | — (new) | Extensibility | Client registering remote tools into the tool registry; off by default; default *ask* | 10, 6 | Approval per call, audit, journal, cancel, timeout; server command shown to the user before first start | A fake MCP server tool asks, runs, is audited and can be stopped | Tests with a fake server; S-2 regression test (no unapproved run) |
| 13 | Feedback store (LM-06) | `learning/racd/distiller.py` pair schema | Intelligence | Pairs from approve/deny/undo in `agent/store`; reviewable and deletable | 6 | Local only; deletion works; no raw secrets | Undo creates a pair; the user can delete it | Tests |
| 14 | Evaluation gate (LM-08) | `evolution/registry/gate.py` rules | Intelligence | Gate over benchmark results (overall plus held-out not lower); promote and rollback logged | 9, 13 | Never auto-promotes | A worse candidate is rejected; rollback restores | Tests on fake runs |
| 15 | Plan schema and workflow engine (methodology 7; ORCH) | `planner_api.py` plan JSON shape (idea only) | Orchestration | Plan → node graph running the existing loop serially | 5, 6, 10 | Node permission no higher than the task's; graph Stop | Plan shown and editable before run; Stop cancels all nodes; restart marks the graph interrupted | Tests plus smoke test |
| 16 | Retire the older tree | `core/` (except moved), `learning/eval`, `learning/traces`, `evolution` (after 14), `mcp_servers/*`, `dashboard/`, `omni_app.py`, `memory/` | — | Delete after ports; drop the `[legacy]` extra and its tests | 1–14 as relevant; **owner approval** | — | Suite green without the older deps | Dependency list shrinks; exe build green |

---

## 8. Regression and acceptance-test requirements

1. **Route allow-list test:** the served app exposes only `/api/agent/*` and static files (exe **and** source backend).
2. **Token tests:** missing or wrong token → 401; unset `OMNI_API_TOKEN` → refuse (after item 2).
3. **Approval binding matrix** for every write or exec tool:
   - wrong id → 409
   - replayed id → refused
   - changed pre-image → refused
   - Read-only mode → denied
4. **Concurrency (after D-038):**
   - chat during a pending approval succeeds
   - a second writer in the same folder waits
   - never two model calls at once (fake model asserts no overlap)
5. **Stop:** under 1 s for a running, waiting or queued task, and for each graph node later.
6. **Recovery:** after a kill, unfinished items show as interrupted, never re-run; unmatched op_started shows as outcome unknown.
7. **Audit:** chain verifies after every test scenario; every executed action has an entry.
8. **Extensibility:** MCP and skill tools cannot run without the policy decision; a skill's text cannot change the mode.
9. **Benchmarks:** the fake-model full set stays at its current pass count in CI; held-out is reported separately.
10. **Packaging:** exe build plus `--check` in CI; a manual exe smoke test before any release.
11. **To add:** an automated end-to-end smoke test (Playwright or a scripted browser) against the source backend with the fake model, covering:
    - wizard
    - chat
    - task with approval and undo
    - ask about a task
    - diagnostics

---

## 9. Deferred capabilities (explicit)

| Capability | Why deferred |
|---|---|
| Real Qwen3 4b/8b benchmarks, GPU saturation, large-context and multi-model stress | Owner instruction; 8 GB / 4 GB VRAM hardware. **No hardware validation is claimed.** |
| Parallel model execution and parallel sub-agents | One model at a time on 8 GB; serial scheduling first |
| Fusion: consensus, synthesis, disagreement tracking | Needs registry, router and orchestration (v0.8). No model-weight fusion is claimed. |
| Fine-tuning, RLHF and teacher→student (methodologies 1 and 10) | Need LM-06 data plus the LM-08 gate first; training is never automatic |
| Tree search (methodology 8) | High cost; after the evaluation gate |
| Docker or container execution of any kind | Host-socket rule; S-2 |
| Installer, AppImage, signed updates, keychain (N10), code signing (N11) | v1.0; owner decisions |
| Companion | After event bus and tray; read-only status first |
| Linux tray and notifications validation | No Linux test machine verified in this session |
| Voice | Not planned before v1.0 |

---

## 10. Recommended implementation sequence

Each step is a separate branch from `main`, with owner approval before each merge.

| Phase | Steps | What it gives |
|---|---|---|
| **0. Housekeeping** (owner approval) | Fast-forward `main` to the wizard. Decide where the two audit docs go. Remove the merged worktrees. | Baseline |
| **1. Security baseline** | Items 1, 2, 3 | S-1 and S-3 closed |
| **2. Execution trust for concurrency** | Items 4, 5 | D-038 done safely |
| **3. Shared runtime services** | Items 6, 7 | Event bus and access summary |
| **4. Desktop finish (v0.6)** | Item 8, single instance, icon, companion prototype | v0.6 complete |
| **5. Visibility (v0.7 start)** | Item 9, navigation rail with Overview | Evaluation and overview pages |
| **6. Extensibility core** | Items 10, 11, then 12 | Tool registry, skills, MCP client |
| **7. Workflow and methodology engine** | Item 15, LM-15 selector with methodologies 3, 4 (complete with best-of-N) and 6 | v0.7 |
| **8. Learning** | Items 13, 14, then RACD (LM-02) | v0.9 track |
| **9. Retire the older tree** | Item 16 | One architecture |

**Critical path:** 1 → 2 → 4 → 5 → 6 → 15. The event bus (6) gates tray, companion and overview. The tool registry (10) gates skills and MCP.

---

## Owner decisions required

1. **D-037:** approve option B (isolate, then port formats and rules, then retire), or choose A or C.
2. **D-038:** approve releasing the model lock during approvals, with a write lease, pre-image binding and single-use ids (§6).
3. **Priority of S-1:** fix the source-run backend before any other feature work (recommended).
4. **Git housekeeping:**
   - fast-forward `main` to `f9a8018`
   - push
   - remove the two merged worktrees
   - where to commit the two audit documents
5. **Dependency change:** moving `langgraph`, `litellm` and `mcp` to an optional extra changes `uv.lock`, so it needs approval.
