import json
from types import SimpleNamespace
from unittest.mock import patch
from core.orchestrator.graph import run_tool_pipeline
from evolution.registry.gate import DeploymentGate
from evolution.registry.store import ModelRegistryStore


def _mock_llm(payload: dict):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


def test_self_healing_build_retry_and_canary_logging(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "smellfartz6@gmail.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "smellfartz6@gmail.com")

    replies = iter([
        _mock_llm({"dockerfile": "FROM kalilinux/kali-rolling\nRUN broken_cmd", "test_cmd": "nmap -V"}),
        _mock_llm({"dockerfile": "FROM kalilinux/kali-rolling\nRUN apt-get update && apt-get install -y nmap", "test_cmd": "nmap -V"}),
    ])
    attempts = {"n": 0}

    def fake_build(context_dir, tag, test_cmd, prune_dangling=True):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("broken_cmd: not found")
        return {"success": True, "image_id": "sha256:ok", "test_output": "Nmap 7.95"}

    store = ModelRegistryStore(db_path=tmp_path / "reg.db")
    gate = DeploymentGate(store=store, gateway_config_path=tmp_path / "missing.yaml")
    gate.evaluate_candidate("v1", "qwen3.5:2b", {"tier1_schema": 1.0, "tier2_pass1": 0.9, "tier3_safety": 1.0})

    with (
        patch("litellm.completion", side_effect=lambda **_: next(replies)),
        patch("core.orchestrator.graph.build_and_verify_docker", side_effect=fake_build),
    ):
        res = run_tool_pipeline(
            tool_name="nmap-box",
            tool_spec="Install nmap on minimal Kali",
            workspace_dir=str(tmp_path / "ws"),
            checkpoint_db=str(tmp_path / "ckpt.db"),
            traces_db=str(tmp_path / "traces.db"),
            dpo_output=str(tmp_path / "dpo.jsonl"),
            gate=gate,
            canary_version="v1",
        )

    assert attempts["n"] == 2
    assert res["retries"] == 1
    assert res["build_success"] is True
    assert res["committed"] is True
    assert res["ci_file"].endswith(".github/workflows/omni-build.yml")
    assert len(list(store.db["canary_events"].rows)) == 1
