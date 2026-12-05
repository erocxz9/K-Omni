"""SEC-02 (R-1): the UI proxies no longer lend the backend token to any loopback program.

Every API call needs, in addition to the per-launch backend token (which only the proxies hold):
  * a browser session cookie (HttpOnly, SameSite=Strict) obtained by redeeming the single-use launch code that only
    the launcher's own window receives, and
  * for state-changing methods, the X-OMNI-Request header (a cross-site page cannot send it without a CORS preflight,
    which OMNI never grants).
"""
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import session_auth

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "sec02-backend-token-0123456789"
PORT = 5555
BASE = f"http://127.0.0.1:{PORT}"
MUTATING = ("POST", "PUT", "DELETE", "PATCH")


def _calls(app):
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            if m.upper() in ("GET",) + MUTATING:
                yield m.upper(), re.sub(r"\{[^}]+\}", "x", path)


@pytest.fixture()
def fresh_sessions(monkeypatch):
    store = session_auth.SessionStore()
    monkeypatch.setattr(session_auth, "sessions", store)
    return store


@pytest.fixture()
def backend(monkeypatch, fresh_sessions):
    """The backend as the proxies reach it: loopback Host and the per-launch token, no session yet."""
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    from agent.app import create_app
    app = create_app()
    return app, TestClient(app, base_url="http://127.0.0.1:8090", headers={"x-omni-token": TOKEN})


@pytest.fixture()
def desktop(tmp_path, monkeypatch, fresh_sessions):
    """The packaged app's single server (static UI + proxy), exactly as omni.exe runs it."""
    import omni_desktop
    static = tmp_path / "out"
    static.mkdir()
    (static / "index.html").write_text("<html>omni</html>", encoding="utf-8")
    monkeypatch.setattr(omni_desktop, "ui_dir", lambda: static)
    monkeypatch.setenv("OMNI_API_TOKEN", "")
    app = omni_desktop.build_app(TOKEN, port=PORT)
    return TestClient(app, base_url=BASE)


def _start(client, code, **headers):
    """Proxy clients (the exe server) use /api/session/start; the bare backend serves it at /api/agent/..."""
    path = "/api/agent/session/start" if str(client.base_url).endswith(":8090") else "/api/session/start"
    return client.post(path, json={"code": code}, headers={"x-omni-request": "1", **headers})


def _browser_session(client, store) -> dict[str, str]:
    """What the app window does after the launcher opens /?launch=<code>."""
    r = _start(client, store.issue_launch_code(), **{"sec-fetch-site": "same-origin", "origin": BASE})
    assert r.status_code == 200, r.text
    return {"cookie": f"{session_auth.COOKIE}={r.cookies[session_auth.COOKIE]}"}


# ------------------------------------------------------------------ legitimate browser session
def test_launch_code_gives_an_httponly_strict_session_cookie(backend, fresh_sessions) -> None:
    _, c = backend
    r = _start(c, fresh_sessions.issue_launch_code())
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{session_auth.COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/api" in cookie
    assert "Max-Age" not in cookie and "Expires" not in cookie          # ends with the window
    assert TOKEN not in r.text and TOKEN not in cookie                  # the backend token is never handed out
    sid = r.cookies[session_auth.COOKIE]
    ok = {"cookie": f"{session_auth.COOKIE}={sid}"}
    assert c.get("/api/agent/health", headers=ok).status_code == 200
    assert c.put("/api/agent/settings", json={"mode": "ask"}, headers={**ok, "x-omni-request": "1"}).status_code == 200


def test_legitimate_desktop_flow_through_the_proxy(desktop, fresh_sessions) -> None:
    page = desktop.get(f"/?launch={fresh_sessions.issue_launch_code()}")   # the window loads the page (static)
    assert page.status_code == 200 and "omni" in page.text
    s = _browser_session(desktop, fresh_sessions)
    same = {"sec-fetch-site": "same-origin", **s}
    assert desktop.get("/api/settings", headers=same).status_code == 200
    r = desktop.put("/api/settings", json={"mode": "ask"}, headers={**same, "x-omni-request": "1", "origin": BASE})
    assert r.status_code == 200


# ------------------------------------------------------------------ no / missing / invalid / expired session
def test_every_backend_route_refuses_without_a_session(backend) -> None:
    app, c = backend
    calls = [(m, p) for m, p in _calls(app) if not p.endswith("/session/start")]
    assert len(calls) >= 35
    for m, p in calls:
        r = c.request(m, p, json={}, headers={"x-omni-request": "1"})
        assert r.status_code == 401, (m, p, r.status_code)


@pytest.mark.parametrize("sid", ["", "not-a-session", "x" * 43])
def test_invalid_session_is_refused(backend, sid) -> None:
    _, c = backend
    r = c.get("/api/agent/health", headers={"cookie": f"{session_auth.COOKIE}={sid}"})
    assert r.status_code == 401


def test_expired_sessions_are_refused(backend, fresh_sessions, monkeypatch) -> None:
    _, c = backend
    sid = _start(c, fresh_sessions.issue_launch_code()).cookies[session_auth.COOKIE]
    ok = {"cookie": f"{session_auth.COOKIE}={sid}"}
    assert c.get("/api/agent/health", headers=ok).status_code == 200
    now = time.time()
    monkeypatch.setattr(session_auth.time, "time", lambda: now + session_auth.IDLE_SECONDS + 1)
    assert c.get("/api/agent/health", headers=ok).status_code == 401           # idle timeout
    sid2 = _start(c, fresh_sessions.issue_launch_code()).cookies[session_auth.COOKIE]
    later = now + session_auth.IDLE_SECONDS + 1
    for step in range(1, 30):   # stay active, but pass the absolute lifetime
        t = later + step * (session_auth.IDLE_SECONDS - 60)
        monkeypatch.setattr(session_auth.time, "time", lambda t=t: t)
        code = c.get("/api/agent/health", headers={"cookie": f"{session_auth.COOKIE}={sid2}"}).status_code
        if t - later > session_auth.ABSOLUTE_SECONDS:
            assert code == 401
            break
        assert code == 200
    else:
        pytest.fail("absolute lifetime never reached")


def test_launch_codes_are_single_use_and_expire(backend, fresh_sessions, monkeypatch) -> None:
    _, c = backend
    assert _start(c, "guessed-code").status_code == 401
    assert _start(c, "").status_code in (401, 422)
    code = fresh_sessions.issue_launch_code()
    assert _start(c, code).status_code == 200
    assert _start(c, code).status_code == 401                                  # replay
    stale = fresh_sessions.issue_launch_code()
    now = time.time()
    monkeypatch.setattr(session_auth.time, "time", lambda: now + session_auth.CODE_SECONDS + 1)
    assert _start(c, stale).status_code == 401                                 # expired


def test_ending_the_session_and_restarting_invalidate_it(backend, fresh_sessions, monkeypatch) -> None:
    _, c = backend
    sid = _start(c, fresh_sessions.issue_launch_code()).cookies[session_auth.COOKIE]
    ok = {"cookie": f"{session_auth.COOKIE}={sid}"}
    r = c.post("/api/agent/session/end", headers={**ok, "x-omni-request": "1"})
    assert r.status_code == 200 and f"{session_auth.COOKIE}=" in r.headers.get("set-cookie", "")
    assert c.get("/api/agent/health", headers=ok).status_code == 401
    sid = _start(c, fresh_sessions.issue_launch_code()).cookies[session_auth.COOKIE]
    monkeypatch.setattr(session_auth, "sessions", session_auth.SessionStore())  # application restart
    assert c.get("/api/agent/health", headers={"cookie": f"{session_auth.COOKIE}={sid}"}).status_code == 401


def test_state_changes_need_the_request_header_even_with_a_session(backend, fresh_sessions) -> None:
    app, c = backend
    sid = _start(c, fresh_sessions.issue_launch_code()).cookies[session_auth.COOKIE]
    ok = {"cookie": f"{session_auth.COOKIE}={sid}"}
    for m, p in _calls(app):
        if m in MUTATING:
            assert c.request(m, p, json={}, headers=ok).status_code == 403, (m, p)


# ------------------------------------------------------------------ R-1: local programs through the proxy
LOCAL_PROGRAM_HEADERS = [
    {},                                                                                   # plain local process
    {"sec-fetch-site": "same-origin"},                                                    # forged fetch metadata
    {"origin": BASE, "referer": BASE + "/"},                                              # forged Origin/Referer
    {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors", "origin": BASE, "referer": BASE + "/",
     "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Edg/131",
     "x-omni-request": "1"},                                                              # full browser imitation
    {"x-omni-token": "guess", "sec-fetch-site": "same-origin", "x-omni-request": "1"},    # token guess
]


@pytest.mark.parametrize("headers", LOCAL_PROGRAM_HEADERS)
def test_local_program_gets_nothing_through_the_proxy(desktop, headers) -> None:
    for path in ("/api/health", "/api/settings", "/api/diagnostics", "/api/sessions", "/api/audit"):
        assert desktop.get(path, headers=headers).status_code == 401, (path, headers)
        assert desktop.get("/api/agent" + path[4:], headers=headers).status_code == 401, (path, headers)


@pytest.mark.parametrize("headers", LOCAL_PROGRAM_HEADERS)
def test_privileged_operations_through_the_proxy_are_refused_without_a_session(desktop, headers, tmp_path) -> None:
    from agent import settings as settings_store
    before = settings_store.load()
    proj = tmp_path / "victim"
    proj.mkdir()
    attempts = [
        ("PUT", "/api/settings", {"workspace": str(proj), "mode": "auto", "allow_remote": True}),   # settings
        ("POST", "/api/sessions", {"task": "delete everything"}),                                    # task execution
        ("POST", "/api/sessions/x/approval", {"answer": "always", "approval_id": "x"}),              # approvals
        ("POST", "/api/sessions/x/undo", {}),                                                        # file writes
        ("POST", "/api/models/pull", {"name": "x"}),                                                 # downloads
        ("POST", "/api/pick-folder", {}),
        ("POST", "/api/conversations", {"title": "x"}),
        ("POST", "/api/recovery/restore-backup", {}),                                                # file replace
    ]
    for m, p, body in attempts:
        r = desktop.request(m, p, json=body, headers=headers)
        assert r.status_code == 401, (m, p, headers, r.status_code)
    assert settings_store.load() == before


def test_cross_origin_browser_requests_are_refused_even_with_the_cookie(desktop, fresh_sessions) -> None:
    s = _browser_session(desktop, fresh_sessions)
    for headers in ({"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"},
                    {"origin": "http://evil.example"}, {"origin": f"http://127.0.0.1:{PORT + 1}"},
                    {"origin": "null"}):
        r = desktop.put("/api/settings", json={"mode": "auto"}, headers={**s, "x-omni-request": "1", **headers})
        assert r.status_code == 403, headers


def test_dns_rebinding_and_host_or_port_manipulation_are_refused(desktop, fresh_sessions) -> None:
    s = _browser_session(desktop, fresh_sessions)
    for host in ("evil.example", f"evil.example:{PORT}", f"127.0.0.1.evil.example:{PORT}", f"127.0.0.1:{PORT + 1}",
                 "127.0.0.1", f"localhost:{PORT + 7}", ""):
        r = desktop.get("/api/settings", headers={**s, "host": host, "sec-fetch-site": "same-origin"})
        assert r.status_code == 403, host
    assert desktop.get("/api/settings", headers={**s, "host": f"localhost:{PORT}"}).status_code == 200


def test_launch_code_cannot_be_redeemed_cross_site(desktop, fresh_sessions) -> None:
    code = fresh_sessions.issue_launch_code()
    assert _start(desktop, code, **{"sec-fetch-site": "cross-site"}).status_code == 403
    assert _start(desktop, code, origin="http://evil.example").status_code == 403
    assert desktop.post("/api/session/start", json={"code": code}).status_code == 403   # no X-OMNI-Request
    assert _start(desktop, code).status_code == 200      # not consumed by the refused attempts


# ------------------------------------------------------------------ launchers hand the code only to the window
def test_exe_opens_its_window_with_a_fresh_launch_code(fresh_sessions) -> None:
    import omni_desktop
    url = omni_desktop.launch_url(PORT)
    m = re.fullmatch(rf"http://127\.0\.0\.1:{PORT}/\?launch=([A-Za-z0-9_\-]{{32,}})", url)
    assert m and fresh_sessions.redeem(m.group(1))


def test_source_launcher_gives_the_code_to_the_backend_and_window_only() -> None:
    start = (ROOT / "scripts" / "start.py").read_text(encoding="utf-8")
    assert "OMNI_LAUNCH_CODE" in start and "?launch=" in start
    assert "OMNI_UI_PORT" in start
    route = (ROOT / "ui" / "app" / "api" / "[...path]" / "route.ts").read_text(encoding="utf-8")
    assert "OMNI_LAUNCH_CODE" not in route          # the UI server never sees the code
    assert "cookie" in route.lower() and "set-cookie" in route.lower() and "OMNI_UI_PORT" in route


def test_backend_reads_the_source_run_launch_code_from_its_environment(monkeypatch) -> None:
    monkeypatch.setenv("OMNI_LAUNCH_CODE", "source-run-code-0123456789abcdef0123")
    store = session_auth.SessionStore.from_environment()
    assert store.redeem("source-run-code-0123456789abcdef0123")
    assert not store.redeem("source-run-code-0123456789abcdef0123")
