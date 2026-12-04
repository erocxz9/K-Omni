# Security model

> Part of the OMNI documentation set (master requirements §16). **Current** sections describe code verified at commit `2f4946a` (v0.4.0); **Proposed** sections are not implemented. Requirement IDs refer to the traceability matrix in [AUDIT_2026-12-05.md](AUDIT_2026-12-05.md).

## Trust boundaries
- **Trusted:** the user (local), OMNI's code, and the policy in `agent/policy.py` and `agent/commands.py`.
- **Untrusted:** model output, repository files (including tests and READMEs), tool output, web or remote provider responses,
  MCP servers, other local processes and web pages in the user's browser.

## Current controls (verified, with tests)
| Control | Implementation | Tests |
|---|---|---|
| Workspace jail | `resolve_inside` resolves symlinks and `..`; drive root/home refused | `test_agent.py` (symlink test runs on Linux CI; skipped on Windows), `test_security.py` |
| No shell | argv parsing, `shell=False` | `test_agent.py` |
| Deny-list | shells, delete, network tools, package managers, `git push/reset/clean` | `test_agent.py`, `test_mcp_servers.py` |
| Approvals | read = allow; write and command = ask (Ask), allow (Auto), deny (Read-only); test runs ask once per task (Ask), deny (Read-only) | `test_agent.py`, `test_v05_foundations.py` |
| Audit log | append-only `audit` table (triggers), `/api/audit` | `test_v05_foundations.py` |
| Backups and undo | `.omni/backups/`, `undo_all` | `test_agent.py`, `test_agent_api.py` |
| Local API | loopback bind, per-launch token, Host/Origin checks | `test_desktop.py`, `test_agent_api.py` |
| Remote providers | opt-in, env-only keys, never returned | `test_v04.py`, `test_providers.py` |
| Model URLs | http(s) only | `test_security.py` |
| Remote hosts in code | allowed only in `agent/providers.py` | `test_security.py` |

## Threats and gaps
| Threat | Status | Planned mitigation |
|---|---|---|
| Malicious project tests | **Mitigated v0.5.0**: approval once per task in Ask mode, denied in Read-only; Auto mode runs them (user's choice) | No-network sandbox (D-033) |
| Prompt injection via repo files or tool output | Policy enforced in code; injection fixture test (v0.5.0) | Extend fixtures per new tool |
| Path traversal / symlink escape | Mitigated | Keep the tests |
| Local API abuse (CSRF, DNS rebinding) | Mitigated | — |
| Secret exposure in logs | Partial (keys never returned; `omni.log` not redacted) | Redacting logger and diagnostics export |
| Malicious dependencies | Scanned by hand for v0.3.4 (clean) | pip-audit, npm audit, bandit and gitleaks in CI |
| Compromised MCP server | Not wired | Explicit configuration, per-tool permissions, schemas |
| Update tampering | No updater | Checksums and signatures (v1.0) |
| Agent collusion or conflicts | Single agent | Verifier role and evidence rules (v0.8) |
| Resource exhaustion | One run at a time; caps | Wall-clock budgets (v0.5b) |

## Autonomy levels
| Level | Status |
|---|---|
| Read-only | ✅ |
| Ask-first | ✅ (tests approved once per task since v0.5.0) |
| Supervised task | ✅ as "Auto" with the deny-list |
| Automation profile | Future; needs audit log, budgets and an emergency stop |
