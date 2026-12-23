# Companion design

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

Status: **Partly implemented (backend only, unreleased).** Everything below "Current" is still Proposed.

## Current (OMNI-V06-COMP-02, branch `omni-v06-comp-02`, uncommitted)

- **Contract:** `agent/companion.py` (OMNI-DIR-01, `917c293`) maps task status through `store.LIFECYCLE` to an activity:

  | Task status | Activity |
  |---|---|
  | queued | waiting |
  | running | working |
  | waiting | needs_you |
  | done | celebrating |
  | stopped | idle |
  | error, max_steps, interrupted, time_limit | concerned |

- **Aggregation:** `from_sessions()` reads only each in-memory task's current `(id, status)`.
  - When several tasks are active, the most urgent wins: waiting, then running, then queued, then finished.
  - `needs_approval` counts the tasks that are waiting for approval right now.
  - No hook in `SessionManager` and no new event bus: the state is computed when the status is read.
- **Setting:** `companion_enabled`, **off by default** on new installs. When off, `GET /api/agent/companion` returns only `{"enabled": false}`, and nothing else in the app changes.
  - **How to enable:** there is no UI control yet. Send `PUT /api/agent/settings` with `"companion_enabled": true` alongside the other settings, through the same protected API.
  - **When the field is left out:** a settings save that omits `companion_enabled` (as today's UI form does) keeps the stored value. Only an explicit `true` or `false` changes it.
- **API:** `GET /api/agent/companion` on the existing protected router (token, session cookie, loopback host). It has no mutation route: POST, PUT and DELETE return 405.
  - Response when on: `{"enabled", "name", "activity", "needs_approval"}`.
  - No task ids, task text, file paths, file contents, approval ids or keys.
- **Tests:**
  - `tests/test_companion_contract.py`: aggregation, waiting count, disabled state, public view.
  - `tests/test_agent_api.py`: off by default, two waiting tasks counted with no sensitive data, read-only and protected, the flag kept when a settings save omits it, explicit `false` turns it off.
- **Not built:** UI or desktop widget, notifications, persistence or migration, telemetry, network access, and the name and personality settings.

## Role
- An optional, small, original desktop widget that shows OMNI's status and offers quick entry to chat.
- It is a **presentation layer over the same task and session services**, not an agent.
- It has no privileged API: everything it shows comes from the existing local API (`/sessions`, events).

## States
| State | Shown when | Behaviour |
|---|---|---|
| Idle | No active task | Subtle idle animation; no unsolicited messages |
| Thinking | Plan or response being prepared | Low-key animation; no progress percentages |
| Working | Approved task running | Task name and stage; click opens the workbench |
| Awaiting approval | Gated action pending | Persistent alert; approval happens only in the main window |
| Completed | Task finished | Brief signal and a link to results |
| Error / blocked | Failure or policy block | Short explanation and a link to logs |
| Listening | Only if voice is ever enabled | Visible indicator and a stop control |

## Privacy and permissions
- No screenshots, window inspection, microphone, keystrokes or activity inference.
- Nothing leaves the PC because of the companion.
- The same workspace boundaries and approval gates apply.

## Accessibility and performance
- Text labels for every state; keyboard reachable.
- Reduced-motion and minimal (static) modes.
- No LLM is kept resident for animation, and animation pauses when hidden.
- A static fallback is used if animation fails.

## Defaults
- Off by default; launch with the app is a user setting (N9).
- Animated 2D with a minimal fallback (N2).
- Original artwork only.
