# Chat and workspace

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Current
- Only **task sessions** exist. Each one runs the agent in the chosen folder under the selected approval mode.
- "Read-only" mode is the nearest thing to chat: it can read files and run tests, but never edit.
- Sessions are listed in the sidebar, including earlier runs from history (read-only). Since v0.5.0 every status change and event is
  saved as it happens; a task that was running when OMNI closed shows as *Interrupted* and is never resumed automatically.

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
