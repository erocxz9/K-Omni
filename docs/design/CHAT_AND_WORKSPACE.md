# Chat and workspace

> **Since 22 Dec 2026 (D-048):** commands, tests and git are turned off for tasks; see [SECURITY_MODEL.md](../SECURITY_MODEL.md). What this page says about them describes the switched-off code.

> **State:** built. Checked against `main` at `2ff47c3` (24 December 2026). Requirement IDs: [AUDIT_2026-12-05.md](../history/AUDIT_2026-12-05.md).

## Current
- **Chats** (OMNI-CHAT-001 to 004): the model answers without any tools, so a chat cannot read or change files. Chats are saved, named,
  searched, archived and deleted. **Turn into task** builds a request from the chat; you edit it, and nothing starts before you confirm.
  The task keeps a link to its chat.
- **Ask about a finished task** (OMNI-CHAT-006): a chat that gets the record of that task as data, and no tools.
- **Tasks** (OMNI-TASK-001, 002): one agent works on one request, in *Ask first*, *Automatic* or *Read-only*. Every status change and event is
  saved as it happens. A task that was running when OMNI closed shows as *Interrupted* and is never resumed or repeated by itself.
  The list of states is in [CONTRACTS.md](../CONTRACTS.md).
- **Archive, restore, delete (2026-12-18):** **Task or chat > Archive** hides a finished task or a chat from the list. **Show archived** at the
  foot of each list shows them, with **Restore from archive** and **Delete** in the same menu. Delete asks first and removes the record and transcript (task: record, events and
  state history; chat: messages; tasks started from a deleted chat stay). It never touches project files, and the
  append-only audit log keeps its entries and records each delete (`history_delete`). Running tasks and tasks still writing
  their last events cannot be archived or deleted. A task that still has its own copy can be archived, but not deleted:
  merge or discard the copy first. API: `GET /sessions?archived=true`, `POST /sessions/{id}/archive?archived=`, `POST /sessions/{id}/delete`,
  `POST /conversations/{id}/delete`. The terminal app has the same: `/archive` (the open chat or task), `/archived`,
  `/restore <id>` (an id prefix is enough) and `/delete` (asks first).
- **Rename tasks (2026-12-18):** a finished task can be renamed like a chat: **Task or chat > Rename** (F2) in the desktop app, or
  `/rename <title>` in the terminal app with the task open. The title is only a label (history schema v6 adds
  `sessions.title`); the request itself is kept, and "Run again" and "Ask about this task" still use it. An empty title
  shows the request again. Running tasks cannot be renamed. API: `POST /sessions/{id}/rename` with `{"title": ...}`.
- **Kept own copies (2026-12-22):** a stopped task that ran in its own copy and was never merged or discarded keeps
  that copy (OMNI never deletes it on its own: that could lose work). `GET /sessions` now marks such tasks with
  `kept_copy: true`, and the terminal app's session lists (Ctrl+S, `/sessions`) start its title with `[copy kept]`
  (at the front, because those lists cut titles at 40 and 60 characters); open the task, then
  `/worktree status | merge | discard`. In the desktop app, open the task and choose **Review and merge…**.
  Diagnostics list kept copies under "task copies", including copies whose task is no longer in history.
- **Isolated tasks (2026-12-23, D-050, D-056):** every desktop task that may write works in its own copy of your folder as it
  is now, uncommitted changes included; folders without git work too. The terminal app does the same (`/isolate off` turns it
  off there). Ignored files are not in the copy.
- **Review and merge:** the review shows the whole diff of the files the task's tools edited; untick what you do not want, and
  it stays in the task's copy. **Undo changes** puts back what a merge replaced. Merge writes exactly the ticked files into
  your folder as ordinary uncommitted changes: OMNI makes no commit, so `git diff` shows them and you commit when you
  like. If one of those files is no longer as it was when the task started, nothing is merged and the files are named;
  the task's copy is kept. API: `POST /sessions`, `GET /sessions/{id}/worktree`,
  `POST /sessions/{id}/worktree/merge` with the `review` id and optionally `files` (positions in `changes`), `POST /sessions/{id}/worktree/discard`.
- **Workflows in the desktop app:** the picker next to the mode; `GET /workflows` lists them.
- **Approvals belong to the window that started the task (D-051).** Another window can take over only once that one is gone.

### Access summary for a running task (OMNI-CHAT-005)
- **What it shows:** under the task request, a collapsed "What this task can access" panel. It lists:
  - the project folder;
  - the model, the provider, and whether it runs on this PC or online;
  - the endpoint (scheme, host and port only);
  - the approval mode and the step and time limits;
  - the tools by kind (read, change, run);
  - for each kind of action, whether it is allowed, asks you first, or is blocked;
  - the programs and git commands that are always blocked.
- **Where it comes from:** `agent/access.py` builds it once, when the task starts, from the same settings the task runs with. Changing Settings later does not change it.
  - Every rule is the answer `agent/policy.py` gives for the task's mode.
  - The always-blocked lists come from `agent/commands.py`, and the tool groups from `agent/tools.py`.
  - It only reports permissions: it grants nothing and changes no approval behaviour.
- **Command rules are examples:** the policy decides each actual command. The summary shows its answer for representative commands: `python -m pytest` for tests, `git status` for read-only git, `make build` for other commands.
- **Privacy:**
  - The project folder is the only path shown.
  - The endpoint never includes a user name, password, path or query.
  - No API key value or key variable name is included.
- **Limit:** the summary is kept in memory only. Tasks from earlier runs (history) show "not recorded"; storing it would need a database migration.
- **API:** `access` is included in `GET /api/agent/sessions` and `GET /api/agent/sessions/{id}`, and is `null` for tasks from history.

## Proposed
- A state before the start, in which a plan is shown and approved.
- The changes of a finished task as context for a chat about it.
