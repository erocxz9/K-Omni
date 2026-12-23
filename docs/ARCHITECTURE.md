# Architecture

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current (v0.6.x, branch `omni-tui`, verified 2026-12-10): three front ends, one core
All three front ends use the same `agent/` core. None of them adds permissions of its own.
```
GUI   omni_desktop.py ── pywebview window ── Next.js UI ── FastAPI agent/api.py ── agent/service.py (sessions, store, approvals)
CLI   python -m agent.cli check|run|demo ─────────────────────────────────────────┐
TUI   python -m agent.cli  (no command; agent/tui.py Session) ───────────────────┤
                                                                                  ▼
        providers.make_client (Ollama, LM Studio, llama.cpp, OpenAI-compatible) ── Agent (agent/loop.py)
            Agent ── Toolbox (agent/tools.py, workspace jail) ── policy.decide + commands.py (deny/ask/allow)
            Agent ── project_verifier (agent/service.py): runs the project's tests before accepting "done"
            result.status: done | needs_review | max_steps | error | time_limit
```
- **TUI.**
  - `agent/tui.py` is a standard-library-only REPL:
    - a welcome box, the `❯` prompt and a spinner
    - one plain line per action, with inline approvals (y / n / always)
    - slash commands (`/help` lists them); `/verbose` shows the internal steps
  - Ctrl+C sets `client.cancel`, which closes the HTTP request so the model server stops generating (P-4).
  - Scripts and the TUI's tests stand in for input and output through the `Session(read=, write=)` hooks.
- **Chat versus task.**
  - In the TUI, `/chat` calls the model with **no tools**: it cannot edit files or run commands (B.3).
  - Task mode uses the session's approval mode: ask, auto or readonly.
- **Honest status (D-041).** If the last test run failed, the result is `needs_review`, not `done`. That covers the model's own run and the verifier's. pytest exit 5 ("no tests collected") is not a failure (`loop.tests_ok`).
- **Launchers.**
  - `scripts/omni-agent.sh` / `.cmd` set `OMNI_CWD`, so the TUI works in the folder it was started from.
  - The `.sh` scripts are executable in git.

The section below is **historical** (v0.4.0) and kept for reference.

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

Milestones: [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md).
