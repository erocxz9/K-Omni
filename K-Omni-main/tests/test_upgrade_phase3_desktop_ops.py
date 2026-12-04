from types import SimpleNamespace
from unittest.mock import patch
import pytest
from core.orchestrator.planner_api import TaskPlanStore
from mcp_servers.desktop_ops.server import (
    get_desktop_session,
    inspect_system_resources,
    list_listening_ports,
    run_desktop_action,
)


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
