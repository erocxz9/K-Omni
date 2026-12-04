# First-run setup

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Current
- On first launch, if no model or folder is set, Settings opens automatically. The empty screen shows a checklist: Ollama running, model chosen, folder set.
- **Ollama:** connection status, installed models, and "Pull" (download only on click; progress shown).
- **Provider:** model source picker. Remote providers are locked until "Allow remote models" is on, and Settings shows whether the key variable is set.
- **Hardware:** GPU name and VRAM (NVIDIA), with a recommended context for the chosen model.

## Proposed wizard (OMNI-DESK-010)
1. **Welcome:** local-first, with remote providers optional.
2. **Hardware check:** OS, CPU, RAM, GPU/VRAM, free disk, installed runtimes (Ollama, LM Studio and others).
3. **Model:** discovered models, a recommendation for this hardware, and the download size before asking.
4. **Providers:** off by default; credentials through secure settings (env today, keychain pending N10).
5. **Privacy:** what stays local, what is sent when remote is enabled, and which features need the network.
6. **Workspace:** choose a folder and see what the agent may do.
7. **Companion:** on/off, appearance, notifications (off by default).
8. **Voice:** only if opted in (not planned before v1.0).
