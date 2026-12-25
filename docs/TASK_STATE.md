# Task state

## Audit log: a result for every request (2026-12-24, owner approved; branch `audit-log-results`)
- A discard or undo that fails is logged as `error`; before, only `requested` stayed. One place (`_audited`) now serves merge, discard and undo.
- **Found with it:** a task that changed nothing stayed "running" for ever if the log was locked when its unused copy was removed. It now ends normally.
- **Logged first, then deleted** (review of this change): the unused copy, and a chat in both apps. If the log cannot be written they stay.
- **A failed save is taken back** (second review; older fault): `agent/store.py` left the change open, so it was saved later and locked other windows out. All five ways of saving are fixed. Both apps now delete a chat through one function, `SessionManager.delete_chat`.
- 10 new tests, all failed first. Windows (25 December): suite 970 passed/43 skipped/0 failed; the installed app was not built. Linux (Kali, 25 December): suite 984 passed/29 skipped/0 failed; new AppImage 42 of 42 cases on virtual screens.

## Audit of 2026-12-24: findings 1 to 6 (owner approved; in `main` since pull requests 20 and 21)
- **1, old tasks:** a task that still has its own copy is always in the list of both apps; the desktop's task search asks the history too (`GET /sessions?q=`). The terminal app has no task search.
- **2, long tasks:** fixed with pull request 20 (next section).
- **3, slow answers:** a timeout of an OpenAI-compatible server is a timeout, so the step is tried once more.
- **4, merge and audit log:** `requested` is written before merge, discard and undo; without it nothing is changed. The result follows; if that fails, the task shows a warning instead of an error.
- **5, wrong task after a right click:** the list the click came from is cleared, not the one on screen.
- **6, OpenAI:** `max_completion_tokens` for api.openai.com only; no empty tool list. **Open:** never tried with the real service; its reasoning models may also refuse the temperature OMNI sends.
- **Tests:** 16 new, 13 of them failed first (`tests/test_audit_2026_12_24.py`, `tests/test_qt_app.py`). Windows: suite 960 passed/43 skipped/0 failed; the installed app was not built. Linux (Kali): suite 974 passed/29 skipped/0 failed; new AppImage 42 of 42 cases on a virtual screen.
- **App cases made patient:** W06, W11 and W28 failed once in CI on a slow machine. They clicked while the review was still saving, or closed the window before it showed the task as finished. Reproduced here by holding the history's write lock (the build without these fixes fails W06 and W28 the same way); the cases now wait for what a person sees.

## A context that fits the computer (2026-12-24, owner approved steps 1 to 3 of the context plan; branch `context-size`)
- **One read fits the context:** a file read, list or search may take about 40% of it. A longer file comes in parts with the line to go on with. Before, one read could be up to 200 KB and push the task itself out.
- **Trimming counts what is sent:** written files and edits are counted and shortened when they are old, for Ollama and OpenAI-compatible servers. History and review keep the full text. Not counted: Claude's own reply blocks.
- **Planning (D-059):** without an NVIDIA card Settings plan with normal memory, at most 16384; the estimate is right for models like qwen3.5, which keep text only in every fourth layer.
- **Default:** 16384 without an NVIDIA card and with 12 GB or more, else 4096. Saved values stay.
- **Windows:** suite 944 passed/43 skipped/0 failed. The installed app was not built or tried again.
- **Linux (Kali):** suite 958 passed/29 skipped/0 failed; new AppImage 42 of 42 cases on a virtual screen; the core picks 16384 there. qwen3.5:4b corrected a function near the end of a 240-line file with 16384 and with 4096.
- **Real models in the apps (Kali, build before this change):** qwen3.5:4b and qwen3:1.7b in the terminal app, four models in the desktop app: edit, approval, merge, undo and chat work.
- **Found by that, not fixed:** the terminal app's greeting says tasks run "in your folder"; its list says "[copy kept]" until the next refresh after a merge; its review does not say how to merge (`/worktree merge`); the desktop app shows a search without the word searched for.
- **Open: the packaged Linux app can crash while it closes after `--check`** (memory fault, 1 of 150 with the build before this change, once with the new build, which then passed 176 times). The check itself was correct. Cause unknown; it can make a build fail.
- **Timing repeated** with a corrected script (Kali, context 16384, Automatic): qwen3.5:4b, five small tasks twice, 144 s in the middle, 123 to 174 s, all ten edits correct by reading. qwen3:1.7b was stopped after three runs: one correct (224 s), one at the 10-minute limit, one ended with empty replies. One function in a 240-line file: 285 s with 16384, 185 s with 4096, one run each, both edits correct.
- **Next (proposed):** let the 200-line default grow with the context and share the space between reading and writing; summarise older steps.

## Test cases for the installed app, separate for Windows and Linux (2026-12-23, owner approved; branch `app-scenarios`, from `main` at `f5fb3fd`)
- **Two lists** (D-057): `tests/app/cases_windows.py` (40) and `cases_linux.py` (42). 34 in each are what people do on any system, 6 and 8 what only users of that system meet. Each system has its own expectations, results and verdict; they are not compared (owner instruction, it replaces the shared list with a comparison). How: [TEST_STRATEGY.md](TEST_STRATEGY.md).
- **Like a person (owner request):** the first version pressed buttons and filled fields through the accessibility interface, which works even for a control nobody could click. Now every step is a mouse click at the control's place or a typed key, Enter sends, the X closes, and approval modes are chosen in the window. Setup now ends with a first finished task; new are Approve all, changing the project in the folder dialog, finding an old task again, and two tasks at once.
- **Two more faults found by that,** each with a test that failed first: the window kept saying "Ollama is not running" after Ollama was started; a right click on a task that was not open offered a grey menu, or one for the task open before.
- **Three more found by the cases for one system only,** fixed the same way: a merge while a file was open in another program left the other files behind and blocked every further merge (Windows); chats, history, settings and logs could be read by other accounts where home folders are open to them (Linux); a file behind a link out of the project was refused with words nobody understands (Linux).
- **Five faults found and fixed with it, each with a test that failed first:** on Windows every `git` or `nvidia-smi` that the core started opened a terminal window and took the focus (every three seconds while a task ran on a PC with an NVIDIA card); a menu entry chosen through an accessibility tool blocked that tool until the dialog was closed; the menu also stayed open, with entries that no longer fitted; on Linux three drop-down lists were announced without what they are for; on desktops without a tray a closed window stayed signed in, so the next window could not approve its task for two minutes (D-051 promised it at once).
- **The list can fail:** a build with five deliberate faults, and without the two fixes above, failed all eight affected cases and passed the unaffected one (Windows).
- **Windows, final code:** 38 of 38 cases, several runs in a row; suite 929 passed/43 skipped/0 failed. Not run: W37 (needs the visible screen), W40 (needs a throw-away machine; passed in CI).
- **Linux (Kali), final code:** 42 of 42 cases on a virtual screen and on the real desktop (before the review fixes twice each); suite 943 passed/29 skipped/0 failed; two single tasks with the real model `qwen3.5:4b` by hand, both correct.
- **Every new case was seen to fail once** on a build with its fault, except L41 (AppImage moved and renamed), W37 and W40.
- **CI (pull request 19, `fa31e36`):** one job and one verdict for each system, first run. Windows Server 2025: 39 of 39 with W40, W37 not run. Ubuntu 22.04: 42 of 42.
- **Open: Python crashed in tests on one Windows machine** (two of seven parallel groups on 23 Dec, memory faults in a thread Python did not know). Not seen again in 30 repeated groups with a recorder attached; the attack tests are ruled out as cause. The machine runs a preview build of Windows and had little free memory; cause unknown. If it returns, repeat the run with `OMNI_CRASH_RECORDER=1`: `tests/crash_recorder.py` then names module, test and thread.
- **Review of this branch, eight findings fixed (owner approved):** the Windows runner force-ended a process by its number alone, which Windows had given to another program after 1.7 s in a measurement, now only `omni.exe`; a merge names the right file also when another program does not even let it be read (it named another one, or gave an internal error); if a task or chat does not load after a right click, the menu closes (its entries acted on the one open before); the crash recorder runs only on request, because it could block a test run; the recovery of a merge that cannot be put back has a test; `xvfb.sh` never deletes into a mounted folder; W39 fails if it cannot look at the user's desktop; the history's path is written in one place.
- **Small finding:** the Windows sandbox cannot copy Python if a path in it would pass 260 characters (long settings folder, source runs). No effect while commands are off.

## v0.6: native window, mandatory own copies, installer and AppImage (2026-12-23, owner directive; merged as pull request 17, `f5fb3fd`)
- **Baseline:** pull request 16 merged as `1b9150c` with every check green; it contained pull request 15, which closed with it.
- **Native window (R3, D-055):** Qt 6 widgets on Windows and Linux (`agent/qt_app/`), one more client of the background core. No web view, no browser fallback. The web page stays in source (`--web`) until the owner accepts the native window.
- **Own copies (D-056):** the core gives every desktop task that may write its own copy, uncommitted changes included, with or without git. Merge takes the ticked files; a merge can be undone.
- **Sandbox in the task path (D-056):** `Toolbox._exec` has no other way to start a program. Commands stay off (`containment.ACTIVE`). Wiring it in found a fault the stand-alone tests could not: the project's Python was not recognised.
- **Packages:** Windows setup program and zip; Linux AppImage and tar.gz. None needs Node.js.
- **Review before the pull request:** four faults found by reading the code and fixed: unchanged copies stayed on disk, two starts at the same moment opened two windows, copies were readable by other accounts on Linux, packages were built but never installed or started on a clean machine.
- **Evidence:** Windows, final code: 912 passed/42 skipped/0 failed; app installed from the setup program and driven from outside 20 of 20. Kali, the same code: 929/25/0, AppImage driven from outside 19 of 19, one real task with `qwen3.5:4b` 4 of 4. CI is green on the pull request and on `main` after the merge, packages included.
- **A failed driven run, explained:** once the driver did not find the task after reopening. A dump of the process showed the app healthy; the driver had taken hold of the "Starting OMNI" window, which had the same title. It has its own title now, and closing it cancels the start.
- **Open: the test process crashes now and then on one Windows machine.** On 23 Dec, in a run of documents-only changes, two of seven parallel test groups ended with a memory fault inside Python (access violation, guard page violation), both in worker threads during API tests. Rerun, both groups passed: 912 passed/42 skipped in all. The two tests involved then passed 12 of 12 repeats under load. Cause unknown; little memory was free. Not seen on CI or Kali.
- **Not tested:** Wayland, a person with a screen reader, a real model in the Windows app (too little free memory), a real online provider.
- **Known limits, classified:** [SECURITY_MODEL.md](SECURITY_MODEL.md). None blocks v0.6 while commands are off.
- **Published downloads are older:** v0.5.1 and v0.6.0-beta have none of the work of 22 and 23 December. Their release pages and the README warn about it until the next release.
- **Next (proposed, not approved):** release v0.6 after the owner's trial; limits for memory, disk and CPU in the sandbox, with commands still off.
- **Waiting for the owner:** trying the app; the version number; removing the old web window; turning commands on; whether `omni-agent run` and the classic terminal app should use own copies too; code signing.

## Native window on Linux, real app runs on both systems (2026-12-23, owner request; merged as pull request 16, `1b9150c`)
- **Linux window (D-054):** the packaged app opens its own GTK/WebKit window; same code as on Windows. Checked on Kali (XFCE, X11): icon, folder dialog, attention flag, close, reopen in place, minimised and maximised, two windows on one core, message after a killed core, fallback without a display. A real task with a local model (`qwen3.5:4b`): own copy, approval, review, merge.
- **Found by using it:** WebKit on Linux held back the end of a burst of events, so an approval could show 15 s late. The core now sends five quick keep-alives after a burst: 40 of 40 approvals within 0.33 s (before: 2 of 4 stalled; with one keep-alive 2 of 12). Also: window taller than a small screen, buttons offered after a merge, a stream that could close before the last event.
- **Evidence, same code:** Windows 864 passed/41 skipped, Kali 880 passed/25 skipped. Click-through of the installed app: Windows 25 of 25, Kali 15 of 15, both with a stand-in for Ollama (too little free memory on the Windows machine for a real model).
- **Open:** once, on Windows, the test process itself crashed (access violation in Python's asyncio, in `test_audit_4_to_9.py`) with little memory free. It did not happen again in 4 runs of that group and 12 of that file (6 on the code before these changes). Cause unknown.
- **Not tested:** other distributions, Wayland, CI. **R3 left:** AppImage, Tauri trial, code signing.

## Unusual use: 27 faults found and fixed (2026-12-23, owner request; merged as pull request 16, `1b9150c`)
- **How:** every feature tried the way careless or unlucky use goes: a crash mid-task, files held open, odd file names, double presses, moved folders, two windows. Each fault has a test that failed first (`tests/test_unusual_use.py`); the five in the web UI were found by reading the code and their fixes checked in the running UI, without an automated test.
- **Most serious:** after a crash or an error a task said it had changed nothing, so its own copy looked safe to discard; an approval showed only the first 15 lines of a new file; text could disguise itself in a review (direction overrides, terminal codes); a second Enter started a second task; a merge into a moved project recreated the old folder; a deleted chat could keep its answer.
- **CI:** the Windows failure on pull request 15 (`420a9ce`) is one of them: renaming in the instant a task ends. The fix came with pull request 16.
- **Evidence:** Windows 858 passed/34 skipped, then the affected tests again after two later edits (595 passed); Kali 867 passed/25 skipped with one wrong assertion in a new test, corrected and rerun there (24 passed; the same 24 fail on the old code). UI type check on both. Packages built, installed and updated on both in scratch folders.
- **Owner decision:** a task with **Own copy** started in a folder inside a repository sees the whole repository. It now says so; limiting it to the chosen folder would be a design change.

## Native desktop, slice B (2026-12-23, owner: "move with development of the native desktop and UI"; merged as pull request 16, `1b9150c`)
- **Native (R3):** per-user install, update and uninstall on Windows (D-053), OMNI's own icon, remembered window, taskbar flash.
- **UI:** changes view for every task, task search, keyboard shortcuts, light theme, folder switch in the top bar, "review" mark on tasks whose copy is not merged, Settings opens at once, no more text saying that OMNI runs tests.
- **Tried in the packaged app on Windows:** install, open, move, reopen, maximise, refused uninstall while open, uninstall. UI clicked through with a scripted model in both themes.
- **Evidence:** Windows 836 passed/32 skipped, UI type check, package built. Not run on Kali or CI yet; the flash was called on a real window but not watched by eye.

## Protection first: isolated tasks back, sandbox built (2026-12-23, owner approved; branch `safe-task-copies`, pull request 15)
- **On again:** isolated tasks, on separate clones with a reviewed-bytes merge (D-050); in the desktop app too, with a workflow picker (R4 slice A).
- **Approvals** belong to the window that started the task (D-051).
- **Built, not in use:** the OS sandbox (D-052). Commands, tests and git stay off for tasks (`containment.ACTIVE`).
- **Evidence:** Windows 814 passed/32 skipped, Kali 826/20, 0 failed, on identical content. Escape attempts: 25 on Windows and 23 on Linux, all denied inside; outside, all but one work (leaving a job object, which only means something inside). Kali also ran an isolated task with a real model (`qwen3.5:4b`): only the reviewed file changed. Desktop flow clicked through on Windows with a scripted model; Windows package built, `--check` OK. CI not run on this branch; packaged app not used for an isolated task.
- **Before commands come back (owner decision):** route `Toolbox._exec` through the sandbox and nothing else, for isolated tasks only; dependencies of the project beyond OMNI's Python; memory and disk limits on Linux.

## Repository consolidation (2026-12-23, owner approved; merged as pull request 14, `cb28876`)
- **One repository, one worktree.** `main` is the integration branch. `hygiene-1` is merged into it; every other local branch was already in `main` and was deleted. Dropped stashes are kept as `refs/archive/2026-12-23/*`.
- **Commits:** `38effb2` containment, `e6d072e` audit 1-3, `eb2dff9` audit 4-9, `2769ea6` Linux permissions, `20e7e07` CI, `70cb489` legacy and dependencies, `185921d` docs, merge `c6b714d`. The full Windows suite passed on each of the first six and on the merge.
- **Merged `main`, Windows:** 755 passed/30 skipped (25 of them need Linux), package built, packaged app 23 of 23 live checks, CLI, UI type check, real Anthropic SDK against a local server 2 of 2.
- **Merged `main`, Kali (`f0bc1f3`):** 769 passed/16 skipped, UI type check, package built, CLI, desktop app in browser mode, packaged app 27 of 27 live checks (`qwen3.5:4b`), `git fsck` clean. The one clone there is on `main` with a clean tree; its earlier uncommitted files were all already in history. The old test folders are kept for audit in one labelled folder outside the repository (owner decision).
- **Folder tidy:** dated reports are in `docs/history/` with an index in [README.md](README.md); unused `workspace/` and a duplicate skill guide removed. Old builds and the legacy modules' leftover data moved out of the project folder to the owner's archive.
- **Pull requests:** #1-#14 are merged. Their listed follow-ups are done except the native Linux window, the SIGILL at exit (not reproducible), and seeing the crash message of a killed core by eye.
- **CI:** green on #14.


## Containment (2026-12-22, owner approved; merged locally 2026-12-23)
- **Done:** commands, tests, git and isolated tasks are off (`agent/containment.py`, D-048); environment allowlist; project folder re-checked for queued and running tasks. Windows: 654 passed/6 skipped; Kali: 646 passed/14 skipped on identical content. CI not run.
- **Audit findings 1-12 and three containment texts (owner approved, merged locally 2026-12-23):**
  - 1-3: remote endpoint check, stoppable searches, damaged history (`tests/test_audit_1_to_3.py`).
  - 4-9: audit entry size, settings file, tool-call limit, Claude client, backups, chat retries (`tests/test_audit_4_to_9.py`).
  - 10-12: release workflow, legacy code removed (D-049), dependencies (`tests/test_product_boundary.py`).
  - Results on identical content: Windows 751 passed/8 skipped, Kali 743 passed/16 skipped (Python 3.12). Live runs with a local model from source and from the packaged app on both systems: 23 of 23 checks each. On Kali that needs a 4B model (`qwen3.5:4b`); `qwen3:1.7b` did not finish the coding task in 280 s (21 of 23). The Claude client was tested with the real SDK against a local server, not against the Claude API.
  - **Linux file permissions fixed (23 Dec, owner approved):** files OMNI edited or created became 0600. Now an edited file keeps its permissions and a new one follows the umask; settings and undo copies stay 0600 (`_atomic_write` in `agent/tools.py`, `tests/test_file_permissions.py`). With it: Windows 755 passed/30 skipped, Kali 769 passed/16 skipped, packaged app on Kali 27 of 27 live checks. CI not run.
  - **Not done:** CI (needs a push), a real remote provider, a release, Python 3.11.
- **Waiting for the owner:** the architecture proposal: trusted integration (private control repository), the sandbox (AppContainer, bubblewrap), and approval ownership. Each part of containment is lifted only when its replacement passes its tests on Windows, Kali and CI.

## Hygiene before R4 (2026-12-22, owner chose "hygiene first"; branch `hygiene-1`)
- **Done (on the branch):** `requirements.txt` regenerated from `uv.lock` (audit 9); `omni.spec` was already untracked and git-ignored (audit 10, nothing to do); task list marks kept own copies (`kept_copy`), terminal app lists show `[copy kept]` before the title (a review found a mark at the end was cut off); flaky undo test waits up to 30 s. PR #13 (docs) merged as `4052851`.
- **Phase 0 (execution directive), same branch:** baseline report written (owner copy). **Critical fix:** git through `run_command` could stage and commit in Auto mode, and a merge then carried OMNI's undo backups and unreviewed files into the user's folder. Now git changes are asked even in Auto mode, refused in managed worktrees at the execution boundary, and a merge carries only the tool-edited files (`tests/test_git_shell_safety.py`, 41 tests). The undo test's failures traced to a ~2 s refused connection to Ollama at each task start on Windows plus a 4 s wait. Also fixed: CLI option prefixes, diagnostics model, kept copies in diagnostics, merge messages, git < 2.31. Committed locally as `39902b3`, not pushed.
- **Small fixes from the security plan (22 Dec, same branch, second commit, not pushed; Windows 609 passed/6 skipped, Kali 602 passed/13 skipped):** protected folders at any depth and case, `-z` file names, git ≥ 2.17 check, `LC_ALL=C` for OMNI's git, jail moved into `agent/`, 0.5 s memory-warning timeout, diagnostics ignore running copies (`tests/test_security_small_fixes.py`). Python 3.11 vs 3.12 left for the owner. Then findings 4 and 6 of the second audit (project folder containing OMNI's config folder, later extended to folders inside it such as `locks`; Windows name aliases like `.omni./x`) and clearer git-version errors (`tests/test_workspace_config_protection.py`). Approval ownership (finding 5) stopped: cannot be made safe in the current architecture; owner decision needed. Trusted integration, clone per task and approval binding await architecture approval.
- **Waiting for the owner:** delete merged remote branches and Kali leftovers; the D-037 legacy delete is done (D-049).
- **Next:** R4 slice A (plan waiting for approval).

## R3 slice A done; R4 slice A proposed (2026-12-22, `main` at `c626c04`)
- **Done and verified since R0** (all merged into `main` with CI green on Ubuntu and Windows):
  - **R1 shared contracts** (PR #3, `4e71445`): one event envelope and one task state list in the core, cross-client tests ([CONTRACTS.md](CONTRACTS.md)).
  - **R3 slice A** (PR #4, `9a3f85d`): the core runs in the background and outlives the window; windows attach with a per-user key; idle stop and Quit (D-047).
  - **Audit fixes** (PR #5, `c4952f3`): live tasks are never marked interrupted by another OMNI process; `grep` stays in the project folder; no reads of `.git/`/`.omni/`; **Quit OMNI** button.
  - **Wait message** (PR #6, `21d6201`): "waiting for the model" only when a task really waits.
  - **History** (PR #7 `c0543e7`, terminal app `44153b3`, PR #10 `cfcf521`): archive, restore, delete and rename for chats and tasks, in the GUI and the terminal app; history schema v6.
  - **Build telemetry off** (PR #8, `7604552`): Next.js usage data off for every UI build and dev run.
  - **Window follows its core** (PR #11, `62c02e4`): windows close after Quit and say so after a crash.
  - **Faster task list, Windows lock race** (PR #12, `c626c04`): the list shows at once when Ollama is off; local model timings recorded in [RESOURCE_MANAGEMENT.md](RESOURCE_MANAGEMENT.md).
  - Evidence: Windows 493 passed/4 skipped (rc 0); Kali 495 passed/1 skipped (rc 0) at `62c02e4`; GUI and terminal app tried live on both.
- **Open:** native Linux window (system PyGObject/GTK WebKit2, owner); SIGILL at exit on non-AVX CPUs (not reproducible); kept worktrees of never-merged tasks; legacy code and stale `requirements.txt`/`omni.spec` (audit 8–10, owner); editing or resuming a past task (product decision); R3 installer and Tauri spike (owner approvals).
- **Next:** R4 slice A, isolated tasks and workflows in the desktop app (plan waiting for owner approval).

## R1 next (2026-12-11, superseded by the section above)
- **Done and verified (Bible R0):**
  - `omni-tui` merged (PR #1, `ccfa4e7`): Textual TUI phases 0–6b, worktree isolation, workflows, audit fixes 1–4, Kali fixes.
  - Open-items cleanup merged (PR #2, `34ad1e3`): worktree removed after merge (audit finding 7), isolated approval wording, AVX2-aware model advice, Linux GTK build warning.
  - Evidence: Windows 450 passed/2 skipped; Kali 451 passed/1 skipped; CI green on Ubuntu and Windows.
  - Docs follow the owner's Project Bible ([OMNI_PROJECT_BIBLE.md](OMNI_PROJECT_BIBLE.md), D-046).
- **Open:** real GTK window in the Linux bundle (system PyGObject, owner); SIGILL at exit on non-AVX CPUs (not reproducible); worktrees of stopped, never-merged tasks; audit findings 5, 6, 8–12.
- **Next:** Bible R1, shared core/interface contracts. Plan first, for owner approval.

## v0.6.x TUI + Kali (2026-12-10, branch `omni-tui`, pushed, not merged)
- **Done and verified:**
  - Terminal app (`agent/tui.py`).
  - Honest `needs_review` status (D-041).
  - Verifier in the TUI.
  - Ctrl+C cancels the model request.
  - Executable launchers.
  - Evidence: 340 passed and 1 skipped on Windows at `d30a0de`; live Kali run passed (see [ACTIVITY_2026-12-10.md](history/ACTIVITY_2026-12-10.md)).
- **Kali VM:**
  - CPU=host with AVX2; Ollama has `bonsai4b`, `bonsai8b`, `qwen2.5-coder:1.5b` and `qwen3:1.7b`.
  - herdr 0.9.5 and llama.cpp b13132 installed (D-042).
- **Open:**
  - `/gui` on Linux and the Kali suite at `d30a0de` (both not verified).
  - The duplicate "blocked" line.
  - Packaged Linux build issues (`gi` missing, SIGILL on CPUs without AVX).
  - Merge `omni-tui` into `main` (owner).
- **Next:** plan the full-screen Textual TUI (owner choice 2026-12-10), then the worktree service and the workflow engine (Proposed).

Older entries follow.

> Part of the OMNI documentation set. Updated 2026-12-06.
>
> **Now:** v0.6.0-beta release candidate being prepared on branch `d038-approval-safeguards` (base `4a938df`, 5 commits ahead of local `main` `b4fc786`, which is 1 ahead of `origin/main` `d843bc4`). Nothing pushed, merged or tagged. Latest published release: v0.5.1. Newest sections are at the end.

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
  - ~~ask about a finished task without execution rights (CHAT-006)~~ done in v0.6 part 2
  - the access summary inside running tasks (CHAT-005)
  - first-run wizard (the diagnostics screen with the restore button is done in v0.6 part 2)
  - app icon, menu and single instance
  - tray and notifications
  - companion prototype

## Packaged-exe test (2026-12-05, no local LLM)
- **Method:**
  - Built `dist/omni/omni.exe` from `main`.
  - A scripted OpenAI-compatible model server stood in for the model, selected through the *LM Studio* source.
  - Separate test config folder and test project (`calc.py` with a bug and a pytest test).
  - The exe's own UI and API were driven in the browser pane. Screen control of the native window can't be granted over Remote Control.
- **Passed:**

  | Area | Result |
  |---|---|
  | Startup and self-check | Passed |
  | Settings | Model source LM Studio, model list from the server, time limit |
  | Approval binding | Wrong or missing id → 409, nothing applied |
  | Edit approval | Exact diff shown; applied only after approval |
  | Undo | Restored the file |
  | Workspace jail | A write outside the project was refused |
  | Audit log | Chain verified |
  | Stop | A running model call stopped in 68 ms |
  | Restart after a forced kill | Task interrupted, not re-run; history and chats kept |
  | Chat and Turn into task | Draft produced; nothing started |
  | Real test run | With a real Python on PATH: approval asked once, tests ran and passed, final check reused the approval |

- **Bugs found and fixed:**
  - `python` → omni.exe in the packaged app (critical)
  - the Microsoft Store placeholder python counted as Python
  - Stop on a queued task, and the queued status
  - Escape didn't close dialogs
  - the status dot showed Ollama for every model source
- **Not covered:**
  - native window chrome, the folder dialog and WebView2 (need screen control from the desktop app)
  - the local Qwen model, by the owner's choice
  - online providers with real keys
  - Linux
- **Design issue noted, not changed:** a task waiting for approval holds the one-model lock, so other tasks and chat wait.
  Releasing the lock during approvals needs a decision on the 8 GB one-model rule.

## v0.6 part 2 (2026-12-05)
- **CHAT-006, done:**
  - "Ask about this task" on any finished task opens a chat whose first stored message (role `task_context`) holds the task record: request, status, summary, changed files and recent events.
  - The record goes into the system prompt as data. The chat still gets no tools.
  - Running tasks are refused (400), unknown ones return 404.
- **Diagnostics screen, done:**
  - `GET /api/agent/diagnostics` reports history, audit chain, model source, model and project folder, plus OS and Python. It holds no keys.
  - Restore button (only after a failed upgrade), Copy report, Check again.
- **Tests:** `tests/test_v06_ask_task.py` (4).
  - With a real Python on PATH: full suite 197 passed, 1 skipped. Without one, 3 benchmark/API tests skip their test runs and fail; this is environmental and happens on unchanged code too.
  - `test_api_reports_history_error_and_restores` failed once in one full run and passed on re-runs (flaky; to investigate).
- **Left in v0.6:** CHAT-005 access summary, first-run wizard, icon/menu/single instance, tray and notifications, companion prototype.

## Verification and first-run wizard (2026-12-05)
- **`b4fc786` verified:** clean tree, 10 files, 1 commit ahead of origin (not pushed).
- **Smoke test** (app run from source with the fake model server):
  - Diagnostics: all five checks shown, Escape closes it.
  - Ask about this task: a chat opens with the task record and the reply arrives; the model request had no tools; an unknown task returns 404.
  - Noted: if the model call fails, the user's message stays saved without a reply (existing chat behaviour).
- **Flaky test** `test_api_reports_history_error_and_restores`: not reproduced in 4 full runs and repeated isolated runs. No code change; watch for it.
- **First-run wizard:** on branch `v0.6-first-run-wizard`, not merged.
  - 3 new tests; full suite 200 passed, 1 skipped (real Python on PATH).
  - Clicked through on a fresh config: an invalid folder was refused; Finish saved; the wizard did not return after a reload.

## SEC-01: source-run API auth (2026-12-05, branch `sec-01-source-run-auth`, `af5cb0d`)
- The source run serves only the token-protected agent API (`agent/app.py`); the older `dashboard.app` routes are no longer served by it. Auth fails closed (no token configured → 503).
- Report: `docs/history/SECURITY_REMEDIATION_REPORT.md`.

## SEC-02 (R-1): UI proxy sessions (2026-12-05, branch `sec-02-proxy-session`, `7442199`)
- Single-use launch code → HttpOnly, SameSite=Strict session cookie; writes need `X-OMNI-Request: 1`; proxies check the exact host:port. Local programs can no longer borrow the backend token through the UI.
- Report: `docs/history/SEC02_PROXY_SECURITY_REPORT.md`.

## D-038 and audit fixes 1–2 (2026-12-05, branch `d038-approval-safeguards`, `daf3a50`)
- The model is lent out while a task waits for approval, guarded by file pre-image binding, single-use approval ids and a per-folder write lease (parent/child folders included). Still one model call at a time.
- Audit fix 1: a failed `op_started` journal save blocks the action. Audit fix 2: Undo keeps files changed after the task and reports them.
- **Checks:** full suite 252 passed, 1 skipped, three runs in a row (real Python on PATH); live source-run check passed. Not re-run after the commit.
- Report: `docs/history/D038_APPROVAL_SAFEGUARDS_REPORT.md`. Record and retrospective: `docs/history/PROJECT_RECORD_AND_RETROSPECTIVE.md`.

## Owner decision (2026-12-06)
- **Pi is not used** (D-039). Claude Code does the work directly. The Pi role in `OMNI_MASTER_EXECUTION_BLUEPRINT.md` is superseded but that file is not edited.

## Open gates (owner)
1. Merge wizard → SEC-01 → SEC-02 → D-038 into `main`, then release v0.6.0-beta.
   - **Release gate, unverified:** packaged-app build and smoke check (`scripts/build_app.py`, `omni.exe --check`). Blocked 2026-12-06: npm/Node.js not available in the build shell. UI build covered by the reviewer's direct Next.js production build. Python suite 255 passed, 1 skipped; `uv lock --check` passed.
2. D-037 deletion of older modules.
3. L-2/L-3 hardening timing.
4. N10 keychain, N11 code signing.
5. Resume real Qwen benchmarks (deferred).
6. Audit findings 3–7: chat orphan message, legacy clean-up, version unification, test PATH dependence, flaky restore test.

## OMNI-DIR-01 contracts (2026-12-06, branch `omni-dir-01-contracts`, `917c293`)
- Provider and agent registry contract (`agent/registry.py`) and companion event contract (`agent/companion.py`), reuse and gap matrix, and end-of-day report. Reviewed and committed.

## OMNI-V06-COMP-02: companion status wiring (2026-12-06, branch `omni-v06-comp-02` from `917c293`, uncommitted)
- **Read-only status API:** `GET /api/agent/companion`, derived from the in-memory tasks' current statuses. Off by default (`companion_enabled`); when off it returns `{"enabled": false}` only. Enabled through `PUT /api/agent/settings` with `"companion_enabled": true`; a settings save that omits the field keeps the stored value (revision 1, after review).
- **Protection:** existing router auth. No mutation route. No task ids, text, paths, file contents or approval ids in the response.
- **Not built:** UI, notifications, persistence, telemetry. Details: `docs/COMPANION_DESIGN.md` "Current".
- **Note:** this branch does not contain the uncommitted v0.6.0-beta candidate changes in `K-Omni-main`.

## OMNI-CHAT-005: access summary for a running task (2026-12-06, branch `omni-v06-comp-02`, uncommitted)
- Accepted for its backend, API and contract tests. **UI build unverified:** Node.js and npm are not available here. Details: `docs/CHAT_AND_WORKSPACE.md`.

## OMNI-DIR-02: read-only registry API (2026-12-06, branch `omni-v06-comp-02`, uncommitted)
- `GET /api/agent/registry` returns `{"entries": [...]}`, the data from `agent/registry.load()` unchanged. Every route keeps its own verification status, capabilities and evidence.
- Catalogue entries stay unknown and unverified, Pi stays rejected, and nothing claims "verified".
- Protected by the existing router auth. GET only: POST, PUT, DELETE and PATCH return 405.
- `key_env` is the environment variable's name only. The endpoint never reads a key value.
- Tests: `tests/test_dir02_registry_api.py`.

- **Review status:** Claude reports 77 focused tests passing; OMNI-DIR-02 is paused awaiting independent Codex review. See [next-phase delivery plan](history/NEXT_PHASES_2026-12-06.md).
