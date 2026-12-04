from unittest.mock import patch
from fastapi.testclient import TestClient
from dashboard.app import app
from learning.traces.collector import TraceCollector


def test_desktop_telemetry_endpoint_and_ui_card(tmp_path) -> None:
    client = TestClient(app)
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

    client = TestClient(app)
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
