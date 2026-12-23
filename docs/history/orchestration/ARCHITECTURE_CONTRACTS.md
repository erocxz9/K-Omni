# Architecture contracts

Shared interfaces that more than one workstream depends on. Under the Master Execution Blueprint (§7.3, §13) these are
**centrally owned by the main orchestrator**. Changing any of them needs an ADR and **owner approval**, given before
implementation (gate G2). Specialist sessions treat them as read-only.

## C1 Persistence: `agent/store.py`
- SQLite schema versioned by `PRAGMA user_version`, through the ordered `MIGRATIONS` list (currently v2).
- Tables: `sessions`, `events`, `task_transitions`, `audit` (append-only triggers), `bench_runs`, `bench_results`.
- Rules:
  - migrations are additive
  - a backup is taken before migrating
  - failure rolls back and raises `MigrationError`
  - only the orchestrator adds a migration, numbered in sequence

## C2 Task lifecycle: `agent/service.py`, `agent/store.py` `LIFECYCLE`
- Session statuses: `running`, `waiting`, `done`, `error`, `max_steps`, `stopped`, `interrupted`, `time_limit`.
- Lifecycle states: `running`, `awaiting_approval`, `completed`, `cancelled`, `blocked`.
- Restart rule: a task left unfinished is marked `interrupted` and is never replayed.
- One model run at a time (`SessionManager._lock`).

## C3 Policy and approvals: `agent/policy.py`, `agent/commands.py`, `agent/loop.py` `_execute` / `_may_verify`
- `decide(kind, name, args, mode) → Decision(action allow|ask|deny, reason, tag)`.
- Modes: `ask`, `auto`, `readonly`. The deny-list always applies.
- Test commands ask once per task in `ask` and are denied in `readonly`.
- Every side effect passes through this path. No other component may execute tools.

## C4 Event schema: `Session.push` and `agent/events.py`
- Event: `{seq, kind, message, data, time}`.
- Kinds: `info`, `warn`, `error`, `assistant`, `tool_call`, `tool_result`, `approval`, `approval_result`, `final`, `end`, `metrics`.
- New kinds are additive. The UI ignores kinds it doesn't know.

## C5 Local API: `agent/api.py`, `omni_desktop.py`
- Prefix `/api/agent`.
- Loopback Host check, per-launch token (`X-OMNI-Token`) and Origin check.
- Routes are additive. Changing or removing a route or its request/response shape is a contract change.

## C6 Model clients: `agent/llm.py`, `agent/providers.py`
- `chat(messages, tools) → ChatReply(content, tool_calls, raw, usage, truncated)`.
- `make_client(provider, …)`.
- Remote providers need `allow_remote` and keys from the environment.

## C7 Settings: `agent/settings.py`
- `Settings` dataclass, with `validate()` as the single source of rules.
- Fields are additive, with defaults that keep old `settings.json` files working.

## C8 Methodologies: `docs/LEARNING_METHODOLOGIES.md` (from `OMNI_SPEC.md` §5.4)
The ten names, definitions and intent are fixed (D-026). Workflow work maps them; it never renames them.

## C9 Release and versioning: `scripts/build_app.py` `VERSION`, `CHANGELOG.md`, tags, `.github/workflows/omni-ci.yml`
Only the orchestrator, with owner approval, changes these.

## Proposed v0.5c contract changes (need owner approval before implementation)
| ID | Change | Contract | Compatibility |
|---|---|---|---|
| P-1 | **Approval binding:** each `approval` event carries `approval_id` and `action_hash` = SHA-256 of (session id, tool, canonical args, workspace). `POST /sessions/{id}/approval` must send the same `approval_id`; a stale or mismatched id gets 409. The once-per-task test approval binds to the exact command string, so a different test command asks again | C3, C4, C5 | UI must send `approval_id`. Old clients are rejected (safer) |
| P-2 | **Audit integrity:** migration v3 adds `prev_hash` and `hash` to `audit` (hash chain); `verify_audit()` and `GET /audit/verify` report the first broken link | C1, C5 | Existing rows get a chain computed at migration time and are marked `legacy` |
| P-3 | **Operation journal:** before a side-effecting tool runs, an `op_started` event is persisted; afterwards `op_finished`. After a crash, a started operation without a finished record is reported as "outcome unknown" on the interrupted task and is never re-run | C2, C4 | Additive event kinds |
| P-4 | **Cancellation during a model call:** Stop aborts the in-flight model request (the client closes the HTTP connection) instead of waiting for it to finish; commands already honour timeouts | C2, C6 | Behaviour only |
| P-5 | **Restore from migration backup:** `Store.restore_backup(path)` and a documented recovery procedure; the app offers it when `MigrationError` occurs | C1 | Additive |
