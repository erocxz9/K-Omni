# Changelog

## Unreleased (since the terminal app merge)
### Added
- **A native window on Windows and Linux**, built from real widgets (Qt 6) instead of a web page: tasks, chats, approvals, review, settings, first-run setup and diagnostics, with menus, shortcuts, system dialogs, a tray icon and notifications. A second start brings the open window forward. OMNI no longer opens a browser when its window cannot start; it says why.
- **Windows installer** in one file (`…-setup.exe`) and a **Linux AppImage**. Neither needs Node.js, WebView2 or WebKit.
- **Merge only the files you tick.** The rest stays in the task's copy for later.
- A task that changes nothing leaves no copy behind.
- **For developers: user test cases for the installed app** (`tests/app`), one list for Windows (40) and one for Linux (42) ([how](docs/TEST_STRATEGY.md)).
- **Undo a merge**, also after OMNI was closed. Files you changed since then are left alone.
- **Export a diagnostics report** (Help > Diagnostics). If the background core stops unexpectedly, the window offers to start it again.
- **Install from the zip on Windows:** run `Install OMNI.cmd`. OMNI gets a Start menu entry and appears in Windows' list of apps; no administrator rights. Run it again to update. Uninstalling keeps your settings and history.
- **Desktop app:** OMNI's own icon, light and dark following the system, **View changes** for finished tasks, task search, and the project folder can be changed from the top of the window. The window remembers its size and place, and its taskbar button flashes when a task needs you.
- **Every desktop task works in its own copy** of your folder as it is now, uncommitted changes included, with or without git. **Review and merge…** shows the whole diff; merging writes exactly that into your folder as uncommitted changes. OMNI no longer makes a merge commit. The terminal app does the same unless you type `/isolate off`.
- **Workflows in the desktop app:** choose one under the task box.
- **Background core** (R3): closing the window no longer ends running tasks; the next window attaches to the same core. Idle stop after 10 minutes with no window and no task, and **File > Quit OMNI**.
- **History actions:** archive, restore, delete and rename for chats and tasks, in the desktop app and the terminal app (`/archive`, `/archived`, `/restore`, `/delete`, `/rename`). Delete asks first and the audit log keeps a record.
- **Event envelope** for clients: `GET /sessions/{id}/events?format=envelope` (R1).
- **Kept own copies are visible:** the task list marks stopped tasks whose own worktree was never merged or discarded (`kept_copy`); the terminal app's session lists start such a task's title with `[copy kept]`.

### Changed
- **Larger context where there is room for it:** a computer without an NVIDIA card and with 12 GB of memory or more now starts with 16,384 tokens instead of 4,096. Others keep 4,096. A size you saved is not changed.
- **Settings suggest a context without an NVIDIA card too**, from the computer's normal memory. The estimate for models like `qwen3.5` was about four times too high.
- Running OMNI needs nine fewer packages: `pytest`, `httpx`, `pyyaml` and what they brought along are no longer installed with it. `uv sync` still installs the test tools; `uv sync --no-dev` does not.
- The window closes after Quit, and shows a message if the core crashes.
- "Waiting for the model" is shown only when another task really holds the model.
- The task list appears at once even when Ollama is off.
- Next.js telemetry is off for every UI build and dev run.
- `requirements.txt` regenerated from `uv.lock`: only the product's own dependencies (the legacy extras had stayed in it).

### Security
- **The README and the release pages warn about the old downloads:** v0.6.0-beta and earlier run a task's commands without a sandbox.
- **Isolated tasks share nothing with your repository.** The earlier design used linked worktrees: code in a task could move your branches, and programs it planted ran during OMNI's own review. Copies made by older versions are kept, but OMNI no longer reviews or merges them.
- **Approvals belong to the window that started the task.** Another program that signs in to OMNI cannot approve its actions, even with the right id.
- **A task can start a program only inside a sandbox** (AppContainer on Windows, bubblewrap on Linux): there is no other code path left, and without a sandbox nothing starts. Commands themselves stay off.
- The sandbox did not recognise the project's Python when a task asked for it by name. Found by running it inside a real task.
- **Commands, tests and git are turned off for now** (`agent/containment.py`, no setting turns them back on). A command a task runs could read OMNI's attach key, change your repository and use the network, and git could run programs named in a repository's own config, even in Read-only mode. Tasks can still read, search and edit files. Because tests cannot run, a task in a project with tests now ends as "needs review", never "done" (`omni-agent run` then exits with 1). Benchmarks with a real model are refused.
- A project folder replaced by a link while its task was queued or running is refused; it could lead the file tools into OMNI's own settings folder.
- Programs OMNI starts no longer inherit its API token or provider keys, and on Windows are never taken from the current folder.
- **Remote models off now means this computer only:** the server address is checked, not the provider's name. An LM Studio or Ollama address on another computer (also through `OLLAMA_API_BASE`) is refused until "Allow remote models" is on; a saved one is cleared on load. The classic terminal app skipped the check completely, for online providers too. Both terminal apps now follow the saved setting. Requests to a server on this computer no longer go through a system proxy or follow redirects.
- **Release downloads:** the release workflow uses only actions pinned to a commit, runs read-only except for the publishing step, publishes with GitHub's own CLI, and builds without shared caches.
- **Removed code:** the earlier modules (`core/`, `dashboard/`, `learning/`, `evolution/`, `mcp_servers/`, `omni_app.py`), including a command server and a git server without today's protections. The app did not use them. The `legacy` extra is gone.
- **Searches cannot freeze OMNI:** a search pattern from the model could block the whole app for hours. Searches now run in their own process with a 30 s limit, and Stop ends them.
- **Git through the shell tool:** `git add`, `git commit` and every other git command that changes state are now asked even in Auto mode (only `status`, `diff`, `log`, `show` run freely) and refused inside a task's own copy. Command wrappers such as `env` and `wsl` are blocked. A merge carries only the files the task's tools edited: commits the task made itself, generated files and `.omni/` undo backups stay out.

### Fixed
- **Work you have not merged stays in the task list**, however old the task is. After 100 newer tasks (50 in the terminal app) it used to vanish. The task search in the desktop app now also finds older tasks.
- **A merge that worked is no longer shown as failed** when the audit log cannot be written at that moment. Merge, discard and undo are now logged before they change anything; if that fails, nothing is changed.
- **A task that changed nothing could stay "running" for ever,** and keep OMNI from quitting, if the audit log could not be written at its end. It now ends normally.
- **A discard or an undo that fails** now has its result in the audit log, not only the request.
- **Nothing is deleted without an entry in the audit log:** a chat, and the unused copy of a task that changed nothing, used to go first and be logged afterwards. If the log cannot be written, they now stay.
- **A change to the history that was reported as failed no longer happens later.** If another program was reading the history file at that moment, a deleted chat could still vanish with the next save, and other OMNI windows could not read the history until then.
- **A slow answer from LM Studio, llama.cpp and similar servers** is tried once more, as with Ollama. The task used to end with "cannot reach".
- **OpenAI:** the answer limit is sent under the name newer models ask for, and an empty tool list is left out. Not tested with the real service.
- **A task or chat that does not load** can no longer leave its menu pointing at the one open before, also after changing the tab.
- **A long file no longer pushes the task out of the model's context.** One read could be up to 200 KB; it now comes in parts that fit, and the model is told how to go on.
- **Long tasks no longer overflow the context unnoticed.** Trimming counted only texts, not the files the model had written; it now counts and shortens older edits too, and the context shown in the window includes them.
- **A task that was cut off by a crash or an error lists the files it changed**, so they can be viewed, reviewed and merged. It used to say it changed nothing.
- **An approval shows the whole new file**, not its first 15 lines, and characters that hide or reorder text are written out in approvals and reviews.
- **A merge while one of the files is open in another program** left the other files in your project and then refused every further merge. Now nothing is changed, the message names the file, also if the other program does not let it be read, and merging works once it is closed.
- **On Linux, OMNI's folder with chats, history, settings and logs is closed to other accounts.** Where home folders are open to them, they could read it.
- A changed file behind a link that leads out of the project is named in plain words, with how to merge the others.
- If Ollama is started after OMNI, the window notices it within seconds; it used to say "Ollama is not running" until the next restart.
- A right click on a task or chat that is not open offers what fits that one. The menu was grey, or fitted the one open before. If the one clicked cannot be loaded, the menu closes.
- Choosing Rename, Delete or another menu entry through voice control or a screen reader no longer blocks that tool until the dialog is closed, and the menu no longer stays open.
- On Windows, OMNI no longer opens a terminal window for a moment whenever it uses `git` or reads the GPU's memory. It took the keyboard focus, every three seconds while a task ran on a PC with an NVIDIA card.
- On desktops without a tray icon, a task that waits for you can be approved from the next OMNI window at once; it used to be refused for two minutes after you closed the first one.
- On Linux, screen readers can tell what the model, approvals and workflow lists are for; only the chosen entry was announced.
- The window fits small screens: at its usual height, **Merge** and the task box could be below the edge.
- After a merge or discard, a task no longer offers View changes and Undo. The folder dialog starts in the current project.
- A finished task cannot be left showing "working" because its last event was missed.
- Undo restores the other files when one is in use, and can be repeated for that one. View changes says when a task's copy is gone.
- Editing keeps each line's ending, and replacing a whole file keeps Windows line endings.
- A merge is refused when the project folder was moved, instead of creating the old folder again.
- One unreadable file no longer ends a search, a pipe no longer blocks it, and large skipped folders such as `node_modules` are not walked at the start of a task.
- File names and model text that are not valid Unicode no longer make a task impossible to open.
- Desktop app: a second Enter does not start a second task; Enter that confirms a typed character (Japanese, Chinese, Korean input) does not send; an answer stays in its own chat; a held Ctrl+N makes one chat; changing one setting no longer undoes a change made in another window.
- Stop says so when a task runs in another OMNI window or terminal. A task can be renamed or deleted the moment it ends.
- A chat deleted while the model answers leaves nothing behind; chat without a model says to choose one; chat search takes `%` and `_` literally.
- Closing a minimised window keeps its remembered size. Uninstalling on Windows also works when the last message stays open. The Linux installer refuses while OMNI runs and keeps the old version until the new copy is complete.
- Settings opens at once; with Ollama off it took over four seconds.
- The app no longer says it runs your project's tests: commands and tests are off in this version.
- On Linux, a file OMNI edits keeps its permissions (an executable script stays executable) and a new file gets the usual ones; both used to become readable by you only.
- The audit log can be read again after a tool used more than 2,000 characters. Long text is shortened with its length and SHA-256.
- One wrong value in `settings.json` no longer stops the app or resets the other settings. The file is replaced in one step, the version before is kept, and Diagnostics says what is wrong.
- When a model asks for more than four tools at once, OMNI runs four and tells it so. Before, the next request to an OpenAI-style service was invalid.
- Claude: Stop and the time limit end a request at once, and an answer cut off at the length limit is no longer taken as finished. Chat marks cut-off answers from any model.
- OMNI's undo copies (`.omni/backups`) no longer appear in `git status` or `git add -A`.
- Sending a chat message again after a failure no longer stores it twice.
- A damaged history file (`omni.db`) no longer breaks every page. OMNI runs without history, says why, and leaves the file unchanged.
- While tests are turned off, workflow stages no longer tell the model to run them, a task's access panel lists only usable tools.
- A merge blocked by an untracked file in your folder now names the file instead of saying "conflicts"; other merge failures show git's reason.
- `omni-agent` no longer accepts shortened options: `--mode readonly` used to be read as `--model readonly`, leaving read-only mode off.
- The terminal app's diagnostics show the model in use, not the saved one; diagnostics list kept task copies.
- Isolated tasks no longer need git 2.31 or newer, and are refused with a clear message on git older than 2.17.
- File tools refuse `.git` and `.omni` at any depth and in any letter case: a nested repository's hooks and `.OMNI` on Windows could be written. On Windows, `.omni.`, `.omni ` and `.omni::$INDEX_ALLOCATION` are refused too.
- A project folder that is, contains or lies inside OMNI's own settings folder (for example `~/.config`, `AppData\Roaming` or `OMNI\locks`; a task's own copy is still allowed) is refused: a task could rewrite OMNI's settings (provider, remote access), database or attach key with ordinary file tools. A saved project folder that is now refused is cleared on load; the other settings are kept.
- Clear messages when git is missing or its version cannot be read.
- The review lists non-ASCII file names as they are; OMNI's git messages are read in English whatever the system language.
- Diagnostics no longer count a running task's copy as kept; the memory warning waits at most 0.5 s for Ollama (a refused connection cost about 2 s per task on Windows).
- Opening a second OMNI app no longer marks the first one's running tasks as interrupted.
- `grep` and `list_files` no longer follow symlinks out of the project folder; `read_file` and `grep` refuse `.git/` and `.omni/`.
- The core can no longer crash when a task is added while it checks the task list, or on a Windows lock-file race when a task ends.
- "Ask about this task" works for tasks that ended as needs review.
- A test that waited only 4 s for a task failed on the slow Windows CI runner; it now waits up to 30 s.

## Terminal app (branch `omni-tui`, merged in PR #1)
### Added
- **Terminal app.** Run `omni-agent` (or `python -m agent.cli`) with no command:
  - a welcome box, the `❯` prompt and a live spinner
  - one plain line per action, with inline approvals and coloured diffs
  - slash commands: `/help`, `/model`, `/models`, `/provider`, `/mode`, `/chat`, `/task`, `/workspace`, `/demo`, `/check`, `/log`, `/status`, `/clear`, `/gui`, `/verbose`, `/quit`
  - chat mode never gets tools

### Changed
- **Honest result.** A task whose last test run failed ends as **needs review**, never "done". The terminal app now also runs the project's tests before accepting "done", like the desktop app. pytest finding no tests is not a failure.

### Fixed
- **Ctrl+C** in the terminal app now stops the model on the server too, so the next task no longer waits behind it.
- **Linux launchers** (`scripts/*.sh`) are executable again.

## v0.6.0-beta — chat, first-run setup, security hardening (pre-release, published 2026-12-09)
### Security
- **Source run serves only the token-protected agent API** (SEC-01). The older `dashboard` routes are no longer reachable
  from `scripts/start.py`, and API auth fails closed: no token configured → 503, wrong or missing token → 401.
- **UI proxies no longer lend the backend token to other local programs** (SEC-02). The window signs in with a single-use
  launch code (10 minutes) that becomes an HttpOnly, SameSite=Strict session cookie kept in memory only. Changes also
  need an `X-OMNI-Request` header, and the proxy checks the exact host and port.

### Changed
- **Chat and other tasks keep working while a task waits for your approval** (D-038). Still one model call at a time.
  Safeguards: an approved file change is refused if the file changed after you saw the preview; each approval works
  once; only one task that can write works in a project folder (or its parent or child folders) at a time.
- **Undo never overwrites later edits.** Files changed after the task are kept and listed.
- **An action is refused if OMNI cannot record it** in the task journal first.
- One version number everywhere (`0.6.0-beta`): build script, Python package, lock file, UI package.

### Added (v0.6 part 1: chat and task separation)
- **Chat** (sidebar: Chats | Tasks): questions, explanations and planning. A chat never receives tools, cannot see or
  change the project, and never runs anything; if the model asks for a tool, nothing runs and the reply points to
  *Turn into task*. Chats are saved, searchable, renamable and archivable, and survive restarts.
- **Turn into task:** builds a task brief from the chat (your last request plus the chat's notes) and shows what the
  task can access (project folder, approval mode, model, always-blocked actions). Nothing starts until you press
  *Start task*. The task links back to its chat, and the chat lists the tasks made from it.
- Database migration v4 (conversations, messages, task → chat link).
### Added (v0.6 part 2)
- **Ask about this task:** a finished task's summary card opens a chat about it. The chat sees the task record but still cannot read files or run anything (OMNI-CHAT-006).
- **First-run wizard:** five steps (welcome, your PC, model, privacy, project folder), each skippable. Existing users with a model and folder set don't see it.
- **Diagnostics screen** (🩺 in the sidebar): checks history, audit log, model source, model and project folder. Includes Copy report (no keys or file contents) and a Restore history button after a failed upgrade.

### Fixed (found by testing the packaged exe)
- **Critical: in the packaged app, `python` meant OMNI itself.** Test commands such as `python -m pytest` would have
  started another copy of OMNI instead of running the tests (present since the first packaged release). The app now
  uses the Python on PATH, never itself, and skips Windows' Microsoft Store placeholder `python.exe`; if no real
  Python is found it says so clearly.
- **Stop on a task waiting behind another task** now takes effect at once; such tasks show as *queued* ("waiting for
  the model") instead of *running*.
- Escape closes Settings and the task-review dialog. The sidebar status dot shows the selected model source instead of
  always showing Ollama.
- **History could be switched off on a fresh install:** the first page load opened the database from several requests at
  once and the migrations raced ("duplicate column"). History now opens once, under a lock, and each migration step
  re-reads the schema version inside SQLite's write lock, so two openers never apply the same step.
- A non-SQLite error inside a migration step now rolls back too (deferred review minor #3).

## 2026-12-05 — v0.5.1 speed groundwork (milestone v0.5b, part 1)
- **Stable prompt prefix:** when the conversation gets too long, older tool output is trimmed down to 60% of the budget
  in one go (the newest result is never trimmed), so the next steps start with the same text and Ollama can reuse its
  cached prompt instead of re-reading everything.
- **Fewer model calls:** the first message includes a short list of the project's files (up to 60; skips .git,
  node_modules, build folders), so the model does not need a step just to list files.
- **Time limit per task** (Settings, default 30 min, 0 = none); the task stops cleanly with status *time_limit*.
  Benchmark: `--max-minutes`.
- **RAM and disk detection:** the speed bar shows free RAM; Settings and task start warn when the model cannot fit in
  the RAM that is free. Low-memory errors from Ollama ("memory layout cannot be allocated") are explained.
- **Speed bar accuracy:** context use is now estimated from the whole conversation (Ollama's prompt count excludes cached
  tokens); a separate "new prompt" figure shows how many tokens had to be processed.
- **Benchmark:** 6 new tasks (Python, JavaScript); task sets `quick` (6), `full` (12), `heldout` (3, never used for
  tuning) and `all`.
- Not measured yet on a real model: this PC had under 1 GB of RAM free and Ollama could not load qwen3:4b.

## 2026-12-05 — v0.5.0 foundations (master requirements milestone v0.5a)
### Security
- **Project tests now need approval in "Ask first" mode**, once per task. Test files are project code, so a repository
  could run anything through them. The final test check before "done" asks too; declining skips it and says so. Auto mode
  is unchanged. **Read-only mode no longer runs tests** (it still reads files and git history).
- **Append-only audit log** of tool calls, approval requests, decisions and policy denials (SQLite triggers block edits
  and deletes). `GET /api/audit`.
- New security regression tests: a repository README with injected instructions cannot make the agent use the network,
  delete files, write outside the folder, read system files or push; API token/Host checks.
### Reliability
- **Database migrations**: schema version tracking, a backup copy before upgrading, and rollback on failure. A v0.4
  history database upgrades with nothing lost.
- **Task state saved as it happens**: every status change and event is written immediately, not only at the end.
- **No replay after a restart**: a task that was running when OMNI closed is shown as *Interrupted* and never resumed
  automatically. *Run again* only fills in the request; you press Enter to start a new run.
- Past tasks from earlier runs appear in the sidebar and can be opened (read-only).

## 2026-12-05 — v0.4.0 visible and choosable
### Added
- **Model source picker** (Settings): Ollama, LM Studio, llama.cpp, vLLM, Jan, LocalAI, KoboldCpp, TabbyAPI, or online
  providers (OpenAI, Gemini, Mistral, Groq, OpenRouter, DeepSeek, Claude). Online providers need the "Allow remote models"
  switch and an API key in an environment variable; keys are never stored or shown by OMNI.
- **Live speed bar** under the transcript: tokens/s (last and average), step time, context used vs the limit,
  total tokens and time, and how much of the model is on the GPU.
- **Native folder picker**: "Choose…" opens the Windows/Linux folder dialog (in the app window).
- **GPU-fit planner**: Settings shows whether the chosen context fits in GPU memory and recommends one
  (qwen3:4b on a 4 GB GPU → 4096; 8192 or qwen3:8b would spill to the CPU).
- **WebView2 check**: if the Windows WebView2 runtime is missing, OMNI explains it and offers Microsoft's download page
  instead of silently opening a browser. Linux prints which package to install.
### Fixed
- Session history was never saved in the app (the store class was passed instead of an instance). Found in the in-app test.
- "Not enough memory" from Ollama is now a readable message.
- Model list for online providers no longer shows results from a provider you already switched away from.

## 2026-12-05 — v0.3.4 documentation, security check, clearer downloads
- README rewritten for the current app: download table, first-run steps, what the agent may and may not do, measured accuracy,
  developer setup. Removed the `<your-username>` placeholder and outdated sections. `PREREQUISITES.md` and `AGENTS.md` updated.
- Release page now explains which file is the app; GitHub's automatic "Source code" archives contain only the source.
- Security: model server addresses must be `http://` or `https://` (a `file://` address from settings or the environment is refused);
  new test. Checks run: pip-audit and npm audit (no known vulnerabilities), bandit (no high-severity findings), secret scan of the
  full git history (none found).

## 2026-12-05 — v0.3.3 repository clean-up
- Local user names removed from the stored benchmark results; Next.js starter README removed; build file names in the README corrected.
- First release published through the CI `release` job (the v0.3.2 tag did not trigger a run).

## 2026-12-05 — v0.3.2 cleaner repository and one-click Windows download
### Changed
- Repository flattened: the app now lives at the repository root instead of a nested `K-Omni-main/` folder.
  This also puts the CI workflow where GitHub runs it (it never ran before).
- README starts with a direct Windows download link; no cloning, Python or Node needed to use the app.
### Added
- CI `release` job: pushing a `v*` tag builds Windows and Linux packages and publishes them on GitHub Releases,
  with stable names (`omni-windows-x64.zip`, `omni-linux-x64.tar.gz`) behind the README links.

## 2026-12-04 — v0.3.1 troubleshooting from the first real-model runs
### Fixed
- One slow model step no longer ends a task: per-step token cap (`num_predict`), one retry after a request timeout.
- A reply cut off by the token cap is treated as unfinished, not as the final answer; the cap grows after it.
- The agent re-runs the project's tests before accepting "done" and sends failures back to the model (up to 2 times).
- Benchmark results now record the agent's own summary or error.
- Unreachable server is reported as such, not as a slow model.
### Changed
- Defaults: context 4096 (keeps a 4B model on a 4 GB GPU), thinking = model default, 4096 tokens per step, model kept loaded
  between steps (`keep_alive`). New settings Thinking and Max tokens per step in the app.
- qwen3:4b on the 6 runnable tasks: 2/6 in 82 min → 3/6 in 58 min, 12–18 → 30–33 tokens/s.

## 2026-12-04 — v0.3 benchmark, providers and packaged app
### Added
- Phase 2.1: SQLite store (`agent/store.py`), language detection and network-free test runners (`agent/languages.py`),
  `output_language` setting, benchmark harness (`python -m benchmarks`) with 9 tasks in Python, JS/TS, Java, Rust and C#,
  fake-model benchmark in CI.
- Providers (`agent/providers.py`): local OpenAI-compatible servers, remote APIs (OpenAI, Gemini, Mistral, Groq, OpenRouter,
  DeepSeek) and Claude (official SDK, optional). `python -m benchmarks --provider ...`.
- Packaged desktop app: `omni_desktop.py` + `scripts/build_app.py` (Windows zip / Linux tar.gz with per-user `install.sh`);
  CI `package` job builds both.
- Spec: speed and time optimisation (§5.12, PF-01..12), sub-agents, output languages, plugins, 10 methodologies, calibration
  dashboard; decisions D-015..D-022.
### Changed
- UI builds in two modes (`OMNI_EXPORT=1` for the static desktop export).
- Security test allows remote endpoints only in `agent/providers.py`, which must mark them opt-in.

## 2026-12-04 — v0.2 desktop app and repository repair
### Added
- Desktop app: Next.js UI (`ui/`) with sessions sidebar, live transcript, diff-based approval cards,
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
