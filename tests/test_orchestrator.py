import pytest

pytest.importorskip("langgraph", reason="legacy module: install the legacy extra")
import json
from types import SimpleNamespace
from unittest.mock import patch
from core.orchestrator.graph import run_tool_pipeline
from core.orchestrator.self_builder import SelfBuilder, load_skills, orchestrate_task
from evolution.registry.gate import DeploymentGate
from evolution.registry.store import ModelRegistryStore


def _mock_llm(payload: dict):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


def _mock_patch_llm(patches: list[dict], summary: str = "Apply fix"):
    payload = {"summary": summary, "patches": patches, "test_args": ["-q"]}
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


def test_self_healing_build_retry_and_canary_logging(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "omni@local")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "omni@local")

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
    assert res["ci_file"].replace("\\", "/").endswith(".github/workflows/omni-build.yml")
    assert len(list(store.db["canary_events"].rows)) == 1


def test_self_builder_approval_gate_and_rollback_on_test_failure(tmp_path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "test_app.py").write_text("from app import VALUE\ndef test_v(): assert VALUE == 2\n", encoding="utf-8")

    sb = SelfBuilder(repo_root=tmp_path)

    # 1. Unapproved call returns AWAITING_APPROVAL without modifying files
    with patch("litellm.completion", return_value=_mock_patch_llm([{"path": "app.py", "content": "VALUE = 2\n"}])):
        pending = sb.apply_and_verify("Set VALUE=2", ["app.py"], approved=False)
    assert pending["status"] == "AWAITING_APPROVAL"
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    # 2. Approved call where pytest keeps failing rolls back to original file content
    with patch("litellm.completion", return_value=_mock_patch_llm([{"path": "app.py", "content": "VALUE = 99\n"}])):
        rolled = sb.apply_and_verify("Set VALUE=2", ["app.py"], approved=True, max_retries=1)
    assert rolled["status"] == "ROLLED_BACK"
    assert rolled["verified"] is False
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    # 3. Approved call where pytest succeeds commits verified patch
    with patch("litellm.completion", return_value=_mock_patch_llm([{"path": "app.py", "content": "VALUE = 2\n"}])):
        ok = sb.apply_and_verify("Set VALUE=2", ["app.py"], approved=True, max_retries=1)
    assert ok["status"] == "COMPLETED"
    assert ok["verified"] is True
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "VALUE = 2\n"


def test_skills_loader_and_orchestration_depths(tmp_path) -> None:
    assert len(load_skills()) >= 1
    (tmp_path / "mod.py").write_text("X = 10\n", encoding="utf-8")
    (tmp_path / "test_mod.py").write_text("from mod import X\ndef test_x(): assert X == 10\n", encoding="utf-8")

    with patch("litellm.completion", return_value=_mock_patch_llm([{"path": "mod.py", "content": "X = 10\n"}])):
        sub = orchestrate_task("Verify mod", ["mod.py"], depth="subagentic", approved=True, repo_root=tmp_path)
        deep = orchestrate_task(
            "Verify mod deep",
            ["mod.py"],
            depth="deep",
            approved=True,
            repo_root=tmp_path,
            checkpoint_db=tmp_path / "ckpt.db",
        )

    assert sub["depth"] == "subagentic"
    assert len(sub["subagents"]) == 2
    assert deep["depth"] == "deep"
    assert deep["checkpointed"] is True


def test_auto_racd_distillation_triggered_after_self_healing_retry(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "omni@local")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "omni@local")

    replies = iter([
        _mock_llm({"dockerfile": "FROM kalilinux/kali-rolling\nRUN bad", "test_cmd": "echo ok"}),
        _mock_llm({"dockerfile": "FROM kalilinux/kali-rolling\nRUN echo fixed", "test_cmd": "echo ok"}),
    ])
    attempts = {"n": 0}

    def fake_build(context_dir, tag, test_cmd, prune_dangling=True):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("build failed on attempt 1")
        return {"success": True, "image_id": "sha256:ok", "test_output": "ok"}

    dpo_file = tmp_path / "dpo_pairs.jsonl"
    with (
        patch("litellm.completion", side_effect=lambda **_: next(replies)),
        patch("core.orchestrator.graph.build_and_verify_docker", side_effect=fake_build),
        patch("core.orchestrator.graph.distill_dpo_dataset", return_value=1) as mock_distill,
    ):
        res = run_tool_pipeline(
            tool_name="racd-hook-test",
            tool_spec="Test auto RACD hook",
            workspace_dir=str(tmp_path / "ws"),
            checkpoint_db=str(tmp_path / "ckpt.db"),
            traces_db=str(tmp_path / "traces.db"),
            dpo_output=str(dpo_file),
        )

    assert res["build_success"] is True
    assert res["retries"] == 1
    assert res["dpo_pairs_distilled"] == 1
    mock_distill.assert_called_once()
