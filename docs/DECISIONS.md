# OMNI — Decision Records

## D-001 (2026-12-04) Adopt the reviewed `K-Omni-phase1.zip` agent core
Context: an unapplied archive from an earlier session implemented plan-v2 Phase 0/1 (`agent/` tool loop, `core/workspace/jail.py`, 16→7 test modules).
Decision: reviewed the security-relevant code (jail, commands, tools, policy, loop, llm) and adopted it in one commit instead of rewriting.
Consequence: legacy per-stage tests removed; coverage kept in the merged modules.

## D-002 (2026-12-04) Desktop UI = Next.js run locally + Python backend (owner choice)
Context: owner asked for "Vercel" tooling for a Windows app. Vercel cannot produce a desktop program.
Decision (owner-selected): Next.js app in `ui/`, run locally (`next start` on 127.0.0.1), shown in a pywebview window
(browser fallback). Nothing is deployed to Vercel. Python stays the agent engine; UI talks to it through a same-origin proxy.
Trade-off: two runtimes (Node 20+ and Python 3.12) to install; accepted by the owner.

## D-003 (2026-12-04) Model choice: local Ollama only, user-selectable (owner choice)
Decision: the app lists the models in the local Ollama, lets the user pick any of them and pull new ones on click.
No API keys or remote providers in the app. The app does not implement the Claude/Qwen routing workflow
(owner: "need not follow the claude/Qwen workflow in the application"); that workflow remains the directive for
OMNI's own development (`docs/MASTER_ENGINEERING_DIRECTIVE.md`).

## D-004 (2026-12-04) Design source = `OMNI_Project_Plan_v2.docx` (owner choice)
Where documents disagree, plan v2 governs app design, except the UI technology (D-002 replaces its PySide6 window).

## D-005 (2026-12-04) Localhost API protection
Decision: per-launch random token held only by the UI server and backend; loopback Host checks on both;
Origin/Sec-Fetch-Site checks in the proxy. Reason: a local agent API that can edit files must not be reachable by
arbitrary web pages (CSRF / DNS rebinding). Enforced in code, not only by binding to 127.0.0.1.

## D-006 (2026-12-04) Keep LangGraph for the legacy Docker pipeline for now
The directive discourages LangGraph without a demonstrated need. The new agent does not use it; only the legacy
Docker generator does. Removal is deferred until that pipeline is either ported to the agent loop or dropped.
