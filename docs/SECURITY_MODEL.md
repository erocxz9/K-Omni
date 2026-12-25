# Security model

> Part of the OMNI documentation set (master requirements §16). It describes the source on `main` as of 23 Dec 2026 (`f5fb3fd`); dates and versions in the text say when a control was added. **The published downloads (v0.6.0-beta and earlier) lack everything dated 22 Dec 2026 or later:** they have no containment and no sandbox. Mitigations called planned are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Trust boundaries
- **Trusted:** the user (local), OMNI's code, and the policy in `agent/policy.py` and `agent/commands.py`.
- **Untrusted:** model output, repository files (including tests and READMEs), tool output, web or remote provider responses,
  MCP servers, other local processes and web pages in the user's browser.

## Containment (22 Dec 2026, D-048): commands and git are off
Until the owner turns commands on again, `agent/containment.py` keeps these off. `ACTIVE` is a constant: no option, file or environment variable changes it.
- `run_command`, `git_status`, `git_diff` and `git_commit` are denied without asking in every mode (`agent/policy.py`), refused again where programs are started (`Toolbox._exec`), and not offered to the model. The automatic test check does not run, so a task in a project with tests ends as `needs_review`.
- Isolated tasks are on again since 23 Dec, on a new design (next section). Copies made by older versions share the user's `.git`; their review, merge and discard stay refused, and they are kept.
- Child processes OMNI still starts to detect tools (`nvidia-smi`, `dotnet`) get an allowlisted environment without OMNI's token or provider keys. On Windows, programs are never taken from the current folder.
- A project folder replaced by a link after its task started is refused, both when a queued task begins and on every tool call. The exemption for folders inside OMNI's settings folder applies only to real task copies.
- **Still open:** in a task that is not isolated, commands would act on the user's own folder, so the sandbox accepts task copies only. A program already running as the user, outside OMNI, can still read `locks/core.key` and sign in as a window (D-047). A link swapped in between the check and the file operation is not covered.
- Tests: `test_containment.py` runs OMNI as shipped. Tests of the switched-off code opt out one by one with the `uncontained` fixture.

## Isolated tasks (23 Dec 2026, D-050, D-056)
- **Not optional in the desktop app:** the core gives every task that may write its own copy, whatever the client asks for (`agent/api.py`). Read-only tasks read the folder itself. `omni-agent run` and the classic terminal app still edit the folder, asking first by default.
- **Own copy:** `tasks/<id>/work` is a separate clone of the last commit (no shared objects, hard links, remote or `.git`) with the user's uncommitted and untracked files on top; ignored files, links and `.git`/`.omni` are left out. A folder without git is copied file by file. What the task's work is compared with (`base.git`, `found/`, `task.json`) lies beside it, out of the file tools' reach.
- **OMNI's git:** hardened calls read the user's repository twice, to copy the commit and to list files, when the task starts (`worktrees._git`: no hooks, no user or system configuration, no network protocols). Nothing OMNI runs afterwards touches the user's repository with git, and git never runs in the task's copy, so configuration, hooks, filters or attributes in either place start nothing.
- **Review:** the files the task's tools edited, compared as bytes, with a `review` id over exactly those bytes. Files that git, CI or an editor act on are flagged.
- **Merge:** needs that id. It writes the reviewed bytes as ordinary uncommitted changes, only for the files the user ticked, only over files that are still as they were when the task started, refuses links on either side, and puts everything back if one write fails. It makes no commit.
- **Undo a merge:** the replaced files are kept in `merged/<id>/`, outside the project. Undo restores a file only if it is still exactly what the merge wrote; it is audited, and works after a restart.
- **What stays on disk:** OMNI's own folder (chats, history, settings, logs) and every copy are readable by this user only (on Linux the folder is closed at each start, also one made by an earlier version), and one in which the task changed nothing is removed when the task ends.
- Tests: `test_task_copies.py` (A1-A6 against the copy, a hostile user repository, links, forged file lists, changes after the review).

## Who may approve (23 Dec 2026, D-051)
A task belongs to the signed-in window that started it. Another window, or a front end inside the core, is refused even with the right approval id (HTTP 403, audited as `approval_refused`). A new window can take over only when the first one has been silent for two minutes or signed out; that is audited first (`approval_owner`) and the user is asked. Any window may stop a task. **Limit:** a program outside the sandbox that runs as the user can sign in as a new window and wait for that. Tests: `test_approval_owner.py`.

## Sandbox for programs (23 Dec 2026, D-052, D-056): the only way in, behind a closed door
`agent/sandbox.py` runs one program in a task copy. `Toolbox._exec`, the one place where a task can start a program, first refuses (containment, D-048) and has nothing but the sandbox behind that: no sandbox, or a task without its own copy, and nothing starts. Commands stay off until the owner decides. `test_task_sandbox.py` lifts containment in the test only and runs a hostile test suite through a whole task.
| | Windows (`sandbox_windows.py`) | Linux |
|---|---|---|
| Identity and files | AppContainer per task copy, and a token on which the user's own account no longer counts: only Windows, Program Files, a readable copy of Python and the task copy open | bubblewrap, all namespaces: only `/usr`, the language runtime (read-only) and the task copy exist |
| Network | none, this computer's own ports included | none (own network namespace) |
| Processes | job object: 64 processes, 4 GB, no clipboard or other windows; all end with the run | own process namespace, ends with the run |
| No sandbox available | refused, nothing starts | refused, nothing starts |

The second lock on Windows is needed: an AppContainer alone could read the user's registry, including environment variables that may hold API keys (found by the escape test). `tests/data/escape_probe.py` tries the ways out once without the sandbox, where they work, and once inside, where all must fail (`test_sandbox.py`).
**Limits:** no CPU or disk quota, and no memory limit on Linux; a kernel flaw is not covered; the program can change anything in its own copy, which is why the review compares with OMNI's private base.

## Known limits at v0.6 and what they mean
| Limit | Class | Why |
|---|---|---|
| Sandbox: no memory limit on Linux, no CPU or disk quota on either system | Documented limitation; must be solved before commands are turned on | No task can start a program in v0.6, so nothing reaches the sandbox |
| A program that already runs as the user, outside OMNI, can read `locks/core.key`, sign in as a new window and take over a task's approvals once the starting window has been gone for two minutes. The question before a take-over is asked by the window, so such a program would not ask | Documented limitation (accepted with D-047, D-051) | It could change the user's files directly anyway; every sign-in and take-over is audited. Task code cannot do it: it cannot run |
| `omni-agent run` and the classic terminal app edit the project folder itself, asking first by default | Documented limitation; owner decision | Not part of the packaged desktop app; they have no merge step |
| Packages are not code-signed | Owner decision; needs a certificate | Windows warns about an unknown publisher; it does not affect what the app can do |
| Not checked by a person with a screen reader | After v0.6 | Names, focus order and contrast are tested automatically |
| Linux beyond the distributions CI starts the AppImage on; Wayland | After v0.6 | Stated in the release notes |

The rows below about commands and git describe code that containment currently switches off.

## Current controls (verified, with tests)
| Control | Implementation | Tests |
|---|---|---|
| Workspace jail | `resolve_inside` (`agent/tools.py`) resolves symlinks and `..`; drive root/home refused. `.git` and `.omni` are refused for reading and writing at any depth, compared the way the OS reads names (any letter case; on Windows also trailing dots/spaces and `name:stream`, e.g. `.omni./x`). A project folder may not be OMNI's config folder, contain it or lie inside it; the only exception is a task copy, `worktrees/<id>` (`validate_workspace`; `settings.json`, `omni.db` and `locks/core.key` were writable through a project like `~/.config`, and `core.key` through the `locks` folder itself). As a second layer, file tools refuse targets inside the config folder when the task's folder is outside it. **Limit:** this covers OMNI's file tools only; code a task runs can still read these files. `grep`/`list_files` skip files that link out of the folder; `read_file` and `grep` refuse `.git/` and `.omni/` (a remote URL in `.git/config` can hold a token) | `test_agent.py`, `test_audit_2026_12_12.py` (symlink tests run on Linux CI; skipped on Windows), `test_security.py` |
| No shell | argv parsing, `shell=False` | `test_agent.py` |
| Deny-list | shells, delete, network tools, package managers, command wrappers (`env`, `wsl`, `dash`, `fish`, `cscript`…), `git push/reset/clean/rebase/remote/config/gc/filter-branch`, git options before the subcommand | `test_agent.py` |
| Git changes (22 Dec, Phase 0 finding C) | git through `run_command` is read-only by allowlist (`status`, `diff`, `log`, `show`); any other git subcommand or alias (`add`, `commit`, `stash`, `checkout`, `branch`, `update-ref`, `merge`, `tag`, `rm`, `restore`…) is **asked even in Auto mode** (`agent/policy.py`) and **refused in an OMNI-managed worktree** without asking (the approval preview refuses it, and `Toolbox.run_command` refuses it again at the execution boundary), whatever the approval. Merge builds one new commit from the task's starting point holding only the files the task's tools edited (`worktrees.merge`), so commits a task made by other means (e.g. a script running git) and OMNI's `.omni/` backups never reach the user's folder; an untracked or ignored user file the merge would overwrite stops it with the file names. **Limit (demonstrated 22 Dec, `attack_paths.py`):** project code a task runs (a test file under pytest, a script, nested child processes, `os.system`) can still run git or write files itself. From a task's worktree it moved the user's `main`, another task's branch, staged a change in the user's index, set `core.hooksPath` in the shared config and planted a `pre-commit` hook, all without a question in Auto mode (Ask mode asks before running the script, not before what it does). The merge keeps such commits out, but refs, index, config and hooks are shared. Isolation options (per-task clone, OS sandbox) are under owner review (D-033) | `test_git_shell_safety.py` |
| Approvals | read = allow; write and command = ask (Ask), allow (Auto), deny (Read-only); each exact test command asks once per task (Ask), deny (Read-only) | `test_agent.py`, `test_v05_foundations.py`, `test_v05c_reliability.py` |
| Approval binding (v0.5c) | every approval has an `approval_id` and an `action_hash` (SHA-256 of session, tool, exact arguments, workspace); the answer must quote the pending id or it is refused (HTTP 409) and the action does not run; a changed test command asks again | `test_v05c_reliability.py` |
| Audit log | append-only `audit` table (triggers), `/api/audit`. Deleting a task or chat from history removes its transcript, never its audit entries, and is itself audited (`history_delete`). Merge, discard and undo are logged as `requested` before any file changes, then with their result; without the first entry nothing is changed. Chats, tasks and unused copies are deleted only after their entry is written | `test_v05_foundations.py`, `test_history_actions.py`, `test_audit_2026_12_24.py` |
| Audit entries (22 Dec) | text up to 2,000 characters is kept whole; longer text keeps its first 500 characters, its length and its SHA-256; an entry is at most 16,000 characters. The full text is in the task's own events until the user deletes the task. Entries cut by older versions are shown as text and still verify | `test_audit_4_to_9.py` |
| Settings file | types and ranges are checked on read and write; one bad field costs only that field, and `allow_remote` is on only for a real `true`. Writes replace the file in one step and keep the version before (`settings.json.bak`); a damaged file is kept as `settings.json.damaged-<time>`. Problems name fields, never values | `test_audit_4_to_9.py` |
| Claude client | Stop and the time limit end a request and close its connection; a cut-off answer is never final and its tool calls never run; errors carry no request content or key | `test_audit_4_to_9.py` |
| Backups in the project | `.omni/backups/.gitignore` keeps undo copies out of `git add -A`. Copies a user committed earlier stay in their history | `test_audit_4_to_9.py` |
| Release pipeline | actions pinned to commits, read-only by default, only `release` may write, GitHub's own CLI publishes, and downloads are built without shared caches. Checked with actionlint and zizmor; not yet run on GitHub | `test_product_boundary.py` |
| Damaged history | checked when opened (`PRAGMA quick_check`) and on query errors; history and the audit log turn off with a message, and the file is never changed or replaced. Tasks can still run, without an audit record | `test_audit_1_to_3.py` |
| Audit integrity (v0.5c) | hash chain (`prev_hash`, `hash`); `GET /api/audit/verify` reports the first edited, deleted or reordered row. Limit: someone with write access to the file who recomputes the whole chain is not detected; keep the reported `head` elsewhere to detect that. Rows recorded before v0.5c are marked `legacy` | `test_v05c_reliability.py` |
| Operation journal (v0.5c) | `op_started` is saved before each side-effecting tool and `op_finished` after it; after a crash an unmatched start is shown as "outcome unknown" and is never re-run | `test_v05c_reliability.py` |
| Stop (v0.5c) | Stop aborts a model request in flight (connection closed) and the task ends as stopped | `test_v05c_reliability.py` |
| Backups and undo | `.omni/backups/`, `undo_all` | `test_agent.py`, `test_agent_api.py` |
| Local API | loopback bind, per-launch token, Host/Origin checks | `test_desktop.py`, `test_agent_api.py` |
| Desktop attach (R3, D-047) | the background core writes a random attach key to `locks/core.key` (owner-only file; on Windows the per-user config folder), new on each core start; a new app window trades it at `/api/session/attach` for one single-use launch code; every attempt is audited (`desktop_attach`, allow/deny) and an attach the audit log cannot record is refused. **Trade-off (owner-approved):** any program running as the same user can read the key and open a session; before R3 only the launching window could | `test_r3_core.py` |
| Remote providers | opt-in, env-only keys, never returned. With remote off, only a server address on this computer is used (127.x.x.x, `::1`, or `localhost` that resolves there), whatever the provider's name; checked when settings are saved and loaded, and again before any client is built (`providers.refuse_remote`). Requests to this computer bypass proxies and do not follow redirects. Limit: a program on this computer that forwards requests elsewhere is not detected | `test_v04.py`, `test_providers.py`, `test_audit_1_to_3.py` |
| Search patterns | the model's regular expressions run in a separate OMNI process with a 30 s limit that Stop can end (`agent/search.py`). It limits time, not memory, and is not a sandbox | `test_audit_1_to_3.py` |
| Model URLs | http(s) only | `test_security.py` |
| Remote hosts in code | allowed only in `agent/providers.py` | `test_security.py` |

## Threats and gaps
| Threat | Status | Planned mitigation |
|---|---|---|
| Malicious project tests | **Switched off** since 22 Dec 2026 (D-048): no task runs tests. The published downloads still do: without asking in Auto mode, and before v0.5.0 in Ask mode too | Turned on again only inside the sandbox (D-052), after its limits are added |
| Prompt injection via repo files or tool output | Policy enforced in code; injection fixture test (v0.5.0) | Extend fixtures per new tool |
| Path traversal / symlink escape | Mitigated | Keep the tests |
| Local API abuse (CSRF, DNS rebinding) | Mitigated | — |
| Secret exposure in logs | Partial (keys never returned; `omni.log` not redacted) | Redacting logger and diagnostics export |
| Malicious dependencies | Checked by hand on 23 Dec 2026: 118 locked packages against the OSV database, no known vulnerability | pip-audit, npm audit, bandit and gitleaks in CI |
| Compromised MCP server | Not wired | Explicit configuration, per-tool permissions, schemas |
| Update tampering | No updater | Checksums and signatures (v1.0) |
| Agent collusion or conflicts | Single agent | Verifier role and evidence rules (v0.8) |
| Resource exhaustion | One run at a time; caps | Wall-clock budgets (v0.5b) |

## Autonomy levels
| Level | Status |
|---|---|
| Read-only | ✅ |
| Ask-first | ✅ (tests approved once per task since v0.5.0) |
| Supervised task | ✅ as "Auto" with the deny-list |
| Automation profile | Future; needs audit log, budgets and an emergency stop |
