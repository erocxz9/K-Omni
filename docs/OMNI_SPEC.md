# OMNI — Requirements & Development Plan

> **What this page is for (24 December 2026):** the register of requirement IDs (§5) and the decisions D-001 to D-024 (§9). Both are in force.
> **§6, §7, §8 and §10 are a record** of v0.2 to v0.6.x and are not kept up to date. Today: [ARCHITECTURE.md](ARCHITECTURE.md), [TASK_STATE.md](TASK_STATE.md), and the roadmap in the [Bible](OMNI_PROJECT_BIBLE.md).

| Companion file | Role |
|---|---|
| `CLAUDE.md` | Short permanent rules for Claude Code (loaded automatically) |
| `docs/MASTER_ENGINEERING_DIRECTIVE.md` | Complete owner directive for *how OMNI is engineered*; kept verbatim; wins on engineering-process questions |
| `CHANGELOG.md` | What changed, release by release |
| `README.md`, `docs/DEMO.md` | User-facing quick start and CLI demo |

This document replaces the earlier HANDOVER, PHASE0_AUDIT, PHASE2_PLAN, TASK_STATE, DECISIONS, DESKTOP_APP and ROADMAP
files. They remain in git history (commit `62573f7` and earlier).

---

## Contents
1. How to use this document
2. Product vision and scope
3. Roles
4. Environment and constraints
5. Requirements (functional, model behaviour, accuracy & calibration dashboard, methodologies, non-functional, security, runtimes,
   frontier-class capabilities, sub-agents, output languages, connectors/skills/plugins, speed and time optimisation)
6. Architecture (record)
7. Status and verification (record)
8. Development plan (record) (Phase 2 in detail, Phase 3 capability parity and extensibility, later phases)
9. Decision log
10. Risks and open issues
11. How to run, test and contribute
12. Glossary

---

## 1. How to use this document
- **Starting a session:** read [AGENT_QUICK_START.md](AGENT_QUICK_START.md) and [TASK_STATE.md](TASK_STATE.md), then the requirements in §5 that the work touches.
- **Requirement IDs** (`FR-…`, `MB-…`, `AC-…`, `LM-…`, `NFR-…`, `SR-…`, `PR-…`, `FC-…`, `SA-…`, `OL-…`, `PL-…`, `PF-…`) are stable. Refer to them in commits and tests.
- **Status values:** ✅ Done (verified) · 🟡 Partial · ⬜ Planned · ⛔ Out of scope.
- **Updating:** when a step finishes, update its requirement statuses here, and [TASK_STATE.md](TASK_STATE.md). New decisions go to [DECISIONS.md](DECISIONS.md).
  Keep the CHANGELOG for release notes.
- **Precedence:** owner instructions in chat > this document (product scope) > master directive (engineering process) > older plan documents
  (`OMNI_Project_Plan_v2.docx`, the handoff .docx), which are historical input only.

## 2. Product vision and scope
> The product definition is [PRODUCT_VISION.md](PRODUCT_VISION.md) (D-058). This section describes its software engineering part.

**Vision.** A local coding agent for Windows and Linux in the style of Codex or Claude Code. It works inside a real project:
it reads, searches, edits, runs tests, fixes failures and asks before risky actions. It runs on the model the user chooses
from their own machine, with no paid APIs, and lets users tune, measure and improve that model.

**Goals**
1. A dependable agent on small local models (2B–9B), made accurate by checks around the model, not by model size.
2. Full user control of model behaviour, from sampling settings to changes inside the network while it runs (steering, adapters).
3. Accuracy that is measured: a multi-language benchmark and a live dashboard, not claims.
4. Learning methods that improve results over time, each gated by evaluation.
5. Portable across Windows 10/11, Linux distributions and WSL2; works on an 8 GB RAM, CPU-first machine.
6. **Feature parity with frontier coding agents** (Codex, Claude Code, Cursor-class tools): planning, codebase search, language-server
   diagnostics, multi-file changes, review mode, vision input, MCP tools, sub-agents and model cascades (§5.8).
7. **Any local runtime, not only Ollama**: llama.cpp, LM Studio, vLLM, Foundry Local / ONNX Runtime, KoboldCpp, Jan, LocalAI, llamafile,
   TabbyAPI and any OpenAI-compatible local server (§5.7).
8. **Large tasks split into modules** handled by sub-agents and integrated by an orchestrator (§5.9).
9. **User choice everywhere:** output programming and natural languages (§5.10); learning and working methodologies (§5.4);
   connectors, skills and plugins, including paid services the user chooses (§5.11).
10. **Calibration you can see:** a preview and efficiency dashboard showing how each setting changes results (§5.3).
11. **Fast enough to use:** a quick task in minutes, not tens of minutes, on an 8 GB laptop with a 4 GB GPU (§5.12).

**How we compete with frontier models (honest framing).** On an 8 GB laptop a local 2B–9B model doesn't reason as well as a frontier model.
OMNI closes the gap where it can be closed:
- **Equal features:** everything in §5.8.
- **Verification:** tests, compiler and language-server feedback decide whether a change is right, not the model's own claim.
- **Context engineering:** code search, repository map and retrieval, so a small model sees exactly the right code.
- **Bigger models when the hardware allows:** cascade from small to large local models; multi-GPU or remote local servers (vLLM) for
  users who have them.

Success is measured on the benchmark against published frontier-agent tasks of the same type, never claimed.

**Non-goals.** OMNI itself requiring paid APIs, cloud logins or subscriptions: the core stays local-first and fully usable offline
(D-003). Paid services are available only through connectors and plugins the user installs and pays the vendor for (D-016). Changing a model's
fixed architecture (layer count, heads, sizes), which needs full retraining.

**Anti-goals (a failure even if the code runs).** Documentation that claims unbuilt features. Edits applied silently or irreversibly.
Accuracy numbers without data behind them. OMNI-built tooling whose purpose is to strip a model's own safety training (D-014).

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
| FR-05 | Approval modes: ask (default), auto, read-only; diff preview before every write; approve / approve-all / deny (Full access mode: SR-12) | ✅ |
| FR-06 | Stop a running task; undo restores every file a session changed, byte-identical (originals backed up in `<project>/.omni/backups/<session>/`, which is write-protected from the agent) | ✅ |
| FR-07 | Desktop UI: sessions sidebar, live transcript (tool calls, diffs, approvals, summary), message box, minimal dark style | ✅ |
| FR-08 | Settings: pick any installed Ollama model (size, parameters, quantization shown); pull a model by name with progress | ✅ |
| FR-09 | Settings: project folder (the jail), context size, temperature, step limit, tool-calling mode; saved per user | ✅ |
| FR-10 | Command-line interface for the same engine (`python -m agent.cli`) | ✅ |
| FR-11 | Sessions, events and metrics persist across restarts (SQLite) | 🟡 2.1: `agent/store.py`; finished sessions + events + benchmark runs saved, `/api/agent/history`; UI history view ⬜ 2.4 |
| FR-12 | Language awareness: detect project language/build system and its test command; repository map within a token budget | 🟡 2.1: detection + test command (`agent/languages.py`, `/api/agent/projects/languages`); repo map ⬜ 3.1 |
| FR-13 | Multi-language support: Python, Java, Rust, JS/TS, Go, C/C++, C#, extensible | 🟡 2.1: detection for all; tasks for Python, JS/TS, Java, Rust, C#; Go/C/C++ tasks ⬜ 2.2 |
| FR-14 | Resume an interrupted session; checkpoint before edit batches; branch-per-task git workflow | ⬜ Phase 3 |
| FR-15 | Conversation compaction when the context fills (basic trimming exists) | 🟡 |
| FR-16 | Packaged app (`omni.exe` / Linux binary) that starts on a clean machine | 🟡 v0.3: `scripts/build_app.py` → Windows zip (built + self-checked + UI smoke-tested here, 23 MB); Linux tar.gz + per-user `install.sh` built in CI only (not run on a real Linux machine yet); clean-machine test ⬜ |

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
| MB-11 | OMNI does not build tooling whose purpose is to strip a model's safety training (e.g. refusal-direction removal). Users may still load any model file they choose (PR-10) | (policy, D-014) |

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
| AC-01 | Benchmark tasks in `benchmarks/tasks/<lang>/<id>/` (fixture, `task.md`, `check`, `meta.json`); ≥ 40 tasks; categories: bug fix, add function, refactor, add test, explain | 🟡 9 tasks (bug fix, add function); check lives in `meta.json`; protected test files restored before checking |
| AC-02 | Languages and network-free checks: Python `pytest`, Java `mvn -o test` / `gradle --offline test`, Rust `cargo test --offline`, JS/TS `node --test` / `npm test`, Go `go test ./...`, C/C++ `ctest` / `make test`, C# `dotnet test --no-restore` | ⬜ |
| AC-03 | Fixtures have no third-party dependencies; missing toolchains are reported as **skipped**, never as failed | ✅ |
| AC-04 | 20% held-out tasks that prompt optimisation never sees | ⬜ 2.2 |
| AC-05 | Runner: temp copy inside the jail, auto mode, fixed seed, sequential, cancellable, shows remaining time; quick set (1 per language) and full set | ✅ `python -m benchmarks` (temp copy is the agent's jail) |
| AC-06 | Metrics: pass/fail, steps, tool calls, invalid calls, first-try edit match, tokens, tokens/s, time, peak RAM, token confidence (when `n_probs` is available) | 🟡 all but peak RAM (2.4) and token confidence (2.5) |
| AC-07 | Right-side collapsible **Accuracy** panel; tabs Live · Benchmark · Trends | ⬜ 2.4 |
| AC-08 | Live tab: current-session metrics from the event stream | ⬜ 2.4 |
| AC-09 | Benchmark tab: run quick/full, filter by language and category; pass rate by language × category; A/B of two models, profiles or neural controls; click a failure to open its transcript | ⬜ 2.4 |
| AC-10 | Trends tab: pass rate over time, labelled by profile, neural controls and learning methods | ⬜ 2.4 |
| AC-11 | Fewer than 5 results → "not enough data"; every metric links to its definition | ⬜ 2.4 |
| AC-12 | CI runs the benchmark against a scripted fake model | ✅ |
| AC-13 | **Calibration impact:** for any change of profile, neural control, methodology, plugin or output language, show before/after differences in pass rate, first-try edit match, tool validity, time, tokens and RAM, with sample counts and confidence ranges | ⬜ 2.4 |
| AC-14 | **Preview before apply:** while editing calibration, run the same prompt or 1–3 quick tasks with current vs new settings side by side (outputs, diffs, metrics); save only after seeing it | ⬜ 2.4 |
| AC-15 | **Sensitivity sweeps:** vary one setting (temperature, top_p, steering strength −2…+2, LoRA scale, context size, best-of-N) over the quick set; chart metric vs value and suggest the best value | ⬜ 2.4 |
| AC-16 | **Efficiency metrics:** time to solution, tokens per solved task, prompt and generation tokens/s, first-token latency, peak RAM/VRAM, CPU/GPU use, retries, approvals per task, paid-connector cost (PL-11) | ⬜ 2.4 |
| AC-17 | **Methodology attribution:** with/without comparison of each enabled methodology per language and category | ⬜ 2.8 |
| AC-18 | **Sub-agent view:** per-module time, tokens, status and critical path (SA-07) | ⬜ 3.4 |
| AC-19 | Quality signals beyond tests: lint/format clean, language-server diagnostics count, diff size, review findings | ⬜ 3.2 |
| AC-20 | Export metrics as CSV/JSON and a one-page report | ⬜ 2.4 |

**Dashboard layout (right-side panel):** Live · **Calibrate** (preview, sweeps, impact) · Benchmark (A/B) · **Efficiency** · Trends.

Proposed targets, fixed after the first real baseline: tool-call validity ≥ 95%, first-try edit match ≥ 80%, a measurable gain from LM-01..03.

### 5.4 Learning and working methodologies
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

Additional methods:

| ID | Method | How it works | Changes weights | Status |
|---|---|---|---|---|
| LM-09 | RLHF pipeline | Human feedback (LM-06) → preference optimisation (DPO/ORPO/KTO) → LoRA adapter (LM-07) → evaluation gate | Yes | ⬜ 2.9 |
| LM-10 | Self-consistency / best-of-N | Generate N candidate solutions; tests, linters or voting choose one (N limited by RAM) | No | ⬜ 2.7 |
| LM-11 | Reflexion | After a failure the model writes a short lesson; lessons are stored per project and retrieved on similar tasks | No | ⬜ 2.7 |
| LM-12 | Plan-and-execute | Explicit plan, step-by-step execution with checks after each step; feeds sub-agent decomposition (§5.9) | No | ⬜ 2.8 |
| LM-13 | Tree search | Explore alternative edits as a search tree (tree-of-thought / MCTS-style) with test results as the reward; bounded depth and width | No | ⬜ 2.8 |
| LM-14 | Teacher→student distillation | A larger local model (or a user-enabled remote connector, PL-04) solves tasks; verified solutions train or prompt the smaller model | Optional | ⬜ 2.9 |
| LM-15 | **Methodology selector** | Users opt into methodologies per profile or per task, combine them, see estimated time/RAM cost and compatibility warnings; presets *Fast*, *Accurate*, *Learn from me*; every run records the methodologies used | — | ⬜ 2.7 |

**The 10 selectable methodologies** (LM-15). Each can be switched on or off and is measured on the dashboard (AC-17):

| # | Methodology | Kind | Built from | Relative cost |
|---|---|---|---|---|
| 1 | RLHF (preference learning) | learning, changes weights | LM-06, LM-07, LM-09 | high (training) |
| 2 | RACD (retrieval-augmented context distillation) | learning, context | LM-02 | low |
| 3 | In-context learning & skills | working, context | LM-01, PL-02 | low |
| 4 | Test-driven verify & retry | working | LM-03 | medium |
| 5 | Self-consistency / best-of-N | working | LM-10 | medium–high |
| 6 | Reflexion (lessons from failures) | learning, memory | LM-11 | low |
| 7 | Plan-and-execute / modular decomposition | working | LM-12, §5.9 | medium |
| 8 | Tree search over solutions | working | LM-13 | high |
| 9 | Prompt & profile optimisation | learning, offline | LM-04 | medium (offline) |
| 10 | Teacher→student distillation | learning | LM-14 | high (offline) |

Steering from feedback (LM-05) and the evaluation gate (LM-08) apply on top of any combination.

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
| SR-01 | All agent and MCP file access is jailed to the chosen folder (`resolve_inside` in `agent/tools.py`); drive roots and the home folder are refused as project folders | ✅ |
| SR-02 | Commands never run through a shell; chaining, pipes and redirects are rejected | ✅ |
| SR-03 | Denied in Read-only, Ask and Auto modes: shells, deletion, network tools, package installs/fetches, `git push/reset/clean/rebase/remote/config/gc` (lifted only in Full access, SR-12) | ✅ |
| SR-04 | Language test runners are allowed only in their network-free forms (FR-13); builds need approval | ✅ |
| SR-05 | Backend and UI bind to 127.0.0.1; a random token per launch, held only server-side; loopback Host + Origin/Sec-Fetch-Site checks | ✅ |
| SR-06 | MCP filesystem root comes from `OMNI_WORKSPACE`, never from the caller; Docker only with `OMNI_ENABLE_DOCKER=1`, context jailed, no container network | ✅ |
| SR-07 | Self-builder pytest arguments filtered to an allowlist | ✅ |
| SR-08 | Model output, repository files, retrieved text, vectors, adapters and imported models are treated as untrusted (checked, size-limited, never executed) | 🟡 |
| SR-09 | Model downloads, model builds, training and promotions happen only on an explicit user action | 🟡 (pull ✅) |
| SR-10 | Learning data stays local, can be viewed and deleted, and is never uploaded | ⬜ |
| SR-11 | Never weaken these controls to make a feature work; enforce them at the execution boundary, not only in prompts | (policy) |
| SR-12 | **Permission modes** (like Codex / Claude Code): *Read-only* · *Ask first* (default) · *Auto* · **Full access** (opt-in per project). Full access lifts the folder jail, command deny rules and approvals for that project, after a one-time confirmation that names the risks; it's shown in a red banner on every screen and can be revoked at any time. Backups and undo stay on in every mode | ⬜ 3.6 |
| SR-13 | Protections against *outside* attackers stay on in every mode, Full access included: loopback binding, per-launch token, Origin checks (SR-05), and untrusted-file handling for downloaded models, vectors and adapters (SR-08) | (policy) |

### 5.7 Model runtimes (providers)
All runtimes sit behind one provider interface (chat, tool calls, streaming, model list, capability report, health), so the agent,
benchmark and dashboard work the same on each. A runtime is used only if it is installed and running locally; OMNI detects it and
never installs it automatically. Default ports below are typical values, to be confirmed at implementation.

| ID | Runtime | Why users want it | Integration | Platforms | Status |
|---|---|---|---|---|---|
| PR-01 | Ollama | easiest model management | native API (`/api/chat`, `/api/tags`, `/api/show`, `/api/create`) | Win, Linux | ✅ |
| PR-02 | llama.cpp `llama-server` | full in-network control (steering, LoRA strength, KV cache, RoPE, samplers) | native `/completion` + OpenAI routes | Win, Linux | ⬜ 2.5 |
| PR-03 | LM Studio | popular desktop app, curated GGUF/MLX catalogue | OpenAI-compatible server (typically `:1234`) + model list | Win, Linux | ⬜ 2.5 |
| PR-04 | vLLM | high throughput, large models, multi-GPU, tensor parallel | OpenAI-compatible server | Linux / WSL2 + NVIDIA | ⬜ 2.5 |
| PR-05 | Microsoft Foundry Local / ONNX Runtime GenAI | Windows-native, DirectML/NPU acceleration | OpenAI-compatible endpoint | Windows | ⬜ 2.5 |
| PR-06 | KoboldCpp, llamafile | single-file portable runtimes | OpenAI-compatible endpoints | Win, Linux | ⬜ 2.5 |
| PR-07 | Jan, LocalAI | local app/server ecosystems | OpenAI-compatible endpoints | Win, Linux | ⬜ 2.5 |
| PR-08 | TabbyAPI (ExLlamaV2/V3) | fast GPU-only EXL2/EXL3 quantized models | OpenAI-compatible server | NVIDIA | ⬜ 2.5 |
| PR-09 | Generic OpenAI-compatible local server | anything else (SGLang, TGI, text-generation-webui …) | base URL + model name; local or LAN addresses only | any | ⬜ 2.5 |
| PR-10 | Hugging Face model import | use models not packaged for a runtime | download GGUF/safetensors on user action → load in llama.cpp/Ollama/vLLM | any | ⬜ 3.x |

| ID | Requirement | Status |
|---|---|---|
| PR-11 | Runtime picker in Settings: detected runtimes, health, models per runtime; switch without restarting the app | ⬜ 2.5 |
| PR-12 | Capability report per runtime and model (tool calling, vision, thinking, max context, which neural controls apply), used to show or hide features | ⬜ 2.5 |
| PR-13 | Tool calling where native support is missing: strict JSON fallback or grammar-constrained output (llama.cpp `json_schema`) | 🟡 (JSON fallback ✅) |
| PR-14 | **Model catalogue** of recommended open coding models with license, size, RAM/VRAM need and the runtimes that can load them. Families to evaluate include Qwen coder models, DeepSeek coder models, Mistral's Codestral/Devstral, Google Gemma, Microsoft Phi, Meta Llama, IBM Granite and GLM. The catalogue is filled from the benchmark (AC-*) on the user's hardware, never from marketing claims; exact versions are confirmed at implementation | ⬜ 2.5 |
| PR-15 | Only one runtime runs inference at a time on 8 GB machines; others are left idle or stopped on request | ⬜ 2.5 |
| PR-16 | LAN servers (a stronger local machine on the same network) are allowed by explicit address; still no paid or cloud APIs | ⬜ 2.5 |

### 5.8 Frontier-class agent capabilities
| ID | Capability | What it adds | Status |
|---|---|---|---|
| FC-01 | Plan mode | Model drafts a step plan; user edits or approves; execution follows the plan with progress ticks | ⬜ 3.1 |
| FC-02 | Codebase index & semantic search | Local embeddings (small embedding model via the active runtime) + FTS5 hybrid search over the project; `search_code` tool | ⬜ 3.1 |
| FC-03 | Language-server diagnostics | Runs the project's language server (pyright, rust-analyzer, jdtls, gopls, clangd, tsserver, OmniSharp) when installed; errors after each edit are fed back to the model — large accuracy gain for small models | ⬜ 3.2 |
| FC-04 | Multi-file patches | Apply a set of edits atomically with one combined diff and one approval; partial failure rolls back | ⬜ 3.2 |
| FC-05 | Review mode | Review the working tree or a branch diff: findings with file/line, severity and a suggested fix | ⬜ 3.3 |
| FC-06 | Vision input | Paste screenshots, diagrams or error images for models with vision capability (PR-12) | ⬜ 3.3 |
| FC-07 | MCP client | Use external MCP tool servers the user adds (local stdio/HTTP); each tool goes through the same permission mode | ⬜ 3.4 |
| FC-08 | Sub-agents | Delegate search or test-running to a sub-agent with its own small context; runs sequentially on 8 GB, in parallel when RAM/VRAM allows | ⬜ 3.4 |
| FC-09 | Model cascade | Start with a small fast model; escalate to a larger local model after failed tests or low confidence; per-step model choice recorded | ⬜ 3.5 |
| FC-10 | Draft-and-verify | Small model drafts, larger model or tests verify; speculative decoding where the runtime supports it | ⬜ 3.5 |
| FC-11 | Reasoning budget | Per-task thinking level/budget for thinking models (`think` level, llama.cpp `--reasoning-budget`) | ⬜ 3.5 |
| FC-12 | Web & docs lookup (opt-in) | Fetch documentation pages or search results when the user enables network for a session; results treated as untrusted | ⬜ 3.6 |
| FC-13 | Project memory | Per-project notes and conventions (an `OMNI.md` like `CLAUDE.md`) loaded automatically, editable in the UI | ⬜ 3.1 |
| FC-14 | Slash commands & skills | `/plan`, `/review`, `/test`, `/explain`, user-defined skills from markdown | ⬜ 3.3 |
| FC-15 | Editor & terminal integration | Open a file at a line in the user's editor; integrated terminal panel that shows commands the agent ran | ⬜ 4.x |
| FC-16 | Long-context handling | Automatic compaction + retrieval instead of stuffing; RoPE/YaRN extension where measured to help (MB-09) | ⬜ 3.5 |

### 5.9 Sub-agent task decomposition
Large tasks are split into modules that sub-agents build separately and the orchestrator integrates (extends FC-08).

| ID | Requirement | Status |
|---|---|---|
| SA-01 | The orchestrator splits a large task into **modules**, each with a goal, files/interfaces it owns, acceptance tests and dependencies (a dependency graph). The user sees, edits and approves the breakdown before work starts | ⬜ 3.4 |
| SA-02 | **Interfaces first:** the orchestrator writes module interfaces/stubs and shared contracts before implementation, so modules can proceed independently | ⬜ 3.4 |
| SA-03 | Each module runs in a **sub-agent** with its own bounded context, role (coder, tester, reviewer, documenter, researcher), model/profile, output language (OL) and methodology (§5.4) | ⬜ 3.4 |
| SA-04 | **Scheduling:** dependency order; modules run in parallel only when RAM/VRAM, runtimes or LAN servers allow it, otherwise as a queue. Pause, resume, retry or cancel per module | ⬜ 3.4 |
| SA-05 | **Isolation:** each module works on its own branch/worktree or scratch copy; merge with conflict detection, then integration tests across modules | ⬜ 3.4 |
| SA-06 | Sub-agents return a bounded summary (what changed, tests, open issues). On failure: retry, escalate to a bigger model (FC-09), re-split, or ask the user | ⬜ 3.4 |
| SA-07 | **Module board** in the UI: tree/board of modules with status, per-module transcript and diffs, grouped approvals, critical path | ⬜ 3.4 |
| SA-08 | Every module and sub-agent runs under the same permission mode and plugin permissions as the parent (no privilege gain by delegation) | ⬜ 3.4 |

### 5.10 Output language preferences
| ID | Requirement | Status |
|---|---|---|
| OL-01 | Settings: preferred **programming language(s)** for new code, with version and toolchain (e.g. Python 3.12, Java 21 + Gradle, Rust edition, TypeScript + Node, Go, C++20 + CMake, C# .NET) and preferred frameworks | 🟡 2.1: `output_language` setting + API; UI field ⬜ 2.3 |
| OL-02 | Per-task override from a language chip in the message box; per-module choice in sub-agent plans (SA-03), so one task can mix languages (e.g. Rust core + TypeScript UI) | ⬜ 2.3 |
| OL-03 | In an existing project the detected language (FR-12) wins by default; a conflicting preference triggers a question, never a silent rewrite into another language | ✅ (system prompt rule) |
| OL-04 | **Port/translate** task type: convert a file or module to another language, port its tests, run both test suites, report differences | ⬜ 3.3 |
| OL-05 | Style per language: formatter, linter, naming and test framework (ruff/black, rustfmt, gofmt, prettier, google-java-format, clang-format, dotnet format); applied and checked after edits when installed | ⬜ 2.3 |
| OL-06 | **Natural language** of responses, explanations and code comments is selectable (e.g. English, Hindi, Telugu, Spanish); code identifiers stay in the chosen programming convention | ⬜ 2.3 |
| OL-07 | Benchmark and dashboard report results per output language, so users see which languages their model handles well | ⬜ 2.4 |

### 5.11 Connectors, skills and plugins
Users extend OMNI with what they need, including paid third-party services they choose to use (D-016).

| ID | Requirement | Status |
|---|---|---|
| PL-01 | **Plugin** = a signed/hashed package with a manifest (name, version, publisher, price model, permissions, entry points) bundling any of: skills, tools (MCP servers), connectors, slash commands, methodologies, dashboard widgets | ⬜ 3.7 |
| PL-02 | **Skills:** markdown instructions + examples (like Claude skills), selectable per task and auto-suggested by task type; user-authored or installed | ⬜ 3.3 |
| PL-03 | **Connectors**, free or paid at the user's choice. Examples: GitHub/GitLab/Bitbucket, Jira/Linear, Slack/Teams, Confluence/Notion, databases (PostgreSQL, MySQL, SQLite, MongoDB), cloud (AWS, Azure, GCP), CI/CD, package registries, documentation search | ⬜ 3.7 |
| PL-04 | **Remote model connectors** (optional, off by default): OpenAI-compatible or vendor APIs (e.g. OpenAI, Anthropic, Google, Mistral) with the user's own key; usable as a cascade escalation target (FC-09) or a sub-agent model (SA-03). Clearly labelled "sends code off this PC" | ⬜ 3.8 |
| PL-05 | **Catalogue UI:** browse, install from file, git URL or registry; shows publisher, price (free / paid / subscription, as stated by the vendor), permissions, version and changelog. OMNI processes no payments; paid plugins use the vendor's own licence or account | ⬜ 3.7 |
| PL-06 | **Permissions enforced at the boundary:** declared filesystem scope, network hosts, commands and secrets; approved at install and again when they grow. Plugins run as separate processes (MCP stdio/HTTP), never imported into OMNI | ⬜ 3.7 |
| PL-07 | **Credentials** in the OS keychain (Windows Credential Manager, libsecret/KWallet); never in settings files, logs, prompts or model context; secrets redacted from tool output | ⬜ 3.7 |
| PL-08 | **Data-egress notice:** before a connector first sends code or data off the PC, show what and where; a session indicator stays visible while egress is possible. Full access mode does not skip this consent | ⬜ 3.7 |
| PL-09 | Enable/disable plugins per project; features appear only when the required plugin and model capability are present (PR-12) | ⬜ 3.7 |
| PL-10 | Plugin/skill/connector SDK with templates, a local test harness and documentation | ⬜ 3.8 |
| PL-11 | Usage and cost tracking for paid connectors (calls, tokens, estimated cost from rates the user enters) shown on the dashboard, with optional budget limits | ⬜ 3.8 |
| PL-12 | Plugin output is untrusted: it can't change permission modes, approve actions or alter other plugins' permissions (prompt-injection defence) | ⬜ 3.7 |

### 5.12 Speed and time optimisation
Measured on the reference PC (i5-12500H, 8 GB RAM, RTX 3050 Laptop 4 GB): `qwen3:4b` Q4_K_M with `num_ctx` 8192 loads as 4.2 GB, of
which only 2.7 GB fits in VRAM. The rest runs on the CPU, and benchmark tasks take 13–16 minutes each. Main causes: CPU/GPU split, qwen3's
default thinking output, a large context re-read every step, and long tool schemas. Targets: a quick-set task under 3 minutes with a 4B model,
first token under 5 s on a warm model.

| ID | Requirement | Status |
|---|---|---|
| PF-01 | **Fit-to-GPU planner:** from model size, quantization, `num_ctx` and KV-cache type, estimate VRAM/RAM; pick the largest context that keeps the model fully on the GPU; warn when layers would spill to the CPU and show the expected slowdown | ⬜ 2.2 |
| PF-02 | **Thinking control** (🟡 v0.3.1: setting + UI; measured: off is worse for qwen3): `think` off / low / medium / high per profile and per task (Ollama `think`; `/no_think` fallback for models without it). Default *off* for tool steps, *on* for planning and hard retries | ⬜ 2.2 |
| PF-03 | **Runtime speed settings** surfaced and explained: flash attention and KV cache q8_0/q4_0 (`OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`), `num_gpu` layers, `num_thread`, `num_batch`, `keep_alive` (model stays loaded between steps), `num_predict` cap per step | ⬜ 2.2 |
| PF-04 | **Prompt-prefix reuse:** stable system prompt + tool list first so the runtime's prompt cache is reused; compact tool schemas; tool outputs trimmed to what the step needs | ⬜ 2.2 |
| PF-05 | **Context discipline:** small default context (4096) with retrieval/compaction instead of a large window (FC-16); context grows only when a step needs it | ⬜ 2.2 |
| PF-06 | **Fewer model calls:** batch read-only tool calls in one step; deterministic actions (running tests after an edit, listing files at start) done by OMNI without a model round-trip; early stop when tests pass | ⬜ 2.2 |
| PF-07 | **Model routing by step:** a small fast model for reading, searching and summaries; the larger model only for edits and planning (FC-09). One model loaded at a time unless both fit in memory | ⬜ 3.5 |
| PF-08 | **Speculative decoding** with a draft model where the runtime supports it (llama.cpp `--spec-draft-model`, vLLM) — measured, not assumed | ⬜ 2.5 |
| PF-09 | **Time budgets:** per-task wall-clock budget and per-step token budget; the UI shows elapsed time, ETA and tokens/s live; a budget hit stops cleanly with partial results | ⬜ 2.2 |
| PF-10 | **Speed benchmark mode:** prompt tokens/s, generation tokens/s, first-token latency, load time and VRAM/RAM split per model and setting, saved to the store and shown on the Efficiency tab (AC-16) | ⬜ 2.2 |
| PF-11 | **Speed presets:** *Fastest* (think off, 4K context, q8 KV cache, fully on GPU), *Balanced*, *Best quality*; the preview (AC-14) shows the time/quality trade-off before applying | ⬜ 2.3 |
| PF-12 | Methodology cost control: best-of-N, tree search and sub-agents show estimated time before running and respect the time budget (LM-15, SA-04) | ⬜ 2.7 |

**Quick wins to try now (owner, no code needed):** set the user environment variables `OLLAMA_FLASH_ATTENTION=1` and
`OLLAMA_KV_CACHE_TYPE=q8_0`, then restart Ollama; use a 4096 context; prefer `qwen3:4b` over `qwen3:8b` on this GPU (8B Q4 is 5.2 GB and
cannot fit in 4 GB VRAM).

## 6. Architecture (record of v0.2)
```
 pywebview window / browser
        │ same-origin, no token
        ▼
 Next.js UI  (ui, 127.0.0.1:3210)
   app/page.tsx · components/Transcript.tsx · components/SettingsDrawer.tsx · lib/api.ts
   app/api/[...path]/route.ts  proxy: Host/Origin/Sec-Fetch-Site checks, adds X-OMNI-Token
        │
        ▼
 FastAPI  (dashboard/app.py, 127.0.0.1:8090; loopback middleware)
   agent/api.py       /api/agent/*  (token + loopback Host)
   agent/service.py   SessionManager: one run at a time, events, approvals, stop, undo
   agent/settings.py  %APPDATA%\OMNI\settings.json | ~/.config/omni/settings.json (OMNI_CONFIG_DIR overrides)
   agent/ollama_admin.py  health, models (/api/tags, /api/show), pulls
   agent/loop.py tools.py policy.py commands.py schema.py llm.py   engine (also used by agent/cli.py)
        │
        ▼
 Ollama (OLLAMA_API_BASE, default http://127.0.0.1:11434)     [planned: provider interface for llama.cpp, LM Studio, vLLM, Foundry Local, … §5.7]
```
**Agent API (`/api/agent`).** `GET /health` · `GET /models` · `GET /models/{name}/details` · `POST /models/pull` (SSE) · `GET|PUT /settings` ·
`GET|POST /sessions` · `GET /sessions/{id}` · `GET /sessions/{id}/events?after=N` (SSE) · `POST /sessions/{id}/approval {yes|no|always}` ·
`POST /sessions/{id}/stop` · `POST /sessions/{id}/undo`. Event kinds: info, assistant, tool_call, tool_result, approval, approval_result, warn, error, final, end.

**Other modules (removed 22 Dec 2026, D-049; listed for history).** `core/gateway` (LiteLLM roles) · `core/orchestrator` (LangGraph Docker-tool pipeline, plan/approve/SSE API, self-builder) ·
`mcp_servers/` filesystem, kali_shell (restricted), git_ops, desktop_ops · `learning/` traces, DPO distiller, RLHF bundle, promotion checks ·
`evolution/registry` model store and DeploymentGate.

**Repository layout.** Workspace root: `CLAUDE.md`, `CHANGELOG.md`, `docs/` (this file, the directive). Application: repository root (flattened in v0.3.2)
(agent, ui, core, dashboard, mcp_servers, learning, evolution, scripts, skills, tests, workspace). Config env vars: `OMNI_UI_PORT`,
`OMNI_BACKEND_PORT`, `OLLAMA_API_BASE`, `OMNI_CONFIG_DIR`, `OMNI_WORKSPACE`, `OMNI_ENABLE_DOCKER`, `OMNI_API_TOKEN` (set by the launcher).

## 7. Status and verification (record, v0.2 to v0.6.x)
**Done (2026-12-04, Windows 11).**
- Phase 0 audit, repository repair, v0.2 desktop app. Commits: `3045c78` (baseline import) → `2646ce9` (v0.2) → docs commits.
- `uv run --python 3.12 pytest -q` → **99 passed, 1 skipped**. `npm run build` OK. `scripts/doctor.ps1` → ready.
- Live UI run against a scripted fake Ollama: list → read → edit approval with diff → applied → Undo restored the file.

**Phase 0 findings, all fixed in v0.2:** unrestricted shell MCP tool; host Docker socket use; caller-chosen filesystem root; unfiltered
self-builder test args; 5 Windows-only test failures; WAL/SHM files in tree; missing bootstrap/doctor/start scripts; documentation drift.

**Step 2.1 (2026-12-04):** store, language detection, safe test runners, output-language setting, benchmark harness with 9 tasks in 5
languages, CI fake-model run. `pytest -q` → **108 passed, 1 skipped**. `python -m benchmarks --fake --set full` → 6/6 runnable pass,
3 skipped (this PC has Python and Node; no JDK, Rust or .NET SDK). A no-op model fails all six, so the checks are real.

**v0.3 (2026-12-04):**
- **Providers** (`agent/providers.py`): OpenAI-compatible client for local servers (LM Studio, llama.cpp, vLLM, Jan, LocalAI,
  KoboldCpp, TabbyAPI, Ollama `/v1`) and remote APIs (OpenAI, Gemini, Mistral, Groq, OpenRouter, DeepSeek); Claude via the official
  `anthropic` SDK (optional install). Remote use needs `--yes-remote` and a key from the environment (D-016). Tested offline with fakes;
  **no real remote run yet** (no keys on this PC; Claude Pro login cannot be reused for API calls).
- **Desktop app** (`omni_desktop.py`): one process serves the static UI export and only the agent API; per-launch token kept server-side;
  same loopback/same-origin rules as the Next proxy. `dist/omni/omni.exe` launched here: Ollama connected, models listed, settings saved.
- `pytest -q` → **124 passed, 1 skipped** (v0.3.1).
- **First real-model baseline (qwen3:4b Q4_K_M, num_ctx 8192, seed 42, full set):** 2/6 runnable tasks passed (33%): js-add-chunk,
  py-bugfix-average. 3 skipped (no JDK/Rust/.NET SDK). 0 invalid tool calls; every first edit applied. 82 min total, 5–23 min per task,
  11.6–18.5 tokens/s. py-add-slugify hit the 600 s request timeout in its first step (long thinking output), and 2 tasks stopped after
  2–3 steps without fixing the bug. These are the 'before' numbers for step 2.2 (speed: thinking control, GPU fit). qwen3:8b not run yet.
- **Troubleshooting round (v0.3.1), same 6 runnable tasks, qwen3:4b:**

  | Run | Change | Passed | Total time | tokens/s | Finding |
  |---|---|---|---|---|---|
  | baseline | num_ctx 8192, no step cap | 2/6 | 82 min | 12–18 | model spills off the 4 GB GPU; one step hit the 600 s timeout and killed the task |
  | v2 | num_ctx 4096, thinking **off**, cap 1024, test re-check | 1/6 | 12 min | 28–30 | 6.7× faster, but the capped reasoning text was taken as the final answer |
  | v3 | + capped reply treated as unfinished | 1/6 | 19 min | ~29 | with thinking off qwen3 still writes 3–16k chars of reasoning as plain text and never acts |
  | v4 | thinking **on** (model default), cap 4096 | **3/6** | **58 min** | **30–33** | clean answers; remaining 3 fails hit the cap during long thinking |

  Direct probe: same prompt, thinking off → 141 s and no answer; thinking on → 122 s and the correct one-line fix. Defaults are now
  thinking = model default, num_ctx 4096, 4096 tokens per step, test re-check before "done" (2 retries), one retry after a timeout.
  After v4 the cap now doubles (up to 16384) after a capped reply; **not measured yet**.
- **Bugs fixed in this round:** the harness dropped the agent's error message; a request timeout ended the whole task; a capped
  reply counted as "done"; the agent could finish without passing tests; a connect failure was mislabelled as a slow model (caught by tests).

**v0.3.2 / v0.3.3 (2026-12-05): repository and distribution.**
- Repository published at https://github.com/erocxz9/K-Omni. The nested `K-Omni-main/` folder was flattened, which also moved the CI
  workflow to `.github/workflows/` at the root, where GitHub runs it (it had never run before). First GitHub CI run: tests and UI build
  pass on Ubuntu and Windows.
- Distribution (D-023): pushing a `v*` tag runs the `release` job, which builds the Windows and Linux packages on GitHub and attaches
  them to a GitHub Release with stable names. README download link:
  `https://github.com/erocxz9/K-Omni/releases/latest/download/omni-windows-x64.zip`.
- Clean-up: local user names removed from stored benchmark results; Next.js starter README removed. Local Windows build of v0.3.2 passed
  its self-check after the flatten; `pytest -q` → 124 passed, 1 skipped.
- The v0.3.2 tag did not start a workflow run (pushed together with `main`); v0.3.3 is the first tag released through CI. The
  published `omni-windows-x64.zip` was downloaded and its `omni.exe --check` passed (Ollama reached).
- v0.3.4: README/PREREQUISITES rewritten; release notes name the app files; model server URLs restricted to http(s).
  Security checks: pip-audit, npm audit → no known vulnerabilities; bandit → no high-severity findings; git-history secret scan → none.
  `pytest -q` → 125 passed, 1 skipped.

**v0.4.0 (2026-12-05): review items E1, E2, E3, E7, E10.**
- E1 provider picker in Settings (`provider`, `base_url`, `allow_remote` settings; remote presets refused unless opted in;
  keys only from environment variables, D-024). E2 per-step `metrics` events + speed bar + `/runtime` (GPU, loaded models).
  E3 native folder dialog via pywebview (`/capabilities`, `/pick-folder`; app window only). E7 `agent/gpu.py` planner
  (nvidia-smi + model shape): qwen3:4b on the 4 GB RTX 3050 → recommends 4096, flags 8192 and qwen3:8b as spilling.
  E10 WebView2 registry check with an explanation dialog.
- In-app test (packaged exe, native window): model source list, opt-in switch, key message, Choose… opened the Windows
  folder dialog, GPU notice for qwen3:4b (fits) and qwen3:8b (spills, 5.8 GB). Speed bar checked with a scripted model
  (30 tok/s, context meter, totals). A real-model run was not possible: the PC had 0.7 GB of 7.7 GB RAM free
  (Ollama: "model requires more system memory").
- Bugs found by the in-app test and fixed: session history was never saved in the app (since v0.3); unreadable
  low-memory error; stale provider model list.
- `pytest -q` → 138 passed, 1 skipped. UI build OK. Windows build self-check OK.

**v0.5.0 (2026-12-05): master-requirements milestone v0.5a Foundations.** Migrations (`PRAGMA user_version`, backup,
rollback); task transitions and events saved as they happen; restart → Interrupted, never replayed; test commands ask
once per task (Ask) and are denied (Read-only); append-only audit log; injection/API security tests. `pytest -q` →
149 passed, 1 skipped. Checked in the packaged app with a seeded v0.4 database. See CHANGELOG and docs/TASK_STATE.md.

**v0.5.1 (2026-12-05): v0.5b part 1.** Stable-prefix compaction, file overview in the first message, time limit per task,
RAM/disk detection, context-meter fix, 15 tasks (12 development + 3 held-out). Real-model benchmark not run: 0.8 GB RAM
free, Ollama returned "memory layout cannot be allocated". 155 passed, 1 skipped.

**v0.6.x terminal app (2026-12-10, branch `omni-tui`).**
- **Interactive TUI** (`agent/tui.py`, the default for `omni-agent` with no command): ✅ verified on Windows and on Kali with a real local model.
- **Honest status:** a failed last test run ends as `needs_review`, not `done` (D-041). ✅
- **Evidence:**
  - 340 passed, 1 skipped (Windows, `d30a0de`).
  - Kali: `qwen2.5-coder:1.5b` fixed `calc.py`, with tests checked: done in 228 s.
  - Bonsai 1-bit benchmarks: 4B writes 6.1 tokens/s, 8B writes 4.1 tokens/s.
  - Details in [ACTIVITY_2026-12-10.md](history/ACTIVITY_2026-12-10.md).
- **Worktrees and the workflow engine:** ⬜ Proposed (`WORKFLOW_ENGINE.md`).

**Not verified.** Remote providers with real keys. Linux/WSL2 on a real machine (the Linux package is built in CI but not run on a desktop). The exe is not code-signed, so Windows SmartScreen warns on first run. Packaged app on a clean machine.
A full agent task inside the packaged app with a real model (owner will test).

**Phase tracker** (master directive phases → status): 0 audit ✅ · 1 portable foundation ✅ (Linux run pending) · 2 inference provider ✅ (no real
model run yet) · 3 MCP 🟡 (servers hardened; Claude Code ↔ MCP worker not wired) · 4 orchestration 🟡 (sessions/approvals; no complexity router) ·
5 restricted execution 🟡 (jail/deny/undo; no OS-level sandbox) · 6 memory ⬜ · 7 RACD ⬜ · 8 feedback/evaluation ⬜ · 9 advanced/GPU ⬜.
The app's Phase 2 (§8) covers directive phases 6–9 for the app.

## 8. Development plan (record; the Bible's roadmap replaced it, D-046)
### 8.1 Next step
**2026-12-05:** the owner's Master Product Requirements v1.0 was audited ([AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md)). Proposed next milestone v0.5a Foundations; awaiting decisions B1–B3 ([TASK_STATE.md](TASK_STATE.md)).
Review of v0.3.4 (limitations, frontier comparison, enhancements E1–E12, release plan v0.4–v0.7, SDLC verification): [REVIEW_2026-12-05.md](history/REVIEW_2026-12-05.md). Proposed next release v0.4 = E1, E2, E3, E7, E10, awaiting owner approval.
**Waiting on the owner:** approve Phase 2 (+ Phase 3 outline) and pull `qwen3.5:4b` (and `qwen3.5:2b`). Then start **step 2.1**.

### 8.2 Phase 2 — Model Behaviour & Neural Controls, Accuracy Dashboard, Learning Methods (status: drafted, awaiting approval)
| Step | Delivers | Requirements | Done when |
|---|---|---|---|
| 2.1 | SQLite store; language detection + test-runner policy; output-language preference (basic); benchmark harness; Python, Java, Rust, JS/TS tasks; CI fake-model run | FR-11, FR-12, FR-13, SR-04, OL-01, OL-03, AC-01..03, AC-05, AC-06, AC-12 | Same seed gives the same results; **real baseline for qwen3.5:4b and 2b** on installed toolchains |
| 2.2 | **Speed first:** fit-to-GPU planner, thinking control, runtime speed settings, prompt-prefix reuse, small context, fewer model calls, time budgets, speed benchmark | PF-01..06, PF-09, PF-10 | Quick-set task time on qwen3:4b cut by at least 3× against the 2.1 baseline with pass rate not lower; model fully on GPU at the chosen context |
| 2.2b | Go, C/C++, C# tasks; held-out set | FR-13, AC-01..04 | ≥ 40 tasks; missing toolchains reported as skipped |
| 2.3 | Profiles, Model tab, capability check, memory estimate, `/api/create` builds; language chip, style tools, response language; speed presets | MB-01..05, MB-10, OL-02, OL-05, OL-06, PF-11 | Each option round-trips; unsupported options hidden |
| 2.4 | Dashboard panel: Live, **Calibrate** (preview before apply, sweeps, impact), Benchmark A/B, **Efficiency**, Trends; per-language results; export | AC-07..16, AC-20, OL-07 | Numbers match the database; a preview and a sweep run end-to-end in the UI |
| 2.5 | Provider interface + runtimes (incl. speculative decoding, PF-08) (llama.cpp, LM Studio, vLLM, Foundry Local, KoboldCpp/llamafile, Jan/LocalAI, TabbyAPI, generic OpenAI-compatible); runtime picker; capability report; model catalogue; llama.cpp advanced samplers, KV cache, RoPE, LoRA strength | PR-01..09, PR-11..16, MB-06, MB-07, MB-09 | Same benchmark task runs on every installed runtime; LoRA strength changes per request; catalogue filled from measured results |
| 2.6 | Steering-vector builder, strength and layer controls | MB-08 | Preset vector built, applied, A/B-measured, removed cleanly |
| 2.7 | Methodology selector; in-context/skills, RACD, verify & retry, best-of-N, Reflexion; time estimates and budgets | LM-01..03, LM-10, LM-11, LM-15, PF-12 | Each one measured against the baseline, with the result recorded |
| 2.8 | Prompt optimisation, steering from feedback, preference data, plan-and-execute, tree search, evaluation gate, methodology attribution | LM-04..06, LM-08, LM-12, LM-13, AC-17, SR-10 | Promotion happens only through the gate; held-out results recorded |
| 2.9 | Fine-tuning tiers A–D (export/import first); RLHF pipeline; teacher→student distillation | LM-07, LM-09, LM-14, SR-09 | Tier detected correctly (this PC = B); import path benchmarked |

Rules for every step: one commit with tests; update §5 statuses, §7 and §8; only one inference backend loaded at a time; no new heavy core dependencies
(training packages optional; charts are plain SVG).

### 8.3 Phase 3 — Frontier-class capability parity, sub-agents and extensibility (status: planned)
| Step | Delivers | Requirements | Done when |
|---|---|---|---|
| 3.1 | Plan mode, codebase index + semantic search, project memory (`OMNI.md`) | FC-01, FC-02, FC-13 | Plan edited/approved in UI; `search_code` beats grep-only on benchmark retrieval tasks |
| 3.2 | Language-server diagnostics after edits; atomic multi-file patches | FC-03, FC-04 | Pass-rate gain measured per language with LSP on vs off |
| 3.3 | Review mode, vision input, slash commands and skills; port/translate tasks | FC-05, FC-06, FC-14, PL-02, OL-04 | Review findings validated on seeded-bug fixtures; images accepted only by vision-capable models |
| 3.4 | Sub-agent task decomposition (modules, interfaces first, scheduling, worktrees, module board); MCP client | SA-01..08, FC-07, FC-08, AC-18 | A multi-module task (e.g. library + CLI + tests in two languages) is split, built, merged and passes integration tests; runs stay within the RAM budget |
| 3.5 | Model cascade, draft-and-verify, reasoning budget, long-context handling; session resume, checkpoints, branch per task | FC-09..11, FC-16, FR-14, FR-15 | Cascade beats the best single model on pass rate or time; resume-after-kill test passes |
| 3.6 | Full access mode; opt-in web/docs lookup | SR-12, SR-13, FC-12 | Mode switch, banner and revoke tested; outside-attacker protections verified still active |
| 3.7 | Plugin system and catalogue; connectors; permission manifests; keychain credentials; egress notices | PL-01, PL-03, PL-05..09, PL-12 | A free connector (e.g. GitHub) and a local MCP plugin install, run under declared permissions, and uninstall cleanly |
| 3.8 | Remote/paid model connectors; plugin SDK; usage and cost tracking with budgets | PL-04, PL-10, PL-11 | A user-keyed remote model works as a cascade target; costs appear on the dashboard; budget limit stops calls |

Head-to-head report: after Phase 3, publish benchmark results for OMNI + the best local model on the reference PC beside the
same task types run with a frontier agent (run manually by the owner). Measured, not claimed.

### 8.4 Later phases (outline)
- **Phase 4 — Packaging & platforms:** PyInstaller/onedir builds with the UI, Linux/WSL2 verification, installer polish, editor/terminal integration (FR-16, NFR-02, FC-15).
- **Phase 5 — Development-side integration (directive):** Claude Code ↔ local MCP worker, complexity/risk router for OMNI's own development, OS-level sandbox for command execution; Hugging Face import (PR-10).
- **Housekeeping, any time:** retire or port the LangGraph Docker pipeline (D-006); refresh `AGENTS.md`/`PREREQUISITES.md`.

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
| D-012 | 2026-12-04 | Many local runtimes behind one provider interface, not only Ollama (owner) | §5.7; detection only, never auto-install; LAN servers by explicit address; still no paid/cloud APIs |
| D-013 | 2026-12-04 | Aim for feature parity with frontier coding agents; add opt-in **Full access** mode (owner) | §5.8 / Phase 3. Quality gap acknowledged and measured. Full access lifts jail/deny/approvals per project with confirmation and a banner; backups/undo and outside-attacker protections (SR-13) stay on |
| D-014 | 2026-12-04 | Owner asked to "remove the security behaviours": OMNI's own guardrails become optional via D-013; tooling that strips a **model's** safety training is not built (Claude's decision) | Users can still load any model they choose; MB-11 |
| D-015 | 2026-12-04 | Sub-agent decomposition of large tasks into modules is a core working method (owner) | §5.9; parallel only within resources; no privilege gain by delegation |
| D-016 | 2026-12-04 | Connectors, skills and plugins, including paid third-party services and remote model APIs, may be installed by the user (owner) | Amends D-003: core stays local-first and offline-capable; paid/remote use is opt-in, off by default, with egress consent, keychain credentials and cost tracking |
| D-017 | 2026-12-04 | Users choose output programming language(s) and the natural language of responses (owner) | §5.10; project's detected language wins unless the user confirms otherwise |
| D-018 | 2026-12-04 | Ten user-selectable learning and working methodologies, incl. RLHF and RACD (owner) | §5.4, LM-15; each measured and gated |
| D-019 | 2026-12-04 | Calibration preview and efficiency dashboard (owner) | AC-13..20; Calibrate and Efficiency tabs |
| D-020 | 2026-12-04 | Speed is a first-class goal; speed work moves ahead of more benchmark tasks (owner) | §5.12; step 2.2 is now speed, task expansion becomes 2.2b; every later step reports time as well as quality |
| D-021 | 2026-12-04 | Packaged app = one Python process serving a static UI export; no Node.js at runtime; legacy control plane (litellm) left out of the app (Claude) | `omni_desktop.py`, `scripts/build_app.py`; dev mode (`scripts/start.py`) unchanged |
| D-022 | 2026-12-04 | Remote and paid API setup (keys, billing) is the user's responsibility; OMNI only reads keys from the environment (owner) | Supersedes asking for keys in-session |
| D-023 | 2026-12-05 | Users download the packaged app from GitHub Releases, built by CI from a version tag; built binaries are never committed to git (Claude, owner asked for a download without cloning) | `release` job in `omni-ci.yml`; README download link; code signing not done yet |
| D-024 | 2026-12-05 | v0.4 reads remote API keys from environment variables only; OS keychain storage waits for the owner's decision (review §11) | Settings shows whether the key variable is set, never the key |
| D-011 | 2026-12-04 | All planning consolidated into this document (owner) | Replaces TASK_STATE, DECISIONS, HANDOVER, PHASE0_AUDIT, PHASE2_PLAN, DESKTOP_APP, ROADMAP. This deliberately departs from the directive §12 file list; directive file kept verbatim |

## 10. Risks and open issues (record)
**Risks**
- Small models score low, especially on Rust, Java and C++. Per-language results keep this visible.
- Steering, RoPE scaling and fine-tunes can quietly lower quality. Every one is A/B-measured and gated.
- A GGUF file from Ollama may not load in a given llama.cpp build. Checked per model, falling back to Ollama-only controls.
- Benchmarks on CPU are slow across seven languages. The quick set is the default; the full set runs on request.
- Toolchain differences (Maven/Gradle offline caches, MSVC vs MinGW). Fixtures avoid external dependencies and are tested in CI.
- Options change between Ollama and llama.cpp versions. Options are discovered at runtime, and unknown ones are never sent.
- Overfitting to the benchmark. The held-out set is never used for optimisation.
- Full access mode lets a model run any command on the PC. Mitigations: opt-in per project, confirmation, banner, backups/undo, revocable; outside-attacker protections stay on.
- Runtimes that claim OpenAI compatibility differ in tool-call and streaming details. Each runtime gets a conformance test before it is marked ✅.
- Larger models (cascade, vLLM) exceed 8 GB RAM / 4 GB VRAM. Gated by detected hardware and shown as unavailable rather than failing silently.
- Plugin supply chain: a malicious plugin could misuse its permissions. Mitigations: separate processes, declared and enforced permissions, hashes/signatures, permission-diff on update.
- Paid or remote connectors send code off the PC and cost money. Mitigations: off by default, egress consent, visible indicator, cost tracking and budgets.
- Sub-agents and costly methodologies (best-of-N, tree search) multiply run time on CPU. Mitigations: cost estimates before running, presets, RAM-aware scheduling.
- Methodology combinations can interact badly. Mitigations: compatibility rules in the selector and ablation results (AC-17).

**Known issues**
1. ~~No real-model run yet~~: qwen3:4b runs recorded in §7.
2. ~~Sessions in memory only~~: SQLite store since step 2.1.
3. Force-killing `start.py` can leave the Node server holding its port; Ctrl+C or closing the window is clean.
4. Legacy Docker pipeline uses LangGraph and Kali-specific prompts.
5. `AGENTS.md` and `PREREQUISITES.md` partly describe the older Kali/CLI focus.
6. ~~Nested folder~~: flattened in v0.3.2.
7. The Windows exe is not code-signed (SmartScreen warning on first run).

**Owner actions pending:** approve Phase 2 (and the Phase 3 outline) · pull models · optionally install the runtimes you want supported first (llama.cpp, LM Studio, Foundry Local, …) for 2.5+.

## 11. How to run, test and contribute
**Users:** download `omni-windows-x64.zip` from the latest GitHub Release, unzip, run `omni\omni.exe` (Ollama required).
Linux: `omni-linux-x64.tar.gz`, then `./install.sh` (per-user, no sudo).

**Releasing:** set `VERSION` in `scripts/build_app.py`, add a CHANGELOG entry, commit, then push a tag on its own:
`git tag -a vX.Y.Z -m "OMNI vX.Y.Z"; git push origin vX.Y.Z`. CI tests, builds both packages and publishes the Release.

**Developers:**
```powershell
.\scripts\bootstrap.ps1          # once: Python env (uv, 3.12) + UI install/build
.\scripts\doctor.ps1             # read-only diagnostics
.\scripts\start.ps1              # backend + UI, opens a window (--no-window, --dev, --port, --backend-port)
uv run --python 3.12 pytest -q   # backend tests (run from the repo root)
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
**Sub-agent:** a separate agent run with its own context that builds one module of a larger task. **Reflexion:** storing short lessons
from failures and reusing them. **Best-of-N:** generating several answers and keeping the one that passes checks. **Tree search:** exploring
alternative solutions as a tree, scored by tests. **Distillation:** a stronger model's verified answers used to improve a smaller one.
**Plugin manifest:** the file declaring what a plugin contains and what it may access. **Egress:** data leaving the PC.
