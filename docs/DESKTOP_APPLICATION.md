# Desktop application

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current: the native window (v0.6, D-055)
- **Entry:** `omni_desktop.py`. It starts or finds the background core and opens the window in `agent/qt_app/` (Qt 6 widgets through PySide6), on Windows and Linux alike. There is no web view, and OMNI never opens a browser instead: if the window cannot start, it says why and ends.
- **Parts:** `client.py` (requests and event streams, no Qt), `work.py` (requests off the window's thread, message boxes), `widgets.py` (transcript, approvals, diffs), `dialogs.py` (settings, first run, review, diagnostics), `window.py` (main window), `app.py` (single instance, tray, notifications, core supervision).
- **Tasks:** list with status in words, search, archive, rename, delete; request box with model, approvals and workflow; live transcript; approvals with the whole change; **Review and merge** with a tick per file; **Undo changes** after a merge; run again; ask about a task.
- **Chats:** list, search, title, archive; **Turn into task** shows the request to edit before anything starts.
- **Menus and keys:** Ctrl+N new, Ctrl+O project folder, Ctrl+, settings, Ctrl+K search, Ctrl+L write, Ctrl+1/2 tasks/chats, Ctrl+R review, Ctrl+D changes, Ctrl+. stop, F2 rename, F5 refresh, Ctrl+W close, Ctrl+Q quit. Enter never approves, merges or deletes on its own.
- **System dialogs** for folders and for saving the diagnostics report.
- **One window per user:** a second start brings the open one forward and ends. The two talk over a local socket that only this user can open; it can say "come forward" and nothing else.
- **Tray and notifications:** a notification and a flashing taskbar button when a task needs approval or ends while you look elsewhere. A notification opens the task; it cannot answer an approval. Closing the window while a task is unfinished keeps OMNI in the tray; otherwise closing ends the window. Without a tray, closing always ends the window and the task goes on in the core.
- **Core (R3, D-047):** one background process per user (`omni --core`), so tasks outlive the window. It stops after 10 minutes with no window and no unfinished task, or on **File > Quit OMNI**, which is refused while a task is unfinished. If it stops unexpectedly the window says so and offers to start it again. A window whose session ran out (a night asleep) signs in again by itself; approving a task it started before then asks once.
- **Accessibility:** every control has a name and is reachable with Tab; states are words, not only colours; text contrast is at least 4.5:1 on light and dark. The packaged app is tested through the systems' accessibility interfaces (UI Automation, AT-SPI). Not tested with a screen reader by a person.
- **Text safety:** everything from a model or file is plain text; characters that hide or reorder text are written out.
- **Errors:** unexpected errors go to `omni.log` and are told once. **Help > Diagnostics > Export report** saves the checks and the end of OMNI's own logs, with the home folder written as `~`.
- **Files:** settings, history, logs and `window.ini` are in `%APPDATA%\OMNI` or `~/.config/omni`, as before.
- **Self-test:** `omni --check` starts a core and the real window without a display, and ends with 0 only if the window loaded from it.
- **Known limit:** ending the window's whole process tree (Task Manager, "End process tree") also ends the core it started.

## Earlier window (source runs only)
`python omni_desktop.py --web` opens the previous window, which shows the web page in `ui/` (pywebview; needs `uv sync --extra web` and `ui/out`), and `--no-window` shows it in a browser. It is not in the packaged app. It goes when the owner has accepted the native window.
