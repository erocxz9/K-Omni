# OMNI v0.2 Project Specification & Agent Rules

## 1. Environment & Resource Guardrails (4.5 GB RAM / 57 GB Disk VM)
- **Zero-Cost Local Inference:** Route all LLM calls through `litellm` using `core/gateway/litellm_config.yaml` (`http://127.0.0.1:11434`, active model `qwen3.5:2b`). Never use cloud APIs or paid keys.
- **CPU & Freeze Prevention:** Ollama is pinned to `OLLAMA_NUM_THREADS=1`. Always pass `response_format={"type": "json_object"}` and strip `<think>...</think>` blocks before parsing JSON.
- **Small-Model Discipline:** Keep functions under 60 lines, use Python type hints + Pydantic v2 models, and execute all Python/test commands via `uv run` inside `~/omni`.
- **MCP SDK v2.x Rule:** Always import `from mcp.server.mcpserver import MCPServer` (never `FastMCP`).
- **Container & Disk Hygiene:** Cap Docker build containers at `2560m` (`2.5 GB`), enforce `<= 600s` timeouts, base images on `kalilinux/kali-rolling`, and prune dangling images (`dangling=True`). Control plane runs on `http://127.0.0.1:8090`.

## 2. Build & Verification Discipline
1. Build **one phase at a time** in the exact order below.
2. Write offline `pytest` unit tests in `tests/` (mocking `litellm.completion` and Docker daemon calls) for every phase.
3. Verify `uv run pytest -v` passes 100% before committing: `git add . && git commit -m "feat(phaseX): <summary>"`.

## 3. OMNI v0.2 Roadmap (Baseline Stages 1–4 Done)
- **Phase 1:** `core/orchestrator/planner_api.py` + `dashboard/app.py` + `tests/test_upgrade_phase1_plan_stream.py` — `POST /api/plan` (`AWAITING_APPROVAL` 3–5 step JSON plan), `POST /api/approve/{task_id}`, and `GET /api/stream/{task_id}` live SSE streaming.
- **Phase 2:** `dashboard/app.py` + `tests/test_upgrade_phase2_gui.py` — Codex-style single-file dark interactive GUI on `http://127.0.0.1:8090` (vanilla HTML/CSS/JS, companion status header, interactive step approval cards, live `EventSource` SSE drawer, and workspace/status inspector).
- **Phase 3:** `mcp_servers/desktop_ops/server.py` + `tests/test_upgrade_phase3_desktop_ops.py` — `MCPServer("omni-desktop-ops")` read-only RAM/swap/disk, `ss -tulpn` port, and X11/Wayland session diagnostics + approval-gated mutating desktop actions.
- **Phase 4:** `core/orchestrator/graph.py` + `scripts/launch_gui.sh` + `scripts/omni-gui.desktop` + `tests/test_upgrade_phase4_launcher_racd.py` — Auto-trigger `distill_dpo_dataset()` when self-healing retries succeed (`retries > 0` and `build_success`), plus native Kali desktop launcher (`~/.local/share/applications/omni-gui.desktop`).
