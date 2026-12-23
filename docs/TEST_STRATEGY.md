# Test strategy

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- **pytest:** 138 passed, 1 skipped (2026-12-05), offline, with fakes for models and Docker. Runs in CI on Ubuntu and Windows.
- **Native window:** `tests/test_qt_app.py` drives real Qt widgets without a display against a real core over its real API; only the model is scripted. The packaged app is driven from outside by the test cases below.
- **Earlier web page:** `npm run build` (type check) in CI.
- **Benchmark:** a scripted fake model in CI (harness check). Real-model runs by hand (qwen3:4b, four runs recorded).
- **Packaging:** exe/tar.gz built and `--check` self-test in CI; the downloaded release is checked by hand.
- **In-app:** native-window check by hand for v0.4.0.
- **Security scans:** pip-audit, npm audit, bandit and a secret scan, run by hand for v0.3.4.

## The installed app: test cases for Windows, test cases for Linux
Each system has its own list, its own expectations and its own verdict: `tests/app/cases_windows.py` (W01, W02, …) and `tests/app/cases_linux.py` (L01, L02, …). **The results of one system are never a measure for the other**, and nothing compares them. A visible feature is finished on a system when that system's case passes there. Each case starts with fresh settings, a fresh project and a scripted model, does what a person would do for a reason of their own, and checks what that person would see as well as files, saved settings, saved history and processes.

**Like a person:** controls are found through the system's accessibility interface but used with the mouse and the keyboard: a click where the control is on the screen, text typed key by key, Enter to send, the X to close. A control that is covered, greyed out or outside the window does not react, and the case fails. Settings are changed in the window, not in a file, wherever the case is about them.

| File | Holds |
|---|---|
| `cases_windows.py`, `cases_linux.py` | The list of that system, and what is expected only there |
| `steps.py` | What people do with OMNI, step by step; a list picks from it. Not a test case by itself |
| `harness.py` | What a case can do and look at |
| `windows.py` + `windows.ps1`, `linux.py` | How a control is found, clicked and typed into on that system. No expectations in here |
| `xvfb.sh` | A virtual screen with a session bus and a window manager, for Linux |
| `model.py` | The scripted stand-in for Ollama |
| `run.py` | Runs the list, writes `results.json`, `report.md` and, for a failure, the window's picture and texts, logs, events and the model's requests |

**Windows** (`--hidden`: on a desktop of its own, so it neither takes the focus nor your mouse and keys; `--jobs 4`: four cases at a time, about a minute in all):
```powershell
.venv\Scripts\python.exe tests\app\run.py <path to omni.exe> --hidden --jobs 4 --out results-windows
```
**Linux**, on a virtual screen (needs `python3-gi gir1.2-atspi-2.0 at-spi2-core dbus-x11 xvfb xdotool xfwm4 imagemagick`; uses the system's `python3`):
```sh
sh tests/app/xvfb.sh /usr/bin/python3 tests/app/run.py <path to the AppImage> --out results-linux
```
`--only W03,W07` runs single cases; the others then count as *not run* and the end code is not 0.

Two Windows cases need more and are listed as *not run* without it: **W37** (the icon by the clock) needs the visible screen, `--desktop`, with nobody using the computer for a minute; **W40** (setup file, update, removal) changes the real account's list of apps, `--clean-machine`, only on a throw-away machine such as CI.

**Adding a case:** a `Case(...)` in the list of the system it is about. If only that system behaves so, write its function there; if people do the same on both, put the function into `steps.py` and give each list its own entry and its own expectations. Start from something a user wants, not from a control; prefer results over screen texts; wait for the new page before you check that something is gone; and see the case fail once on a build with the fault. Give new controls a name for accessibility: the cases and screen readers find them by it.

**Isolation:** settings, home and project folder of a run are temporary; the environment of the app is built from nothing. The run fails if the real user's OMNI settings changed. Results can contain local paths: do not commit them.

**If a test run itself dies on Windows,** repeat it with the environment variable `OMNI_CRASH_RECORDER=1`: `tests/crash_recorder.py` then leaves a file in `%TEMP%\omni-test-crashes` that names the module, the test and the thread.

## Required going forward
| Layer | Required |
|---|---|
| Unit | Each new module; every state transition and migration |
| Integration | API to service to store; workflow stages; router fallbacks when a provider is unavailable |
| Security regression | Injection fixtures; traversal and symlink; token/Host/Origin; deny-list; test-command approval; chat has no tools; companion has no privileged endpoints |
| Failure paths | Retries exhausted, cancel, restart mid-task (no replay), provider down, out of memory |
| UI | Build, plus component tests for new surfaces; in-app checklist per release |
| Packaging | CI self-check; clean-VM install/upgrade/uninstall checklist per release |
| Benchmark | Fake in CI; real-model quick set before each minor release (results in OMNI_SPEC §7); held-out set never used for tuning |
| Scans | pip-audit, npm audit, bandit (fail on high), gitleaks: add to CI |
