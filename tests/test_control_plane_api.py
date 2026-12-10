import pytest

pytest.importorskip("litellm", reason="legacy module: install the legacy extra")
import json
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard.app import app
from learning.traces.collector import TraceCollector
from tests.conftest import AUTH


def _mock_plan_llm(**_):
    plan = {
        "steps": [
            {"step_num": 1, "title": "Generate Dockerfile", "command_hint": "FROM kalilinux/kali-rolling"},
            {"step_num": 2, "title": "Build Image", "command_hint": "docker build -t omni-va ."},
            {"step_num": 3, "title": "Run Verification", "command_hint": "python3 --version"},
        ]
    }
    raw = f"<think>planning steps</think>{json.dumps(plan)}"
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])


def test_dashboard_status_and_build_endpoints(tmp_path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    home = client.get("/")
    assert home.status_code == 200
    assert "OMNI" in home.text

    status = client.get(f"/api/status?registry_db={tmp_path}/r.db&traces_db={tmp_path}/t.db")
    assert status.status_code == 200
    assert "active_model" in status.json()

    fake_state = {"tool_name": "ffuf", "build_success": True, "retries": 0, "ci_file": ".github/workflows/omni-build.yml"}
    with patch("dashboard.app.run_tool_pipeline", return_value=fake_state):
        resp = client.post("/api/build", json={"tool_name": "ffuf", "tool_spec": "Install ffuf"})
    assert resp.status_code == 200
    assert resp.json()["build_success"] is True


def test_plan_approve_and_sse_stream_lifecycle(tmp_path) -> None:
    db_file = str(tmp_path / "tasks.db")
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)

    with (
        patch("litellm.completion", side_effect=_mock_plan_llm),
        patch("core.orchestrator.planner_api.run_tool_pipeline") as mock_exec,
    ):
        plan_resp = client.post(
            "/api/plan",
            params={"db_path": db_file},
            json={"tool_name": "mini-va", "tool_spec": "Build VA scanner"},
        )
        assert plan_resp.status_code == 200
        task = plan_resp.json()
        assert task["status"] == "AWAITING_APPROVAL"
        assert len(task["steps"]) == 3
        mock_exec.assert_not_called()

    fake_result = {
        "tool_name": "mini-va",
        "build_success": True,
        "retries": 0,
        "ci_file": ".github/workflows/omni-build.yml",
        "last_error": "",
    }
    with patch("core.orchestrator.planner_api.run_tool_pipeline", return_value=fake_result):
        app_resp = client.post(f"/api/approve/{task['task_id']}", params={"db_path": db_file})
        assert app_resp.status_code == 200

        with client.stream("GET", f"/api/stream/{task['task_id']}", params={"db_path": db_file}) as stream:
            body = "".join(stream.iter_text())

    assert "event: plan_ready" in body
    assert "event: done" in body
    assert '"build_success": true' in body


def test_plan_rejection_flow(tmp_path) -> None:
    db_file = str(tmp_path / "tasks_reject.db")
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)

    with patch("litellm.completion", side_effect=_mock_plan_llm):
        task = client.post(
            "/api/plan",
            params={"db_path": db_file},
            json={"tool_name": "reject-test", "tool_spec": "Test rejection"},
        ).json()

    rej_resp = client.post(
        f"/api/approve/{task['task_id']}",
        params={"db_path": db_file},
        json={"approved": False},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "REJECTED"


def test_model_override_and_approved_steps_forwarded_to_pipeline(tmp_path) -> None:
    db_file = str(tmp_path / "tasks_fwd.db")
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)

    with patch("litellm.completion", side_effect=_mock_plan_llm):
        plan_resp = client.post(
            "/api/plan",
            params={"db_path": db_file},
            json={"tool_name": "fwd-tool", "tool_spec": "Test forwarding", "model": "qwen3.5:4b"},
        )
    task = plan_resp.json()
    assert task["model"] == "qwen3.5:4b"

    captured: dict = {}

    def fake_pipeline(*args, **kwargs):
        captured["model"] = kwargs.get("model")
        captured["approved_steps"] = kwargs.get("approved_steps")
        on_ev = kwargs.get("on_event")
        if on_ev:
            on_ev("step", {"phase": 1, "node": "planner", "status": "RUNNING", "message": "[planner] ok"})
            on_ev("step", {"phase": 2, "node": "builder_verifier", "status": "RUNNING", "message": "[builder_verifier] ok"})
        return {
            "tool_name": "fwd-tool",
            "build_success": True,
            "retries": 0,
            "ci_file": ".github/workflows/omni-build.yml",
            "last_error": "",
        }

    with patch("core.orchestrator.planner_api.run_tool_pipeline", side_effect=fake_pipeline):
        client.post(f"/api/approve/{task['task_id']}", params={"db_path": db_file})
        with client.stream("GET", f"/api/stream/{task['task_id']}", params={"db_path": db_file}) as stream:
            body = "".join(stream.iter_text())

    assert captured["model"] == "qwen3.5:4b"
    assert len(captured["approved_steps"]) == 3
    assert "[planner] ok" in body
    assert "[builder_verifier] ok" in body


def test_codex_dark_gui_renders_all_panels() -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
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

    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    resp = client.get("/api/workspace", params={"workspace_dir": str(ws)})
    assert resp.status_code == 200
    assert resp.json() == {"files": ["scanner/Dockerfile"]}


def test_companion_pet_and_qwen_model_flexibility(monkeypatch) -> None:
    from learning.eval.benchmark import load_gateway_model
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    html = client.get("/").text
    assert 'id="companion-pet"' in html
    assert "qwen3.5:2b" in html
    assert "qwen3.5:9b" in html

    monkeypatch.setenv("OMNI_MODEL", "qwen3.5:4b")
    assert load_gateway_model("omni-planner")["model"] == "ollama_chat/qwen3.5:4b"
    assert load_gateway_model("omni-planner", model_override="qwen3.5:9b")["model"] == "ollama_chat/qwen3.5:9b"


def test_gui_feedback_and_self_build_endpoints(tmp_path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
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


def test_desktop_telemetry_endpoint_and_ui_card(tmp_path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    html = client.get("/").text
    assert 'id="desktop-telemetry"' in html
    assert "/api/desktop" in html
    assert "/api/distill" in html

    with patch("dashboard.app.list_listening_ports", return_value={"available": True, "tool": "ss", "output": "8090"}):
        resp = client.get("/api/desktop", params={"workspace_dir": str(tmp_path)})
    assert resp.status_code == 200
    data = resp.json()
    assert data["resources"]["cpu_count"] >= 1
    assert data["ports"]["output"] == "8090"
    assert "platform" in data["session"]


def test_distill_and_export_dpo_bundle_endpoint(tmp_path) -> None:
    traces_db = tmp_path / "traces.db"
    dpo_jsonl = tmp_path / "dpo.jsonl"
    bundle_dir = tmp_path / "bundle"

    collector = TraceCollector(db_path=traces_db)
    collector.record_trace("va-tool", "Build VA", "FROM kali\nRUN fail", success=False, error_log="err")
    collector.record_trace("va-tool", "Build VA", "FROM kali\nRUN ok", success=True)

    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    resp = client.post(
        "/api/distill",
        params={
            "traces_db": str(traces_db),
            "dpo_jsonl": str(dpo_jsonl),
            "bundle_dir": str(bundle_dir),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["pairs_distilled"] == 1
    assert body["manifest"]["num_pairs"] == 1
    assert (bundle_dir / "job_manifest.json").exists()


def test_skills_library_list_and_create(tmp_path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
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
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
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
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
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
