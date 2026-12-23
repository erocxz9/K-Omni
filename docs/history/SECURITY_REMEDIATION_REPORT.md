# SEC-01: Source-run security remediation report

> 2026-12-05.
>
> | | |
> |---|---|
> | **Branch** | `sec-01-source-run-auth`, cut from `v0.6-first-run-wizard` @ `f9a8018`. `main` was not touched. |
> | **State** | Uncommitted (by instruction). Nothing pushed, merged or deleted. |
>
> **Evidence labels**
> - **[V]** verified by running it
> - **[A]** assumption
> - **[Rec]** recommendation
>
> Unit and API tests are reported separately from live runtime checks. Passing unit tests are not treated as end-to-end security validation.

## 1. Root cause [V]

`scripts/start.py`, the documented way to run OMNI from source, started `uvicorn dashboard.app:app` as the backend. `dashboard.app` is the older "control plane". It mounted the shipped agent router **plus 15 older routes**, protected only by a loopback Host check (with a `testserver` exemption) and **no token**.

Three design faults combined:

1. **Wrong app launched.** The source run served the older app instead of an agent-only app. The packaged exe was already agent-only.
2. **Fail-open token check.** `agent/api.py:require_local_client` skipped the token check when `OMNI_API_TOKEN` was unset. `scripts/launch_gui.ps1/.sh` and `omni_app.py` started `dashboard.app` **without setting a token**. So in those launch modes the **whole agent API** (start tasks, answer approvals, change settings, undo) was also open to any local program.
3. **Documentation routes.** FastAPI's default `/docs`, `/redoc` and `/openapi.json` were served without a token on `dashboard.app`.

## 2. Affected endpoints and execution pathways

### 2.1 Routes served by the source-run backend before the fix [V]

Measured on `dashboard.app` with the server token set and the request **without** a token:

| Route | Method | Pathway | Before (no token) |
|---|---|---|---|
| `/` | GET | Older inline HTML UI | 200 |
| `/api/workspace?workspace_dir=` | GET | **Directory listing of a caller-chosen folder** | 200 |
| `/api/desktop?workspace_dir=` | GET | System resources, listening ports | 200 |
| `/api/status?registry_db=&traces_db=` | GET | Opens SQLite files at caller-chosen paths | 200 |
| `/api/models` | GET | Lists models | 200 |
| `/api/connectors?db_path=` | GET / POST | Connector store at a caller-chosen DB path (**file write**) | 200 / 422 |
| `/api/skills?skills_dir=` | GET / POST | **File write to a caller-chosen folder.** Exploit confirmed: a file was created | 200 / 200 |
| `/api/models/select` | POST | Writes LiteLLM gateway config; sets `os.environ` | 422 (body), reachable |
| `/api/feedback` | POST | Appends to DPO JSONL (caller-chosen path) | 422 (body), reachable |
| `/api/distill` | POST | Trace → DPO dataset; writes a training bundle with an executable script | not called (side effects) |
| `/api/build` | POST | **AI execution:** LLM plan → writes Dockerfile and files → Docker build (if `OMNI_ENABLE_DOCKER=1`) → **git init and commit** | not called |
| `/api/self-build` | POST | **AI execution:** LLM patches to **repository files**, applied when the request body says `approved: true` (self-approval) → runs pytest | not called |
| `/api/plan` | POST | LLM planner; stores the plan | not called |
| `/api/approve/{task_id}` | POST | Approves an older plan and starts it | not called |
| `/api/stream/{task_id}` | GET | Event stream | not called |
| `/docs`, `/redoc`, `/openapi.json` | GET | API description | 200 |
| `/api/agent/*` (35 route-methods) | all | Shipped agent API | 401 with the token set; **200 with no token set** (launch_gui / omni_app modes) |

Routes marked "not called" are reachable and accept requests. I didn't call them because they would trigger LLM, git or Docker side effects. They were reviewed in code: `dashboard/app.py:363-400`, `core/orchestrator/*`, `mcp_servers/*`.

**Browser-originated attacks:**
- A cross-site "simple" POST (`text/plain` body) got 422.
- DNS rebinding was blocked by the Host check.

So the exposure was **to local programs**, not to web pages [V].

### 2.2 Execution pathways reviewed (all in the older tree) [V by code review]

| Pathway | What it does | Approval | Audit / journal | Cancel | Workspace isolation | Exposed after SEC-01? |
|---|---|---|---|---|---|---|
| `core/orchestrator/graph.py` (`/api/build`) | LLM → files → Docker → git commit | none | none | none | `resolve_inside` on writes | **No** (route not served) |
| `core/orchestrator/self_builder.py` (`/api/self-build`) | LLM patches to repo files, then pytest | client-supplied flag | none | none | `_safe_target` under the repo | **No** |
| `mcp_servers/kali_shell.run_kali_command` | Runs a command (`shell=False`, agent deny rules) | none | none | timeout only | jailed cwd | **No.** Not served, no `__main__`, only imported by `graph.py` |
| `mcp_servers/kali_shell.build_and_verify_docker` | Docker build, then `/bin/sh -c <test_cmd>` (network off) | none | none | none | context jailed; uses the **host Docker daemon** | **No** (and still needs `OMNI_ENABLE_DOCKER=1`) |
| `mcp_servers/git_ops.commit_tool_changes` | `git init`, checkout, add, commit in a given folder | none | none | none | none | **No** |
| `mcp_servers/desktop_ops.run_desktop_action` | Opens a URL; "approval token" = any task id | weak | none | — | — | **No** |
| `mcp_servers/filesystem` | Jailed read/write | none | none | — | jail | **No** |
| `learning/rlhf/dpo_trainer` (`/api/distill`) | Writes a training script bundle (never runs it) | none | none | — | caller path | **No** |

None of these pathways is integrated or exposed. Per instruction, none was changed or deleted. Their retirement or port follows D-037 (approved: selective integration).

## 3. Changes made

| File | Change |
|---|---|
| `agent/app.py` (**new**) | `create_app()` / `app`: a FastAPI app with **only** `agent.api.router`; `/docs`, `/redoc` and `/openapi.json` disabled. The single backend definition for source runs **and** the exe. |
| `agent/api.py:27-48` | New `check_local_request()`, shared by every HTTP surface. **Fail-closed:** non-loopback Host → 403; server without `OMNI_API_TOKEN` → **503 for every request**; missing or wrong token → 401. Bytes-safe `hmac.compare_digest`. `require_local_client` uses it. |
| `omni_desktop.py:127-131` | `agent_api()` now returns `agent.app.create_app()`, so the exe and source run share one app. Behaviour unchanged; the exe already set a token and disabled docs. |
| `scripts/start.py:38-44` | Backend is now `uvicorn agent.app:app` (was `dashboard.app:app`). |
| `scripts/launch_gui.ps1`, `scripts/launch_gui.sh` | Previously started `dashboard.app` on 8090 **without a token** and opened a browser. Now they delegate to `scripts/start.py`, which sets the per-launch token and serves only the agent API. |
| `scripts/omni-gui.desktop` | The Linux source fallback ran `omni_app.py` (older dashboard, no token). It now runs `scripts/start.py`. |
| `dashboard/app.py:20-36` | **Not deleted.** It is no longer launched by anything. The old loopback-only middleware (with its `testserver` exemption) is replaced by the same fail-closed `check_local_request` on **every** route, including `/` and docs. Docs are disabled. Effect: if started by hand (for example `python omni_app.py`), every route returns 503 without a server token and 401 without the right header. |
| `tests/test_sec01_auth.py` (**new**, 11 tests) | Negative and regression tests (section 5). |
| `tests/conftest.py` | Sets a test `OMNI_API_TOKEN` for every test and exports `AUTH`. Tests that need another value set their own. |
| `tests/test_v04.py`, `test_v05c_reliability.py`, `test_v06_chat.py`, `test_v06_ask_task.py`, `test_control_plane_api.py` | Their API clients now send the token (`headers=AUTH`, loopback base URL). Without it they correctly get 503. No assertion was weakened. |
| `tests/test_packaging_launchers.py:70-72` | Asserted the old, insecure launcher contract (`127.0.0.1:8090` in `launch_gui.*`). Now asserts that the launchers use `scripts/start.py` and not `dashboard.app`. |

**Untouched:**
- deny rules
- policy
- the tools jail
- approval binding
- the UI proxy (`ui/app/api/[...path]/route.ts`)
- the desktop proxy logic
- all older modules other than the `dashboard/app.py` middleware

The exe rebuild and the Next build regenerated the git-ignored `dist/`, `build/`, `ui/out` and `ui/.next`.

## 4. Before and after behaviour [V]

| Check | Before | After (tests) | After (live source run, `scripts/start.py`) | After (rebuilt exe) |
|---|---|---|---|---|
| Older routes on the backend (all 15 paths) | 7×200, 4×422 reachable, plus side-effect routes | not served (`test_source_backend_serves_only_the_agent_api`) | **all 404** (17 route-methods probed) | **404** (`/api/skills`, `/api/build`, `/api/self-build`, `/api/workspace`) |
| `/docs`, `/openapi.json`, `/redoc` | 200 | 404 | 404 | `/docs` and `/openapi.json` 404; `/redoc` 200 is the UI's static 404 page (no API content, verified) |
| Agent API, no token | 401 (token set) / **200 (token unset)** | 401 for all 35 route-methods | 401 | 401 |
| Agent API, wrong token | 401 / **200 (unset)** | 401 for all | 401 | 401 |
| Agent API, empty token header | 401 / **200** | 401 for all | — | — |
| Server started without a token | **serves everything** | **503 for every route**, with any header | n/a (launcher always sets one) | n/a |
| Foreign Host header, with a valid token | 403 | 403 for all | 403 | 403 |
| Older dashboard started by hand | open (loopback only) | 401 without token, 503 without server token, every route | — | `omni_app.py` with no token: `/`, `/api/skills`, `/api/agent/health` all 503 |
| `POST /api/skills?skills_dir=<folder>` (the exploit) | **200, file created** | 401, folder not created | 404 | 404 |
| UI proxy, same-origin page request | 200 | — | 200 | 200 |
| UI proxy, cross-site or foreign Origin | 403 | — | 403 | 403 |

## 5. Authentication and authorization test results [V]

`tests/test_sec01_auth.py`: **11 passed**. Written first; all 11 failed before the fix.

| Test | Proves |
|---|---|
| `test_source_backend_serves_only_the_agent_api` | Source app paths are all `/api/agent/*` (≥30); none of the 15 older paths; docs 404; older paths 404/405 even **with** a valid token |
| `test_launchers_start_the_agent_only_backend` | `start.py` uses `agent.app:app`; no launcher references `dashboard.app` or `omni_app.py` |
| `test_every_agent_route_refuses_missing_or_wrong_token` ×3 | Every agent route-method (≥35, enumerated from the schema) → 401 with no header, an empty header, or a wrong token |
| `test_every_agent_route_refuses_when_the_server_has_no_token` ×2 | Token env unset **or** empty → every route → 503, whatever header is sent |
| `test_every_agent_route_refuses_foreign_hosts_even_with_the_token` | Every route → 403 for a non-loopback Host |
| `test_legacy_dashboard_also_fails_closed_if_started_by_hand` | Every older dashboard route → 401 (no or wrong token) and 503 (no server token) |
| `test_legacy_skill_write_to_a_chosen_folder_is_refused_without_token` | The confirmed exploit now returns 401 and the folder isn't created |
| `test_authenticated_agent_operations_still_work` | With the token: health, settings, diagnostics, chat create and send, task start and read, audit verify all succeed |

**Against the vulnerable baseline** (pre-commit review): the committed code at `f9a8018` was exported to a scratch folder, and the new tests plus conftest were copied in.

1. **Baseline as committed:** **11 of 11 failed**.
2. **Baseline plus only the new `agent/app.py` wrapper** (old fail-open check, old dashboard, old launchers), to separate behaviour from the missing module: **5 failed on the vulnerable behaviour**:
   - `test_every_agent_route_refuses_when_the_server_has_no_token` ×2: `GET /api/agent/health` returned **200** with no server token
   - `test_legacy_dashboard_also_fails_closed_if_started_by_hand`: `POST /api/plan` returned 422, not 401
   - `test_legacy_skill_write_to_a_chosen_folder_is_refused_without_token`: **200**
   - `test_launchers_start_the_agent_only_backend`

   The other **6 passed**. They are guard and regression tests for properties that already held when a token was set: 401 for a missing or wrong token, 403 for a foreign host, an agent-only route list once the wrapper exists, and authenticated operations. They are not vulnerability detectors, and are labelled as such here.

**Full suite:** 211 passed, 1 skipped. Re-run immediately before commit: **211 passed, 1 skipped**. That is the previous 200 plus 11 new; the skip is the Windows symlink test. Run with a real Python on PATH.

## 6. Source-run regression results [V, live]

`scripts/start.py --no-window --port 3311 --backend-port 8191`, with a fresh config and the browser-open step replaced by a no-op command:

- Backend and UI started; "OMNI is running".
- Probes: see section 4. Raw output was kept in the session scratchpad (`sec01_live.txt`).
- In the browser pane, through the UI proxy:
  - first-run wizard shown
  - `health`, `setup`, `diagnostics`, `settings`, `sessions` and `conversations` all 200
  - creating a chat: 200
- **Full task** against a scripted OpenAI-compatible fake model ("LM Studio" source), Ask mode:
  - the edit approval was shown and approved in the UI
  - the test command approval was shown and approved
  - the task finished `done`, `calc.py` changed, the tests ran
  - audit chain verified (6 rows, intact)
  - a later approval with a wrong id → 400

## 7. Packaged-app regression results [V, live]

- Rebuilt `dist/omni/omni.exe` from this branch with `scripts/build_app.py`; the build's `--check` self-test passed.
- Probes on port 8777: see section 4.
- UI served; page-path API calls (`/api/health`, `/api/diagnostics`) return 200.
- **Not done on the exe in this pass:** a full approval task. The exe still uses the same app and router as the source run, and was task-tested on 2026-12-05 before this change. The native window was not driven (no screen control over Remote Control).

## 8. Remaining risks and deferred work

| ID | Risk | Status | Proposed |
|---|---|---|---|
| **R-1 (UNRESOLVED by SEC-01)** | **The UI proxies hold the token for any local program.** In both the source run (Next route at `ui/app/api/[...path]/route.ts`) and the exe (`omni_desktop.py` `DesktopApp`), a loopback request **without** browser headers (`Sec-Fetch-Site`, `Origin`) is forwarded with the token. Verified: `curl http://127.0.0.1:<ui>/api/health` → 200 in both. The proxies stop web pages (cross-site and foreign Origin → 403) but not local programs running as the same user. This existed before SEC-01 and is unchanged. | Open | **SEC-02 candidate:** bind the UI to a per-launch secret the page receives at load (for example an HttpOnly SameSite=Strict cookie set on the first navigation by the window that launched it), and require it on proxied calls. Same-user local programs remain a limited threat on a desktop OS [A]. |
| R-2 | Older execution pathways (`kali_shell`, `graph.py`, `self_builder.py`, `git_ops`, `desktop_ops`) still exist in the repository, importable but not served. | Contained | D-037 (approved): port formats and rules only; retire the rest with owner approval. **No bulk deletion done.** |
| R-3 | `omni_app.py` still starts the older dashboard. It is now useless (503 on every route) but present. | Contained | Retire under D-037. |
| R-4 | Older-only dependencies (`langgraph`, `litellm`, `mcp`) remain required in `pyproject.toml`. | Deferred | Approved in principle. A separate change, because it alters `uv.lock` and needs dependency and regression validation. |
| R-5 | Approval binding has no file pre-image (S-4); needed before D-038 concurrency. | Open | SEC/D-038 work. Concurrency stays off until it passes. |
| R-6 | Unkeyed audit hash chain (S-6). | Accepted for now | v1.0. |
| R-7 | No automated end-to-end UI test; the live checks above were manual or scripted probes. | Open | Add a scripted browser end-to-end test against the source backend with the fake model. |
| R-8 | `README.md` and docs mentioning `dashboard.app` or `launch_gui` behaviour were not updated (constraint: no unrelated edits). | Deferred | Docs pass after review. |

## 9. Decisions for review before SEC-02

1. Accept the SEC-01 diff (14 modified, 3 new files, listed above) for commit on `sec-01-source-run-auth`.
2. Priority of **R-1** (proxy as a token holder for local programs) as SEC-02, versus D-038 safeguards (R-5) first.
3. Whether the next step may make the older dependencies optional (R-4: changes `uv.lock`).
4. Integration order: `sec-01` builds on the unmerged wizard commit. Merging it means wizard then SEC-01 into `main`, after your approval.
