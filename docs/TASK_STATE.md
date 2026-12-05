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

## v0.5.1 (milestone v0.5b, part 1) — done
- **Implemented:** stable-prefix compaction, project overview in the first message, per-task time limit, RAM/disk detection and warnings, a corrected context meter, 6 new tasks, and a held-out set.
- **Checks:** `pytest -q` 155 passed, 1 skipped. The UI builds and the Windows build passes its self-check.

## Next bounded task: v0.5b part 2 (needs the owner)
Free about 3 GB of RAM (close browsers and other large apps). Ollama could not load qwen3:4b with 0.8 GB free.
Then run, in this order:
1. `uv run --python 3.12 python -m benchmarks --model qwen3:4b --set full --max-minutes 20 --json > bench_v051_full.json`
   to compare with the v0.3.1 result (3/6 in 58 min on the old 6 runnable tasks).
2. The same with `--set heldout` to confirm.
3. qwen3:8b on `--set quick` for comparison (it spills to the CPU on 4 GB of VRAM).

## v0.5b part 2: partial real-model run (stopped by the owner, 2026-12-05)
- **Run:** qwen3:4b, `--set full`, seed 42, time limit 20 min. Stopped after 9 of 12 tasks (2 skipped: no .NET or Java):
  - **6 of 7 passed**: js-add-chunk, js-bugfix-clamp, js-bugfix-title-case, py-add-slugify, py-bugfix-average, py-bugfix-dedupe
  - **1 failed**: ts-bugfix-word-count (910 s)
  - Passing tasks took 190–447 s each.
- **Comparison with v0.3.1** (same original tasks): 4 of 5 reached passed, against 3 of 6. About 6–7 minutes per task, against about 10.
- **Caveats:** the run overlapped with test runs in another worktree, and about 22% of the model was on the CPU because
  other apps held 1.3 GB of VRAM. The held-out set and qwen3:8b were not run (the owner chose to skip further Qwen runs).
  Raw log: `docs/benchmarks/qwen3-4b/bench_v051_partial.log`.

## v0.6 part 1: chat and task separation (2026-12-05, on `main`, not released)
- **Done:** chat with no tools (CHAT-001); saved, searchable, renamable and archivable chats (CHAT-002/003/007); explicit, reviewable *Turn into task* with an access summary, and a task → chat link (CHAT-004). Migration v4.
- **Bug found by the in-app check and fixed:** racing migrations on first page load disabled history on fresh installs.
- **Checks:**
  - `pytest -q` → 188 passed, 1 skipped.
  - UI build OK.
  - Checked in the real UI with a scripted model on a fresh database: chat, reload (saved), *Turn into task* dialog, Start → task ran and linked back.
- **Next in v0.6:**
  - ask about a finished task without execution rights (CHAT-006)
  - the access summary inside running tasks (CHAT-005)
  - first-run wizard and diagnostics screen (with the restore button)
  - app icon, menu and single instance
  - tray and notifications
  - companion prototype
