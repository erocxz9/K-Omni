# Companion design

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

Status: **Proposed** (v0.6 prototype). Nothing is implemented.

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
