# Task state

> Part of the OMNI documentation set. Updated 2026-12-05.

## Current
- **v0.5.0 (milestone v0.5a Foundations)** is done:
  - migrations
  - persisted task state with no replay after restart
  - test-command approval (Ask mode) and no tests in Read-only
  - append-only audit log
  - prompt-injection and API security tests
- **Checks:** `pytest -q` 149 passed, 1 skipped; the UI builds; the Windows build self-check passes.
- **In-app check** in the packaged app, using a test config folder:
  - a v0.4 database with a task left "running" was migrated (version 2, backup written)
  - the task showed as Interrupted
  - *Run again* filled the request without starting it

## Decisions made
B1 (approve plan), B2 (ask once per task) and B3 (focused docs plus OMNI_SPEC status) were accepted by the owner (D-028 to D-030).
D-032 (Read-only denies tests) and D-033 (sandbox split out) were recorded.

## Open (optional)
- N10: keychain for API keys.
- N11: code-signing certificate.

## Next bounded task: v0.5b Performance
1. Measure the current defaults again (qwen3:4b quick set), including the cap-doubling change. This needs about 3 GB of free RAM: close other apps first.
2. Add wall-clock budgets per task.
3. Prompt-prefix reuse and fewer model calls.
4. RAM and disk detection in the runtime panel.
5. A qwen3:8b comparison and more tasks plus a held-out set.
