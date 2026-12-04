import json
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard.app import app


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


def test_plan_approve_and_sse_stream_lifecycle(tmp_path) -> None:
    db_file = str(tmp_path / "tasks.db")
    client = TestClient(app)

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
    client = TestClient(app)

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
    client = TestClient(app)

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
