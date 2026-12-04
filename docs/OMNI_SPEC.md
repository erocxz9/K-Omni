# OMNI — Requirements & Development Plan

**The single working document for OMNI.** Read this first in every new session.
Last updated: 2026-12-04 · App version: v0.2 · Branch: `main`

| Companion file | Role |
|---|---|
| `CLAUDE.md` | Short permanent rules for Claude Code (loaded automatically) |
| `docs/MASTER_ENGINEERING_DIRECTIVE.md` | Complete owner directive for *how OMNI is engineered*; kept verbatim; wins on engineering-process questions |
| `CHANGELOG.md` | What changed, release by release |
| `K-Omni-main/README.md`, `K-Omni-main/docs/DEMO.md` | User-facing quick start and CLI demo |

This document replaces the earlier HANDOVER, PHASE0_AUDIT, PHASE2_PLAN, TASK_STATE, DECISIONS, DESKTOP_APP and ROADMAP
files. They remain in git history (commit `62573f7` and earlier).

---

## Contents
1. How to use this document
2. Product vision and scope
3. Roles
4. Environment and constraints
5. Requirements (functional, model behaviour, accuracy, learning, non-functional, security)
6. Current architecture
7. Current status and verification
8. Development plan (Phase 2 in detail, later phases)
9. Decision log
10. Risks and open issues
11. How to run, test and contribute
12. Glossary

---

## 1. How to use this document
- **Starting a session:** read §7 (status) and §8 (the next step), then the requirements that step touches.
- **Requirement IDs** (`FR-…`, `MB-…`, `AC-…`, `LM-…`, `NFR-…`, `SR-…`) are stable. Refer to them in commits and tests.
- **Status values:** ✅ Done (verified) · 🟡 Partial · ⬜ Planned · ⛔ Out of scope.
- **Updating:** when a step finishes, update its requirement statuses, §7 and §8, and add a §9 entry for any decision. Keep the CHANGELOG
  for release notes. Don't create new planning files; extend this one.
- **Precedence:** owner instructions in chat > this document (product scope) > master directive (engineering process) > older plan documents
  (`OMNI_Project_Plan_v2.docx`, the handoff .docx), which are historical input only.

## 2. Product vision and scope
**Vision.** A local coding agent for Windows and Linux in the style of Codex or Claude Code. It works inside a real project:
it reads, searches, edits, runs tests, fixes failures and asks before risky actions. It runs on the model the user chooses
from their own machine, with no paid APIs, and lets users tune, measure and improve that model.

**Goals**
1. A dependable agent on small local models (2B–9B), made accurate by checks around the model, not by model size.
2. Full user control of model behaviour, from sampling settings to changes inside the network while it runs (steering, adapters).
3. Accuracy that is measured: a multi-language benchmark and a live dashboard, not claims.
4. Learning methods that improve results over time, each gated by evaluation.
5. Portable across Windows 10/11, Linux distributions and WSL2; works on an 8 GB RAM, CPU-first machine.

**Non-goals.** Matching frontier-model quality. Paid APIs, cloud logins or subscriptions inside the app. Changing a model's fixed architecture
(layer count, heads, sizes), which needs full retraining.

**Anti-goals (a failure even if the code runs).** Documentation that claims unbuilt features. Edits applied silently or irreversibly.
Accuracy numbers without data behind them. Any feature that removes a model's safety behaviour.

## 3. Roles
| Who | Role |
|---|---|
| Owner | Product decisions, approvals for privileged/destructive actions, model downloads, hardware choices |
| Claude Code | Primary engineer for building OMNI (architecture, implementation, tests, review), per the master directive |
| Local models (Qwen etc.) | Inside the **app**: the user's chosen base model. In OMNI's **own development**: an optional delegated worker per the directive |
| ChatGPT Go | Manual, independent advisor only; never wired into the runtime |

Owner decision D-003: the *app* does not implement the Claude/Qwen routing workflow; any local model can be the base model.

## 4. Environment and constraints
**Reference machine (owner's PC, measured 2026-12-04).** Windows 11 Home 10.0.26300 · i5-12500H (16 threads) · 7.7 GB RAM ·
NVIDIA RTX 3050 Laptop **4 GB VRAM** + Intel UHD · Ollama 0.20.2 (no models installed yet) · Node 22.23 / npm 10.9 ·
uv 0.13 (project uses Python 3.12; the 3.15 default fails to build `zstandard` without MSVC) · Git 2.56 · no Docker · no WSL.

**Hard constraints.** One model inference at a time on 8 GB. No hardcoded OS paths (use pathlib and env vars). Bash must not be required.
No privileged or automatic system installs. Minimal dependencies: SQLite/FTS5 rather than heavy infrastructure (no Redis, Qdrant or Kubernetes).

## 5. Requirements

### 5.1 Functional — agent and desktop app
| ID | Requirement | Status |
|---|---|---|
| FR-01 | User describes a task; agent loop chooses tools, sees results, continues until done or step limit | ✅ |
| FR-02 | Tools: read file, list/glob, grep, exact-match edit, write file, run command (no shell), git status/diff/commit | ✅ |
| FR-03 | Edits must match exactly once, otherwise they're rejected and the model retries with the real file content | ✅ |
| FR-04 | Native Ollama tool calling with strict-JSON fallback; argument schema validation and coercion | ✅ |
| FR-05 | Approval modes: ask (default), auto, read-only; diff preview before every write; approve / approve-all / deny | ✅ |
| FR-06 | Stop a running task; undo restores every file a session changed, byte-identical (originals backed up in `<project>/.omni/backups/<session>/`, which is write-protected from the agent) | ✅ |
| FR-07 | Desktop UI: sessions sidebar, live transcript (tool calls, diffs, approvals, summary), message box, minimal dark style | ✅ |
| FR-08 | Settings: pick any installed Ollama model (size, parameters, quantization shown); pull a model by name with progress | ✅ |
| FR-09 | Settings: project folder (the jail), context size, temperature, step limit, tool-calling mode; saved per user | ✅ |
| FR-10 | Command-line interface for the same engine (`python -m agent.cli`) | ✅ |
| FR-11 | Sessions, events and metrics persist across restarts (SQLite) | ⬜ 2.1 |
| FR-12 | Language awareness: detect project language/build system and its test command; repository map within a token budget | ⬜ 2.1 |
| FR-13 | Multi-language support: Python, Java, Rust, JS/TS, Go, C/C++, C#, extensible | ⬜ 2.1–2.2 |
| FR-14 | Resume an interrupted session; checkpoint before edit batches; branch-per-task git workflow | ⬜ Phase 3 |
| FR-15 | Conversation compaction when the context fills (basic trimming exists) | 🟡 |
| FR-16 | Packaged app (`omni.exe` / Linux binary) that starts on a clean machine | ⬜ Phase 4 |

### 5.2 Model behaviour and neural controls
A trained model's architecture is fixed. These are the levels of change OMNI offers:

| Level | Changes | Controls | Backend |
|---|---|---|---|
| L1 Decoding | token choice | temperature, top_k, top_p, min_p, repeat/presence/frequency penalties, seed, stop, max tokens | Ollama, llama.cpp |
| L1b Advanced samplers | token choice | DRY, XTC, Mirostat, sampler order, logit bias, grammar / JSON schema | llama.cpp |
| L2 Runtime | memory/speed/context | num_ctx, GPU layers, threads, batch, `think` level (low…max), KV-cache type, flash attention, speculative decoding | both / llama.cpp |
| L3 Neural, while running | activations and attention | steering vectors (strength, layer range), LoRA adapters with a strength per request, RoPE/YaRN context scaling | llama.cpp |
| L4 Model build | derived model | built-in system prompt, saved parameters, template, quantization (`/api/create`) | Ollama |
| L5 Weights | knowledge | LoRA/QLoRA fine-tune → adapter (used at L3) or merged model (imported via `FROM`) | external/local GPU |

| ID | Requirement | Status |
|---|---|---|
| MB-01 | Profiles: named sets of L1–L3 settings + persona + tool mode; built-in Precise / Balanced / Exploratory; clone, export, import (JSON) | ⬜ 2.3 |
| MB-02 | Model tab grouped as Sampling · Advanced samplers · Length & context · Repetition · Hardware · Reasoning · Output shape · Persona, with plain help and reset per group | ⬜ 2.3 |
| MB-03 | Show only options the active backend and model support (capability check via `/api/show` and the llama.cpp startup check) | ⬜ 2.3 |
| MB-04 | Live RAM/VRAM estimate for context, KV-cache type and GPU layers; warn above machine limits | ⬜ 2.3 |
| MB-05 | Build custom model (L4) with preview and confirmation; created models tagged `omni-` for easy deletion | ⬜ 2.3 |
| MB-06 | Optional llama.cpp provider (`llama-server` on 127.0.0.1), user-installed and detected; Ollama remains the default | ⬜ 2.5 |
| MB-07 | LoRA adapter mixer: load at start (`--lora-init-without-apply`), strength per request (`lora: [{id, scale}]`) | ⬜ 2.5 |
| MB-08 | Steering-vector builder: user/preset example pairs → `cvector-generator` → vector; strength slider (−2…+2) and layer range (`--control-vector-scaled`, `--control-vector-layer-range`; needs a restart) | ⬜ 2.6 |
| MB-09 | Context extender (RoPE/YaRN) with a quality warning; kept only if the benchmark A/B is not worse | ⬜ 2.5 |
| MB-10 | Every run records its profile and neural controls so results can be attributed | ⬜ 2.3 |
| MB-11 | No control that removes or bypasses a model's safety behaviour | ⬜ (policy) |

Verified in docs on 2026-12-04:
- **Ollama:** options num_keep, seed, num_predict, draft_num_predict, top_k, top_p, min_p, repeat_last_n, temperature, repeat_penalty,
  presence_penalty, frequency_penalty, penalize_newline, stop, numa, num_ctx, num_batch, num_gpu, main_gpu, use_mmap, num_thread
  (`typical_p` is deprecated). `think` can be a bool or a level. `/api/create` takes `from`, `system`, `parameters` and `quantize`. The Modelfile `ADAPTER` instruction
  is **not documented**.
- **llama.cpp server:** the control-vector flags (startup only), `--lora*` plus the per-request `lora` field, `--rope-*` / `--yarn-*`, `-ctk/-ctv`, `-fa`,
  and on `/completion`: `logit_bias`, `grammar`, `json_schema`, `dry_*`, `xtc_*`, `mirostat`, `samplers`, `n_probs`. `--spec-draft-model` for speculative decoding.

### 5.3 Accuracy, benchmark and dashboard
| ID | Requirement | Status |
|---|---|---|
| AC-01 | Benchmark tasks in `benchmarks/tasks/<lang>/<id>/` (fixture, `task.md`, `check`, `meta.json`); ≥ 40 tasks; categories: bug fix, add function, refactor, add test, explain | ⬜ 2.1–2.2 |
| AC-02 | Languages and network-free checks: Python `pytest`, Java `mvn -o test` / `gradle --offline test`, Rust `cargo test --offline`, JS/TS `node --test` / `npm test`, Go `go test ./...`, C/C++ `ctest` / `make test`, C# `dotnet test --no-restore` | ⬜ |
| AC-03 | Fixtures have no third-party dependencies; missing toolchains are reported as **skipped**, never as failed | ⬜ |
| AC-04 | 20% held-out tasks that prompt optimisation never sees | ⬜ 2.2 |
| AC-05 | Runner: temp copy inside the jail, auto mode, fixed seed, sequential, cancellable, shows remaining time; quick set (1 per language) and full set | ⬜ 2.1 |
| AC-06 | Metrics: pass/fail, steps, tool calls, invalid calls, first-try edit match, tokens, tokens/s, time, peak RAM, token confidence (when `n_probs` is available) | ⬜ 2.1 |
| AC-07 | Right-side collapsible **Accuracy** panel; tabs Live · Benchmark · Trends | ⬜ 2.4 |
| AC-08 | Live tab: current-session metrics from the event stream | ⬜ 2.4 |
| AC-09 | Benchmark tab: run quick/full, filter by language and category; pass rate by language × category; A/B of two models, profiles or neural controls; click a failure to open its transcript | ⬜ 2.4 |
| AC-10 | Trends tab: pass rate over time, labelled by profile, neural controls and learning methods | ⬜ 2.4 |
| AC-11 | Fewer than 5 results → "not enough data"; every metric links to its definition | ⬜ 2.4 |
| AC-12 | CI runs the benchmark against a scripted fake model | ⬜ 2.1 |

Proposed targets, fixed after the first real baseline: tool-call validity ≥ 95%, first-try edit match ≥ 80%, a measurable gain from LM-01..03.

### 5.4 Learning methods
| ID | Method | How it works | Changes weights | Status |
|---|---|---|---|---|
| LM-01 | In-context examples | Per-language worked examples and skills, within a token budget | No | ⬜ 2.7 |
| LM-02 | Retrieval (RACD) | FTS5 over successful, approved sessions → rank → de-duplicate → distil → bounded context package; retrieval quality measured | No | ⬜ 2.7 |
| LM-03 | Verify & retry | Test-and-fix loop with the project's runner; best-of-N (N≤3), with tests picking the winner | No | ⬜ 2.7 |
| LM-04 | Prompt optimisation | Search persona and profile variants on the benchmark (not the held-out set); owner reviews before adopting | No | ⬜ 2.8 |
| LM-05 | Steering from feedback | Steering vector built from the user's approved vs undone outputs | No (activations) | ⬜ 2.8 |
| LM-06 | Preference data | Approvals, denials, undos and corrections → DPO pairs (extends `learning/racd/distiller.py`); reviewable, deletable | No | ⬜ 2.8 |
| LM-07 | Fine-tuning | LoRA/QLoRA on LM-06 data → adapter or merged model | Yes | ⬜ 2.9 |
| LM-08 | Evaluation gate | Promote a profile, prompt, vector, adapter or model only if the pass rate is no lower overall and on held-out tasks, and safety checks pass; one-click promote/rollback, logged (reuses `evolution/registry` DeploymentGate) | — | ⬜ 2.8 |

**Fine-tuning tiers (LM-07), detected by `doctor`:** A — no suitable GPU: export the bundle and import the result · B — 4–8 GB VRAM (this PC):
local QLoRA for models ≤ 2B, short context · C — ≥ 8–12 GB: local LoRA/QLoRA for 4B–9B · D — the user's own remote GPU over SSH, with no
credentials stored by OMNI. Training packages are optional extras installed only on confirmation, and training never starts automatically.

### 5.5 Non-functional
| ID | Requirement | Status |
|---|---|---|
| NFR-01 | Runs on Windows 10/11 natively (PowerShell) | ✅ |
| NFR-02 | Runs on Linux (Kali, Ubuntu, Debian, Fedora, Arch) with a POSIX shell; WSL2 without assuming systemd | 🟡 CI only |
| NFR-03 | `scripts/bootstrap`, `doctor`, `start` (.py logic + thin .ps1/.sh) | ✅ |
| NFR-04 | 8 GB RAM baseline: one inference at a time, configurable context/limits, timeouts | ✅ |
| NFR-05 | Graceful degradation: clear messages when Ollama, a model, Node or a toolchain is missing | ✅ |
| NFR-06 | Reproducible tests on Windows and Ubuntu (CI) | ✅ |
| NFR-07 | Structured logs; telemetry off (`NEXT_TELEMETRY_DISABLED=1`) | 🟡 |
| NFR-08 | Accessible UI: keyboard operable, labelled controls | 🟡 |

### 5.6 Security
| ID | Requirement | Status |
|---|---|---|
| SR-01 | All agent and MCP file access is jailed to the chosen folder (`core/workspace/jail.py`); drive roots and the home folder are refused as project folders | ✅ |
| SR-02 | Commands never run through a shell; chaining, pipes and redirects are rejected | ✅ |
| SR-03 | Always denied: shells, deletion, network tools, package installs/fetches, `git push/reset/clean/rebase/remote/config/gc` | ✅ |
| SR-04 | Language test runners are allowed only in their network-free forms (FR-13); builds need approval | ⬜ 2.1 |
| SR-05 | Backend and UI bind to 127.0.0.1; a random token per launch, held only server-side; loopback Host + Origin/Sec-Fetch-Site checks | ✅ |
| SR-06 | MCP filesystem root comes from `OMNI_WORKSPACE`, never from the caller; Docker only with `OMNI_ENABLE_DOCKER=1`, context jailed, no container network | ✅ |
| SR-07 | Self-builder pytest arguments filtered to an allowlist | ✅ |
| SR-08 | Model output, repository files, retrieved text, vectors, adapters and imported models are treated as untrusted (checked, size-limited, never executed) | 🟡 |
| SR-09 | Model downloads, model builds, training and promotions happen only on an explicit user action | 🟡 (pull ✅) |
| SR-10 | Learning data stays local, can be viewed and deleted, and is never uploaded | ⬜ |
| SR-11 | Never weaken these controls to make a feature work; enforce them at the execution boundary, not only in prompts | (policy) |

## 6. Current architecture
```
 pywebview window / browser
        │ same-origin, no token
        ▼
 Next.js UI  (K-Omni-main/ui, 127.0.0.1:3210)
   app/page.tsx · components/Transcript.tsx · components/SettingsDrawer.tsx · lib/api.ts
   app/api/[...path]/route.ts  proxy: Host/Origin/Sec-Fetch-Site checks, adds X-OMNI-Token
        │
        ▼
 FastAPI  (K-Omni-main/dashboard/app.py, 127.0.0.1:8090; loopback middleware)
   agent/api.py       /api/agent/*  (token + loopback Host)
   agent/service.py   SessionManager: one run at a time, events, approvals, stop, undo
   agent/settings.py  %APPDATA%\OMNI\settings.json | ~/.config/omni/settings.json (OMNI_CONFIG_DIR overrides)
   agent/ollama_admin.py  health, models (/api/tags, /api/show), pulls
   agent/loop.py tools.py policy.py commands.py schema.py llm.py   engine (also used by agent/cli.py)
        │
        ▼
 Ollama (OLLAMA_API_BASE, default http://127.0.0.1:11434)     [planned: llama-server on 127.0.0.1, MB-06]
```
**Agent API (`/api/agent`).** `GET /health` · `GET /models` · `GET /models/{name}/details` · `POST /models/pull` (SSE) · `GET|PUT /settings` ·
`GET|POST /sessions` · `GET /sessions/{id}` · `GET /sessions/{id}/events?after=N` (SSE) · `POST /sessions/{id}/approval {yes|no|always}` ·
`POST /sessions/{id}/stop` · `POST /sessions/{id}/undo`. Event kinds: info, assistant, tool_call, tool_result, approval, approval_result, warn, error, final, end.

**Other modules (legacy, kept).** `core/gateway` (LiteLLM roles) · `core/orchestrator` (LangGraph Docker-tool pipeline, plan/approve/SSE API, self-builder) ·
`mcp_servers/` filesystem, kali_shell (restricted), git_ops, desktop_ops · `learning/` traces, DPO distiller, RLHF bundle, promotion checks ·
`evolution/registry` model store and DeploymentGate.

**Repository layout.** Workspace root: `CLAUDE.md`, `CHANGELOG.md`, `docs/` (this file, the directive). Application: nested `K-Omni-main/`
(agent, ui, core, dashboard, mcp_servers, learning, evolution, scripts, skills, tests, workspace). Config env vars: `OMNI_UI_PORT`,
`OMNI_BACKEND_PORT`, `OLLAMA_API_BASE`, `OMNI_CONFIG_DIR`, `OMNI_WORKSPACE`, `OMNI_ENABLE_DOCKER`, `OMNI_API_TOKEN` (set by the launcher).

## 7. Current status and verification
**Done (2026-12-04, Windows 11).**
- Phase 0 audit, repository repair, v0.2 desktop app. Commits: `3045c78` (baseline import) → `2646ce9` (v0.2) → docs commits.
- `uv run --python 3.12 pytest -q` → **99 passed, 1 skipped**. `npm run build` OK. `scripts/doctor.ps1` → ready.
- Live UI run against a scripted fake Ollama: list → read → edit approval with diff → applied → Undo restored the file.

**Phase 0 findings, all fixed in v0.2:** unrestricted shell MCP tool; host Docker socket use; caller-chosen filesystem root; unfiltered
self-builder test args; 5 Windows-only test failures; WAL/SHM files in tree; missing bootstrap/doctor/start scripts; documentation drift.

**Not verified.** A task with a real model (none installed). Linux/WSL2 on a real machine. A packaged executable.

**Phase tracker** (master directive phases → status): 0 audit ✅ · 1 portable foundation ✅ (Linux run pending) · 2 inference provider ✅ (no real
model run yet) · 3 MCP 🟡 (servers hardened; Claude Code ↔ MCP worker not wired) · 4 orchestration 🟡 (sessions/approvals; no complexity router) ·
5 restricted execution 🟡 (jail/deny/undo; no OS-level sandbox) · 6 memory ⬜ · 7 RACD ⬜ · 8 feedback/evaluation ⬜ · 9 advanced/GPU ⬜.
The app's Phase 2 (§8) covers directive phases 6–9 for the app.

## 8. Development plan
### 8.1 Next step
**Waiting on the owner:** approve Phase 2 and pull `qwen3.5:4b` (and `qwen3.5:2b`). Then start **step 2.1**.

### 8.2 Phase 2 — Model Behaviour & Neural Controls, Accuracy Dashboard, Learning Methods (status: drafted, awaiting approval)
| Step | Delivers | Requirements | Done when |
|---|---|---|---|
| 2.1 | SQLite store; language detection + test-runner policy; benchmark harness; Python, Java, Rust, JS/TS tasks; CI fake-model run | FR-11, FR-12, FR-13, SR-04, AC-01..03, AC-05, AC-06, AC-12 | Same seed gives the same results; **real baseline for qwen3.5:4b and 2b** on installed toolchains |
| 2.2 | Go, C/C++, C# tasks; held-out set | FR-13, AC-01..04 | ≥ 40 tasks; missing toolchains reported as skipped |
| 2.3 | Profiles, Model tab, capability check, memory estimate, `/api/create` builds | MB-01..05, MB-10 | Each option round-trips; unsupported options hidden |
| 2.4 | Accuracy panel (Live, Benchmark, A/B, Trends) | AC-07..11 | Numbers match the database; A/B works end-to-end |
| 2.5 | llama.cpp provider, advanced samplers, KV cache, RoPE, LoRA strength | MB-06, MB-07, MB-09 | Same task runs on both backends; LoRA strength changes per request |
| 2.6 | Steering-vector builder, strength and layer controls | MB-08 | Preset vector built, applied, A/B-measured, removed cleanly |
| 2.7 | In-context examples, retrieval, verify & retry | LM-01..03 | Each one measured against the baseline, with the result recorded |
| 2.8 | Prompt optimisation, steering from feedback, preference data, evaluation gate | LM-04..06, LM-08, SR-10 | Promotion happens only through the gate; held-out results recorded |
| 2.9 | Fine-tuning tiers A–D (export/import first) | LM-07, SR-09 | Tier detected correctly (this PC = B); import path benchmarked |

Rules for every step: one commit with tests; update §5 statuses, §7 and §8; only one inference backend loaded at a time; no new heavy core dependencies
(training packages optional; charts are plain SVG).

### 8.3 Later phases (outline)
- **Phase 3 — Sessions & git:** resume after a crash, checkpoint before edit batches, branch per task, model-written commit messages, compaction (FR-14, FR-15).
- **Phase 4 — Packaging & platforms:** PyInstaller/onedir builds with the UI, Linux/WSL2 verification, installer polish (FR-16, NFR-02).
- **Phase 5 — Development-side integration (directive):** Claude Code ↔ local MCP worker, complexity/risk router for OMNI's own development, OS-level sandbox for command execution.
- **Housekeeping, any time:** flatten `K-Omni-main/K-Omni-main/` (owner decision); retire or port the LangGraph Docker pipeline (D-006); refresh `AGENTS.md`/`PREREQUISITES.md`.

## 9. Decision log
| ID | Date | Decision | Why / consequence |
|---|---|---|---|
| D-001 | 2026-12-04 | Adopted the reviewed agent core from `K-Omni-phase1.zip` | Implemented plan-v2 Phase 0/1; reused rather than rewritten. Legacy per-stage tests merged |
| D-002 | 2026-12-04 | UI = Next.js run locally + Python backend, shown in pywebview (owner) | Vercel can't make desktop apps; nothing deployed. Cost: Node 20+ and Python 3.12 |
| D-003 | 2026-12-04 | Local Ollama only, user-selectable model; app does not follow the Claude/Qwen workflow (owner) | Directive still governs how OMNI itself is built |
| D-004 | 2026-12-04 | `OMNI_Project_Plan_v2.docx` was the design source, except UI tech (D-002) | Now superseded by this document |
| D-005 | 2026-12-04 | Per-launch token + loopback/Origin checks on the local API | Prevents web pages driving the agent (CSRF / DNS rebinding) |
| D-006 | 2026-12-04 | Keep LangGraph only for the legacy Docker pipeline | Directive discourages it; removal deferred |
| D-007 | 2026-12-04 | Baseline model qwen3.5:4b; 2b as light comparison (owner delegated) | Plan default; fits 8 GB at 4-bit |
| D-008 | 2026-12-04 | Multi-language agent and benchmark (owner) | Test runners allowed in network-free form; installs denied |
| D-009 | 2026-12-04 | Fine-tuning offered by detected capability tier (owner) | Never automatic; gated |
| D-010 | 2026-12-04 | Neural controls via optional llama.cpp provider (owner) | Ollama doesn't expose steering/LoRA strength/KV/RoPE; A/B-measured; no safety-removal controls |
| D-011 | 2026-12-04 | All planning consolidated into this document (owner) | Replaces TASK_STATE, DECISIONS, HANDOVER, PHASE0_AUDIT, PHASE2_PLAN, DESKTOP_APP, ROADMAP. This deliberately departs from the directive §12 file list; directive file kept verbatim |

## 10. Risks and open issues
**Risks**
- Small models score low, especially on Rust, Java and C++. Per-language results keep this visible.
- Steering, RoPE scaling and fine-tunes can quietly lower quality. Every one is A/B-measured and gated.
- A GGUF file from Ollama may not load in a given llama.cpp build. Checked per model, falling back to Ollama-only controls.
- Benchmarks on CPU are slow across seven languages. The quick set is the default; the full set runs on request.
- Toolchain differences (Maven/Gradle offline caches, MSVC vs MinGW). Fixtures avoid external dependencies and are tested in CI.
- Options change between Ollama and llama.cpp versions. Options are discovered at runtime, and unknown ones are never sent.
- Overfitting to the benchmark. The held-out set is never used for optimisation.

**Known issues (v0.2)**
1. No real-model run yet.
2. Sessions are in memory only (fixed by FR-11).
3. Force-killing `start.py` can leave the Node server holding its port; Ctrl+C or closing the window is clean.
4. Legacy Docker pipeline uses LangGraph and Kali-specific prompts.
5. `K-Omni-main/AGENTS.md` and `PREREQUISITES.md` partly describe the older Kali/CLI focus.
6. Nested `K-Omni-main/K-Omni-main/` folder (flattening undecided).

**Owner actions pending:** approve Phase 2 · pull models · decide on flattening · optionally install llama.cpp (`llama-server`, `cvector-generator`) for 2.5+.

## 11. How to run, test and contribute
```powershell
cd K-Omni-main
.\scripts\bootstrap.ps1          # once: Python env (uv, 3.12) + UI install/build
.\scripts\doctor.ps1             # read-only diagnostics
.\scripts\start.ps1              # backend + UI, opens a window (--no-window, --dev, --port, --backend-port)
uv run --python 3.12 pytest -q   # backend tests (run from K-Omni-main/)
cd ui; npm run build             # UI build / type-check
```
Linux: `./scripts/bootstrap.sh`, `./scripts/doctor.sh`, `./scripts/start.sh`.

**Conventions.** One step per commit, with tests and a message referencing requirement IDs. Commits end with the Claude co-author line;
the repo-local git identity is set. Never claim a test passed without running it, and record results in §7. Don't overwrite user work; preserve
working components. Large logs go to files and only excerpts are reported. Ask the owner only about genuinely blocking decisions.
Destructive, privileged, deployment, download and training actions need the owner's approval.

## 12. Glossary
**Jail:** the project folder the agent is confined to. **Profile:** saved behaviour settings. **Steering vector:** a direction added to the model's internal
activations on chosen layers to shift behaviour without retraining. **LoRA:** small trainable adapter weights layered on a base model; QLoRA trains
them on a 4-bit model. **RACD:** retrieval-augmented context distillation, which supplies bounded, relevant history to the model. **DPO:** training from
preferred vs rejected output pairs. **Evaluation gate:** a benchmark-based check before anything new is used. **Held-out set:** benchmark
tasks never used for tuning. **KV cache:** the model's attention memory; storing it at lower precision saves RAM/VRAM.
