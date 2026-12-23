# Multi-session development guide (terminal-first)

> **Superseded (2026-12-06):** all Pi CLI / Pi coding-agent instructions here are superseded by [DECISIONS.md](../../DECISIONS.md) D-039 and must not be followed. Claude Code does the work directly.

How OMNI is built with Claude Code and Pi working in parallel (Master Execution Blueprint §0, §7, §7A, §8, §8A). All
commands are PowerShell. Each session runs in its **own Windows Terminal tab**, in its own worktree.

## Layout
| Folder | Branch | Who | Purpose |
|---|---|---|---|
| `$env:USERPROFILE\Downloads\K-Omni-main` | `main` | Orchestrator | Contracts, briefs, integration, releases (with owner approval) |
| `$env:USERPROFILE\Downloads\K-Omni-review` | `review/security-qa` | Pi (P2), later session D | Read-only review |
| `$env:USERPROFILE\Downloads\K-Omni-v05c` | `feature/v05c-reliability` | Claude (P1) | v0.5c implementation |

Briefs and references are copied into each worktree's `.session\` folder, which git ignores through
`.git/info/exclude`, so they are never committed by accident. Sources live in `docs/orchestration/` in the main checkout.

## One-time prerequisites
1. **Claude Code CLI** (not installed on this PC). Install it with Anthropic's official installer from a PowerShell
   window, then run `claude` once to sign in:
   ```powershell
   irm https://claude.ai/install.ps1 | iex
   ```
   Until then, P1 can run as a separate Claude **desktop-app** session in the same worktree. The orchestrator can start
   it there on request.
2. **Pi model.** Pi's default `ollama/qwen3.5:2b` is not installed. Choose one of these:
   - **Local, nothing leaves the PC:**
     - Add qwen3:4b to Pi's Ollama provider in `$env:USERPROFILE\.pi\agent\models.json`, next to the existing qwen3.5:2b
       entry, with the same fields and `"id": "qwen3:4b"`.
     - Use `--model ollama/qwen3:4b`.
     - Do not run it while an OMNI task or benchmark is using the model (8 GB RAM).
     - Expect a shallow review from a 4B model.
   - **Remote:**
     - `--model anthropic/claude-opus-5-5` (or another listed by `pi --list-models anthropic`).
     - The brief and every file Pi reads are sent to that provider and billed to the account Pi is signed in with.
     - Pi reports anthropic, openai, openai-codex and github-copilot as ready.

## Launch commands

### Tab 1: Orchestrator
This session (Claude desktop app) in `$env:USERPROFILE\Downloads\K-Omni-main`. Check state at any time:
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-main; git status --short --branch; git worktree list
```

### Tab 2: P2, Pi design review (read-only; launch now)
Pick **one** of the two lines. The review is printed and saved to `.session\P2-review.md`.

Local model:
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-review; pi -p --model ollama/qwen3:4b --tools read --no-session "@.session\orchestration\briefs\P2-pi-v05c-design-review.md" "Carry out this brief. Print only the handoff." | Tee-Object .session\P2-review.md
```
Remote model:
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-review; pi -p --model anthropic/claude-opus-5-5 --tools read --no-session "@.session\orchestration\briefs\P2-pi-v05c-design-review.md" "Carry out this brief. Print only the handoff." | Tee-Object .session\P2-review.md
```
`--tools read` gives Pi file reading only: no bash, edit or write. To talk to Pi interactively instead, drop `-p`,
`--no-session` and the pipe.

### Tab 3: P1, Claude v0.5c implementation (launch only after you approve P-1..P-5)
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-v05c; uv sync --frozen --python 3.12; claude "Read .session\orchestration\briefs\P1-claude-v05c-implementation.md and .session\OMNI_MASTER_EXECUTION_BLUEPRINT.md section 18, then carry out brief V05C-1. Stay inside its owned paths and finish with the section 9.2 handoff."
```

## Handoff and integration (orchestrator)
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-v05c; git status --short; git diff --check; git log --oneline 18021e4..HEAD
```
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-main; git diff --stat 18021e4 feature/v05c-reliability
```
Merging into `main`, pushing, tagging and releasing happen only after your explicit approval (blueprint §8, G7).

## Clean-up after a workstream is merged (needs approval; removes the folder, keeps the branch)
```powershell
cd $env:USERPROFILE\Downloads\K-Omni-main; git worktree remove ..\K-Omni-v05c
```

## Rules for every session
- One worktree and branch per coding session.
- Never edit another session's worktree.
- Shared contracts (ARCHITECTURE_CONTRACTS.md, C1–C9) change only through the orchestrator and an owner-approved ADR.
- Pi gets briefs, never Claude's conversation. Treat its output as untrusted input and verify it against the code and tests.
- Only one local model may run at a time on this PC.
