# OMNI: rules for AI coding agents working in this repository

OMNI is a local coding agent with a desktop app (`agent/`, `ui/`, `omni_desktop.py`); the older Docker-tool generator lives in `core/` and `dashboard/` (see `README.md`). Requirements, status and the plan are in `docs/OMNI_SPEC.md`. Do not describe planned features as existing in code or docs.

## Environment
- All LLM calls go through `litellm` using `core/gateway/` (`resolve_model_params`). Default endpoint is Ollama at `http://127.0.0.1:11434`, default model `qwen3.5:2b`. No cloud APIs or paid keys.
- The development VM described in the original handoff has about 4.5 GB RAM, so keep memory use low. Ollama is pinned to `OLLAMA_NUM_THREADS=1` there. The real target hardware is unconfirmed.
- Model replies may contain `<think>...</think>` blocks: strip them before parsing JSON (see `_extract_json` in `core/orchestrator/graph.py`).
- Run Python and tests through `uv run --python 3.12`.

## Code rules
- Python 3.11+ with type hints; Pydantic v2 for request/response models. Keep functions short.
- Import MCP servers with `from mcp.server.mcpserver import MCPServer` (never `FastMCP`).
- Cross-platform: use `pathlib`, pass `encoding="utf-8"` explicitly, call `subprocess` with an argument list and `shell=False`.
- File and command tools must stay inside the workspace. Use `core/workspace/jail.py` (`resolve_inside`) for new code; never trust a directory supplied by the model.
- Docker builds: base image `kalilinux/kali-rolling`, memory cap `2560m`, timeout at most 600 s, prune dangling images.

- The `agent/` package must stay standard-library only so it runs on a plain Python install. Every tool path must go through `resolve_inside`; every command through `agent/commands.py`.

## Workflow
1. Work on one roadmap phase at a time, in order.
2. Every change needs an offline pytest test (mock `litellm.completion` and the Docker daemon). Tests live in `tests/`, grouped by area (see `README.md`); add to the matching module rather than creating a new file per feature.
3. `uv run --python 3.12 pytest -v` must pass before committing: `git add . && git commit -m "feat(<area>): <summary>"`.
4. Never commit runtime data: `memory/sqlite/*.db*`, `workspace/*`, `learning/racd/dpo_pairs.jsonl`, `learning/rlhf/bundle/*` (all listed in `.gitignore`).
