"""R1 (Project Bible §7, §18): one event envelope, one set of task states, the same state for every client."""
import re
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[1] / "agent"


def core_event_kinds() -> set[str]:
    """Every event kind the core emits: _emit("x"), s.push("x"), Event("x") and stored {"kind": "x"} events."""
    pat = re.compile(r'(?:_emit|\.push|Event)\("([a-z_]+)"|"kind": "([a-z_]+)"')
    kinds = set()
    for f in AGENT.rglob("*.py"):
        if "tui_app" in f.parts:
            continue
        for a, b in pat.findall(f.read_text(encoding="utf-8")):
            kinds.add(a or b)
    return kinds


def test_the_envelope_is_owned_by_the_core_and_the_tui_uses_the_same_one():
    from agent import events
    from agent.tui_app import events as tui_events
    assert events.VERSION == 1
    assert tui_events.Envelope is events.Envelope and tui_events.TYPES is events.TYPES   # one definition, old path kept


def test_every_core_event_kind_has_an_envelope_type():
    from agent.events import TYPES
    kinds = core_event_kinds()
    assert {"approval", "end", "tool_call"} <= kinds            # the scan really finds the core's events
    assert not kinds - set(TYPES), f"unmapped core event kinds: {sorted(kinds - set(TYPES))}"


# ---- step 2: the HTTP API serves the same envelope the TUI builds
import json  # noqa: E402

from agent.llm import ChatReply, ToolCall  # noqa: E402
from tests.test_agent_api import ScriptedLLM, env, wait_status  # noqa: E402,F401  (env is a fixture)

ENVELOPE_KEYS = {"event_id", "task_id", "session_id", "sequence", "type", "timestamp", "schema_version", "message",
                 "payload"}


def sse(body: str) -> list[dict]:
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def finished_edit_task(client, project, manager) -> str:
    ScriptedLLM.script = [
        ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})]),
        ChatReply(content="changed x"),
    ]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "auto"})
    sid = client.post("/api/agent/sessions", json={"task": "set x to 2"}).json()["id"]
    wait_status(manager, sid, {"done", "needs_review"})
    return sid


def test_api_streams_the_core_envelope_when_asked_and_raw_events_by_default(env):
    from agent.events import Adapter
    client, project, manager = env
    sid = finished_edit_task(client, project, manager)
    got = sse(client.get(f"/api/agent/sessions/{sid}/events?format=envelope").text)
    want = [e.to_dict() for e in Adapter(sid).feed(manager.get(sid).events)]
    assert got == want and got and all(set(e) == ENVELOPE_KEYS for e in got)
    assert got[-1]["type"] == "task.state_changed" and got[-1]["schema_version"] == 1
    assert [e["sequence"] for e in got] == sorted({e["sequence"] for e in got})          # ordered, no duplicates
    assert re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", got[0]["timestamp"])             # RFC 3339
    assert "kind" in sse(client.get(f"/api/agent/sessions/{sid}/events").text)[-1]      # web UI format unchanged
    after = sse(client.get(f"/api/agent/sessions/{sid}/events?format=envelope&after=2").text)
    assert after == want[2:]                                                             # reconnect resumes


# ---- step 3: one list of task states (agent.store.LIFECYCLE), terminal states never change
import time  # noqa: E402

from agent.service import SessionManager  # noqa: E402
from agent.settings import Settings  # noqa: E402
from agent.store import Store  # noqa: E402


def test_every_status_the_core_sets_is_a_listed_state():
    from agent.store import LIFECYCLE, TERMINAL, UNFINISHED
    assert set(UNFINISHED) | set(TERMINAL) == set(LIFECYCLE) and not set(UNFINISHED) & set(TERMINAL)
    pat = re.compile(r'status = "([a-z_]+)"|AgentResult\("([a-z_]+)"')
    result = re.compile(r'"status": "([a-z_]+)"')     # task results are built only in the service and the store
    used = set()
    for f in AGENT.rglob("*.py"):
        if "tui_app" not in f.parts:
            text = f.read_text(encoding="utf-8")
            used |= {next(g for g in m if g) for m in pat.findall(text)}
            if f.name in ("service.py", "store.py"):
                used |= set(result.findall(text))
    assert {"done", "needs_review", "stopped", "interrupted"} <= used   # the scan really finds them
    assert not used - set(LIFECYCLE), f"statuses outside the state list: {sorted(used - set(LIFECYCLE))}"


class Boom(ScriptedLLM):
    def chat(self, messages, tools):
        raise RuntimeError("model crashed")


def run_to_end(tmp_path, factory, mode="auto", stop_when_waiting=False):
    proj = tmp_path / "p"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "app.py").write_text("x = 1\n", encoding="utf-8")
    m = SessionManager(client_factory=factory, store=Store(tmp_path / "h.db"))
    s = m.start("set x", Settings(model="m:1", workspace=str(proj), mode=mode))
    end = time.time() + 15
    while s.status not in TERMINAL_STATES and time.time() < end:
        if stop_when_waiting and s.status == "waiting":
            m.stop(s.id)
        time.sleep(0.02)
    return m, s


TERMINAL_STATES = ("done", "needs_review", "error", "max_steps", "time_limit", "stopped", "interrupted")


@pytest.mark.usefixtures("uncontained")
def test_recorded_transitions_use_listed_states_and_end_for_good(tmp_path):
    from agent.store import LIFECYCLE, TERMINAL
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1",
                                                                         "new_text": "x = 2"})]),
                          ChatReply(content="changed x")]
    runs = [run_to_end(tmp_path / "a", ScriptedLLM),
            run_to_end(tmp_path / "b", ScriptedLLM, mode="ask", stop_when_waiting=True),
            run_to_end(tmp_path / "c", Boom)]
    assert [s.status for _, s in runs] == ["done", "stopped", "error"]
    end = time.time() + 15                                            # the status shows just before its history is saved
    while time.time() < end and any(m.store.transitions(s.id)[-1]["state"] != LIFECYCLE[s.status] for m, s in runs):
        time.sleep(0.02)
    time.sleep(0.3)                                                   # nothing may move a finished task
    for m, s in runs:
        states = [t["state"] for t in m.store.transitions(s.id)]
        assert set(states) <= set(LIFECYCLE.values()), states
        assert states[-1] == LIFECYCLE[s.status] and s.status in TERMINAL
        assert m.get(s.id).status == s.status


def test_ask_about_task_works_for_every_finished_state(tmp_path):
    # R1 finding: chat.py kept its own "finished" list without needs_review, so asking about a task whose tests
    # failed said "the task is still running"
    from agent.chat import ChatService
    ScriptedLLM.script = [ChatReply(content="nothing to do")]
    m, s = run_to_end(tmp_path, ScriptedLLM)
    for status in ("needs_review", "interrupted", "time_limit"):
        s.status = status                         # the gate reads only the status
        assert ChatService(m).ask_about_task(s.id)["id"]


# ---- step 4: two clients, one core: the API and the TUI/CLI path see and drive the same task; restart never replays
from fastapi.testclient import TestClient  # noqa: E402

from agent import api as api_mod  # noqa: E402
from tests.conftest import AUTH  # noqa: E402
from tests.test_agent_api import TOKEN  # noqa: E402


@pytest.fixture
def shared(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("OMNI_API_TOKEN", TOKEN)
    project = tmp_path / "proj"
    project.mkdir()
    (project / "app.py").write_text("x = 1\n", encoding="utf-8")
    db = tmp_path / "h.db"
    manager = SessionManager(client_factory=ScriptedLLM, store=lambda: Store(db))
    monkeypatch.setattr(api_mod, "manager", manager)
    from agent.app import app
    client = TestClient(app, base_url="http://127.0.0.1:8090", headers={**AUTH, "x-omni-token": TOKEN})
    yield client, project, manager, db
    for s in list(manager.sessions.values()):
        manager.stop(s.id)


def tui_for(manager, project):
    from agent.tui_app.service import CoreBackend
    return CoreBackend(model="m:1", workspace=str(project), mode="ask", manager=manager)


@pytest.mark.usefixtures("uncontained")
def test_api_and_tui_see_and_drive_the_same_task(shared):
    client, project, manager, _ = shared
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1",
                                                                         "new_text": "x = 2"})]),
                          ChatReply(content="changed x")]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "set x to 2"}).json()["id"]      # started by the API
    wait_status(manager, sid, {"waiting"})

    tui = tui_for(manager, project)                                                          # seen by the TUI
    assert {"kind": "task", "id": sid, "status": "waiting"}.items() <= next(
        i for i in tui.sessions() if i["id"] == sid).items()
    ask = tui.open({"kind": "task", "id": sid})[-1]
    assert ask.type == "approval.requested" and ask.payload["approval_id"] == manager.get(sid).pending_approval
    with pytest.raises(ValueError, match="another window"):                                  # seen, but not its to approve
        tui.answer(ask.payload["approval_id"], "yes")
    assert client.post(f"/api/agent/sessions/{sid}/approval",
                       json={"answer": "yes", "approval_id": ask.payload["approval_id"]}).status_code == 200

    end = time.time() + 15                                                                   # the API answers the rest
    while manager.get(sid).status != "done" and time.time() < end:
        pid = manager.get(sid).pending_approval
        if manager.get(sid).status == "waiting" and pid:
            client.post(f"/api/agent/sessions/{sid}/approval", json={"answer": "no", "approval_id": pid})
        time.sleep(0.05)
    assert client.get(f"/api/agent/sessions/{sid}").json()["status"] == "done"
    assert next(i for i in tui.sessions() if i["id"] == sid)["status"] == "done"
    api_view = sse(client.get(f"/api/agent/sessions/{sid}/events?format=envelope").text)
    tui_view = [e.to_dict() for e in tui.open({"kind": "task", "id": sid})[1:]]            # [0] is the task text
    assert api_view == tui_view
    assert (Path(manager.get(sid).workspace) / "app.py").read_text(encoding="utf-8") == "x = 2\n"   # its own copy (D-056)


def test_after_a_restart_both_clients_see_an_unfinished_task_as_interrupted_and_nothing_replays(shared):
    client, project, manager, db = shared
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.txt", "content": "hi\n"})])]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "write new.txt"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    manager.get(sid).live_lock.release()   # the old process is gone (a live task elsewhere is never interrupted)

    restarted = SessionManager(client_factory=ScriptedLLM, store=lambda: Store(db))          # the app restarts
    assert sid in [r["id"] for r in restarted.listing()]
    tui = tui_for(restarted, project)
    assert next(i for i in tui.sessions() if i["id"] == sid)["status"] == "interrupted"
    assert tui.open({"kind": "task", "id": sid})[-1].type == "task.state_changed"
    assert restarted.get(sid).status == "interrupted" and not (project / "new.txt").exists()   # never resumed
