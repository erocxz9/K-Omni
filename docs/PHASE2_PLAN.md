# OMNI — Phase 2 Plan: Model Behaviour & Neural Controls, Accuracy Dashboard, Learning Methods

Date: 2026-12-04 (rev. 2, with owner answers) · Status: **draft for owner approval** · Builds on v0.2 (`docs/HANDOVER.md`)
Aligns with plan v2 Phase 2 ("Accuracy layer and benchmark") and the directive's Phases 7–8 (RACD, feedback and evaluation).

## 1. Goal
Let users change how their local model behaves, from simple sampling settings down to changes inside the
network applied while it runs. They see on a dashboard whether each change helps, and can improve the model over time
with learning methods suited to their hardware. Everything works for many programming languages, not only Python.

## 2. Owner decisions (2026-12-04)
| # | Question | Decision |
|---|---|---|
| 1 | Baseline model | **Claude's choice: `qwen3.5:4b`** (plan v2 default, fits 8 GB RAM at 4-bit), with `qwen3.5:2b` as the light comparison |
| 2 | Benchmark scope | **Any kind of project, many languages**: Python, Java, Rust, JavaScript/TypeScript, Go, C/C++, C# and more |
| 3 | Fine-tuning hardware | **Depends on the user**: OMNI detects what the machine can do and offers the matching training option |
| 4 | Neural-level control | **Add easy-to-use controls that change the network's internals while it runs** (§3, WP6) |

## 3. What can be changed, from easy to heavy
The fixed architecture of a trained model (layer count, heads, hidden size) can't be edited without retraining.
Everything below *can*, and each level has its own place in Settings:

| Level | What it changes | Controls | Backend | Speed | Undo |
|---|---|---|---|---|---|
| 1. Decoding | how the next token is picked | temperature, top_k, top_p, min_p, repeat/presence/frequency penalties, seed, stop, max tokens | Ollama + llama.cpp | instant | yes |
| 1b. Advanced samplers | finer control of token choice | DRY (anti-repetition), XTC, Mirostat, sampler order, **logit bias** (push or ban tokens), **grammar / JSON schema** (forced output shape) | llama.cpp | instant | yes |
| 2. Runtime | memory, speed, context | context size, GPU layers, threads, batch, `think` level, **KV-cache precision** (f16 → q8_0/q4_0), **flash attention**, speculative decoding with a draft model | both (some llama.cpp only) | restart for some | yes |
| 3. **Neural, while running** | the network's internal activations and attention | **Steering vectors** (activation steering on chosen layers, with a strength slider) · **LoRA adapters with a strength per request** (0 = off … 1 = full, can be mixed) · **RoPE/YaRN context scaling** | llama.cpp | instant (LoRA) / restart (steering) | yes |
| 4. Model build | a derived model in Ollama | built-in system prompt, saved parameters, template, **quantization level** | Ollama `/api/create` | minutes | delete it |
| 5. Weights | what the model knows | LoRA/QLoRA fine-tune → adapter (loaded with level 3) or merged model (level 4) | external or local GPU | hours | keep the base |

Verified in docs on 2026-12-04:
- **Ollama:** the options listed in level 1–2. `think` accepts a level (low/medium/high/max). `/api/create` takes `from`, `system`, `parameters` and `quantize`. The Modelfile `ADAPTER` instruction is no longer documented.
- **llama.cpp server:** startup flags `--control-vector-scaled FILE:SCALE` and `--control-vector-layer-range START END`, so steering changes need a restart. Startup flag `--lora-init-without-apply`, plus a per-request `lora: [{id, scale}]`. Also `--rope-scaling/--rope-scale/--yarn-*`, `-ctk/-ctv` (KV-cache types) and `-fa` (flash attention). `/completion` accepts `logit_bias`, `grammar`, `json_schema`, `dry_*`, `xtc_*`, `mirostat`, `samplers` and `n_probs`. Steering vectors are generated with `cvector-generator` from positive/negative example prompts, using PCA or the mean method.
- The UI shows an option only when the active backend and model report support for it, and runs a capability check at startup.

## 4. Work packages

### WP1 — Multi-language benchmark harness (build first)
- `benchmarks/tasks/<lang>/<id>/`: a fixture project, `task.md`, `check` (test command) and `meta.json` (category, toolchain, held-out flag).
- **Languages and runners** (initial set; more can be added by dropping in a folder):

| Language | Toolchain detected | Check command (run with no network) |
|---|---|---|
| Python | python | `python -m pytest -q` |
| Java | JDK + Maven or Gradle | `mvn -o -q test` / `gradle --offline test` |
| Rust | cargo | `cargo test --offline` |
| JavaScript / TypeScript | node | `node --test` / `npm test` (no install step) |
| Go | go | `go test ./...` (`GOFLAGS=-mod=vendor`) |
| C / C++ | cmake/make + compiler | `ctest` / `make test` |
| C# | dotnet | `dotnet test --no-restore` |
- **Fixtures have no third-party dependencies** (standard library and built-in test frameworks only), so checks never download anything.
- Categories in every language: bug fix, add function, refactor, add test, explain (read-only, scored on required facts).
  Target **≥ 40 tasks**: 10 Python, 6 each for Java/Rust/JS-TS, 4 each for Go/C/C#; 20% kept as a held-out set.
- If a language's toolchain is missing, its tasks are reported as **skipped** with the reason, never as failed. `doctor` lists the toolchains it finds.
- The runner copies each fixture to a temp folder inside the jail and runs the agent in *auto* mode with a chosen profile. It records pass/fail,
  steps, tool calls, invalid calls, first-try edit match, tokens, time, peak RAM, and token confidence when the backend provides it.

### WP1b — The agent becomes language-aware (needed for WP1)
- Project detection: marker files (`Cargo.toml`, `pom.xml`, `build.gradle`, `package.json`, `go.mod`, `CMakeLists.txt`, `*.csproj`,
  `pyproject.toml`) → language, test command and a short "how to test this project" note in the system prompt.
- **Command policy update** (`agent/commands.py`): add per-language **test runners** as safe commands (`cargo test`, `mvn -o test`,
  `gradle --offline test`, `go test`, `node --test`, `npm test`, `dotnet test`, `ctest`) and build commands as approval-required.
  Still always denied: package installs and fetches (`npm install`, `cargo add/install`, `pip`, `mvn` without `-o` where it would download),
  shells, deletion and network tools. Unit tests are added for every new rule.
- A repository map: a compact list of files and symbols per language, within a token budget (plan v2 accuracy layer).

### WP2 — Model Behaviour settings ("Model" tab)
- **Profiles**: named sets of level 1–3 settings plus a persona (system-prompt addition) and a tool mode. Built in: *Precise*, *Balanced*,
  *Exploratory*. Users can clone, export and import them as JSON. Every run records its profile.
- Groups with plain-language help and a reset per group: Sampling · Advanced samplers · Length & context · Repetition · Hardware ·
  Reasoning · Output shape (grammar / JSON schema) · Persona.
- Live RAM/VRAM estimate for the context, KV-cache type and GPU layers, with a warning above this machine's limits (7.7 GB RAM / 4 GB VRAM).
- **Build custom model** (level 4) via `/api/create`, with a preview and confirmation. Created models are tagged `omni-` so they're easy to delete.

### WP3 — Accuracy dashboard (right-side panel)
```
┌ sidebar ┬──────── transcript ────────┬──── Accuracy ▸ ──────────────┐
│ tasks   │                             │ [Live] [Benchmark] [Trends]  │
│         │  ...tool calls / diffs...   │ qwen3.5:4b · Precise · +steer│
│         │                             │ Tool calls valid   94%  ▇▇▇▇▁│
│         │                             │ Edits matched 1st  81%  ▇▇▇▇ │
│         │                             │ Tests (cargo)      ✓ 12/12   │
│         │                             │ Confidence (avg p) 0.87      │
│         │                             │ Approvals 6✓ 1✕ · Undo 0     │
│         │                             │ 18 tok/s · 3.1 GB · 42 s     │
│         │  [ message box ]            │ [Run quick benchmark ▾ lang] │
└─────────┴─────────────────────────────┴──────────────────────────────┘
```
- **Live**: metrics for the current session, updated from the event stream. Shows token confidence when the backend provides `n_probs`.
- **Benchmark**: run the quick set (1 task per language, about 7) or the full set, filtered by language and category. Pass rate by language × category.
  **A/B comparison** of two models or profiles, or the same profile with and without a steering vector or LoRA. Clicking a failed task opens its transcript.
- **Trends**: pass rate over time, with each point labelled by the profile, neural controls and learning methods in use.
- With fewer than 5 results a metric shows "not enough data". Every metric links to its definition.

### WP4 — Learning methods ("Learning" tab)
| # | Method | How it works | Changes weights? |
|---|---|---|---|
| L1 | In-context examples | Per-language worked examples and skills, within a token budget | No |
| L2 | Retrieval (RACD) | SQLite FTS5 over past successful, approved sessions → ranked, de-duplicated, bounded context package | No |
| L3 | Verify & retry | Test-and-fix loop with the project's own runner; best-of-N (N≤3) with tests picking the winner | No |
| L4 | Prompt optimisation | Searches persona and profile variants on the benchmark (never on the held-out set); you review before adopting | No |
| L5 | Steering-vector learning | Build a steering vector from your own good vs bad outputs (approved vs undone edits) with `cvector-generator` | No (activations) |
| L6 | Preference data | Approvals, denials, undos and corrections → DPO pairs; reviewed and deletable | No (data only) |
| L7 | Fine-tuning (LoRA/QLoRA) | Trains on L6 data; the output is an adapter (loaded at a chosen strength) or a merged model | **Yes** |

**Fine-tuning by machine capability** (detected by `doctor`, shown in the Learning tab):

| Tier | Detected | What OMNI offers |
|---|---|---|
| A. No suitable GPU | CPU only or < 4 GB VRAM | Export a training bundle and instructions to train on another machine or a service the user chooses; import the result |
| B. Small GPU (4–8 GB) | e.g. this RTX 3050 (4 GB) | Local QLoRA for ≤ 2B models with a short context and small batch. Clear time estimate; cancellable |
| C. Mid/large GPU (≥ 8–12 GB) | — | Local QLoRA/LoRA for 4B–9B models |
| D. Remote GPU | user-configured SSH host | Run the same training job on the user's own GPU machine over SSH; results are copied back. No credentials are stored by OMNI |

Local training (B/C) uses optional extra Python packages, installed only when the user confirms. It never runs automatically.

**Evaluation gate for everything** (reuses `evolution/registry` DeploymentGate): a new profile, prompt, steering vector, adapter or model
is promoted only if its pass rate is no lower than the current one, both overall and on the held-out set, and safety checks pass. Promote and roll back are one click, and both are logged.
Steering and fine-tuning are for coding behaviour (for example concise vs verbose, cautious vs bold edits). The app does not offer
removing a model's safety behaviour.

### WP5 — Persistence
Sessions, events, metrics and profiles are stored in SQLite (`memory/omni.db`) so the dashboard, retrieval and preference data survive restarts.

### WP6 — Neural controls backend (llama.cpp provider)
- A second inference provider behind the existing provider interface: **llama.cpp `llama-server`**, launched by OMNI on 127.0.0.1,
  for level 1b/2/3 controls that Ollama doesn't expose. Ollama stays the default; the UI shows which backend is active.
- The user installs llama.cpp themselves. OMNI detects it; it never downloads or installs binaries without the user's action.
  OMNI can point it at the GGUF file of a model already in Ollama (read-only; compatibility checked per model).
- **Steering-vector builder**: the user writes or picks pairs of "more like this / less like this" examples (presets: concise,
  explain-more, test-first, cautious edits). OMNI runs `cvector-generator` and saves the vector under `omni-vectors/` with a
  recommended layer range. A strength slider (−2…+2) and a layer-range control apply it, restarting the server with `--control-vector-scaled`.
- **Adapter mixer**: load several LoRA adapters at start (`--lora-init-without-apply`), then set each one's strength per request (`lora: [{id, scale}]`).
- **Context extender**: RoPE/YaRN settings with a warning that quality can drop, so it's measured on the benchmark before being kept.
- Every neural control is part of a profile, so the dashboard A/B can show its real effect.

## 5. Order, deliverables and done-criteria
| Step | Delivers | Done when |
|---|---|---|
| 2.1 | WP5 store + WP1b language detection and command policy + WP1 harness (Python, Java, Rust, JS/TS first) | Same seed gives the same results; fake-model CI run; **real baseline for `qwen3.5:4b` and `qwen3.5:2b`** on installed toolchains |
| 2.2 | Remaining languages (Go, C/C++, C#) + held-out set | Missing toolchains show as skipped; ≥ 40 tasks |
| 2.3 | WP2 profiles + Model tab + `/api/create` builds | Each option round-trips; unsupported options hidden |
| 2.4 | WP3 dashboard (Live, Benchmark, A/B, Trends) | Numbers match the database; A/B works end-to-end |
| 2.5 | WP6 llama.cpp provider + advanced samplers + KV cache + LoRA strength | Same benchmark task runs on both backends; LoRA strength changes per request |
| 2.6 | WP6 steering-vector builder + strength/layer controls | A preset vector is built, applied, A/B-measured and removed cleanly |
| 2.7 | WP4 L1–L3 | Each one is measured against the baseline, with the result recorded |
| 2.8 | WP4 L4–L6 + evaluation gate | A promotion happens only through the gate, and held-out results are recorded |
| 2.9 | WP4 L7 tiers A–D (export/import first; local training last) | Tier detection is correct on this PC (tier B); the import path is benchmarked |

Targets are set after the 2.1 baseline. Proposed: tool-call validity ≥ 95%, first-try edit match ≥ 80%, a measurable gain from L1–L3,
and no neural control kept unless the A/B shows it doesn't make results worse.

## 6. Constraints
- 8 GB RAM: only one inference backend loaded at a time (Ollama *or* llama-server). The benchmark runs sequentially, can be cancelled, and shows remaining time.
- Core install gains no new heavy dependencies; training packages are optional extras. Charts are plain SVG.
- Same security model: fixtures and benchmarks run inside the jail with network-free checks. llama-server binds to 127.0.0.1.
  Steering vectors, adapters and models from outside are treated as untrusted files (checked, size-limited, never executed).
- One commit with tests per step; `docs/TASK_STATE.md` is updated each time.

## 7. Risks
- **Small models will score low on Rust, Java and C++** compared with Python. The dashboard shows results per language so this is visible rather than hidden.
- **Steering vectors and RoPE scaling can quietly reduce quality.** That's why each is A/B-measured and gated.
- **A GGUF file from Ollama may not load in a given llama.cpp build**: checked per model, falling back to Ollama-only controls.
- **CPU benchmark time** across 7 languages: use the quick set by default and run the full set on request.
- **Toolchain differences** (Maven/Gradle offline caches, MSVC vs MinGW): fixtures avoid external dependencies and are tested in CI on Windows and Ubuntu.
- **Option drift** between Ollama and llama.cpp versions: options are discovered at runtime, and unknown options are never sent.
