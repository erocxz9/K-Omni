# Packaging and distribution

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- `scripts/build_app.py` runs four steps:
  1. UI export (`OMNI_EXPORT=1 npm run build`),
  2. PyInstaller onedir build,
  3. `--check` self-test,
  4. zip (Windows) or tar.gz with a per-user `install.sh`, no sudo (Linux).
- **CI** (`.github/workflows/omni-ci.yml`) runs on every push:
  - tests (Ubuntu, Windows)
  - UI build
  - fake benchmark
  - packaging for both OSes
- **On a `v*` tag**, CI also publishes a GitHub Release with stable names: `omni-windows-x64.zip` and
  `omni-linux-x64.tar.gz`. Push the tag on its own; a tag pushed together with `main` did not trigger a run.
- **Runtime dependencies:**

  | Dependency | Notes |
  |---|---|
  | WebView2 (Windows) | Checked at start |
  | GTK 3, WebKit2GTK and `python3-gi` of the distribution (Linux) | Checked at start; without them OMNI opens in the browser and prints the hint |
  | Ollama or another model server | Checked in Settings |
  | NVIDIA driver | Optional, only for GPU detection |
- **Not done:**
  - code signing (Windows warns about an unknown publisher on first start)
  - AppImage/deb
  - clean-VM testing
  - macOS

## Proposed (OMNI-DESK-007/008)
- **Windows:** the per-user install exists (`Install OMNI.cmd`, D-053). A single-file installer with the WebView2
  bootstrapper would need a tool such as Inno Setup. Code signing depends on owner decision N11.
- **Linux:** an AppImage first, then .deb, with the tar.gz kept.
- **Every release:** a clean-VM checklist covering install, first run, a task, undo, upgrade and uninstall.
- **Release artefacts:** SHA-256 checksums published.
