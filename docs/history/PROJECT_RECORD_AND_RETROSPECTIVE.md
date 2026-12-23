# OMNI: Project record and retrospective (v0.2 → D-038)

> 2026-12-05. A complete account of what has been built, fixed, measured and decided, followed by a retrospective that compares the result with the intended end product and the phase plan.
>
> **Status labels**
> - **Shipped:** in a published release
> - **Built:** on a branch, tested, not released
> - **Partial:** some of it works
> - **Not built:** design only, or nothing
>
> **Evidence labels**
> - **[V]** checked by running it
> - **[R]** reported in an earlier document
> - **[E]** an estimate
>
> **Related documents**
> - Earlier detail up to v0.4.0: [PROJECT_HISTORY.md](../PROJECT_HISTORY.md)
> - Requirements and decisions: [OMNI_SPEC.md](../OMNI_SPEC.md), [DECISIONS.md](../DECISIONS.md)
> - Security reports: [SECURITY_REMEDIATION_REPORT.md](SECURITY_REMEDIATION_REPORT.md) (SEC-01), [SEC02_PROXY_SECURITY_REPORT.md](SEC02_PROXY_SECURITY_REPORT.md), [D038_APPROVAL_SAFEGUARDS_REPORT.md](D038_APPROVAL_SAFEGUARDS_REPORT.md)
> - Assessments: [PRODUCT_AUDIT_2026-12-05.md](PRODUCT_AUDIT_2026-12-05.md), [ARCHITECTURE_INTEGRATION_ASSESSMENT.md](ARCHITECTURE_INTEGRATION_ASSESSMENT.md)

---

## Part A: The record

### A1. What OMNI is meant to become

The owner's *Master Product Requirements* describe a **local-first AI engineering, agent-orchestration, learning and automation platform**. It should be a native Windows and Linux desktop app that:

- chats and runs supervised coding tasks on your own PC, with local models first and online models only by opt-in;
- shows what it is doing and why, and asks before anything consequential;
- grows into multi-agent work, model routing and fusion, ten selectable learning and working methodologies (OMNI_SPEC §5.4), RACD memory and controlled learning, connectors, skills and MCP, workflows and an evaluation dashboard;
- has a desktop companion, tray and notifications, an installer and verified updates;
- runs on an 8 GB RAM / 4 GB VRAM laptop and degrades gracefully.

### A2. Timeline of everything done

All dates are 2026-12-04/05. Commits are on the linear history; there's a branch map in A5.

| # | Version / work | Commit(s) | What it delivered |
|---|---|---|---|
| 1 | Baseline import | `3045c78` | Existing code and instruction documents |
| 2 | **v0.2** Phase 0 audit and repair | `2646ce9` | Shell tool removed (argv only plus deny-list); Docker off by default; workspace jail; first desktop UI (sessions, diffs, approvals, undo, three modes); token-protected local API |
| 3 | Planning consolidation | `6119051`–`25e098f` | One spec, `OMNI_SPEC.md`; owner features specified: providers, sub-agents, ten methodologies, connectors, dashboard |
| 4 | **Step 2.1** measurement foundations | `2983ec5`, `915a810` | SQLite history, language detection, safe offline test runners, output language, benchmark (9 tasks, 5 languages); speed goals PF-01..12 |
| 5 | Model providers | `d9f4b08` | Ollama, OpenAI-compatible local servers, online providers, Claude via the official SDK; keys from environment variables only |
| 6 | **v0.3** packaged app | `bced708` | Windows exe and Linux tar.gz; build script with self-check; CI packaging |
| 7 | First real-model benchmark | `a07ca4b` | qwen3:4b: **2/6 in 82 min** [R] |
| 8 | **v0.3.1** real-run fixes | `d6709bf` | Token cap and retry, cut-off detection, tests re-run before "done", context 4096: **3/6 in 58 min**, about 2× faster [R] |
| 9 | **v0.3.2–v0.3.4** publishing | `c150679`–`2586126` | Flattened repo (CI started running), release job with stable asset names, one-click download, username clean-up, http(s)-only model addresses |
| 10 | Review | `d7a5c68` | E1–E12 improvement list, release plan |
| 11 | **v0.4.0** "visible and choosable" | `7b99957` | Model source picker, live speed bar, native folder picker, GPU-fit planner, WebView2 check; **history was never saved before this** (fixed) |
| 12 | Master requirements audit | `2f4946a`, `50ff67d` | Project history; traceability matrix; the §16 documentation set; D-025 to D-036 |
| 13 | **v0.5.0** foundations (v0.5a) | `5878daf` | Database migrations with backup; persisted task lifecycle; restart never replays a task; test-command approval in Ask mode; audit log |
| 14 | **v0.5.1** speed groundwork (v0.5b) | `18021e4` | Stable prompt prefix, project file overview, per-task time limit, RAM/disk detection, held-out benchmark tasks |
| 15 | Partial qwen3:4b run on v0.5.1 | — | **6 of 7** attempted tasks passed; stopped by the owner at 9/12 [R] |
| 16 | **v0.5c** reliability | `0899765`–`d749455`, merged `04a3998` | P-1 approvals bound to the exact action; P-2 hash-chained audit; P-3 operation journal ("outcome unknown" after a crash); P-4 Stop aborts a model call in flight; P-5 restore history from backup; review fixes |
| 17 | Orchestration set-up | `979cf85` | GPU planning against *free* VRAM; terminal-first Claude CLI + Pi blueprint; worktrees, briefs, task board, handover |
| 18 | **v0.6 part 1** chat | `a477bd8` | Chat with **no tools**; saved and searchable chats; reviewable "Turn into task" |
| 19 | Packaged-exe test | `d843bc4` | 5 bugs fixed. **Critical:** in the exe, `python` meant `omni.exe` itself. Also: Store-placeholder Python, Stop on queued tasks, Escape, status dot. |
| 20 | **v0.6 part 2** | `b4fc786` | "Ask about this task" (CHAT-006); Diagnostics screen with restore button |
| 21 | **First-run wizard** | `f9a8018` | Five steps: welcome, PC check with size advice, model, privacy, folder |
| 22 | Product audit | uncommitted doc | Two products found in one repo (shipped app vs unshipped older control plane) |
| 23 | Architecture integration assessment | uncommitted doc | Module-by-module review; six-boundary design; D-037/D-038 recommendations |
| 24 | **SEC-01** source-run security | `af5cb0d` | Source run served 15 unauthenticated older routes, and the token check failed open. Now: agent-only backend; fail-closed authentication everywhere |
| 25 | **SEC-02** proxy session (R-1) | `7442199` | Any local program could use the token-holding UI proxies. Now a single-use launch code becomes an HttpOnly, SameSite=Strict session cookie; exact host:port checks |
| 26 | **D-038** approval safeguards | uncommitted | Model shared during approvals, guarded by file pre-image binding, single-use ids and a per-folder write lease |
| 27 | Audit fixes 1 and 2 | uncommitted | A failed journal save now blocks the action; Undo never overwrites later edits |

### A3. What exists today, by area

| Area | What works [V unless noted] | Main files |
|---|---|---|
| **Desktop app** | Exe with its own window (pywebview/WebView2) or browser fallback; no manual localhost; first-run wizard; Diagnostics; Linux tar.gz | `omni_desktop.py`, `ui/`, `scripts/build_app.py` |
| **Coding agent** | Read/search/edit/write/run-tests/git tools; Ask/Auto/Read-only; diffs; Undo; test re-run before "done"; time and step limits | `agent/loop.py`, `agent/tools.py`, `agent/policy.py`, `agent/commands.py` |
| **Chat** | No tools; saved chats; Turn into task; Ask about a task | `agent/chat.py`, `ui/components/ChatView.tsx` |
| **Models** | 16 provider presets; remote opt-in; GPU, RAM and disk-aware context planning; low-memory messages | `agent/providers.py`, `agent/gpu.py`, `agent/llm.py` |
| **Safety: execution** | No shell; deny-list; workspace jail; approval bound to action and file content; single-use ids; folder lease; operation journal (now also enforced in the real service); Stop within about 70 ms | `agent/loop.py`, `agent/service.py` |
| **Safety: local API** | Fail-closed token; loopback Host and exact port; session cookie from a launch code; `X-OMNI-Request` on writes; docs endpoints off | `agent/api.py`, `agent/app.py`, `agent/session_auth.py`, proxies |
| **Persistence and recovery** | SQLite migrations with backup and restore; tasks interrupted on restart and never replayed; hash-chained audit with a verify button | `agent/store.py` |
| **Benchmarks** | quick (6), full (12), heldout (3), all; fake-model CI run; real qwen3:4b runs [R] | `benchmarks/` |
| **Packaging and CI** | Tests on Ubuntu and Windows; release on `v*` tags with stable asset names | `.github/workflows/omni-ci.yml` |

### A4. Testing growth [V]

| Point | Full suite |
|---|---|
| After the packaged-exe fixes (`d843bc4`) | 193 passed, 1 skipped |
| v0.6 part 2 (`b4fc786`) | 197 passed |
| First-run wizard (`f9a8018`) | 200 passed |
| SEC-01 (`af5cb0d`) | 211 passed |
| SEC-02 (`7442199`) | 237 passed |
| D-038 plus audit fixes (uncommitted) | **252 passed, 1 skipped** (three runs in a row) |

**What the tests don't cover:**
- an automated end-to-end UI test
- the native WebView2 window
- Linux runtime
- real online providers
- real-model benchmarks since v0.5.1 (deferred by the owner)

### A5. Branch map (nothing merged or pushed beyond `main` @ `b4fc786`)

```
origin/main d843bc4
   └─ main b4fc786 (1 commit ahead of origin, not pushed)
        └─ v0.6-first-run-wizard f9a8018
             └─ sec-01-source-run-auth af5cb0d
                  └─ sec-02-proxy-session 7442199
                       └─ d038-approval-safeguards daf3a50 (D-038 + audit fixes + docs, committed)
Worktrees (merged, kept): ../K-Omni-v05c (feature/v05c-reliability), ../K-Omni-review (review/security-qa)
```

The **latest published release is v0.5.1**. None of the v0.6, SEC-01, SEC-02 or D-038 work has reached users yet, including the critical exe Python fix.

### A6. Security issues found and closed

| Found | Severity | Closed by |
|---|---|---|
| Shell tool could run anything | Critical | v0.2 |
| `file://` model URLs accepted | Medium | v0.3.4 |
| History never saved | High (data) | v0.4.0 |
| Approvals not bound to the action | High | v0.5c P-1 |
| Unrecorded operations still ran | High | v0.5c review fix in the agent loop; **fully** closed in the real service only now (audit fix 1) |
| `python` = `omni.exe` in the packaged app | Critical (functional) | `d843bc4` |
| Source run exposed 15 unauthenticated routes; token check failed open | High | SEC-01 |
| Local programs could use the token-holding proxies | High | SEC-02 |
| Approved writes could overwrite a file changed during review | Medium (High once the model is shared) | D-038 pre-image binding |
| Undo could overwrite later edits | High (data) | Audit fix 2 |

**Still open:**
- L-1: malware already running as the same user (out of scope by design)
- L-2: the cookie isn't port-bound in browser-fallback mode
- L-3: the launch code appears on the browser command line in browser-fallback mode
- the older `kali_shell` and pipeline code is still present (contained)
- the audit chain is unkeyed

---

## Part B: Retrospective

### B1. Against the end product

Each area of the vision, scored from the code, not the documents:

| Vision area | Status | Approx. share of end-state built [E] | Comment |
|---|---|---|---|
| Native desktop app | Partial | 60% | Window, no-localhost and wizard are done. Missing: installer, updates, tray, notifications, single instance, signing. |
| Supervised coding agent | Built and shipped | 85% | The strongest part. Missing: best-of-N, multi-file planning. |
| Chat separate from tasks | Built | 85% | Missing: access summary inside running tasks (CHAT-005). |
| Security and trust | Built (much of it unreleased) | 80% | Strong now. L-2/L-3, keychain and sandboxing remain. |
| Model management | Partial | 55% | Providers and resource planning are done. No registry, routing or fallback. |
| Metrics and evaluation | Partial | 30% | Per-task speed bar and a CLI benchmark. No dashboard, history or regression tracking. |
| Ten methodologies | Mostly not built | 10% | Only #4 (test-driven verify & retry) works, partly. |
| Workflow engine | Not built | 0% | Design document only |
| Multi-agent orchestration | Not built in the app | 5% | An unshipped LangGraph prototype exists (to retire, D-037). |
| Model fusion | Not built | 0% | — |
| RACD and controlled learning | Not built in the app | 5% | An unshipped preference-data prototype exists. |
| Connectors, skills, MCP | Not built in the app | 5% | Six skill text files; unshipped servers. |
| Companion | Not built | 0% | Design document only |
| Distribution maturity | Partial | 35% | Release zips and CI. No installer, AppImage or verified updates. |

**Overall [E]:** about **35–40% of the full vision**. Nearly all of the finished part is the foundation that everything else depends on: agent, safety, persistence, local API and packaging. The visible "platform" features (orchestration, methodologies, fusion, RACD, companion, dashboard) are still ahead.

### B2. Plan versus actual (phases)

| Phase / milestone | Planned focus | Actual result | Verdict |
|---|---|---|---|
| Phase 0 (v0.2) | Audit and repair | Done, with a security overhaul | On plan |
| v0.3–v0.3.4 | Benchmark, providers, packaged app, distribution | Done; real-model results modest (3/6) | On plan; quality below hopes |
| v0.4.0 | Visibility and choice | Done; found that history was never saved | On plan |
| v0.5a Foundations | Migrations, lifecycle, no replay, test approval, audit | Done (sandbox split out, D-033) | On plan |
| v0.5b Performance | Prompt reuse, budgets, measurement, more tasks | Groundwork done (v0.5.1); the full comparison run was **deferred** (owner skipped Qwen runs) | Partial: no proof of speed gains yet |
| v0.5c Reliability | Approval binding, audit integrity, journal, Stop, restore | Done and merged | On plan |
| v0.6 Desktop experience | Chat, promote, diagnostics, wizard, icon/menu, single instance, tray, notifications, companion | Chat, promote, ask-about-task, diagnostics and wizard built. Icon, single instance, tray, notifications, companion and CHAT-005 not built. | **About 55% done**, and unreleased |
| *(unplanned)* Security hardening | — | Product audit, architecture assessment, SEC-01, SEC-02, D-038, audit fixes | **Added scope**: necessary, and it delayed v0.6 |
| v0.7–v1.0 | Workflow engine; multi-agent and fusion; RACD and learning; platform release | Not started (design docs only) | Ahead |

### B3. What went well

- **Inspecting before building paid off repeatedly.** Each audit found something real:
  - history never saved
  - `python` meaning the exe
  - 15 open routes
  - token-holding proxies
  - Undo data loss
  - an unenforced journal guarantee
- **Tests first, plus "before" evidence**, made every security claim checkable. Each fix has a test that failed on the old code.
- **Small, linear branches** (wizard → SEC-01 → SEC-02 → D-038) kept each step reviewable and recoverable.
- **Testing the real exe and the real source run** caught problems that unit tests couldn't.

### B4. What didn't go well

- **The release cadence stopped.** Five branches of work, including a critical exe fix, are unreleased. Users still run v0.5.1.
- **Two products in one repository** went unnoticed until v0.6. The older control plane carried the riskiest code and the heaviest dependencies.
- **Performance claims are unproven.** No real-model benchmark since the v0.5.1 changes (deferred), so speed and accuracy progress is unmeasured.
- **Vision features slipped.** Security work (needed) displaced v0.6 desktop features. No v0.7+ platform feature has started.
- **One flaky test** remained unexplained across many runs.
- **Docs lagged the code.** `IMPLEMENTATION_ROADMAP.md` still showed v0.5b/v0.6 as "Planned" after they were partly done. README and older docs still mention the old dashboard.

### B5. Lessons

1. Run every new surface (exe, source run, proxy) as a real user and as an attacker before calling it done.
2. A guarantee must be tested on the real path, not a stand-in. The P-3 test used a fake recorder and missed the real gap.
3. Release small and often, so fixes reach users.
4. Retire dead code early. It hides risk and slows every audit.
5. Keep one up-to-date status page, and update it with each merge.

### B6. Forward timeline to the end product [E]

Estimates assume the current working pattern: one owner plus an AI lead engineer, a few focused sessions per milestone, and no real-model stress testing on current hardware. They are **indicative only**.

| Step | Contents | Depends on | Indicative effort [E] | Exit evidence |
|---|---|---|---|---|
| **0. Integrate and release** | Review and commit D-038; merge wizard → SEC-01 → SEC-02 → D-038 into `main` (approval); one version number; release **v0.6.0-beta** | Owner approval | 1 session | Release published; exe smoke test |
| **1. Finish v0.6** | CHAT-005 access summary; event bus; tray and notifications; single instance, icon, menu; companion prototype (read-only status); L-2/L-3 hardening | Step 0 | 3–5 sessions | Exe test on Windows; Linux tar.gz smoke test |
| **2. D-037 clean-up** | Move `jail.py`; retire the older tree; make `langgraph`/`litellm`/`mcp` optional, then drop them; fix test PATH dependence | Owner approval for deletion | 1–2 sessions | Suite green without the older dependencies; smaller install |
| **3. v0.7 Workflow and methodologies** | Workflow schema and validator; methodology selector (LM-15) with the exact ten §5.4 names; ship #4 complete (best-of-N), #3 (skills), #6 (Reflexion); evaluation API and page; navigation rail | Steps 1–2 | 5–8 sessions | Each methodology has run and failure tests; dashboard shows fake-model results |
| **4. v0.8 Orchestration and fusion** | Roles, task graph, file leases per node, handoffs, graph Stop and recovery; model registry and router; cascade and critique; MCP client through policy | Step 3 | 8–12 sessions | Multi-role task demo with an audit trail; MCP tool asks, logs and stops |
| **5. v0.9 RACD and learning** | FTS5 memory with provenance; feedback review; evaluation gate and rollback; methodologies #1, #2, #9, #10; #8 behind a hardware check | Steps 3–4 | 6–10 sessions | Traceable retrieval; held-out evaluation; deletion works; no automatic training |
| **6. v1.0 Release** | Installer and AppImage; verified updates; keychain (N10); signing (N11); clean-VM install, upgrade and uninstall; security review; comparative evaluation | All above; owner decisions N10/N11 | 4–6 sessions | Clean-VM checklist on Windows and Linux |

**Critical path:** release (0) → event bus (1) → workflow engine (3) → task graph and roles (4) → RACD (5) → release maturity (6).

**Total [E]:** about **28–44 focused sessions** to v1.0, plus deferred hardware benchmarking when better hardware or time allows.

### B7. Decisions waiting on the owner

1. ~~Review and commit D-038 plus audit fixes~~ committed as `daf3a50`. Next: merge order and the v0.6.0-beta release.
2. D-037 deletion step (bulk deletion of older modules needs explicit approval).
3. L-2/L-3 hardening now or later.
4. N10 keychain and N11 code signing (cost).
5. ~~Pi model choice~~ closed: on 2026-12-06 the owner decided not to use Pi (D-039).
6. When to resume real Qwen benchmarks (deferred).
