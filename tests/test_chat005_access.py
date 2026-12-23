"""OMNI-CHAT-005: a running task's access summary, captured from the task's own settings at start."""
import json
import time
from urllib.parse import urlsplit

import pytest

from agent import access
from agent import settings as st
from agent.policy import decide
from agent.providers import PRESETS
from agent.service import SessionManager
from agent.store import Store
from agent.containment import BLOCKED_TOOLS
from agent.tools import TOOL_SPECS
from tests.test_agent_api import ScriptedLLM, env, wait_status  # noqa: F401  (env is a fixture)


def _settings(tmp_path, **kw) -> st.Settings:
    ws = tmp_path / "proj"
    ws.mkdir(exist_ok=True)
    return st.Settings(**{"model": "m:1", "workspace": str(ws), **kw})


@pytest.mark.parametrize("mode", ["ask", "auto", "readonly"])
def test_rules_come_from_the_policy_for_each_mode(tmp_path, mode) -> None:
    a = access.access_summary(_settings(tmp_path, mode=mode), str(tmp_path / "proj"))
    r = a["rules"]
    assert a["mode"] == mode
    assert r["read_files"] == decide("read", "read_file", {}, mode).action
    assert r["change_files"] == decide("write", "write_file", {}, mode).action
    assert r["commit"] == decide("command", "git_commit", {}, mode).action
    for key, command in access.EXAMPLE_COMMANDS.items():
        assert r[key] == decide("command", "run_command", {"command": command}, mode).action, key
    assert r["outside_folder"] == "deny"


def test_tools_are_grouped_by_their_kind(tmp_path) -> None:
    tools = access.access_summary(_settings(tmp_path), str(tmp_path / "proj"))["tools"]
    assert {k: sorted(v) for k, v in tools.items()} == {
        kind: sorted(s["name"] for s in TOOL_SPECS if s["kind"] == kind and s["name"] not in BLOCKED_TOOLS) for kind in ("read", "write", "command")}


def test_always_denied_lists_come_from_the_command_rules(tmp_path) -> None:
    from agent.commands import DENY_EXECUTABLES, DENY_GIT
    a = access.access_summary(_settings(tmp_path), str(tmp_path / "proj"))
    assert a["always_denied"] == {"programs": sorted(DENY_EXECUTABLES), "git": sorted(DENY_GIT)}


def test_endpoint_drops_credentials_path_and_query(tmp_path) -> None:
    s = _settings(tmp_path, provider="lmstudio", base_url="http://user:pw-secret@127.0.0.1:1234/v1?token=qs-secret")
    a = access.access_summary(s, str(tmp_path / "proj"))
    assert a["endpoint"] == "http://127.0.0.1:1234"
    assert "pw-secret" not in json.dumps(a) and "qs-secret" not in json.dumps(a)


def test_no_key_material_for_a_remote_provider(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value-123")
    a = access.access_summary(_settings(tmp_path, provider="openai", allow_remote=True), str(tmp_path / "proj"))
    dumped = json.dumps(a)
    preset = urlsplit(PRESETS["openai"].base_url)            # host spelled only in providers.py (test_security)
    assert a["remote"] is True and a["endpoint"] == f"{preset.scheme}://{preset.hostname}"
    assert "sk-test-value-123" not in dumped and "OPENAI_API_KEY" not in dumped


def test_api_shows_the_access_captured_at_start_not_current_settings(env, tmp_path):  # noqa: F811
    client, project, manager = env
    ScriptedLLM.script = []
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "look"}).json()["id"]
    client.put("/api/agent/settings", json={"model": "m:2", "workspace": str(project), "mode": "auto"})
    a = client.get(f"/api/agent/sessions/{sid}").json()["access"]
    assert (a["mode"], a["model"], a["workspace"]) == ("ask", "m:1", manager.get(sid).workspace)   # its own copy (D-056)
    assert a["rules"]["change_files"] == "ask"
    listed = next(x for x in client.get("/api/agent/sessions").json()["sessions"] if x["id"] == sid)
    assert listed["access"] == a
    dumped = json.dumps(a)
    assert dumped.count(json.dumps(a["workspace"])) == 1 and str(project) not in dumped   # the workspace is the only path
    wait_status(manager, sid, {"done", "needs_review", "error", "max_steps"})


def test_a_task_from_history_has_no_access_record(tmp_path) -> None:
    m = SessionManager(client_factory=ScriptedLLM, store=Store(tmp_path / "h.db"))
    ScriptedLLM.script = []
    s = m.start("look", _settings(tmp_path))
    end = time.time() + 10
    while m.get(s.id).status not in ("done", "error", "max_steps") and time.time() < end:
        time.sleep(0.02)
    assert m.get(s.id).summary()["access"]["model"] == "m:1"
    del m.sessions[s.id]                               # as after a restart: only history remains
    assert m.get(s.id).summary()["access"] is None
    assert next(x for x in m.listing() if x["id"] == s.id)["access"] is None


@pytest.mark.usefixtures("uncontained")
def test_always_allow_updates_the_access_summary(env):  # noqa: F811
    from agent.llm import ChatReply, ToolCall
    client, project, manager = env
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.txt", "content": "hi"})]),
                          ChatReply(content="done")]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "write"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    approval_id = [e for e in manager.get(sid).events if e["kind"] == "approval"][-1]["data"]["approval_id"]
    client.post(f"/api/agent/sessions/{sid}/approval", json={"answer": "always", "approval_id": approval_id})
    wait_status(manager, sid, {"done"})
    a = client.get(f"/api/agent/sessions/{sid}").json()["access"]
    assert a["mode"] == "auto" and a["rules"] == access.rules("auto")
