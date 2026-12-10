"""Phase 3: the Textual app's CoreBackend drives the real SessionManager (scripted model, temp history DB)."""
import threading
from typing import Any

import pytest

from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.store import Store
from agent.tui_app.events import Adapter, sanitize
from agent.tui_app.service import CoreBackend


class Scripted:
    script: list[ChatReply] = []
    seen_tools: list[Any] = []

    def __init__(self, **_: Any) -> None:
        self.json_mode, self.num_ctx = False, 4096
        self._replies = list(type(self).script)

    def chat(self, messages, tools):
        type(self).seen_tools.append(tools)
        return self._replies.pop(0) if self._replies else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "app.py").write_text("x = 1\n", encoding="utf-8")
    store = Store(tmp_path / "h.db")
    mgr = SessionManager(client_factory=Scripted, store=store)
    Scripted.seen_tools = []
    return CoreBackend("m:1", str(proj), "ask", manager=mgr), proj, store


def edit_script():
    return [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})]),
            ChatReply(content="Changed x.")]


def run_answering(backend, answer):
    """Run a task; answer each approval request with `answer` (or stop on 'stop')."""
    seen = []

    def emit(env):
        seen.append(env)
        if env.type == "approval.requested":
            def reply():
                if answer == "stop":
                    backend.stop()
                else:
                    backend.answer(env.payload["approval_id"], answer)
            threading.Timer(0.05, reply).start()
    backend.run("make x 2", emit)
    return seen


def test_approved_edit_runs_through_core_and_is_audited(core):
    backend, proj, store = core
    Scripted.script = edit_script()
    seen = run_answering(backend, "yes")
    types = [e.type for e in seen]
    assert "approval.requested" in types and "tool.started" in types and types[-1] == "task.state_changed"
    assert (proj / "app.py").read_text() == "x = 2\n"
    assert backend.last_status == "done"
    assert any(a["kind"] == "approval" for a in store.audit_entries(backend.sid))  # audit journal written
    assert store.transitions(backend.sid)  # lifecycle recorded in history


def test_declined_edit_leaves_file(core):
    backend, proj, _ = core
    Scripted.script = edit_script()
    run_answering(backend, "no")
    assert (proj / "app.py").read_text() == "x = 1\n"


def test_stop_while_waiting_ends_stopped(core):
    backend, proj, _ = core
    Scripted.script = edit_script()
    run_answering(backend, "stop")
    assert backend.last_status == "stopped"
    assert (proj / "app.py").read_text() == "x = 1\n"


def test_wrong_approval_id_is_refused_by_core(core):
    backend, _, _ = core
    Scripted.script = edit_script()
    errors = []

    def emit(env):
        if env.type == "approval.requested":
            def bad():
                try:
                    backend.answer("forged-id", "yes")
                except Exception as exc:
                    errors.append(exc)
                backend.answer(env.payload["approval_id"], "no")
            threading.Timer(0.05, bad).start()
    backend.run("make x 2", emit)
    assert errors and "out of date" in str(errors[0])


def test_chat_never_gets_tools(core):
    backend, proj, _ = core
    backend.chat = True
    Scripted.script = [ChatReply(content="hello")]
    seen = []
    backend.run("hi", seen.append)
    assert seen[-1].type == "assistant.final" and "hello" in seen[-1].message
    assert Scripted.seen_tools == [[]]
    assert (proj / "app.py").read_text() == "x = 1\n"


def test_adapter_drops_replayed_events_and_strips_control_codes():
    a = Adapter("s1")
    evs = [{"seq": 0, "kind": "info", "message": "a\x1b[31mred\x1b]0;title\x07", "time": 1},
           {"seq": 1, "kind": "final", "message": "ok", "time": 2}]
    first = a.feed(evs)
    assert [e.sequence for e in first] == [0, 1] and first[0].message == "ared"
    assert a.feed(evs) == []       # replay after reconnect: nothing twice
    assert first[1].event_id == "s1:1" and first[1].type == "assistant.final"
    assert sanitize("ok\tline\nnext\x07") == "ok\tline\nnext"


def test_bad_workspace_reports_error_not_crash(tmp_path):
    b = CoreBackend("m:1", str(tmp_path / "missing"), manager=SessionManager(client_factory=Scripted, store=None))
    seen = []
    b.run("x", seen.append)
    assert seen and seen[0].type == "error"


def test_app_approval_modal_drives_core(core):
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import ApprovalModal, Composer, OmniApp
    backend, proj, _ = core
    Scripted.script = edit_script()

    async def go():
        app = OmniApp(backend, demo=False)
        async with app.run_test(size=(100, 30)) as pilot:
            app.post_message(Composer.Submitted("make x 2"))
            import time as _t
            deadline = _t.monotonic() + 30
            while not isinstance(app.screen, ApprovalModal) and _t.monotonic() < deadline:
                await pilot.pause(0.05)
            assert isinstance(app.screen, ApprovalModal)
            await pilot.pause(0.1)
            assert "x = 2" in str(app.screen.query_one("#diff").render())  # exact change shown
            import time as _t
            deadline = _t.monotonic() + 30   # approve every request (the edit, then the final test run)
            while app.busy and _t.monotonic() < deadline:
                if isinstance(app.screen, ApprovalModal):
                    await pilot.press("y")
                await pilot.pause(0.05)
            assert not app.busy
    asyncio.run(go())
    assert (proj / "app.py").read_text() == "x = 2\n"


def test_quit_while_waiting_for_approval_stops_task(core):
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import ApprovalModal, Composer, OmniApp
    backend, proj, _ = core
    Scripted.script = edit_script()

    async def go():
        app = OmniApp(backend, demo=False)
        async with app.run_test(size=(100, 30)) as pilot:
            app.post_message(Composer.Submitted("make x 2"))
            for _ in range(100):
                await pilot.pause(0.05)
                if isinstance(app.screen, ApprovalModal):
                    break
            app.exit()
    asyncio.run(asyncio.wait_for(go(), 20))
    for _ in range(100):
        if backend.manager.get(backend.sid).status == "stopped":
            break
        import time
        time.sleep(0.05)
    assert backend.manager.get(backend.sid).status == "stopped"
    assert (proj / "app.py").read_text() == "x = 1\n"


def test_session_memory_lists_and_reopens_tasks_and_chats(core):
    backend, proj, _ = core
    Scripted.script = edit_script()
    run_answering(backend, "yes")
    task_id = backend.sid
    backend.chat = True
    Scripted.script = [ChatReply(content="hi there")]
    backend.run("hello", lambda e: None)
    chat_id = backend.conversation
    items = backend.sessions()
    kinds = {(i["kind"], i["id"]) for i in items}
    assert ("task", task_id) in kinds and ("chat", chat_id) in kinds
    backend.new()
    replay = backend.open(next(i for i in items if i["id"] == chat_id))
    assert backend.chat and backend.conversation == chat_id
    assert [e.type for e in replay] == ["user.message", "assistant.final"] and "hi there" in replay[1].message
    replay = backend.open(next(i for i in items if i["id"] == task_id))
    assert not backend.chat and replay[0].message == "make x 2"
    assert any(e.type == "tool.started" for e in replay)


def test_new_chat_is_titled_from_first_message(core):
    backend, _, store = core
    backend.chat = True
    Scripted.script = [ChatReply(content="ok")]
    backend.run("How do fixtures work?", lambda e: None)
    assert store.conversation(backend.conversation)["title"] == "How do fixtures work?"


def test_answer_given_the_instant_the_approval_event_appears_is_accepted(core):
    """Race found by the flaky modal test: the event was published before the core recorded which approval id it
    would accept, so a fast answer was refused and the task waited forever."""
    backend, proj, _ = core
    mgr = backend.manager
    Scripted.script = edit_script()
    errors = []
    original = mgr._record

    def record_and_answer(s, event):
        original(s, event)
        if event["kind"] == "approval":
            try:
                mgr.answer(s.id, "yes", event["data"]["approval_id"])  # answer inside publication: fastest possible
            except Exception as exc:
                errors.append(exc)
    mgr._record = record_and_answer
    s = mgr.start("make x 2", backend.settings())
    end = __import__("time").time() + 10
    while s.status not in ("done", "needs_review", "error", "stopped") and __import__("time").time() < end:
        __import__("time").sleep(0.02)
    assert errors == [] and s.status in ("done", "needs_review")
    assert (proj / "app.py").read_text() == "x = 2\n"
