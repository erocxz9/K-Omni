"""Approval ownership (security finding 5, D-051): only the window that started a task can approve its actions. Another
signed-in client cannot, even with the right approval id; it can take over only after that window is gone, and that is
audited."""
import time
from pathlib import Path

import pytest
from tests.conftest import AUTH
from fastapi.testclient import TestClient

from agent import session_auth
from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.settings import Settings
from agent.settings import save
from agent.store import Store


class Edit:
    def __init__(self, *a, **k):
        self.json_mode, self.num_ctx = False, 4096
        self.replies = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "a.txt", "content": "task\n"})])]

    def chat(self, messages, tools): return self.replies.pop(0) if self.replies else ChatReply(content="done")

    def assistant_message(self, r): return {"role": "assistant", "content": r.content}

    def tool_result_message(self, n, o): return {"role": "tool", "content": o}


@pytest.fixture
def world(tmp_path, monkeypatch):
    from agent import api
    from agent.app import create_app
    m = SessionManager(client_factory=Edit, store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api, "manager", m)
    (tmp_path / "p").mkdir()
    save(Settings(model="m", workspace=str(tmp_path / "p"), mode="ask"))
    app = create_app()

    def window():
        """Another program or window that signed in the regular way."""
        cookie = session_auth.sessions.redeem(session_auth.sessions.issue_launch_code())
        return TestClient(app, base_url="http://127.0.0.1:8090", headers={**AUTH, "cookie": f"{session_auth.COOKIE}={cookie}"})
    mine = window()
    sid = mine.post("/api/agent/sessions", json={"task": "x"}).json()["id"]
    end = time.time() + 20
    while not m.get(sid).pending_approval and time.time() < end:
        time.sleep(0.02)
    yield m, m.get(sid), mine, window, Path(m.get(sid).workspace) / "a.txt"   # in the task's own copy (D-056)
    m.stop(sid)


def approve(client, s, answer="yes"):
    return client.post(f"/api/agent/sessions/{s.id}/approval", json={"answer": answer, "approval_id": s.pending_approval})


def finished(s):
    end = time.time() + 20
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    return s.status


@pytest.mark.parametrize("answer", ["yes", "always", "no"])
def test_another_window_with_the_right_id_cannot_answer(world, answer):
    m, s, mine, window, target = world
    assert approve(window(), s, answer).status_code == 403
    time.sleep(0.2)
    assert s.status == "waiting" and not target.exists() and s.agent.mode == "ask"
    assert any(e["kind"] == "approval_refused" and e["decision"] == "deny" for e in m.store.audit_entries(s.id))
    assert approve(mine, s).status_code == 200                  # and the refused try did not use the id up
    assert finished(s) == "done" and target.exists()


def test_a_session_that_ran_out_cannot_answer(world):
    m, s, mine, window, target = world
    session_auth.sessions._sessions.clear()
    assert approve(mine, s).status_code == 401 and s.status == "waiting" and not target.exists()
    assert approve(window(), s).status_code == 403           # nor can the next one, without taking over first


def test_a_client_inside_the_core_process_is_not_the_window_either(world):
    m, s, *_ = world
    with pytest.raises(ValueError, match="another window"):
        m.answer(s.id, "yes", s.pending_approval)


def test_taking_over_is_refused_while_the_first_window_is_there(world):
    m, s, mine, window, target = world
    other = window()
    assert other.post(f"/api/agent/sessions/{s.id}/take-over").status_code == 409
    assert approve(other, s).status_code == 403 and not target.exists()


def test_a_new_window_can_take_over_after_the_first_is_gone_and_it_is_audited(world, monkeypatch):
    m, s, mine, window, target = world
    other = window()
    monkeypatch.setattr(session_auth, "WINDOW_GONE_SECONDS", 0.05)
    time.sleep(0.1)
    assert other.get("/api/agent/session").status_code == 200    # the new window is alive
    assert other.post(f"/api/agent/sessions/{s.id}/take-over").status_code == 200
    assert "approval_owner" in [e["kind"] for e in m.store.audit_entries(s.id)]
    assert approve(mine, s).status_code == 403                    # one owner at a time
    assert approve(other, s).status_code == 200 and finished(s) == "done"


def test_closing_the_session_frees_the_task_at_once(world):
    m, s, mine, window, _ = world
    mine.post("/api/agent/session/end")
    assert window().post(f"/api/agent/sessions/{s.id}/take-over").status_code == 200


def test_the_owner_is_never_told_to_clients(world):
    m, s, mine, window, _ = world
    text = window().get(f"/api/agent/sessions/{s.id}").text + mine.get("/api/agent/sessions").text
    assert s.owner and s.owner not in text


def test_any_window_may_stop_a_task(world):
    _, s, _, window, target = world
    assert window().post(f"/api/agent/sessions/{s.id}/stop").status_code == 200
    assert finished(s) == "stopped" and not target.exists()
