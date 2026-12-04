from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from mcp_servers.filesystem.server import (
    list_workspace_files,
    read_workspace_file,
    write_workspace_file,
)
from mcp_servers.git_ops.server import commit_tool_changes, write_ci_pipeline
from mcp_servers.kali_shell.server import build_and_verify_docker, run_kali_command


def test_filesystem_workspace_io_and_jail(tmp_path) -> None:
    written = write_workspace_file("tools/Dockerfile", "FROM kalilinux/kali-rolling", str(tmp_path))
    assert "tools/Dockerfile" in written
    assert read_workspace_file("tools/Dockerfile", str(tmp_path)) == "FROM kalilinux/kali-rolling"
    assert list_workspace_files(".", str(tmp_path)) == ["tools/Dockerfile"]

    with pytest.raises(ValueError, match="escapes workspace"):
        write_workspace_file("../../outside.txt", "blocked", str(tmp_path))


def test_kali_shell_command_execution(tmp_path) -> None:
    res = run_kali_command("echo 'kali-ready'", cwd=str(tmp_path), timeout=10)
    assert res["exit_code"] == 0
    assert "kali-ready" in res["stdout"]


def test_docker_build_verify_and_prune_mocked(tmp_path) -> None:
    mock_client = MagicMock()
    mock_client.images.build.return_value = (
        SimpleNamespace(id="sha256:abc123"),
        [{"stream": "Step 1/1 : FROM kalilinux/kali-rolling\n"}],
    )
    mock_client.containers.run.return_value = b"pytest: 3 passed"

    with patch("docker.from_env", return_value=mock_client):
        res = build_and_verify_docker(str(tmp_path), "omni-test:latest", "pytest")

    assert res["success"] is True
    assert res["image_id"] == "sha256:abc123"
    assert "3 passed" in res["test_output"]
    mock_client.images.prune.assert_called_once_with(filters={"dangling": True})


def test_git_ops_ci_generation_and_commit(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "omni@local")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "OMNI Bot")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "omni@local")

    ci_res = write_ci_pipeline(str(tmp_path), "github", "kali-scanner:v1", "pytest")
    assert ci_res["ci_file"].endswith(".github/workflows/omni-build.yml")

    git_res = commit_tool_changes(str(tmp_path), "feat/scanner", "ci: add github build workflow")
    assert git_res["committed"] is True
    assert git_res["branch"] == "feat/scanner"
