"""Archive, restore and delete for chats and tasks (owner request 2026-12-18). Deleting removes the transcript but
never the audit log, which is append-only and hash-chained."""
import time

import pytest

from agent.store import Store
from tests.test_d038_safeguards import _pending, _settings, _wait, mgr  # noqa: F401  (mgr is a fixture)


def _done_task(m, tmp_path, name="w"):
    s = m.start("WRITE a.txt", _settings(tmp_path / name, mode="auto"))
    _wait(m, s.id, {"done", "needs_review", "failed"})
    from agent.proclock import task_is_live
    end = time.time() + 10
    while task_is_live(s.id) and time.time() < end:   # the task's thread writes its last events after "done"
        time.sleep(0.02)
    return s.id


def _ids(rows):
    return [r["id"] for r in rows]


# ------------------------------------------------------------------ tasks
def test_archived_task_leaves_the_list_and_comes_back(mgr, tmp_path) -> None:
    sid = _done_task(mgr, tmp_path)
    mgr.archive_task(sid)
    assert sid not in _ids(mgr.listing())
    assert sid in _ids(mgr.listing(archived=True))
    mgr.archive_task(sid, archived=False)
    assert sid in _ids(mgr.listing()) and sid not in _ids(mgr.listing(archived=True))


def test_deleted_task_is_gone_but_the_audit_log_stays_whole(mgr, tmp_path) -> None:
    sid = _done_task(mgr, tmp_path)
    before = len(mgr.store.audit_entries(sid))
    mgr.delete_task(sid)
    assert sid not in _ids(mgr.listing()) and sid not in _ids(mgr.listing(archived=True))
    with pytest.raises(KeyError):
        mgr.get(sid)
    assert mgr.store.events(sid) == [] and mgr.store.transitions(sid) == []
    assert len(mgr.store.audit_entries(sid)) == before + 1   # the delete itself is recorded
    assert mgr.store.verify_audit()["ok"]


def test_a_running_task_cannot_be_archived_or_deleted(mgr, tmp_path) -> None:
    s = mgr.start("WRITE a.txt", _settings(tmp_path / "w"))
    _pending(mgr, s.id)   # waiting for approval: unfinished
    with pytest.raises(ValueError):
        mgr.archive_task(s.id)
    with pytest.raises(ValueError):
        mgr.delete_task(s.id)


# ------------------------------------------------------------------ chats
def test_deleted_chat_is_gone_and_its_tasks_stay(tmp_path) -> None:
    st = Store(tmp_path / "h.db")
    cid = st.create_conversation("plan")
    st.add_message(cid, "user", "hello")
    st.save_session({"id": "t1", "task": "t", "model": "m", "workspace": str(tmp_path), "status": "done",
                     "conversation_id": cid})
    st.delete_conversation(cid)
    assert st.conversation(cid) is None and st.messages(cid) == []
    assert st.session("t1")["conversation_id"] is None


# ------------------------------------------------------------------ API
def test_api_archive_restore_and_delete(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from agent import api as api_mod
    from agent.app import app
    from agent.service import SessionManager
    from tests.conftest import AUTH
    from tests.test_d038_safeguards import Model
    m = SessionManager(client_factory=Model, store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api_mod, "manager", m)
    c = TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH)

    sid = _done_task(m, tmp_path)
    assert c.post(f"/api/agent/sessions/{sid}/archive").status_code == 200
    assert sid in _ids(c.get("/api/agent/sessions?archived=true").json()["sessions"])
    assert c.post(f"/api/agent/sessions/{sid}/archive?archived=false").status_code == 200
    assert c.post(f"/api/agent/sessions/{sid}/delete").status_code == 200
    assert c.get(f"/api/agent/sessions/{sid}").status_code == 404

    cid = c.post("/api/agent/conversations", json={}).json()["id"]
    assert c.post(f"/api/agent/conversations/{cid}/delete").status_code == 200
    assert c.get(f"/api/agent/conversations/{cid}").status_code == 404
