# Updates and recovery

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Current
- No in-app updater. Users download new versions from GitHub Releases.
- User data lives outside the app folder, so replacing the app keeps it:

  | Data | Location |
  |---|---|
  | Settings and history | `%APPDATA%\OMNI` or `~/.config/omni` (`settings.json`, SQLite, `omni.log`) |
  | Per-project backups | `.omni/backups/` |
- Since v0.5.0: schema versions (`PRAGMA user_version`); before an upgrade a copy `omni.db.bak-v<old>-<time>` is written next to the database; a failed migration is rolled back and the data is unchanged.

## Proposed
- **Update check (OMNI-DESK-012):** prompted, never silent. Shows version, notes, size and SHA-256. The download is
  verified against the published checksum (and the signature once signing exists).
- **Migrations (v0.5a):**
  - a `schema_version` table and ordered migration functions
  - an automatic copy of the database before migrating
  - on failure: restore the copy and keep running on the old schema read-only
- **Recovery:** document backup/restore of the config folder, uninstall (data kept unless the user deletes it) and rollback to a previous release.
