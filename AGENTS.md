# OMNI: rules for AI coding agents working in this repository

OMNI is a local coding agent with a desktop app (`agent/`, `ui/`, `omni_desktop.py`). Requirements, status and the plan are in `docs/OMNI_SPEC.md`. Do not describe planned features as existing in code or docs.

## Environment
- Model calls go through `agent/llm.py` (Ollama) and `agent/providers.py` (other servers). Ollama at `http://127.0.0.1:11434` is the default. A server on another computer, or a paid API, needs the user's opt-in (`providers.refuse_remote`).
- The development VM described in the original handoff has about 4.5 GB RAM, so keep memory use low. Ollama is pinned to `OLLAMA_NUM_THREADS=1` there. The real target hardware is unconfirmed.
- Model replies may contain `<think>...</think>` blocks: strip them before parsing JSON (`strip_think` in `agent/llm.py`).
- Run Python and tests through `uv run --python 3.12`.

## Code rules
- Python 3.11+ with type hints; Pydantic v2 for request/response models. Keep functions short.
- Cross-platform: use `pathlib`, pass `encoding="utf-8"` explicitly, call `subprocess` with an argument list and `shell=False`.
- File and command tools must stay inside the workspace. Use `resolve_inside` in `agent/tools.py`; never trust a directory supplied by the model.
- `agent/` uses the standard library, plus FastAPI and Pydantic in `api.py` and `app.py` and Textual in `tui_app/`. `tests/test_product_boundary.py` checks that `pyproject.toml` lists exactly what the product imports. Every tool path must go through `resolve_inside`; every command through `agent/commands.py`.

## Workflow
1. Work on one roadmap phase at a time, in order.
2. Every change needs an offline pytest test (use a scripted model). Tests live in `tests/`, grouped by area (see `README.md`); add to the matching module rather than creating a new file per feature.
3. `uv run --python 3.12 pytest -v` must pass before committing: `git add . && git commit -m "feat(<area>): <summary>"`.
4. Never commit runtime data: `memory/sqlite/*.db*`, `workspace/*`, `learning/racd/dpo_pairs.jsonl`, `learning/rlhf/bundle/*` (all listed in `.gitignore`).
