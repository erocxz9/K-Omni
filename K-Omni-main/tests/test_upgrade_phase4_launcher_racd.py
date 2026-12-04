import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from core.orchestrator.graph import run_tool_pipeline


def _mock_llm(payload: dict):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


def test_auto_racd_distillation_triggered_after_self_healing_retry(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "smellfartz6@gmail.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "smellfartz6@gmail.com")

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


def test_cross_platform_launchers_exist_and_valid_utf8() -> None:
    repo = Path(__file__).resolve().parents[1]
    sh_script = (repo / "scripts" / "launch_gui.sh").read_text(encoding="utf-8")
    ps1_script = (repo / "scripts" / "launch_gui.ps1").read_text(encoding="utf-8")
    desktop_file = (repo / "scripts" / "omni-gui.desktop").read_text(encoding="utf-8")

    assert "127.0.0.1:8090" in sh_script
    assert "127.0.0.1:8090" in ps1_script
    assert "Exec=" in desktop_file
