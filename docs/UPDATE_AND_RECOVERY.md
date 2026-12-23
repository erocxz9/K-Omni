# Updates and recovery

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- No in-app updater. Users download new versions from GitHub Releases.
- User data lives outside the app folder, so replacing the app keeps it:

  | Data | Location |
  |---|---|
  | Settings and history | `%APPDATA%\OMNI` or `~/.config/omni` (`settings.json`, SQLite, `omni.log`) |
  | Per-project backups | `.omni/backups/` |
- Since v0.5.0: schema versions (`PRAGMA user_version`); before an upgrade a copy `omni.db.bak-v<old>-<time>` is written next to the database; a failed migration is rolled back and the data is unchanged.

## Recovery procedures (v0.5c)
**A history-database upgrade failed.**
- OMNI keeps running without history, and `GET /api/agent/health` shows
  `"history": {"ok": false, "error": …, "backup": …}`.
- Nothing was changed: a failed migration is rolled back.
- To go back to the copy taken before the upgrade, call `POST /api/agent/recovery/restore-backup`. It:
  - checks the backup with SQLite's integrity check
  - swaps it in and keeps the replaced file as `omni.db.before-restore-<time>`
  - tells you to restart OMNI. It does not reopen history in the same run, because this version would repeat the failed upgrade on the restored copy
- Restart with the previous release (which can open the restored database) or a fixed version, and report the error.
- An in-app button for this is planned for the v0.6 diagnostics screen.

**OMNI closed while a task was running.**
- On the next start, the task is shown as *Interrupted* and is never resumed automatically.
- If an edit, file write or command was in progress, the task lists it as **outcome unknown**. Check those files (or
  the command's effect) before running the task again. One-click undo is not available after a restart; the
  original files are in `<project>/.omni/backups/<task id>/`.

**Checking the audit log.** `GET /api/agent/audit/verify` returns `ok`, the row count, the first broken row and the
chain `head`. Save the `head` value somewhere outside OMNI if you need to detect a complete rewrite later.

## Proposed
- **Update check (OMNI-DESK-012):** prompted, never silent. Shows version, notes, size and SHA-256. The download is
  verified against the published checksum (and the signature once signing exists).
- **Migrations (v0.5a):**
  - a `schema_version` table and ordered migration functions
  - an automatic copy of the database before migrating
  - on failure: restore the copy and keep running on the old schema read-only
- **Recovery:** document backup/restore of the config folder, uninstall (data kept unless the user deletes it) and rollback to a previous release.
