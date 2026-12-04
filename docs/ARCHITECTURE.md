# Architecture

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Current (v0.4.0)
```
omni.exe ── one Python process (omni_desktop.py)
  ├─ native window: pywebview (WebView2 on Windows, GTK WebKit on Linux); browser fallback
  ├─ static UI (ui/, Next.js export): page, Transcript, SettingsDrawer, MetricsBar
  └─ local API /api/* → /api/agent/* (agent/api.py), loopback + per-launch token + Host/Origin checks
       ├─ SessionManager (agent/service.py): one model run at a time; session threads; approvals; persistence
       │    └─ Agent loop (agent/loop.py): model call → tool call → policy (agent/policy.py) → approval → tool (agent/tools.py)
       │          ├─ jail: core/workspace/jail.py resolve_inside      ├─ commands: agent/commands.py (argv, deny-list)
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

Legacy modules (`core/orchestrator`, `core/gateway`, `dashboard/`, `learning/`, `evolution/`, `mcp_servers/`) are tested
but not used by the app.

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

Milestones: [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md).
