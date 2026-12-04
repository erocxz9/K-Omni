# Changelog

## 2026-12-04 — v0.2 desktop app and repository repair
### Added
- Desktop app: Next.js UI (`K-Omni-main/ui/`) with sessions sidebar, live transcript, diff-based approval cards,
  stop and undo, settings drawer with local Ollama model picker and pull progress.
- Agent backend API `/api/agent/*` (`agent/api.py`, `service.py`, `settings.py`, `ollama_admin.py`).
- `scripts/bootstrap|doctor|start` (`.py` logic + thin `.ps1`/`.sh` launchers), `.python-version` (3.12).
- Adopted the reviewed agent core (`agent/`, `core/workspace/jail.py`) from `K-Omni-phase1.zip`.
- Tests: `tests/test_agent_api.py` (12) and new security regressions in `tests/test_mcp_servers.py`.
- CI: Windows + Ubuntu jobs for the backend tests and the UI build.

### Security
- Filesystem MCP tools no longer accept a caller-chosen `base_dir` (jail root is `OMNI_WORKSPACE`).
- `kali_shell.run_kali_command` applies the agent deny rules (shells, deletion, network, package tools, destructive git).
- Docker build/verify disabled unless `OMNI_ENABLE_DOCKER=1`; context jailed to the workspace; containers run without network.
- Self-builder filters model-chosen pytest arguments to a safe allowlist.
- Agent `list_files` rejects rooted (`/etc/*`) and drive-letter glob patterns on Windows.
- Loopback-Host middleware on the FastAPI app; token-protected agent API.

### Fixed
- Windows portability failures in tests (path separators, `echo` is not an executable, real pywebview window in a test).
- Security test that scanned its own source for banned hosts.
