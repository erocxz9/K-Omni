import json
from types import SimpleNamespace
from unittest.mock import patch
from core.orchestrator.self_builder import SelfBuilder, load_skills, orchestrate_task


def _mock_patch_llm(patches: list[dict], summary: str = "Apply fix"):
    payload = {"summary": summary, "patches": patches, "test_args": ["-q"]}
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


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
