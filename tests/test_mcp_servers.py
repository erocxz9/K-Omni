import pytest

pytest.importorskip("mcp", reason="legacy module: install the legacy extra")
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from core.orchestrator.planner_api import TaskPlanStore
from mcp_servers.desktop_ops.server import (
    get_desktop_session,
    inspect_system_resources,
    list_listening_ports,
    run_desktop_action,
)
from mcp_servers.filesystem.server import list_workspace_files, read_workspace_file, write_workspace_file
from mcp_servers.git_ops.server import commit_tool_changes, write_ci_pipeline
from mcp_servers.kali_shell.server import build_and_verify_docker, run_kali_command


def test_filesystem_workspace_io_and_jail(tmp_path) -> None:
    written = write_workspace_file("tools/Dockerfile", "FROM kalilinux/kali-rolling", str(tmp_path))
    assert Path(written).as_posix().endswith("tools/Dockerfile")
    assert read_workspace_file("tools/Dockerfile", str(tmp_path)) == "FROM kalilinux/kali-rolling"
    assert list_workspace_files(".", str(tmp_path)) == ["tools/Dockerfile"]

    with pytest.raises(ValueError, match="escapes workspace"):
        write_workspace_file("../../outside.txt", "blocked", str(tmp_path))


def test_kali_shell_command_execution(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OMNI_WORKSPACE", str(tmp_path))
    res = run_kali_command("python -c \"print('kali-ready')\"", cwd=str(tmp_path), timeout=30)
    assert res["exit_code"] == 0
    assert "kali-ready" in res["stdout"]


def test_docker_build_verify_and_prune_mocked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OMNI_ENABLE_DOCKER", "1")
    monkeypatch.setenv("OMNI_WORKSPACE", str(tmp_path))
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
    assert Path(ci_res["ci_file"]).as_posix().endswith(".github/workflows/omni-build.yml")

    git_res = commit_tool_changes(str(tmp_path), "feat/scanner", "ci: add github build workflow")
    assert git_res["committed"] is True
    assert git_res["branch"] == "feat/scanner"


def test_kali_shell_cwd_is_jailed_to_workspace(tmp_path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("OMNI_WORKSPACE", str(ws))
    (ws / "sub").mkdir()
    assert run_kali_command("python --version", cwd=str(ws / "sub"), timeout=30)["exit_code"] == 0
    for bad in (str(tmp_path), "..", str(ws / ".." / "ws2"), "/"):
        with pytest.raises(ValueError, match="escapes workspace"):
            run_kali_command("python --version", cwd=bad, timeout=10)
    assert not (tmp_path / "ws2").exists()


def test_read_only_system_and_desktop_diagnostics(tmp_path) -> None:
    res = inspect_system_resources(str(tmp_path))
    assert res["cpu_count"] >= 1
    assert res["disk_total_gb"] > 0
    assert "total_mb" in res["memory_mb"]

    session = get_desktop_session()
    assert "platform" in session
    assert "has_gui" in session


def test_list_listening_ports_cross_platform_fallback() -> None:
    with patch("shutil.which", return_value=None):
        missing = list_listening_ports()
        assert missing["available"] is False

    fake_proc = SimpleNamespace(stdout="Netid State Local Address:Port\ntcp LISTEN 127.0.0.1:8090\n")
    with (
        patch("shutil.which", side_effect=lambda name: "/usr/bin/ss" if name == "ss" else None),
        patch("subprocess.run", return_value=fake_proc),
    ):
        ports = list_listening_ports()
        assert ports["available"] is True
        assert "127.0.0.1:8090" in ports["output"]


def test_desktop_action_approval_gate(tmp_path) -> None:
    db_file = tmp_path / "tasks.db"
    store = TaskPlanStore(db_path=db_file)
    task = store.create_task("gui-open", "Open dashboard", "github", [{"step_num": 1, "title": "t", "command_hint": "c"}])

    # 1. Empty token rejected
    with pytest.raises(ValueError, match="non-empty approval_token"):
        run_desktop_action("open_dashboard_url", "", tasks_db=str(db_file))

    # 2. Unapproved (AWAITING_APPROVAL) task token rejected
    with pytest.raises(ValueError, match="not an approved"):
        run_desktop_action("open_dashboard_url", task["task_id"], tasks_db=str(db_file))

    # 3. Approved (RUNNING) task token succeeds
    store.update_task(task["task_id"], status="RUNNING")
    with patch("webbrowser.open", return_value=True) as mock_open:
        out = run_desktop_action("open_dashboard_url", task["task_id"], tasks_db=str(db_file))
        assert out["opened"] is True
        mock_open.assert_called_once_with("http://127.0.0.1:8090")


def test_mcp_filesystem_tools_do_not_accept_base_dir() -> None:
    import inspect
    from mcp_servers.filesystem import server as fs

    for fn in (fs.mcp_write_workspace_file, fs.mcp_read_workspace_file, fs.mcp_list_workspace_files):
        assert "base_dir" not in inspect.signature(fn).parameters


def test_mcp_filesystem_tools_use_configured_workspace(tmp_path, monkeypatch) -> None:
    from mcp_servers.filesystem import server as fs

    monkeypatch.setenv("OMNI_WORKSPACE", str(tmp_path))
    fs.mcp_write_workspace_file("a/b.txt", "hi")
    assert (tmp_path / "a" / "b.txt").read_text(encoding="utf-8") == "hi"
    with pytest.raises(ValueError, match="escapes workspace"):
        fs.mcp_read_workspace_file("../x.txt")


@pytest.mark.parametrize("cmd", ["rm -rf .", "powershell -c dir", "curl http://example.com", "git push", "python -m pip install x"])
def test_kali_shell_rejects_denied_commands(tmp_path, monkeypatch, cmd) -> None:
    monkeypatch.setenv("OMNI_WORKSPACE", str(tmp_path))
    res = run_kali_command(cmd, cwd=".", timeout=10)
    assert res["exit_code"] == -1 and "rejected" in res["stderr"]


def test_docker_disabled_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("OMNI_ENABLE_DOCKER", raising=False)
    with pytest.raises(PermissionError):
        build_and_verify_docker(str(tmp_path), "x:y")


def test_docker_context_must_be_inside_workspace(tmp_path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("OMNI_ENABLE_DOCKER", "1")
    monkeypatch.setenv("OMNI_WORKSPACE", str(ws))
    with pytest.raises(ValueError, match="escapes workspace"):
        build_and_verify_docker(str(tmp_path), "x:y")


def test_self_builder_sanitizes_model_test_args(tmp_path) -> None:
    from core.orchestrator.self_builder import SelfBuilder

    sb = SelfBuilder(repo_root=tmp_path)
    assert sb._sanitize_test_args(["-q", "-p", "evil_plugin", "--rootdir=/", "../x.py", "tests/t.py::a"]) == [
        "-q", "evil_plugin", "tests/t.py::a"]
