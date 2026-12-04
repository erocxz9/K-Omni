from fastapi.testclient import TestClient
from dashboard.app import app


def test_skills_library_list_and_create(tmp_path) -> None:
    client = TestClient(app)
    skills_dir = tmp_path / "skills"
    save_resp = client.post(
        "/api/skills",
        params={"skills_dir": str(skills_dir)},
        json={"slug": "custom-scanner", "title": "Custom Scanner", "content": "- Run deterministic test"},
    )
    assert save_resp.status_code == 200
    assert save_resp.json()["saved"] is True

    list_resp = client.get("/api/skills", params={"skills_dir": str(skills_dir)})
    assert list_resp.status_code == 200
    skills = list_resp.json()["skills"]
    assert len(skills) == 1
    assert skills[0]["slug"] == "custom-scanner"


def test_connectors_and_plugins_registry(tmp_path) -> None:
    client = TestClient(app)
    db_file = tmp_path / "ext.db"
    initial = client.get("/api/connectors", params={"db_path": str(db_file)}).json()["connectors"]
    ids = {c["id"] for c in initial}
    assert {"mcp-filesystem", "mcp-kali-shell", "mcp-git-ops", "mcp-desktop-ops", "conn-ollama"}.issubset(ids)

    add_resp = client.post(
        "/api/connectors",
        params={"db_path": str(db_file)},
        json={"id": "custom-gh", "name": "GitHub Connector", "kind": "connector", "endpoint": "https://github.com"},
    )
    assert add_resp.status_code == 200
    assert add_resp.json()["connector"]["id"] == "custom-gh"


def test_model_catalog_and_gateway_selection(tmp_path) -> None:
    client = TestClient(app)
    cfg_file = tmp_path / "litellm_config.yaml"
    sel_resp = client.post(
        "/api/models/select",
        params={"gateway_cfg": str(cfg_file)},
        json={"provider": "ollama", "model_id": "qwen3.5:4b", "api_base": "http://127.0.0.1:11434"},
    )
    assert sel_resp.status_code == 200
    assert sel_resp.json()["active_model"] == "ollama_chat/qwen3.5:4b"

    listed = client.get("/api/models", params={"gateway_cfg": str(cfg_file)}).json()
    assert listed["active_model"] == "ollama_chat/qwen3.5:4b"
