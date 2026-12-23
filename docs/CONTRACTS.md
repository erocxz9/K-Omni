# OMNI client contracts (R1)

> Project Bible milestone R1: one core, the same state for every client. **Current** = implemented and tested; **Proposed** = not built.
> Tests: `tests/test_r1_contracts.py`.

All front ends (desktop/web UI through the HTTP API, Textual TUI, classic TUI and CLI through `CoreBackend`) drive the same `SessionManager` and `ChatService`. No client keeps its own task state, approval logic or state list.

## 1. Task states (Current)
The one list is `agent.store.LIFECYCLE` (status → lifecycle state), split into `UNFINISHED` and `TERMINAL`.

| Status | Lifecycle state | Unfinished/terminal | Meaning |
|---|---|---|---|
| `queued` | queued | unfinished | Waiting for the model (one run at a time) or for the folder's write lease |
| `running` | running | unfinished | The agent loop is working |
| `waiting` | awaiting_approval | unfinished | Waiting for the user to answer one exact approval |
| `done` | completed | terminal | Finished, and the final checks passed or were not needed |
| `needs_review` | blocked | terminal | Finished, but tests failed or could not be confirmed (D-041). Never reported as done |
| `error` | blocked | terminal | A model or runtime error ended the task |
| `max_steps` | blocked | terminal | Step budget used up |
| `time_limit` | blocked | terminal | Time budget used up |
| `stopped` | cancelled | terminal | Stopped by the user |
| `interrupted` | blocked | terminal | OMNI closed while the task was unfinished (see §4) |

Rules:
- A terminal status never changes afterwards.
- Every status the code sets is in this list (enforced by a test that scans the code).
- "Done" is never inferred from the model's text.

## 2. Event envelope (Current)
`agent.events.Envelope`, schema version 1 (Bible §7.2). Each core event a session stores becomes one envelope:

| Field | Value |
|---|---|
| `event_id` | `<session_id>:<sequence>`, stable across replays |
| `task_id`, `session_id` | The session id (one session is one task run) |
| `sequence` | Position in the session's event list, from 0, no gaps |
| `type` | Mapped from the core event kind (table below) |
| `timestamp` | RFC 3339, UTC |
| `schema_version` | `1` |
| `message` | Text, with terminal control sequences removed |
| `payload` | The core event's data (e.g. `approval_id`, `preview`, `changed_files`) |

| Core kind | Envelope type |
|---|---|
| `approval` / `approval_result` | `approval.requested` / `approval.resolved` |
| `tool_call` / `tool_result` | `tool.started` / `tool.completed` |
| `assistant` / `final` | `assistant.message` / `assistant.final` |
| `op_started` / `op_finished` | `op.started` / `op.finished` |
| `end` | `task.state_changed` (always the last event of a finished task) |
| `info`, `warn`, `error`, `metrics` | same name |

Every kind the core emits has a type (enforced by a test); a new kind needs a mapping, or the test fails.

**Delivery:**
- In process (TUI, CLI): `Adapter(session_id).feed(events)` returns envelopes and drops any sequence already delivered, so a replay never shows or acts on an event twice.
- HTTP: `GET /api/agent/sessions/{id}/events?format=envelope&after=N` streams envelopes as server-sent events, starting at sequence N (reconnect: pass the last sequence + 1). Without `format`, the stream sends the raw core events the web UI reads today.

## 3. Approvals (Current)
- An approval is for one exact action. Its `approval_id` is single-use, and the answer must quote it (D-038).
- Every client sees the request; only the window that started the task may answer it (D-051), quoting the id from the `approval.requested` payload. The core checks the owner, the id and the action.
- While a task waits, the model is free for other work; a file that changed after the preview is not written.

## 4. Restart and reconnect (Current)
- Session history is saved in SQLite. After a restart, every unfinished task becomes `interrupted` with a final `end` event. It is never resumed or replayed automatically; the user decides what to do next.
- A client that reconnects reads the session list and each session's events again; the envelope's `sequence` lets it skip what it already showed.

## 5. Versioning (Current)
- `schema_version` changes only for a breaking change to the envelope fields. Adding a new event type is not breaking, but it must be added to the type map.
- An unmapped core kind arrives as type `unknown`. Clients must not act on types they do not know.

## 6. Not in R1 (Proposed)
- Local IPC instead of loopback HTTP (named pipes / Unix sockets, ADR-004).
- The web UI reading the envelope stream.
- Worker jobs (R2) and desktop-shell lifecycle (R3).
