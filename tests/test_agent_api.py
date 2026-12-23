"""Desktop-app backend: settings, session service and HTTP API (offline, scripted fake model)."""
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import api as api_mod
from agent import settings as st
from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from tests.conftest import AUTH

TOKEN = "test-token"


class ScriptedLLM:
    """Replays a fixed list of replies; accepts the same constructor kwargs as OllamaClient."""
    script: list[ChatReply] = []

    def __init__(self, **_: Any) -> None:
        self.json_mode, self.num_ctx = False, 4096
        self._replies = list(type(self).script)

    def chat(self, messages, tools) -> ChatReply:
        return self._replies.pop(0) if self._replies else ChatReply(content="done")

    def assistant_message(self, reply: ChatReply) -> dict[str, Any]:
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name: str, output: str) -> dict[str, Any]:
        return {"role": "tool", "content": output}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    project = tmp_path / "proj"
    project.mkdir()
    (project / "app.py").write_text("x = 1\n", encoding="utf-8")
    from agent.store import Store
    manager = SessionManager(client_factory=ScriptedLLM, store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api_mod, "manager", manager)
    from agent.app import app   # the product backend (scripts/start.py, omni_desktop.py), not the legacy dashboard
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers={**AUTH, "x-omni-token": TOKEN})  # + session (SEC-02)
    return client, project, manager


def pending_id(manager, sid):
    """approval_id of the request the session is waiting on (answers must quote it, P-1)."""
    return [e for e in manager.get(sid).events if e["kind"] == "approval"][-1]["data"]["approval_id"]


def wait_status(manager, sid, wanted, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if manager.get(sid).status in wanted:
            return manager.get(sid)
        time.sleep(0.02)
    raise AssertionError(f"status stayed {manager.get(sid).status}")


# ---- settings
def test_settings_roundtrip_and_validation(env):
    client, project, _ = env
    r = client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    assert r.status_code == 200 and r.json()["workspace"] == str(project.resolve())
    assert client.get("/api/agent/settings").json()["model"] == "m:1"
    assert client.put("/api/agent/settings", json={"mode": "yolo"}).status_code == 400
    assert client.put("/api/agent/settings", json={"workspace": str(project / "missing")}).status_code == 400


def test_workspace_rejects_roots_and_home(tmp_path):
    with pytest.raises(ValueError):
        st.validate_workspace(Path(tmp_path).anchor)
    with pytest.raises(ValueError):
        st.validate_workspace(str(Path.home()))


def test_config_dir_is_platform_aware(monkeypatch, tmp_path):
    monkeypatch.delenv("OMNI_CONFIG_DIR", raising=False)
    monkeypatch.setattr(st.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert st.config_dir() == tmp_path / "OMNI"
    monkeypatch.setattr(st.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "x"))
    assert st.config_dir() == tmp_path / "x" / "omni"


# ---- request protection
def test_api_requires_token_and_loopback_host(env):
    client, _, _ = env
    assert TestClient(client.app, base_url="http://127.0.0.1:8090").get("/api/agent/settings").status_code == 401
    evil = TestClient(client.app, base_url="http://evil.example:8090", headers={"X-OMNI-Token": TOKEN})
    assert evil.get("/api/agent/settings").status_code == 403


# ---- sessions
def test_session_needs_model_and_workspace(env):
    client, _, _ = env
    r = client.post("/api/agent/sessions", json={"task": "hi"})
    assert r.status_code == 400 and "model" in r.json()["detail"]


@pytest.mark.usefixtures("uncontained")
def test_session_edit_with_approval_then_undo(env):
    client, project, manager = env
    ScriptedLLM.script = [
        ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})]),
        ChatReply(content="changed x"),
    ]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "set x to 2"}).json()["id"]

    s = wait_status(manager, sid, {"waiting"})
    approval = [e for e in s.events if e["kind"] == "approval"][-1]
    assert "+x = 2" in approval["data"]["preview"]
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"  # nothing applied before approval

    assert client.post(f"/api/agent/sessions/{sid}/approval", json={"answer": "yes", "approval_id": pending_id(manager, sid)}).status_code == 200
    # Ask mode: the final test check runs project code, so it asks once (D-029); declining skips the check
    end = time.time() + 10
    while time.time() < end and sum(e["kind"] == "approval" for e in manager.get(sid).events) < 2:
        time.sleep(0.02)
    test_ask = [e for e in manager.get(sid).events if e["kind"] == "approval"][-1]
    assert test_ask["data"]["tool"] == "run_command" and "test" in test_ask["message"]
    wait_status(manager, sid, {"waiting"})
    assert client.post(f"/api/agent/sessions/{sid}/approval", json={"answer": "no", "approval_id": pending_id(manager, sid)}).status_code == 200
    s = wait_status(manager, sid, {"done"})
    assert any("final test check was skipped" in e["message"] for e in s.events)
    assert s.result["changed_files"] == ["app.py"]
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"    # in its own copy so far (D-056)
    review = client.get(f"/api/agent/sessions/{sid}/worktree").json()["review"]
    assert client.post(f"/api/agent/sessions/{sid}/worktree/merge", json={"review": review}).json() == {"merged": ["app.py"]}
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 2\n"

    body = client.get(f"/api/agent/sessions/{sid}/events").text  # finished session: stream ends
    assert '"kind": "end"' in body

    assert client.post(f"/api/agent/sessions/{sid}/undo").json()["restored"] == ["app.py"]
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_declined_approval_leaves_file_untouched(env):
    client, project, manager = env
    ScriptedLLM.script = [
        ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.txt", "content": "hi"})]),
        ChatReply(content="ok, not writing"),
    ]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "write"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    client.post(f"/api/agent/sessions/{sid}/approval", json={"answer": "no", "approval_id": pending_id(manager, sid)})
    s = wait_status(manager, sid, {"done", "needs_review"})
    assert s.status == "needs_review"   # declined, nothing changed, nothing verified: never "done" (audit item 1)
    assert not (project / "new.txt").exists()


def test_readonly_mode_blocks_writes_without_asking(env):
    client, project, manager = env
    ScriptedLLM.script = [
        ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.txt", "content": "hi"})]),
        ChatReply(content="blocked"),
    ]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "readonly"})
    sid = client.post("/api/agent/sessions", json={"task": "write"}).json()["id"]
    s = wait_status(manager, sid, {"done"})
    assert not any(e["kind"] == "approval" for e in s.events)
    assert not (project / "new.txt").exists()


@pytest.mark.usefixtures("uncontained")
def test_tools_cannot_escape_workspace(env):
    client, project, manager = env
    outside = project.parent / "outside.txt"
    ScriptedLLM.script = [
        ChatReply(tool_calls=[ToolCall("write_file", {"path": "../outside.txt", "content": "x"})]),
        ChatReply(content="done"),
    ]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "auto"})
    sid = client.post("/api/agent/sessions", json={"task": "escape"}).json()["id"]
    wait_status(manager, sid, {"done"})
    assert not outside.exists()


def test_stop_while_waiting(env):
    client, project, manager = env
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "a.txt", "content": "x"})])] * 5
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "loop"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    client.post(f"/api/agent/sessions/{sid}/stop")
    s = wait_status(manager, sid, {"stopped", "done", "error"})
    assert s.status == "stopped"
    assert not (project / "a.txt").exists()


def test_models_endpoint_reports_unreachable_ollama(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setenv("OLLAMA_API_BASE", "http://127.0.0.1:9")
    assert client.get("/api/agent/models").status_code == 503
    assert client.get("/api/agent/health").json()["ollama"]["ok"] is False


def test_pull_rejects_bad_model_name(env):
    client, _, _ = env
    assert client.post("/api/agent/models/pull", json={"name": "../../etc"}).status_code == 400


# ---- companion status (OMNI-V06-COMP-02): read-only, off by default
def test_companion_is_off_by_default(env):
    client, _, _ = env
    assert client.get("/api/agent/settings").json()["companion_enabled"] is False
    assert client.get("/api/agent/companion").json() == {"enabled": False}


def test_companion_counts_waiting_tasks_without_sensitive_data(env, tmp_path):
    client, project, manager = env
    other = tmp_path / "proj2"
    other.mkdir()
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "a.txt", "content": "TOPSECRET"})])]
    sids = []
    for folder in (project, other):
        client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(folder), "mode": "ask"})
        sids.append(client.post("/api/agent/sessions", json={"task": "secret-task-text"}).json()["id"])
        wait_status(manager, sids[-1], {"waiting"})
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask",
                                            "companion_enabled": True})
    r = client.get("/api/agent/companion")
    assert r.json() == {"enabled": True, "name": "OMNI", "activity": "needs_you", "needs_approval": 2}
    for secret in ("secret-task-text", "TOPSECRET", str(project), *sids,
                   *(pending_id(manager, sid) for sid in sids)):
        assert secret not in r.text
    for sid in sids:
        client.post(f"/api/agent/sessions/{sid}/stop")
        wait_status(manager, sid, {"stopped"})
    assert client.get("/api/agent/companion").json()["needs_approval"] == 0


def test_companion_api_is_read_only_and_protected(env):
    client, _, _ = env
    paths = {p: set(m) for p, m in client.app.openapi()["paths"].items() if "companion" in p}
    assert paths == {"/api/agent/companion": {"get"}}
    assert TestClient(client.app, base_url="http://127.0.0.1:8090").get("/api/agent/companion").status_code == 401
    for method in ("post", "put", "delete"):
        assert getattr(client, method)("/api/agent/companion").status_code == 405


def test_companion_flag_survives_settings_saved_without_it(env):
    client, project, _ = env
    base = {"model": "m:1", "workspace": str(project), "mode": "ask"}
    assert client.put("/api/agent/settings", json={**base, "companion_enabled": True}).json()["companion_enabled"] is True
    r = client.put("/api/agent/settings", json={**base, "max_steps": 12})       # today's UI form: no companion_enabled
    assert r.json()["companion_enabled"] is True and r.json()["max_steps"] == 12
    assert client.get("/api/agent/companion").json()["enabled"] is True


def test_companion_flag_explicit_false_disables_it(env):
    client, project, _ = env
    base = {"model": "m:1", "workspace": str(project), "mode": "ask"}
    client.put("/api/agent/settings", json={**base, "companion_enabled": True})
    assert client.put("/api/agent/settings", json={**base, "companion_enabled": False}).json()["companion_enabled"] is False
    assert client.get("/api/agent/companion").json() == {"enabled": False}
    assert client.put("/api/agent/settings", json=base).json()["companion_enabled"] is False   # omitted on a new install
