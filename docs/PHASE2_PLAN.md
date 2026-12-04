# OMNI — Phase 2 Plan: Model Behaviour Lab, Accuracy Dashboard, Learning Methods

Date: 2026-12-04 · Status: **draft for owner approval** · Builds on v0.2 (`docs/HANDOVER.md`)
Aligns with plan v2 Phase 2 ("Accuracy layer and benchmark") and the directive's Phases 7–8 (RACD, feedback and evaluation).

## 1. Goal
Let users change how their chosen local model behaves, see clearly whether a change made it better or worse, and
improve it over time with learning methods, where every improvement is measured before it is used.

## 2. A necessary correction: "tweaking the neural architecture"
A downloaded model's architecture is fixed in its weights: the number of layers, attention heads, hidden size and
vocabulary. Ollama can't change them, and changing them would mean retraining the model. What *can* change a
model's behaviour falls into four levels, from instant to heavy. This plan exposes all four, labelled honestly in the UI:

| Level | What changes | Examples | Cost | Reversible |
|---|---|---|---|---|
| 1. Decoding | how tokens are chosen | temperature, top_k, top_p, min_p, penalties, seed, stop, num_predict | instant | yes |
| 2. Runtime | memory and speed | num_ctx, num_batch, num_gpu (layers on GPU), num_thread, use_mmap, `think` level | instant / reload | yes |
| 3. Model build | a new derived model in Ollama | system prompt, baked parameters, template, **quantization** (`/api/create` `from`+`system`+`parameters`+`quantize`) | minutes, disk | yes (delete it) |
| 4. Weights | what the model knows | LoRA/QLoRA fine-tune → merged weights → import | hours, GPU | yes (keep the base) |

Level 4 is the only one that changes the network itself. It runs outside the app, and its result is imported only after
passing the evaluation gate (§6).

**Verified against Ollama docs (2026-12-04):** documented options are num_keep, seed, num_predict, draft_num_predict,
top_k, top_p, min_p, repeat_last_n, temperature, repeat_penalty, presence_penalty, frequency_penalty,
penalize_newline, stop, numa, num_ctx, num_batch, num_gpu, main_gpu, use_mmap, num_thread (`typical_p` is deprecated).
`think` accepts true/false or a low/medium/high/max level on thinking models. The Modelfile `ADAPTER` instruction is
**no longer documented**, so fine-tuned models come back in as merged GGUF/safetensors via `FROM`. The UI only offers
an option that the installed Ollama and model actually report (`/api/show` capabilities); nothing is assumed.

## 3. Scope: five work packages

### WP1 — Benchmark harness (build first; everything else is measured with it)
- `benchmarks/tasks/<id>/`: a small fixture repo, `task.md` and a `check` command (usually pytest). **30+ tasks**
  in 5 categories: bug fix, add function, refactor, add test, explain/read-only (scored on required facts).
- A runner copies each fixture to a temp folder and runs the agent in *auto* mode with the selected **profile** (WP2).
  It records pass/fail, steps, tool calls, invalid calls, first-try edit matches, tokens, time and peak RAM.
- Results go to SQLite `memory/omni.db` (tables `runs`, `task_results`, `session_metrics`) through one small repository module.
- Quick set (5 tasks, ~minutes) and full set. Offline and reproducible (fixed seed). CI runs it against a scripted fake model.

### WP2 — Model Behaviour settings ("Model" tab in Settings)
- **Profiles**: named sets of level 1–2 options plus a system-prompt addition and a tool mode. Built in: *Precise*
  (low temperature, for code), *Balanced*, *Exploratory*. Users can clone, edit, export and import them as JSON.
- Grouped controls with plain-language help and a reset per group: **Sampling**, **Length & context**, **Repetition**,
  **Hardware** (GPU layers, threads, batch), **Reasoning** (`think` level, shown only on thinking models), **Persona**
  (system-prompt addition, size-limited, shown in full before saving).
- A live RAM/VRAM estimate when changing `num_ctx` or `num_gpu`, with a warning above what this 8 GB / 4 GB VRAM machine can hold.
- **Build custom model** (level 3): choose base, profile and quantization → preview the request → *Create* (confirmation required) →
  `/api/create` with streamed progress → the new model appears in the picker and is tagged `omni-` so it is easy to delete.
- Every run records the profile it used, so the dashboard can attribute results to it.

### WP3 — Accuracy dashboard (right-side panel)
A collapsible panel on the right of the main window (toggle button; hidden below 1100 px width). Three tabs:

```
┌ sidebar ┬──────── transcript ────────┬──── Accuracy ▸ ─────────────┐
│ tasks   │                             │ [Live] [Benchmark] [Trends] │
│         │  ...tool calls / diffs...   │ Model qwen3.5:4b · Precise  │
│         │                             │ Tool calls valid   94%  ▇▇▇▇▁│
│         │                             │ Edits matched 1st  81%  ▇▇▇▇ │
│         │                             │ Tests passing      ✓ 12/12   │
│         │                             │ Approvals  6✓ 1✕ · Undo 0    │
│         │                             │ 18 tok/s · 3.1 GB RAM · 42 s │
│         │  [ message box ]            │ [Run quick benchmark]        │
└─────────┴─────────────────────────────┴──────────────────────────────┘
```
- **Live**: metrics for the open session, updated from the event stream: tool-call validity, first-try edit match,
  tests after changes, approvals vs denials vs undo, tokens/s, RAM, duration.
- **Benchmark**: run the quick or full set for the current model and profile. Shows pass rate overall and by category,
  with a **side-by-side A/B** of two models or profiles and how much they differ. Clicking a failed task opens its
  transcript in the main column.
- **Trends**: pass rate over time per model/profile, with the learning method applied marked on each point (WP4).
- Every number links to its definition. With fewer than 5 results a metric is shown as "not enough data", not as a percentage.

### WP4 — Learning methods ("Learning" tab)
Each method is an opt-in switch with a stated effect, cost and risk. A method is switched on by default only after the
benchmark shows it helps this model.

| # | Method | How it works | Changes weights? | Data it uses |
|---|---|---|---|---|
| L1 | In-context examples | Short worked examples and skills (`skills/*.md`) injected per task category, within a token budget | No | curated examples |
| L2 | Retrieval (RACD) | SQLite FTS5 search over past **successful, approved** sessions → ranked, de-duplicated, distilled into a bounded context package | No | own history |
| L3 | Verify & retry | Test-and-fix loop; optional best-of-N where tests pick the winner (N≤3 on 8 GB) | No | project tests |
| L4 | Prompt optimisation | Searches system-prompt and profile variants on the benchmark and keeps the best; you review the diff before adopting | No | benchmark |
| L5 | Preference data | Approvals, denials, undos and human corrections → DPO pairs (extends `learning/racd/distiller.py`) with a review screen | No (yet) | own sessions |
| L6 | Fine-tuning (LoRA/QLoRA) | Export a bundle (`learning/rlhf/`) → train elsewhere (e.g. on a larger GPU) → merge → import via `FROM` → evaluation gate | **Yes** | L5 data |

- L6 never runs automatically. 4 GB VRAM is not enough for reliable local training, so the app prepares the bundle
  and instructions and imports the result; training happens on hardware the owner chooses.
- **Evaluation gate** (reuses `evolution/registry` DeploymentGate): a candidate (new profile, prompt, derived or fine-tuned model)
  is promoted only if its benchmark pass rate is no worse than the current one and it passes the safety checks.
  Promotion and rollback are one click each, and both are logged.
- Privacy: learning data stays on disk in the project/config folder. It is never uploaded. The user can view and delete it.

### WP5 — Persistence needed by the above
Sessions, events and metrics are saved in SQLite, so the dashboard, retrieval and preference data survive restarts. This is
plan v2 Phase 3's "persistent sessions", pulled forward because WP1–WP4 depend on it.

## 4. Order, deliverables and done-criteria
| Step | Delivers | Done when |
|---|---|---|
| 2.1 | WP5 SQLite store + WP1 harness + 30 tasks | Same seed → same results twice; fake-model CI run passes; first **real baseline** recorded for one model |
| 2.2 | WP2 profiles + Model tab + derived-model build | Each option round-trips to Ollama; unsupported options are hidden; create/delete of an `omni-` model tested |
| 2.3 | WP3 dashboard (Live, Benchmark, A/B, Trends) | Numbers match the SQLite rows; A/B of two profiles works end-to-end in the UI |
| 2.4 | WP4 L1–L3 | Each one is measured against the baseline, and the result is recorded whether it helps or not |
| 2.5 | WP4 L4–L5 + evaluation gate | A prompt variant is promoted only through the gate; a DPO export is reviewed and opened |
| 2.6 | WP4 L6 bundle + import path | A merged model imports via `FROM`, is benchmarked, and is promoted or rejected by the gate |

Targets are set **after** the 2.1 baseline (plan v2 rule: no invented figures). Proposed, to be confirmed:
tool-call validity ≥ 95%, first-try edit match ≥ 80%, and a measurable pass-rate gain from L1–L3 over the baseline.

## 5. Design constraints
- 8 GB RAM, CPU-first: one inference at a time; the benchmark runs sequentially, can be cancelled, and shows remaining time.
- No new heavy dependencies. Charts are drawn with plain SVG in the UI; the backend uses SQLite + FTS5 from the standard library.
- Same security model: benchmark fixtures run in temp folders under the jail, with the deny rules unchanged.
- Each step is one commit with tests; `docs/TASK_STATE.md` is updated per step.

## 6. Risks
- **Small models may score low.** This is expected. The dashboard is there to show that honestly, and profiles plus L1–L3 are the cheap levers.
- **Benchmark speed on CPU**: a 4B model may need tens of minutes for 30 tasks. Hence the quick set, cancellation and progress display.
- **Option drift between Ollama versions**: options are discovered at runtime, and unknown ones are hidden rather than sent.
- **Overfitting to the benchmark** (L4/L6): keep a held-out task set that prompt optimisation never sees.
- **Fine-tune import format**: `ADAPTER` is undocumented, so we rely on merged weights. Verify on the installed Ollama in step 2.6.

## 7. Open questions for the owner
1. Which model should set the first baseline: `qwen3.5:4b` or `qwen3.5:2b`?
2. Should benchmark tasks be general Python only, or also include your own kind of projects (for example security tooling)?
3. For L6, is there a GPU machine or cloud account you intend to train on, or should Phase 2 stop at exporting the bundle?
