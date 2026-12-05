"""Desktop launcher (packaged builds): static UI + token-injecting same-origin proxy."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import omni_desktop
from tests.conftest import AUTH


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    static = tmp_path / "out"
    static.mkdir()
    (static / "index.html").write_text("<html>omni</html>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    monkeypatch.setattr(omni_desktop, "ui_dir", lambda: static)
    monkeypatch.setenv("OMNI_API_TOKEN", "")  # build_app sets it; restored after the test
    app = omni_desktop.build_app("tok123")
    return TestClient(app, base_url="http://127.0.0.1:5555")


def test_static_ui_served(client) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "omni" in r.text
    assert client.get("/some/route").status_code == 200  # falls back to index.html
    assert "no" != client.get("/../secret.txt").text


def test_proxy_adds_token(client) -> None:
    r = client.get("/api/settings", headers={"Sec-Fetch-Site": "same-origin", "cookie": AUTH["cookie"]})
    assert r.status_code == 200 and "model" in r.json()


def test_direct_agent_api_needs_token(client) -> None:
    assert client.get("/api/agent/settings").status_code == 401
    assert client.get("/api/agent/settings", headers={"X-OMNI-Token": "tok123", "cookie": AUTH["cookie"]}).status_code == 200


def test_cross_site_and_foreign_host_refused(client) -> None:
    assert client.get("/api/settings", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/settings", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/settings", headers={"Host": "evil.example"}).status_code == 403


def test_page_cannot_learn_token(client) -> None:
    r = client.get("/api/settings")
    assert "tok123" not in r.text and "tok123" not in client.get("/").text
