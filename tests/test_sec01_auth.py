"""SEC-01: the source-run backend serves only the token-protected agent API, and every API fails closed.

Negative tests: no route answers without a valid token, with the token unset, or for a non-loopback host.
Regression tests: the shipped agent API still works with the token.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.conftest import AUTH

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "sec01-test-token-0123456789"
LEGACY_ROUTES = {"/api/plan", "/api/approve/{task_id}", "/api/stream/{task_id}", "/api/skills", "/api/connectors",
                 "/api/models", "/api/models/select", "/", "/api/workspace", "/api/desktop", "/api/feedback",
                 "/api/distill", "/api/self-build", "/api/status", "/api/build"}


def _paths(app) -> set[str]:
    """Every API path, including routes from included routers (taken from the generated OpenAPI schema)."""
    return set(app.openapi()["paths"])


def _calls(app):
    """(method, concrete path) for every API route, with placeholder path parameters."""
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            if m.upper() in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                yield m.upper(), re.sub(r"\{[^}]+\}", "x", path)


def _source_app():
    from agent.app import create_app
    return create_app()


# ------------------------------------------------------------------ what the source-run backend serves
def test_source_backend_serves_only_the_agent_api(monkeypatch) -> None:
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    app = _source_app()
    paths = _paths(app)
    assert len(paths) >= 30 and all(p.startswith("/api/agent/") for p in paths), sorted(paths)
    assert not paths & LEGACY_ROUTES
    plain = TestClient(app, base_url="http://127.0.0.1:8090")
    for doc in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):   # unauthenticated by default in FastAPI
        assert plain.get(doc).status_code == 404, doc
    c = TestClient(app, base_url="http://127.0.0.1:8090", headers={"x-omni-token": TOKEN})
    for legacy in ("/api/skills", "/api/build", "/api/self-build", "/api/workspace", "/api/plan", "/"):
        assert c.post(legacy, json={}).status_code in (404, 405)
        assert c.get(legacy).status_code in (404, 405)


def test_launchers_start_the_agent_only_backend() -> None:
    start = (ROOT / "scripts" / "start.py").read_text(encoding="utf-8")
    assert "agent.app:app" in start and "dashboard.app" not in start
    for name in ("launch_gui.ps1", "launch_gui.sh", "omni-gui.desktop"):
        text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "dashboard.app" not in text and "omni_app.py" not in text, name


# ------------------------------------------------------------------ fail-closed authentication, every route
@pytest.mark.parametrize("header", [None, "", "wrong-token"])
def test_every_agent_route_refuses_missing_or_wrong_token(monkeypatch, header) -> None:
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    app = _source_app()
    c = TestClient(app, base_url="http://127.0.0.1:8090")
    headers = {} if header is None else {"x-omni-token": header}
    calls = list(_calls(app))
    assert len(calls) >= 35
    for method, path in calls:
        r = c.request(method, path, headers=headers, json={})
        assert r.status_code == 401, (method, path, r.status_code)


@pytest.mark.parametrize("unset", ["", None])
def test_every_agent_route_refuses_when_the_server_has_no_token(monkeypatch, unset) -> None:
    if unset is None:
        monkeypatch.delenv("OMNI_API_TOKEN", raising=False)
    else:
        monkeypatch.setenv("OMNI_API_TOKEN", unset)
    app = _source_app()
    c = TestClient(app, base_url="http://127.0.0.1:8090")
    for method, path in _calls(app):
        for headers in ({}, {"x-omni-token": ""}, {"x-omni-token": "anything"}):
            r = c.request(method, path, headers=headers, json={})
            assert r.status_code == 503, (method, path, headers, r.status_code)


def test_every_agent_route_refuses_foreign_hosts_even_with_the_token(monkeypatch) -> None:
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    app = _source_app()
    c = TestClient(app, base_url="http://evil.example:8090", headers={"x-omni-token": TOKEN})
    for method, path in _calls(app):
        assert c.request(method, path, json={}).status_code == 403, (method, path)


def test_legacy_dashboard_also_fails_closed_if_started_by_hand(monkeypatch) -> None:
    """dashboard.app is no longer launched, but if someone runs it, no route may answer without the token."""
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    pytest.importorskip("mcp", reason="legacy dashboard needs the legacy extra")
    from dashboard.app import app
    c = TestClient(app, base_url="http://127.0.0.1:8090")
    for method, path in _calls(app):
        assert c.request(method, path, json={}).status_code == 401, (method, path)
        assert c.request(method, path, json={}, headers={"x-omni-token": "wrong"}).status_code == 401, (method, path)
    assert c.get("/").status_code == 401
    monkeypatch.setenv("OMNI_API_TOKEN", "")
    for method, path in _calls(app):
        assert c.request(method, path, json={}, headers={"x-omni-token": ""}).status_code == 503, (method, path)


def test_legacy_skill_write_to_a_chosen_folder_is_refused_without_token(monkeypatch, tmp_path) -> None:
    """The exploit verified in the assessment: POST /api/skills?skills_dir=<any folder> without a token."""
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    pytest.importorskip("mcp", reason="legacy dashboard needs the legacy extra")
    from dashboard.app import app
    target = tmp_path / "chosen"
    c = TestClient(app, base_url="http://127.0.0.1:8090")
    r = c.post(f"/api/skills?skills_dir={target}", json={"slug": "probe", "title": "Probe", "content": "# x"})
    assert r.status_code == 401 and not target.exists()


# ------------------------------------------------------------------ legitimate use still works
def test_authenticated_agent_operations_still_work(monkeypatch, tmp_path) -> None:
    from agent import api as api_mod
    from agent.llm import ChatReply
    from agent.service import SessionManager
    from agent.store import Store

    class Fake:
        def __init__(self, **_):
            self.json_mode, self.num_ctx = False, 4096

        def chat(self, messages, tools):
            return ChatReply(content="done")

        def assistant_message(self, r):
            return {"role": "assistant", "content": r.content}

        def tool_result_message(self, n, o):
            return {"role": "tool", "content": o}

    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    monkeypatch.setattr(api_mod, "manager", SessionManager(client_factory=Fake, store=Store))
    proj = tmp_path / "proj"
    proj.mkdir()
    c = TestClient(_source_app(), base_url="http://127.0.0.1:8090", headers={**AUTH, "x-omni-token": TOKEN})  # + session
    assert c.get("/api/agent/health").status_code == 200
    assert c.put("/api/agent/settings", json={"model": "m:1", "workspace": str(proj), "mode": "ask"}).status_code == 200
    assert c.get("/api/agent/diagnostics").status_code == 200
    conv = c.post("/api/agent/conversations", json={"title": "t"}).json()
    assert c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "hi"}).status_code == 200
    s = c.post("/api/agent/sessions", json={"task": "say done"})
    assert s.status_code == 200
    assert c.get(f"/api/agent/sessions/{s.json()['id']}").status_code == 200
    assert c.get("/api/agent/audit/verify").json()["ok"] is True
