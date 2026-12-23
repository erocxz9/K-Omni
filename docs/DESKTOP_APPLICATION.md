# Desktop application

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- **Entry:** `omni_desktop.py` main.
  - Picks a free loopback port and makes a random 32-byte token.
  - Serves the static UI and the agent API through `DesktopApp`, which injects the token and enforces Host/Origin.
- **Window:**
  - pywebview, 1280×840, minimum 820×560.
  - On Windows the WebView2 runtime is checked in the registry. If it's missing, a dialog explains why and offers
    Microsoft's download page, then the browser opens as a fallback.
  - On Linux the window runs in the system's Python, which has the distribution's GTK and WebKit bindings (D-054), and
    the core in OMNI's own. Without them, the package hint is printed and the browser opens.
  - Never larger than the screen, so the buttons at the bottom stay in reach.
- **Install on Windows (D-053):** the zip holds `Install OMNI.cmd`, which runs `omni.exe --install`: a copy in
  `%LOCALAPPDATA%\Programs\OMNI`, a Start menu entry and an entry in Windows' list of apps, for this user, without
  administrator rights. Running it again updates in place; the old version stays until the new copy is complete.
  Uninstall from Windows Settings (or `--uninstall`) keeps settings and history. Both are refused while OMNI runs.
- **Install on Linux:** `install.sh` in the archive follows the same rules: per user, refused while OMNI runs, and the
  old version stays until the new copy is complete. It prints the command that removes OMNI again.
- **Window:** comes back with its last size, place and maximised state (`window.json`); if that screen is gone it opens
  on the main one. The taskbar button asks for attention when the open task needs an approval or ends.
- **Look:** OMNI's own icon; light or dark, following the system.
- **Keys:** Ctrl+N new task or chat, Ctrl+K search, Ctrl+, settings, Esc closes a panel.
- **Changes view:** a finished task's **View changes** shows each file against how it was before (`GET /sessions/{id}/changes`).
- **Native features:** a folder dialog through `agent/desktop_bridge.py`, exposed as `/api/capabilities` and `/api/pick-folder`.
- **Self-test:** `omni.exe --check` starts the app, fetches the UI and `/api/health`, then exits.
- **Logs:** windowed builds write to `%APPDATA%\OMNI\omni.log` or `~/.config/omni/omni.log`.
- **Lifecycle (R3 slice A, D-047):**
  - The core (UI files + agent API) runs as its own background process, one per user: `omni --core`, guarded by
    the OS lock `locks/core.lock`; `locks/core.json` holds its port and process id.
  - `omni` opens the window at once with "Starting OMNI…", attaches to the running core or starts one, then loads the app.
  - Closing the window leaves the core and any running task alive; the next window attaches to the same core and sees
    every event (R1 envelope).
  - Each open window holds `locks/window-<pid>.lock`. The core stops after `OMNI_CORE_IDLE_SECONDS` (default 600) with no
    window and no unfinished task, or on Quit (Settings → **Quit OMNI**, `POST /api/quit`; refused while a task is unfinished).
  - Every open window follows its core (every 2 s): after Quit, from any window, all windows close; if the core crashes,
    the window says "OMNI stopped unexpectedly" instead of showing a dead page. A clean stop removes `core.json`, a crash
    leaves it, which is how the two are told apart. The browser fallback's launcher ends the same way.
  - The folder dialog is offered by the window itself (`window.pywebview.api.pick_folder`); the core has no window.
  - Known limit: ending the window's whole process tree (e.g. Task Manager "End process tree") also ends the core it started.
- **Measured on Windows (source run, Ollama off, idle):** window shown after 2.6 s, core ready after 4.7 s; core 48 MB
  and window Python 66 MB working set; WebView2 processes not measured. Not yet measured on Linux or during a task.

## Proposed (OMNI-DESK-002/003/006/011)
- Menu (File, View, Help → Diagnostics).
- Single-instance lock.
- Health monitor with backend restart.
- Close-to-tray as a setting (default: exit).
- Browser fallback only through an explicit `--browser` diagnostic flag; otherwise show an error screen with guidance.
- Diagnostics export with secrets redacted.
