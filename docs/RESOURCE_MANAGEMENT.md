# Resource management

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- **One model run at a time** across the app (`SessionManager._lock`).
- **GPU planner** (`agent/gpu.py`):
  - NVIDIA VRAM from nvidia-smi
  - estimate = model file + KV cache (layers × KV heads × head dim × 4 bytes per token) + 0.35 GB
  - largest context fitting 95% of VRAM minus 0.2 GB is recommended
  - on the 4 GB RTX 3050 this recommends 4096 for qwen3:4b and flags 8192 and qwen3:8b as spilling
  - without an NVIDIA card it plans with normal memory (free memory minus 1 GB) and suggests at most 16384
  - models that keep only every n-th layer for each token (`full_attention_interval`, qwen3.5) are counted that way
- **Default context (D-059):** 16384 without an NVIDIA card and with 12 GB of memory or more, else 4096. A saved value stays.
- **One read fits the context:** a file read, list or search may take about 40% of it. A longer file comes in parts, whole lines, with the line to go on with.
- **Observed metrics:**
  - tokens/s from Ollama timings (wall time for remote providers)
  - GPU share of loaded models from `/api/ps`
  - shown in the speed bar
- **Budgets:**
  - steps (25)
  - tokens per step (4096, doubling to 16384 after a cut-off)
  - request timeout (600 s, one retry)
  - context compaction at about 70% of context; it counts and shortens older edits too, not only tool output
- **Measured** (qwen3:4b, 4096): 30–33 tok/s; 3/6 tasks in 58 min.

## Measured: what a larger context costs (2026-12-24, Kali, i5-8500, 6 cores, no graphics card, 15.6 GB)
| Model | Memory at 4096 | 8192 | 16384 | 32768 | Writing, empty context | Reading new text |
|---|---|---|---|---|---|---|
| qwen3.5:4b | 3.47 GB | 3.50 | 3.80 | 4.09 | 8.6-8.8 tokens/s at every size | 31-32 tokens/s |
| qwen3:1.7b | 1.79 GB | 2.24 | 3.11 | 4.86 | 21-22 tokens/s at every size | 73 tokens/s |

- **The size itself costs memory, not speed. Filling it costs time:** 2,522 new tokens took qwen3.5:4b 78 s, 6,022 took 195 s, and writing fell from 8.7 to 6.7 and 5.6 tokens/s. Text the model has already seen in the same task is not read again.
- One run for each figure.

## Tiers (planning, not promises)
| Tier | Profile | Behaviour |
|---|---|---|
| Constrained | 8 GB RAM, about 4 GB VRAM | One 4B model, 4096 context, sequential roles |
| Mainstream | 16–32 GB RAM, mid GPU | 7–14B models, limited parallel tasks where measured |
| High-end | 32 GB+ RAM, large GPU | Larger models, selective concurrency |
| Hybrid | Any + remote enabled | Selected stages remote under policy |

## Since v0.5.1
- RAM (Windows `GlobalMemoryStatusEx`, Linux `/proc/meminfo`) and disk detection; free RAM shown in the speed bar;
  warnings when the model would not fit in free RAM.
- Time limit per task (default 30 min). Compaction trims to 60% of the budget at once so the prompt prefix stays cacheable.

## Measured: where a local task's time goes (2026-12-18, Windows, RTX 3050 Laptop 4 GB, qwen3:4b, num_ctx 4096)
Task: fix `add()` in a two-file Python project and run the tests (auto mode, scratch folder).
- Generation is nearly all of it: about 600–1,200 generated tokens per step at 28–29 tokens/s, almost all of it
  qwen3's thinking; each step's prompt is only about 1,000 tokens. Typical run: 4 steps, 2,400–2,600 tokens, 81–93 s.
- **Tried, rejected:** putting files the task names into the first prompt. It saved a step, but the model then thought
  2–3× longer (4,774 and 7,561 tokens, 173 s and 286 s). Not shipped.
- **Tried, rejected:** Ollama flash attention + 8-bit KV cache (`OLLAMA_FLASH_ATTENTION=1`,
  `OLLAMA_KV_CACHE_TYPE=q8_0`). The model then fit fully on the GPU (3.08 GB, before 2.73 of 3.33 GB), but generation got
  slower (24–26 tokens/s) and the runs took 155–168 s.
- **Known not to help:** thinking off for qwen3 (v0.3.1: rambles and never acts).
- What remains: a model that thinks less per step, or a GPU with room for the whole model and context.

## Proposed
- **More detection (OMNI-RES-001):** RAM and disk; AMD and Intel GPUs where possible.
- **Wall-clock budgets** per task and per stage.
- **Model handling:** explicit unload/swap when changing models, and the download size shown before a pull.
- **Graceful degradation:** shorter context or a smaller model under memory pressure; the companion pauses animation.
