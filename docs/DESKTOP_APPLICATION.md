# Desktop application

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Current
- **Entry:** `omni_desktop.py` main.
  - Picks a free loopback port and makes a random 32-byte token.
  - Serves the static UI and the agent API through `DesktopApp`, which injects the token and enforces Host/Origin.
- **Window:**
  - pywebview, 1280×840, minimum 820×560.
  - On Windows the WebView2 runtime is checked in the registry. If it's missing, a dialog explains why and offers
    Microsoft's download page, then the browser opens as a fallback.
  - On Linux, a missing WebKit prints the package hint.
- **Native features:** a folder dialog through `agent/desktop_bridge.py`, exposed as `/api/capabilities` and `/api/pick-folder`.
- **Self-test:** `omni.exe --check` starts the app, fetches the UI and `/api/health`, then exits.
- **Logs:** windowed builds write to `%APPDATA%\OMNI\omni.log` or `~/.config/omni/omni.log`.
- **Lifecycle:** closing the window stops the server. There is no tray, crash recovery or single-instance lock.

## Proposed (OMNI-DESK-002/003/006/011)
- App icon and menu (File, View, Help → Diagnostics).
- Single-instance lock.
- A readiness screen while the backend starts.
- Health monitor with backend restart.
- Close-to-tray as a setting (default: exit).
- Browser fallback only through an explicit `--browser` diagnostic flag; otherwise show an error screen with guidance.
- Diagnostics export with secrets redacted.
