from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard.app import app
from learning.racd.distiller import distill_dpo_dataset
from learning.rlhf.dpo_trainer import prepare_remote_dpo_bundle
from learning.traces.collector import TraceCollector


def test_trace_distillation_and_remote_dpo_bundle(tmp_path) -> None:
    collector = TraceCollector(db_path=tmp_path / "traces.db")
    collector.record_trace("gobuster", "Build gobuster", "FROM kali\nRUN bad", success=False, error_log="exit 1")
    collector.record_trace("gobuster", "Build gobuster", "FROM kali\nRUN apt install -y gobuster", success=True)

    jsonl_path = tmp_path / "dpo.jsonl"
    count = distill_dpo_dataset(collector, output_jsonl=jsonl_path)
    assert count == 1

    manifest = prepare_remote_dpo_bundle(dataset_path=jsonl_path, bundle_dir=tmp_path / "bundle")
    assert manifest["num_pairs"] == 1
    assert manifest["target_runtime"] == "remote_gpu_only"


def test_dashboard_status_and_build_endpoints(tmp_path) -> None:
    client = TestClient(app)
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
