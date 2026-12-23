# Updates and recovery

> **State:** recovery is built; there is no update check. Checked against `main` at `2ff47c3` (24 December 2026). **Proposed** means not built. Requirement IDs: [AUDIT_2026-12-05.md](../history/AUDIT_2026-12-05.md).

## Current
- No in-app updater, by decision (ADR-013). Users download new versions from GitHub Releases and run the setup file again; it is refused while OMNI runs.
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
- To go back to the copy taken before the upgrade, choose **Help > Diagnostics > Restore history from backup** (API: `POST /api/agent/recovery/restore-backup`). It:
  - checks the backup with SQLite's integrity check
  - swaps it in and keeps the replaced file as `omni.db.before-restore-<time>`
  - tells you to restart OMNI. It does not reopen history in the same run, because this version would repeat the failed upgrade on the restored copy
- Restart with the previous release (which can open the restored database) or a fixed version, and report the error.

**OMNI closed while a task was running.**
- On the next start, the task is shown as *Interrupted* and is never resumed automatically.
- If an edit, file write or command was in progress, the task lists it as **outcome unknown**. Check those files (or
  the command's effect) before running the task again. A merge can still be undone after a restart. For a task that worked
  in your folder directly, one-click undo is not available after a restart; the original files are in
  `<project>/.omni/backups/<task id>/`.

**Checking the audit log.** `GET /api/agent/audit/verify` returns `ok`, the row count, the first broken row and the
chain `head`. Save the `head` value somewhere outside OMNI if you need to detect a complete rewrite later.

## Proposed
- **Update check (OMNI-DESK-012):** prompted, never silent. Shows version, notes, size and SHA-256. The download is
  verified against the published checksum (and the signature once signing exists).
- **Recovery:** document backup/restore of the config folder, uninstall (data kept unless the user deletes it) and rollback to a previous release.
