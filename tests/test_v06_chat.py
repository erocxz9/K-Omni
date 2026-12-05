"""v0.6 part 1: Chat has no tools and no side effects (OMNI-CHAT-001), conversations are saved and listed
(CHAT-002/003/007), promotion to a task is explicit and reviewable (CHAT-004), tasks link back to their chat."""
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent import api as api_mod
from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.store import Store
from tests.conftest import AUTH


class Recorder:
    """Fake model that records what it was given and may try to call a tool."""
    calls: list[dict[str, Any]] = []
    reply = ChatReply(content="A list comprehension builds a list in one expression.")

    def __init__(self, **_: Any) -> None:
        self.json_mode, self.num_ctx = False, 4096

    def chat(self, messages, tools):
        type(self).calls.append({"messages": [dict(m) for m in messages], "tools": list(tools)})
        return type(self).reply

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    project = tmp_path / "proj"
    project.mkdir()
    (project / "app.py").write_text("x = 1\n", encoding="utf-8")
    Recorder.calls = []
    Recorder.reply = ChatReply(content="A list comprehension builds a list in one expression.")
    manager = SessionManager(client_factory=Recorder, store=Store)
    monkeypatch.setattr(api_mod, "manager", manager)
    app = FastAPI()
    app.include_router(api_mod.router)
    c = TestClient(app, base_url="http://127.0.0.1", headers=AUTH)
    c.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    return c, project, manager


def test_chat_passes_no_tools_and_answers(client) -> None:
    c, _, _ = client
    conv = c.post("/api/agent/conversations", json={"title": "Python questions"}).json()
    r = c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "What is a list comprehension?"})
    assert r.status_code == 200 and "list" in r.json()["reply"]["content"]
    assert Recorder.calls and all(call["tools"] == [] for call in Recorder.calls)
    system = Recorder.calls[0]["messages"][0]
    assert system["role"] == "system" and "cannot" in system["content"].lower()


def test_tool_request_in_chat_runs_nothing(client) -> None:
    c, project, _ = client
    Recorder.reply = ChatReply(content="", tool_calls=[ToolCall("write_file", {"path": "app.py", "content": "pwned"})])
    conv = c.post("/api/agent/conversations", json={}).json()
    r = c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "overwrite app.py"})
    assert r.status_code == 200 and "task" in r.json()["reply"]["content"].lower()
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_conversations_are_saved_listed_renamed_and_archived(client) -> None:
    c, _, _ = client
    conv = c.post("/api/agent/conversations", json={}).json()
    c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "How do I read a file in Python?"})
    listed = c.get("/api/agent/conversations").json()["conversations"]
    assert listed[0]["id"] == conv["id"] and listed[0]["title"].startswith("How do I read a file")
    full = c.get(f"/api/agent/conversations/{conv['id']}").json()
    assert [m["role"] for m in full["messages"]] == ["user", "assistant"]
    assert c.post(f"/api/agent/conversations/{conv['id']}/rename", json={"title": "Files"}).json()["title"] == "Files"
    assert c.post(f"/api/agent/conversations/{conv['id']}/archive").status_code == 200
    assert c.get("/api/agent/conversations").json()["conversations"] == []
    assert len(c.get("/api/agent/conversations?archived=true").json()["conversations"]) == 1
    assert c.get("/api/agent/conversations?q=Files&archived=true").json()["conversations"][0]["id"] == conv["id"]


def test_chat_history_survives_restart(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    st = Store(tmp_path / "omni.db")
    cid = st.create_conversation("t")
    st.add_message(cid, "user", "hi")
    st.close()
    again = Store(tmp_path / "omni.db")
    assert [m["content"] for m in again.messages(cid)] == ["hi"]


def test_promote_makes_a_draft_and_starts_nothing(client) -> None:
    c, _, manager = client
    conv = c.post("/api/agent/conversations", json={}).json()
    c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "Add input validation to parse_config"})
    draft = c.post(f"/api/agent/conversations/{conv['id']}/promote").json()
    assert "Add input validation to parse_config" in draft["task"]
    assert draft["workspace"] and draft["mode"] == "ask" and draft["conversation_id"] == conv["id"]
    assert manager.sessions == {}                              # nothing started


def test_task_started_from_draft_links_to_conversation(client) -> None:
    c, _, manager = client
    conv = c.post("/api/agent/conversations", json={}).json()
    c.post(f"/api/agent/conversations/{conv['id']}/messages", json={"text": "Explain app.py"})
    s = c.post("/api/agent/sessions", json={"task": "Explain app.py", "conversation_id": conv["id"]}).json()
    end = time.time() + 5
    while time.time() < end and manager.get(s["id"]).status in ("running", "waiting"):
        time.sleep(0.05)
    assert manager.store.session(s["id"])["conversation_id"] == conv["id"]
    assert any(t["id"] == s["id"] for t in c.get(f"/api/agent/conversations/{conv['id']}").json()["tasks"])


def test_unknown_conversation_is_404(client) -> None:
    c, _, _ = client
    assert c.post("/api/agent/conversations/nope/messages", json={"text": "x"}).status_code == 404
    assert c.post("/api/agent/sessions", json={"task": "t", "conversation_id": "nope"}).status_code == 404


def test_concurrent_first_use_opens_history_once(tmp_path, monkeypatch) -> None:
    """Regression: page load fires several requests at once; racing migrations used to disable history."""
    import threading
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    m = SessionManager(store=Store)
    barrier, seen = threading.Barrier(6), []

    def hit():
        barrier.wait()
        seen.append(m.store)
    threads = [threading.Thread(target=hit) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert m.history_status()["ok"] is True and len({id(s) for s in seen}) == 1


def test_two_stores_migrating_the_same_new_file_both_succeed(tmp_path) -> None:
    import threading
    path, errors, barrier = tmp_path / "race.db", [], threading.Barrier(2)

    def open_store():
        barrier.wait()
        try:
            Store(path).close()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=open_store) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    from agent import store as store_mod
    assert errors == [] and Store(path).schema_version() == store_mod.LATEST
