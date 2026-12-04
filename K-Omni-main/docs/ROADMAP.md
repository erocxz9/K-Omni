# OMNI roadmap

Goal: turn OMNI into a coding agent in the style of Claude Code or Codex that runs only on local models through Ollama, on Windows 10/11 and Linux/Kali. **Nothing below is built yet** unless marked done. Full detail is in the project plan document; result targets are provisional until the first benchmark baseline is recorded.

| Phase | Outcome | Status |
| :--- | :--- | :--- |
| 0. Repair and honest docs | Fix known defects, jail the shell tool, consolidate tests, docs match code | In progress (see below) |
| 1. Agent core and tools | Tool-calling loop: read, grep, glob, exact-match edit, write, run command, git; approval policy; event stream | Preview built (`agent/`); not yet run against a real model |
| 2. Accuracy layer and benchmark | Edit validation, test-and-fix loop, repository map, 30+ task offline benchmark with a recorded pass rate | Not started |
| 3. Sessions, undo, git | Resumable sessions in SQLite, checkpoint before edits, one-step undo, branch per task | Not started |
| 4. Interfaces | CLI/TUI first, then a native PySide6 window on the same engine | Not started |
| 5. Skills, learning, packaging | Skills chosen per task, DPO pairs from agent runs, tested `--onedir` builds | Not started |

## Phase 0 checklist
- [x] Complete the truncated custom-endpoint default in `core/gateway/router.py`
- [x] Fix truncated URLs in README and in `scripts/install.sh` / `install.ps1`
- [x] Restrict the `kali_shell` working directory to the workspace, with escape tests
- [x] Consolidate the 16 stage-named test files into 7 domain modules (40 original tests kept)
- [x] Rewrite README.md, AGENTS.md and PREREQUISITES.md to match the code
- [ ] Untrack `memory/sqlite/checkpoints.db-wal` and `-shm` (`git rm --cached`), if `git ls-files` lists them
- [ ] Run the full suite locally and confirm CI is green on Ubuntu and Windows
- [ ] Jail the filesystem server's `base_dir` argument (the model can currently pick its own base)

## Claimed in the original handoff but not present in the code
- A native PySide6 window (`gui/main_window.py`). The app is a FastAPI page opened in pywebview or a browser. If a copy exists on another machine or branch, Phase 4 starts from it.
- Packaging that bundles PySide6, litellm and tiktoken. The build scripts bundle only the gateway config and `skills/`.
- Distinct models per role. All roles use `qwen3.5:2b`.

## Open questions
- Hardware: the handoff describes about 4 GB RAM and 3 vCPUs. The real machine and the largest model it can run are unconfirmed.
- Approach: Option A (rebuild on this repo) is the working choice; a fresh repo or wrapping an existing agent are not ruled out.

## Phase 1 status
Built: tool loop, nine tools, strict argument validation, Ollama native tool calling with JSON fallback, approval policy with deny rules, workspace jail, per-run backups, event stream, CLI (`check`, `run`, `demo`). Tests (`tests/test_agent.py`) use scripted replies and a fake Ollama server.

Phase 1 targets, honestly:
- Path-escape and unsafe-command tests blocked: covered by tests.
- Scripted demo (fix a failing test end to end): passes with scripted replies; **not yet shown with a real model**.
- Tool-call parse success above 95%: **unmeasured**; needs real model runs and the Phase 2 benchmark.
- Known gap: an approved command can still touch paths outside the folder through its own arguments.
