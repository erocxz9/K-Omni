"""OMNI-DIR-02: the provider/agent registry, read-only over the protected API."""
from dataclasses import asdict

from fastapi.testclient import TestClient

from agent import registry
from tests.test_agent_api import env  # noqa: F401  (fixture)


def test_registry_api_returns_the_registry_data(env):  # noqa: F811
    client, _, _ = env
    r = client.get("/api/agent/registry")
    assert r.status_code == 200
    expected = [asdict(e) for e in registry.load().values()]
    assert r.json() == {"entries": [{**e, "routes": [dict(rt, platforms=list(rt["platforms"])) for rt in e["routes"]]}
                                    for e in expected]}


def test_registry_route_status_and_capabilities_are_preserved(env):  # noqa: F811
    client, _, _ = env
    entries = {e["id"]: e for e in client.get("/api/agent/registry").json()["entries"]}
    openai = entries["openai"]["routes"][0]
    assert (openai["verification"], openai["tool_use"], openai["streaming"], openai["headless"]) == \
        ("unit_tested", True, False, True)
    assert openai["evidence"]
    codex = entries["codex"]["routes"][0]
    assert codex == {"access": "unknown", "adapter": "", "key_env": "", "base_url": "", "verification": "unverified",
                     "tool_use": None, "streaming": None, "headless": None, "platforms": [], "evidence": ""}
    assert entries["pi"]["routes"][0]["verification"] == "rejected"
    assert all(rt["verification"] != "verified" for e in entries.values() for rt in e["routes"])


def test_registry_api_carries_no_credential_values(env, monkeypatch):  # noqa: F811
    client, _, _ = env
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(var, f"secret-value-{var.lower()}")
    body = client.get("/api/agent/registry").text
    assert "secret-value-" not in body


def test_registry_api_is_protected_and_read_only(env):  # noqa: F811
    client, _, _ = env
    assert TestClient(client.app, base_url="http://127.0.0.1:8090").get("/api/agent/registry").status_code == 401
    paths = {p: set(m) for p, m in client.app.openapi()["paths"].items() if p.startswith("/api/agent/registry")}
    assert paths == {"/api/agent/registry": {"get"}}
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/api/agent/registry").status_code == 405
