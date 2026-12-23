# OMNI: rules for AI coding agents working in this repository

OMNI is a general-purpose, adaptive, autonomous AI operating environment ([docs/PRODUCT_VISION.md](docs/PRODUCT_VISION.md)). What exists today is a local coding agent with a desktop and a terminal app (`agent/`, `omni_desktop.py`; `ui/` is legacy), see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Start with [docs/AGENT_QUICK_START.md](docs/AGENT_QUICK_START.md); what is done and open is in [docs/TASK_STATE.md](docs/TASK_STATE.md), requirement IDs are in [docs/OMNI_SPEC.md](docs/OMNI_SPEC.md). Do not describe planned features as existing in code or docs.

## Environment
- Model calls go through `agent/llm.py` (Ollama) and `agent/providers.py` (other servers). Ollama at `http://127.0.0.1:11434` is the default. A server on another computer, or a paid API, needs the user's opt-in (`providers.refuse_remote`).
- Keep memory use low: 8 GB of RAM and no GPU must be enough. Limits come from detection, never from one computer.
- Model replies may contain `<think>...</think>` blocks: strip them before parsing JSON (`strip_think` in `agent/llm.py`).
- Run Python and tests through `uv run --python 3.12`.

## Code rules
- Python 3.11+ with type hints; Pydantic v2 for request/response models. Keep functions short.
- Cross-platform: use `pathlib`, pass `encoding="utf-8"` explicitly, call `subprocess` with an argument list and `shell=False`.
- File and command tools must stay inside the workspace. Use `resolve_inside` in `agent/tools.py`; never trust a directory supplied by the model.
- `agent/` uses the standard library, plus FastAPI and Pydantic in `api.py` and `app.py`, Qt (PySide6) in `qt_app/` and Textual in `tui_app/`. `tests/test_product_boundary.py` checks that `pyproject.toml` lists exactly what the product imports. Every tool path must go through `resolve_inside`; every command through `agent/commands.py`.

## Workflow
1. Work on one milestone of the roadmap (R0-R12, in the Bible) at a time, as approved by the owner.
2. Every change needs an offline pytest test (use a scripted model). Tests live in `tests/`, grouped by area (see `README.md`); add to the matching module rather than creating a new file per feature.
3. `uv run --python 3.12 pytest -q` must pass before a commit. Commit, push, merge and release only after the owner has approved it.
4. Never commit runtime data (OMNI keeps it in the user's config folder, not here) or build output (`.gitignore`).
