# Test strategy

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](history/AUDIT_2026-12-05.md).

## Current
- **pytest:** 138 passed, 1 skipped (2026-12-05), offline, with fakes for models and Docker. Runs in CI on Ubuntu and Windows.
- **Native window:** `tests/test_qt_app.py` drives real Qt widgets without a display against a real core over its real API; only the model is scripted. The packaged app is also driven from outside through UI Automation (Windows) and AT-SPI (Linux) before a release.
- **Earlier web page:** `npm run build` (type check) in CI.
- **Benchmark:** a scripted fake model in CI (harness check). Real-model runs by hand (qwen3:4b, four runs recorded).
- **Packaging:** exe/tar.gz built and `--check` self-test in CI; the downloaded release is checked by hand.
- **In-app:** native-window check by hand for v0.4.0.
- **Security scans:** pip-audit, npm audit, bandit and a secret scan, run by hand for v0.3.4.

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
