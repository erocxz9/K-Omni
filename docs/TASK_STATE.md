# Task state

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

**Updated:** 2026-12-05.

## Current
- **Release:** v0.4.0 is released (GitHub Releases); HEAD is `2f4946a` plus the audit documents.
- **Checks:** 138 tests pass with 1 skipped; the UI builds; the release exe self-check is OK.

## In progress
The master requirements audit (assignment §19.1) is complete: [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md). No application
code was changed.

## Waiting on the owner
| # | Decision | Recommendation |
|---|---|---|
| B1 | Approve the plan and v0.5a scope | Approve |
| B2 | Test commands in Ask mode | Ask once per task |
| B3 | Documentation structure | §16 set as the reference; OMNI_SPEC for status and the D-001..024 log |
| N10 | Keychain for API keys | Optional |
| N11 | Code-signing certificate | Optional |

## Next bounded task (after B1)
**v0.5a step 1: database migrations.**
- Add a `schema_version` table and an ordered migration runner in `agent/store.py`.
- Back up the database before migrating.
- Tests: migrate a v0.4 database fixture with existing sessions and events, and confirm nothing is lost; check that
  migrating twice is safe; check that a failed migration restores the backup.
