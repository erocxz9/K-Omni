# Packaging and distribution

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current (v0.6, D-055)
`scripts/build_app.py` makes a PyInstaller one-folder bundle, runs its `--check`, then packs it:

| System | File | What it does |
|---|---|---|
| Windows | `omni-<version>-windows-x64-setup.exe` | One file. Installs for this user, no administrator rights: Start menu entry, icon, entry in Windows' list of apps. Run a newer one to update; uninstall in Windows Settings. `--quiet` shows no messages |
| Windows | `omni-<version>-windows-x64.zip` | The same app to run from a folder, with `Install OMNI.cmd` |
| Linux | `omni-<version>-linux-x64.AppImage` | One file that runs on its own, with desktop entry and icon |
| Linux | `omni-<version>-linux-x64.tar.gz` | The same app with `install.sh` (per user, menu entry) |

- **Inside:** OMNI, its own Python 3.12 and Qt 6. No Node.js, web view or browser. Licence texts of Qt/PySide6 (LGPL 3) are in `licenses/`; its libraries are separate files that can be replaced.
- **Install, update, uninstall (D-053):** refused while OMNI runs; the old version stays until the new copy is complete; settings and history are kept.
- **AppImage:** the core runs on a mount of its own, so it outlives the window. Its start program is AppImage's `type2-runtime`, release 20251108, checked against a fixed SHA-256. Needs FUSE (`fusermount3`), or start it with `--appimage-extract-and-run`. Building needs `mksquashfs`.
- **From the system on Linux:** glibc at least as new as on the build machine, X11 or Wayland, OpenGL/EGL and the usual desktop libraries; `bubblewrap` for the sandbox once commands are turned on.
- **CI** tests both systems and builds all four files on every push, installs, starts and removes the Windows app on a clean machine, and starts the AppImage on Ubuntu 22.04 and 24.04, Debian 12, Kali, Fedora and Arch (its self-check, on a virtual display). It is built on Ubuntu 22.04; a `v*` tag publishes them with stable names. Push the tag on its own.
- **Not done:** code signing (Windows warns about an unknown publisher), .deb, macOS.
