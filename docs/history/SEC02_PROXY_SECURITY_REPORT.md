# SEC-02 (R-1): UI proxy authorization report

> 2026-12-05.
>
> | | |
> |---|---|
> | **Branch** | `sec-02-proxy-session`, cut from the SEC-01 checkpoint `af5cb0d` (`sec-01-source-run-auth`) |
> | **State** | Uncommitted |
> | **Not touched** | `main`, merges, pushes, D-038, deny rules, policy, older modules |
>
> **Evidence labels**
> - **[V]** verified by running it
> - **[A]** assumption
> - **[Rec]** recommendation

## 1. Root cause and attack surface

### Root cause [V]

OMNI has two proxies that hold the per-launch backend token and add it to requests:

| Runtime | Proxy | Where the token is added |
|---|---|---|
| Packaged exe | `omni_desktop.py` `DesktopApp.__call__`: `/api/*` → `/api/agent/*` | `new_headers.append((b"x-omni-token", self.token))` |
| Source run | Next route `ui/app/api/[...path]/route.ts` `forward()` | `"X-OMNI-Token": process.env.OMNI_API_TOKEN` |

Both decided whether to add the token **only from request headers**:
- a loopback `Host`
- `Sec-Fetch-Site` absent or `same-origin`
- `Origin` absent or matching

Those checks stop web pages, but **any local program can omit or forge them**. The proxies therefore acted as a token holder that any loopback client could borrow. The backend could not tell the app's own window from any other program.

### Before (SEC-01 code, exe proxy, a local program with no credentials) [V]

| Request | Result |
|---|---|
| `GET /api/health` | 200 |
| `PUT /api/settings` (`mode=auto`, new `workspace`) | **200: settings changed** (Auto mode skips approvals for allowed actions) |
| `POST /api/conversations` | 200 |
| `GET /api/audit` | 200 |
| Forged `Sec-Fetch-Site: same-origin` | 200 |
| `Host: 127.0.0.1:9999` (wrong port) | 200 |

The same applied to every route behind the proxy:
- task start
- approvals: `answer=always`
- undo (file writes)
- model pull
- folder picker
- backup restore

### Attack surface

- every `/api/*` route of both proxies (all 35+ agent route-methods)
- direct `/api/agent/*` calls to the exe server (token required since SEC-01)
- the static UI (no secrets, unchanged)

---

## 2. Threat model

| Adversary | In scope? | Protection after SEC-02 |
|---|---|---|
| **Web page in any browser** (CSRF, cross-origin fetch, DNS rebinding) | Yes | `SameSite=Strict` cookie; `Origin` and `Sec-Fetch-Site` checks; Host **and port** check; `X-OMNI-Request` on writes (a cross-site page cannot send it without a CORS preflight, which OMNI never answers); backend token |
| **Another local program running as a different OS user** | Yes | Cannot read OMNI's process memory or environment, or the WebView2 profile (OS access control). Needs the session cookie, which it can't obtain without the single-use launch code. |
| **Unauthorized local application running as the same user, using only the network** (curl, scripts, other apps' HTTP clients: the R-1 case) | **Yes (the target of SEC-02)** | Needs the session cookie. It's HttpOnly, never sent to it, and only created by redeeming a single-use, 256-bit, 10-minute launch code delivered only in the window's URL. Forged headers don't help (verified). |
| **Malware already running as the same OS user, with code execution** (reads process memory or environment, injects into the browser or WebView2, reads profile files, controls the screen) | **No: out of scope by design** | It can read `OMNI_API_TOKEN` and `OMNI_LAUNCH_CODE` from process environments, read cookies from memory, or drive the UI directly. No same-user, HTTP-based design can stop this. OS isolation (a separate user, AppContainer or sandbox) is the only real boundary. See section 8. |

---

## 3. Authentication architecture

```
launcher ──(1) creates single-use launch code──► backend memory (exe: same process; source: OMNI_LAUNCH_CODE env)
   │
   └─(2) opens window at  http://127.0.0.1:<ui-port>/?launch=<code>   (code never printed or logged)
                 │
window JS ─(3) POST /api/session/start {code} + X-OMNI-Request ──► proxy ──► backend: code valid, unused, <10 min?
                 │                                                  (adds token)   → consume; create session id
                 ◄──────────── Set-Cookie: omni_session=<id>; HttpOnly; SameSite=Strict; Path=/api (no expiry)
                 │   page removes ?launch from the URL (history.replaceState)
window JS ─(4) any /api/* call: cookie sent automatically, + X-OMNI-Request ──► proxy ──► backend checks:
                                                     Host loopback → token → session cookie → X-OMNI-Request (writes)
```

### Backend checks

`agent/api.py:require_local_client` runs on every route, in this order:

| Order | Check | Refused with |
|---|---|---|
| 1 | Host is loopback | 403 |
| 2 | Server has a token | 503 |
| 3 | Token matches | 401 |
| 4 | Valid session (every route except `/session/start`) | 401 |
| 5 | `X-OMNI-Request: 1` present (non-GET methods) | 403 |

### Session lifecycle

Implemented in `agent/session_auth.py`:
- **In-memory only:** a restart ends every session.
- **Expiry:** 12 hours idle; 7 days absolute.
- **Explicit end:** `POST /api/session/end` ends the session and clears the cookie.
- **Launch codes:** single use, 10-minute expiry.
- **Storage:** only SHA-256 hashes of codes and session ids are kept; comparisons are constant-time.

### Proxies

- **Host and port:** both now require the Host to name the exact UI port:
  - exe: `DesktopApp(port=…)`
  - source: `OMNI_UI_PORT`
- **Forwarding:** they forward `Cookie` and `X-OMNI-Request`, and pass `Set-Cookie` back.
- **No authority of their own:** neither creates sessions or decides anything about them. The decision is in the backend.

### Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Keep header checks only (Origin, Referer, Sec-Fetch-*, User-Agent) | Forgeable by any local program (verified) |
| Give the backend token to the page | Readable by page scripts and any XSS, and it is the backend's master credential |
| Native IPC (pywebview `js_api` bridge) instead of HTTP for the exe | Considered. OS-level access control on IPC would also stop same-user *network-only* clients, but the source run (system browser) can't use it, and it doubles the API surface. The cookie session meets the R-1 goal for both runtimes. **[Rec]** later, for the exe: deliver the launch code through the `js_api` bridge instead of the URL (section 8, L-3). |

---

## 4. Changes made

| File | Change |
|---|---|
| `agent/session_auth.py` (**new**) | `SessionStore`: launch codes, sessions, idle and absolute expiry, end; `from_environment()` for the source run; cookie header helpers |
| `agent/api.py` | `require_local_client` adds the session check (401) and `X-OMNI-Request` on writes (403). New routes: `POST /session/start`, `POST /session/end`, `GET /session`. |
| `omni_desktop.py` | `refusal(headers, port)` checks the exact port. `DesktopApp(..., port)`. `build_app(token, port)`. New `launch_url(port)`, used for the window and the browser fallback. `--check` performs the handshake. The code is never printed. |
| `scripts/start.py` | Creates the launch code. Puts it **only** in the backend's environment (removed from the UI server's) and in the window URL. Sets `OMNI_UI_PORT` for the UI server. |
| `ui/app/api/[...path]/route.ts` | Port check. Forwards `Cookie` and `X-OMNI-Request`. Returns `Set-Cookie`. |
| `ui/lib/api.ts` | `ensureSession()` redeems `?launch=` once, before any call, and strips it from the URL. All requests send `X-OMNI-Request`. |
| `ui/app/page.tsx` | Clear "This window is not signed in to OMNI" screen when there is no session |
| `tests/test_sec02_session.py` (**new**, 26 tests) | Section 5 |
| `tests/conftest.py` | A fresh session store per test (like a restart) and a valid session in `AUTH` |
| `tests/test_agent_api.py`, `test_desktop.py`, `test_v05_foundations.py`, `test_sec01_auth.py` | Their clients now also send the session. No assertion was weakened. |

---

## 5. Test evidence

### Automated: `tests/test_sec02_session.py`, 26 passed [V]

**Before:** run against the SEC-01 commit `af5cb0d`, the file fails to collect, so all 26 fail. The behavioural "before" is the proxy probe in section 1.

| Required case | Test(s) | Result |
|---|---|---|
| Legitimate browser session | `test_launch_code_gives_an_httponly_strict_session_cookie`, `test_legitimate_desktop_flow_through_the_proxy` | Cookie is HttpOnly, SameSite=Strict, Path=/api, has no expiry, and doesn't contain the token; reads and writes succeed |
| No browser session / missing credential | `test_every_backend_route_refuses_without_a_session` | All ≥35 route-methods → 401 |
| Invalid session | `test_invalid_session_is_refused` ×3 | 401 |
| Expired session | `test_expired_sessions_are_refused` | Idle timeout and absolute lifetime → 401 |
| Launch code abuse | `test_launch_codes_are_single_use_and_expire` | Guessed, empty, replayed and expired codes are refused |
| Direct local-process request | `test_local_program_gets_nothing_through_the_proxy` ×5 | 401 on proxy and direct paths |
| Forged Origin and Referer; forged browser-like headers (UA, Sec-Fetch-*, X-OMNI-Request, token guess) | Same, parametrised over 5 header sets | 401 |
| File, Git, settings and task operations | `test_privileged_operations_through_the_proxy_are_refused_without_a_session` ×5 | PUT settings, start task, approval `always`, undo (file writes), model pull, folder picker, chat create and backup restore → 401; **settings unchanged** |
| Cross-origin browser request | `test_cross_origin_browser_requests_are_refused_even_with_the_cookie` | `cross-site`, `same-site`, foreign Origin, other port, `null` Origin → 403 |
| DNS rebinding and Host or port manipulation | `test_dns_rebinding_and_host_or_port_manipulation_are_refused` | `evil.example`, `127.0.0.1.evil.example`, wrong port, missing port, empty Host → 403; `localhost:<port>` → 200 |
| CSRF marker | `test_state_changes_need_the_request_header_even_with_a_session` | Every write route without `X-OMNI-Request` → 403 |
| Session invalidation and restart | `test_ending_the_session_and_restarting_invalidate_it` | After end → 401; after a new store (restart) → 401 |
| Code redemption protected | `test_launch_code_cannot_be_redeemed_cross_site` | Cross-site, foreign Origin or missing header → 403, and the code is not consumed |
| Launcher wiring | `test_exe_opens_its_window_with_a_fresh_launch_code`, `test_source_launcher_gives_the_code_to_the_backend_and_window_only`, `test_backend_reads_the_source_run_launch_code_from_its_environment` | The code goes only to the backend and the window URL; the UI server never sees it |

**Git `push` and `commit` operations:** the agent has no git-write API route. Git commands run only through approved task tool calls. Starting tasks and approving are both covered above.

### Full regression [V]

`pytest` with a real Python on PATH: **237 passed, 1 skipped**. That is 211 from SEC-01 plus 26 new; the skip is the Windows symlink test. `tsc --noEmit` is clean. The Next production build and the static export build both succeed.

---

## 6. Source-run results [V, live]

`scripts/start.py --no-window --port 3312 --backend-port 8192`. The browser-open step was replaced by a script that saves the launch URL, standing in for the window.

**Local program, no session** (curl):

| Request | Result |
|---|---|
| `/api/health` | 401 |
| Forged same-origin + Origin + Referer + UA | 401 |
| `PUT /api/settings` (auto mode) with forged headers and `X-OMNI-Request` | 401 |
| Start a task | 401 |
| Undo | 401 |
| Guessed code | 401 |
| Forged cookie | 401 |
| Wrong port | 403 |
| `evil.example` Host | 403 |
| Backend without token | 401 |

**Window** (browser pane opened the captured launch URL):
- the code was redeemed and removed from the address bar
- `document.cookie` doesn't show the session (HttpOnly)
- health, setup, diagnostics, settings, sessions and conversations: 200
- the first-run wizard appears
- after a reload: still 200
- `PUT /api/settings` without the header: 403
- replaying the used code from curl: 401

**Full task through the UI** with the scripted fake model (Ask mode):
- edit approved in the UI
- while the test-command approval was pending, a local program tried `approval answer=yes` and `answer=always` and `stop` on that task: **all 401**
- the test command was then approved in the UI; `calc.py` was fixed and the model's final answer was "Fixed add() and the tests pass"
- audit chain intact (6 rows)

**After `POST /api/session/end`:** health 401, and the page shows "This window is not signed in to OMNI".

---

## 7. Packaged-app results [V, live]

`scripts/build_app.py` rebuilt `dist/omni/omni.exe`. Its `--check` self-test (which now does the handshake) passed.

**Local program, no session:**

| Request | Result |
|---|---|
| health | 401 |
| Forged browser headers | 401 |
| PUT settings (auto) | 401 |
| Start task | 401 |
| `pick-folder` | 401 |
| Direct `/api/agent/health` | 401 |
| Wrong port | 403 |
| `evil.example` | 403 |

**Window:**
- redeeming cross-site → 403
- same-origin → 200, cookie stored as `#HttpOnly_` with path `/api`
- the same code again → 401
- health and diagnostics with the session → 200
- write without `X-OMNI-Request` → 403
- write with a foreign Origin → 403

**Restart** (exe killed and restarted on the same port):
- old cookie → 401
- old code → 401
- new code → 200
- new session → 200

**UI in a browser engine:** the exe's static UI opened via its launch URL:
- code stripped from the URL
- cookie hidden from scripts
- all API calls 200, chat create 200
- wizard shown

**Not verified:** the WebView2 native window itself. Screen control isn't available over Remote Control, so a Chromium tab of the same origin stood in for it.

---

## 8. Remaining limitations

| ID | Limitation | Severity | Note or recommendation |
|---|---|---|---|
| **L-1** | **Same-user malware** can read `OMNI_API_TOKEN` and `OMNI_LAUNCH_CODE` from process environments or memory, read session cookies from browser memory, or drive the UI. | Accepted (out of scope) | Needs OS isolation (a separate account, AppContainer or sandbox). Documented as a non-goal. |
| **L-2** | **Browser-fallback cookie scope:** cookies are host-scoped, not port-scoped. If OMNI runs in the **system browser** (no WebView2, or `--no-window`) and the user then browses **in that same browser** to another local web server on `127.0.0.1:<other port>`, that server receives the `omni_session` cookie and could replay it through OMNI's proxy. Cross-origin *scripts* on such a page are still blocked (Origin and Sec-Fetch checks, plus the preflight on `X-OMNI-Request`). | Low–Medium [A: needs a hostile local server the user browses to] | The exe's WebView2 window has its own profile and is not affected. **[Rec]** Bind the session to the proxy port (store the port with the session; refuse the cookie on another Host port), or prefer the window and warn when falling back to the browser. |
| **L-3** | **Launch code in the window URL:** with the system browser, the URL is passed on the browser's command line, which other same-user processes can see briefly. A process polling command lines could redeem the code first. The legitimate window would then show "not signed in", so the attack is noticeable but not prevented. | Low (same user, needs a race) | **[Rec]** Exe: hand the code to the page through pywebview's `js_api` bridge instead of the URL. Source run: write it to a per-user, ACL-protected file the page fetches once. |
| L-4 | Sessions last up to 12 h idle or 7 d absolute. There's no visible "sign out" in the UI (only the API). | Low | A UI button can come later; closing OMNI ends sessions. |
| L-5 | The static UI files and `/?launch=` page are served without a session. | Info | They contain no secrets or data; all data is behind `/api`. |
| L-6 | No automated browser end-to-end test (live checks were scripted probes and manual clicks). | Open | Same gap as R-7 in SEC-01. |
| L-7 | The WebView2 native window was not driven. | Open | Manual check on the desktop before release. |

**Unchanged and still open (not SEC-02 scope):**
- R-2/R-3: older modules and `omni_app.py` present, contained
- R-4: optional dependencies
- R-5/S-4: approval pre-image binding, required before D-038
- R-6: unkeyed audit chain
- R-8: README

---

## 9. For review before D-038

1. Accept the SEC-02 diff (11 modified, 2 new files plus this report) for commit on `sec-02-proxy-session`.
2. L-2 and L-3 hardening (port-bound session; code delivery outside the URL): do now as SEC-02b, or defer.
3. Then D-038 safeguards (approval pre-image binding and the workspace write lease) on a new branch.
