# Chat and workspace

> **Since 22 Dec 2026 (D-048):** commands, tests and git are turned off for tasks; see [SECURITY_MODEL.md](SECURITY_MODEL.md). What this page says about them describes the switched-off code. Isolated tasks are on again since 23 Dec 2026 (D-050).

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- Only **task sessions** exist. Each one runs the agent in the chosen folder under the selected approval mode.
- "Read-only" mode is the nearest thing to chat: it can read files and run tests, but never edit.
- Sessions are listed in the sidebar, including earlier runs from history (read-only). Since v0.5.0 every status change and event is
  saved as it happens; a task that was running when OMNI closed shows as *Interrupted* and is never resumed automatically.
- **Archive, restore, delete (2026-12-18):** the **×** on a finished task or a chat archives it (hidden from the list,
  history schema v5 adds `sessions.archived`). **Archived tasks / Archived chats** at the foot of each list shows them,
  with **↺ Restore** and **🗑 Delete**. Delete asks first and removes the record and transcript (task: record, events and
  state history; chat: messages; tasks started from a deleted chat stay). It never touches project files, and the
  append-only audit log keeps its entries and records each delete (`history_delete`). Running tasks, tasks still writing
  their last events, and tasks that still have their own copy (merge or discard it first) cannot be archived or
  deleted. API: `GET /sessions?archived=true`, `POST /sessions/{id}/archive?archived=`, `POST /sessions/{id}/delete`,
  `POST /conversations/{id}/delete`. The terminal app has the same: `/archive` (the open chat or task), `/archived`,
  `/restore <id>` (an id prefix is enough) and `/delete` (asks first).
- **Rename tasks (2026-12-18):** a finished task can be renamed like a chat: **✎** next to it in the GUI list, or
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

### Access summary for a running task (OMNI-CHAT-005, branch `omni-v06-comp-02`, uncommitted)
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

## Proposed (OMNI-CHAT-001..007, OMNI-TASK-001/002)
- **Conversations:**
  - a separate service and table
  - a chat calls the model with **no tools**, so it cannot read or modify files
  - named, searchable, archivable and deletable
- **Promote to task:**
  - turns a conversation into a reviewable task brief: workspace, goal, methodology, permissions, completion criteria
  - the user edits and confirms it, and a link back to the conversation is kept
- **Task workbench:** approvals, diffs, test results, undo and the speed bar stay here.
- **Asking about a finished task:** a read-only chat with the task's summary and diffs as context, and no tools.
- **Persisted lifecycle:**

  | State | Meaning |
  |---|---|
  | Draft | Task intent being formed |
  | Planned | Plan proposed, awaiting review |
  | Running | Approved work in progress |
  | Awaiting approval | A gated action needs review |
  | Blocked | A dependency, policy or error prevents progress |
  | Completed | Completion criteria evaluated |
  | Cancelled | Stopped by the user or system |

  Every transition is stored. After a restart, running tasks become Blocked ("interrupted") and are never replayed
  automatically.
