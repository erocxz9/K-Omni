import json
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard.app import app


def test_codex_dark_gui_renders_all_panels() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "OMNI Control Plane" in html
    assert "Generate Plan" in html
    assert "Approve &amp; Execute" in html
    assert "EventSource" in html
    assert "/api/workspace" in html
    assert "/api/feedback" in html
    assert "/api/self-build" in html


def test_workspace_inspector_endpoint(tmp_path) -> None:
    ws = tmp_path / "workspace"
    (ws / "scanner").mkdir(parents=True)
    (ws / "scanner" / "Dockerfile").write_text("FROM kalilinux/kali-rolling\n", encoding="utf-8")
    (ws / ".git").mkdir()
    (ws / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    client = TestClient(app)
    resp = client.get("/api/workspace", params={"workspace_dir": str(ws)})
    assert resp.status_code == 200
    assert resp.json() == {"files": ["scanner/Dockerfile"]}


def test_companion_pet_and_qwen_model_flexibility(monkeypatch) -> None:
    from learning.eval.benchmark import load_gateway_model
    client = TestClient(app)
    html = client.get("/").text
    assert 'id="companion-pet"' in html
    assert "qwen3.5:2b" in html
    assert "qwen3.5:9b" in html

    monkeypatch.setenv("OMNI_MODEL", "qwen3.5:4b")
    assert load_gateway_model("omni-planner")["model"] == "ollama_chat/qwen3.5:4b"
    assert load_gateway_model("omni-planner", model_override="qwen3.5:9b")["model"] == "ollama_chat/qwen3.5:9b"


def test_gui_feedback_and_self_build_endpoints(tmp_path) -> None:
    client = TestClient(app)
    dpo_file = tmp_path / "dpo.jsonl"

    fb = client.post(
        "/api/feedback",
        params={"dpo_jsonl": str(dpo_file)},
        json={"prompt": "Install nmap", "chosen": "RUN apt-get install -y nmap", "rejected": "RUN nmap"},
    )
    assert fb.status_code == 200
    assert fb.json()["total_pairs"] == 1

    mock_sb = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "summary": "Preview patch",
            "patches": [{"path": "README.md", "content": "# OMNI\n"}],
            "test_args": ["-q"],
        })))]
    )
    with patch("litellm.completion", return_value=mock_sb):
        sb = client.post(
            "/api/self-build",
            json={"goal": "Update README", "target_files": ["README.md"], "depth": "agentic", "approved": False},
        )
    assert sb.status_code == 200
    assert sb.json()["artifacts"]["status"] == "AWAITING_APPROVAL"
