# First-run setup

> **State:** the setup wizard is built; the last section is a proposal. Checked against `main` at `2ff47c3` (24 December 2026). **Proposed** means not built. Requirement IDs: [AUDIT_2026-12-05.md](../history/AUDIT_2026-12-05.md).

## Current: first-run wizard (v0.6; native since D-055, `agent/qt_app/dialogs.py`)
- **When it shows:** on start, if `setup_done` is false and no model and folder are set yet (`GET /api/agent/setup` → `needed`). Users who already set a model and folder never see it.
- **Steps:**
  1. Welcome
  2. Your PC: OS, RAM, NVIDIA GPU and VRAM, free disk, Ollama status, and size advice from RAM/VRAM. No model names are hard-coded.
  3. Model: installed Ollama models, or "Open model settings" for other sources and downloads
  4. Privacy: what stays local; remote is off; what is always blocked
  5. Project folder: Browse in the desktop window, or type a path
- **Finish** saves the model, the folder and `setup_done`. A bad folder is refused with the reason and the wizard stays open.
- **Skip setup** saves only `setup_done`.
- Nothing is downloaded or sent from the wizard.
- **Not in this version:** detecting other runtimes (LM Studio and others) on the PC step, companion options (no companion yet), voice.

## Proposed wizard (OMNI-DESK-010)
1. **Welcome:** local-first, with remote providers optional.
2. **Hardware check:** OS, CPU, RAM, GPU/VRAM, free disk, installed runtimes (Ollama, LM Studio and others).
3. **Model:** discovered models, a recommendation for this hardware, and the download size before asking.
4. **Providers:** off by default; credentials through secure settings (env today, keychain pending N10).
5. **Privacy:** what stays local, what is sent when remote is enabled, and which features need the network.
6. **Workspace:** choose a folder and see what the agent may do.
7. **Companion:** on/off, appearance, notifications (off by default).
8. **Voice:** only if opted in (not planned before v1.0).
