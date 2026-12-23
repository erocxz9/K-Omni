# Architecture

> **Current** describes `main` at `2ff47c3` (24 December 2026). **Historical** and **Proposed** sections say so. What OMNI is meant to become: [PRODUCT_VISION.md](PRODUCT_VISION.md). Decisions: [DECISIONS.md](DECISIONS.md) and the [Bible](OMNI_PROJECT_BIBLE.md).

## Current: one core, several clients
```
Clients   desktop window (omni_desktop.py, agent/qt_app)      terminal apps and omni-agent run (agent/tui_app, tui.py, cli.py)
               │ loopback HTTP, signed in                          │ in their own process
               ▼                                                   │
Core      background core, one per user: agent/api.py              │
               └──────────────► agent/service.py ◄─────────────────┘   history, audit log and locks are shared
                                      ▼
Agent     loop.py ──► policy.py ──► your approval ──► tools.py ──► the task's own copy ──► review ──► merge (worktrees.py)
             └──► llm.py, providers.py: the model
```
- **Clients hold no rights of their own.** Policy, approvals, audit and task state live in the core modules. Every client goes through `service.py`.
- **A task from the desktop works in its own copy** (D-056). Your folder changes only when you merge the files you reviewed. The full-screen terminal app does the same; `omni-agent run` and the first terminal app (`tui.py`) still edit the folder itself.
- **Programs:** a task can start one only through `sandbox.py`, and that is switched off (D-048).
- **One model run at a time** across all OMNI processes; a task that waits for you lends the model to others (D-038).

## Current: which module belongs where
Folders and boundaries are the ones in the source today. Nothing is moved or created for areas that have no code yet.

| Area | Modules | State |
|---|---|---|
| Intelligence and reasoning | `loop.py`, `schema.py`, `chat.py` | ✅ one agent; no plans or reflection of its own |
| Memory, context, knowledge | `store.py` (history, events, audit), `languages.py` | 🟡 history only; no project memory or retrieval |
| Agent runtime, orchestration | `service.py`, `events.py`, `proclock.py`, `app.py`, `api.py`, `desktop_bridge.py` | ✅ for one agent; ⬜ several agents |
| Models and providers | `llm.py`, `providers.py`, `ollama_admin.py`, `gpu.py`, `registry.py` | ✅ use of models; ⬜ registry with origin and checks |
| Workflow engine | `workflows.py` | 🟡 two built-in workflows |
| Execution | `sandbox.py`, `sandbox_windows.py`, `commands.py`, `containment.py`, `worktrees.py` | 🔒 programs off; ✅ task copies, merge, undo |
| Tools and extensibility | `tools.py`, `search.py`; `skills/` (guides, not read by the app) | ✅ file tools; ⬜ skills, MCP, connectors |
| Learning, evaluation, model lifecycle | `benchmarks/` | 🟡 measuring only; ⬜ feedback, RACD, training |
| Native desktop | `omni_desktop.py`, `qt_app/` (`app`, `window`, `dialogs`, `widgets`, `client`, `work`) | ✅ |
| Terminal | `cli.py`, `__main__.py`, `demo.py`, `tui_app/` (`app`, `service`, `events`, `models`, `prefs`, `review`, `settings_screen`, `pet`, `fake`), `tui.py` | ✅; `tui.py` is legacy |
| Companion and voice | `companion.py` | 🟡 status service only, off; ⬜ voice |
| Security, permissions, policy | `policy.py`, `access.py`, `session_auth.py`, `containment.py`; path checks in `tools.py` | ✅, see [SECURITY_MODEL.md](SECURITY_MODEL.md) |
| Configuration, diagnostics | `settings.py`, `diagnostics.py` | ✅ |
| Testing | `tests/`, `tests/app/` (installed app, one list per system) | ✅, see [TEST_STRATEGY.md](TEST_STRATEGY.md) |
| Packaging, distribution | `scripts/build_app.py`, `scripts/windows_setup.py`, `windows_install.py`, `.github/workflows/` | ✅, unsigned |
| Earlier web window (legacy) | `ui/`, the `--web` part of `omni_desktop.py` and of `scripts/start.py` | Goes when the owner has accepted the native window (D-055) |

Paths without a folder are in `agent/`.

**Rules for new code**
- A new area gets a folder when its first working module arrives, not before.
- New clients use the contracts in [CONTRACTS.md](CONTRACTS.md); no second task state, approval path or audit log.
- Capability, availability, permission and security boundary stay separate ([PRODUCT_VISION.md](PRODUCT_VISION.md#autonomy)).

The sections below are **historical** or **proposed**.

## Historical (v0.4.0)
```
omni.exe ── one Python process (omni_desktop.py)
  ├─ native window: pywebview (WebView2 on Windows, GTK WebKit on Linux); browser fallback
  ├─ static UI (ui/, Next.js export): page, Transcript, SettingsDrawer, MetricsBar
  └─ local API /api/* → /api/agent/* (agent/api.py), loopback + per-launch token + Host/Origin checks
       ├─ SessionManager (agent/service.py): one model run at a time; session threads; approvals; persistence
       │    └─ Agent loop (agent/loop.py): model call → tool call → policy (agent/policy.py) → approval → tool (agent/tools.py)
       │          ├─ jail: agent/tools.py resolve_inside             ├─ commands: agent/commands.py (argv, deny-list)
       │          └─ verifier: re-run project tests before "done"     └─ metrics events per step
       ├─ providers (agent/providers.py, agent/llm.py): Ollama, OpenAI-compatible local/remote, Claude SDK
       ├─ store (agent/store.py): SQLite sessions, events, bench_runs, bench_results
       └─ runtime: agent/gpu.py (GPU plan), agent/ollama_admin.py, agent/desktop_bridge.py (folder dialog)
```
Data flow for a task:
1. The UI calls `POST /sessions`.
2. A thread runs `Agent.run`.
3. Events go to memory, and on to the UI over SSE.
4. At the end, the session and its events are saved to SQLite.

The earlier modules (`core/`, `dashboard/`, `learning/`, `evolution/`, `mcp_servers/`, `omni_app.py`) were removed on 22 Dec 2026 (D-049). Nothing in the product used them; they are in the git history.

## Proposed target (dependency order)
```
UI surfaces: Chat · Task Workbench · Methodology selector · Companion · History · Diagnostics
        │  (all are clients of the same services; none has extra privileges)
Services: Conversation svc ─ Task svc (persisted lifecycle) ─ Workflow engine ─ Orchestrator (roles, task graph)
          Model router (registry, strategies) ─ RACD svc (memory, retrieval, distillation) ─ Resource manager
          Audit log ─ Policy/approval (existing) ─ Tools/jail (existing) ─ Providers (existing)
Storage: SQLite with versioned migrations (conversations, tasks, workflows, agent_runs, model_invocations,
         approvals, artifacts, memory, feedback, audit)
```
Rules:
- The existing `Agent` loop becomes the executor of a single workflow stage.
- The policy and approval path stays the only route to side effects.
- The model router sits above `make_client`.

Milestones: [IMPLEMENTATION_ROADMAP.md](history/IMPLEMENTATION_ROADMAP.md).
