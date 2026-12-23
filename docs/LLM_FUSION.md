# Model orchestration ("LLM fusion")

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

**Definition.** In OMNI, "fusion" means orchestration: choosing, sequencing and combining calls to different models. It is
**not** merging neural-network weights. A weight-level merge would need its own design, evaluation and decision record.

## Current
- Provider adapters (`agent/providers.py`):
  - Ollama native
  - OpenAI-compatible: LM Studio, llama.cpp, vLLM, Jan, LocalAI, KoboldCpp, TabbyAPI, Ollama /v1, OpenAI, Gemini, Mistral, Groq, OpenRouter, DeepSeek
  - Claude through the official SDK
- **Remote providers** need opt-in and a key from an environment variable.
- **One model per task**, chosen in Settings.

## Proposed (v0.8)
- **Model registry:**
  - provider, model ID, capabilities (tools, JSON, thinking), context limit, locality, measured speed, benchmark pass rate, status
  - capabilities are tested per endpoint, not assumed
- **Strategies:**

  | Strategy | Use | Main risk |
  |---|---|---|
  | Routing | Pick one model by task, capability, privacy and fit | Misclassification |
  | Cascade | Small model first, escalate when validation fails | Escalation loops |
  | Parallel | Several models analyse independently | Memory and latency (not on the constrained tier) |
  | Critique-and-revise | One proposes, another critiques | Plausible but wrong critique |
  | Evidence-based ensemble | Synthesize using tests and evidence | False consensus |
- **Routing inputs:**
  - task type
  - context needs
  - local/remote policy
  - RAM/VRAM fit (`agent/gpu.py`)
  - OMNI benchmark results
  - latency and cost
  - user preference
- **Transparency:**
  - record which model ran each stage and why
  - show a remote badge
  - keep evidence separate from opinions
  - never use self-reported confidence as the only signal
