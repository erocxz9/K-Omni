"""Tasks can be renamed like chats (owner request 2026-12-18). The title is only a label: the task's request, which
"Run again" and "Ask about this task" use, stays as it was."""
import pytest
from fastapi.testclient import TestClient

from agent.service import SessionManager
from agent.store import Store
from tests.conftest import AUTH
from tests.test_d038_safeguards import Model, _pending, _settings, mgr  # noqa: F401  (mgr is a fixture)
from tests.test_history_actions import _done_task
from tests.test_tui_history_actions import _task
from tests.test_tui_core import core  # noqa: F401  (core is a fixture)


def _row(rows, sid):
    return next(r for r in rows if r["id"] == sid)


def test_a_renamed_task_keeps_its_request_and_survives_a_restart(mgr, tmp_path) -> None:
    sid = _done_task(mgr, tmp_path)
    mgr.rename_task(sid, "  Write a.txt for the demo  ")
    row = _row(mgr.listing(), sid)
    assert row["title"] == "Write a.txt for the demo" and row["task"] == "WRITE a.txt"
    again = SessionManager(client_factory=Model, store=Store(mgr.store.path))   # OMNI restarts
    assert _row(again.listing(), sid)["title"] == "Write a.txt for the demo"
    assert again.get(sid).summary()["title"] == "Write a.txt for the demo"


def test_an_empty_title_goes_back_to_the_request(mgr, tmp_path) -> None:
    sid = _done_task(mgr, tmp_path)
    mgr.rename_task(sid, "Demo")
    mgr.rename_task(sid, "   ")
    assert _row(mgr.listing(), sid)["title"] == ""


def test_a_running_task_cannot_be_renamed(mgr, tmp_path) -> None:
    s = mgr.start("WRITE a.txt", _settings(tmp_path / "w"))
    _pending(mgr, s.id)
    with pytest.raises(ValueError):
        mgr.rename_task(s.id, "Demo")


def test_rename_through_the_api(mgr, tmp_path, monkeypatch) -> None:
    from agent import api
    from agent.app import app
    monkeypatch.setattr(api, "manager", mgr)
    sid = _done_task(mgr, tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)
    r = client.post(f"/api/agent/sessions/{sid}/rename", json={"title": "Demo"})
    assert r.status_code == 200 and r.json()["title"] == "Demo"
    assert _row(client.get("/api/agent/sessions").json()["sessions"], sid)["title"] == "Demo"
    assert client.post("/api/agent/sessions/nope/rename", json={"title": "x"}).status_code == 404


def test_terminal_app_renames_the_open_task(core) -> None:
    backend, _, _ = core
    sid = _task(backend)
    backend.rename("Fixed the parser")
    assert _row(backend.sessions(), sid)["title"] == "Fixed the parser"
