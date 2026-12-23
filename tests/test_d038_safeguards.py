"""D-038: the model is free for others while a task waits for approval, guarded by
(1) file pre-image binding, (2) single-use approval ids, (3) a per-folder write lease, and
(4) never more than one model call at a time."""
import threading
import time
from pathlib import Path

import pytest

from agent import settings as settings_store
from agent.chat import ChatService
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.service import ApprovalMismatch, SessionManager
from agent.store import Store
from agent.tools import Toolbox


# ------------------------------------------------------------------ (1) pre-image binding, at the agent loop
class Scripted:
    """Asks for one write, then finishes."""
    json_mode, num_ctx = False, 4096

    def __init__(self, call: ToolCall) -> None:
        self.calls = [call]

    def chat(self, messages, tools):
        if self.calls:
            return ChatReply(content="", tool_calls=[self.calls.pop(0)])
        return ChatReply(content="done")

    def assistant_message(self, r):
        return {"role": "assistant", "content": r.content}

    def tool_result_message(self, n, o):
        return {"role": "tool", "content": o}


def _agent(tmp_path, call, during_approval):
    events, seen = [], []

    def approver(req):
        seen.append(req)
        during_approval()          # someone changes the folder while the user reviews
        return True
    a = Agent(Scripted(call), Toolbox(tmp_path), mode="ask", approver=approver,
              sink=lambda e: events.append(e), max_steps=4, overview=False)
    return a, events, seen


def test_write_refused_when_the_file_changed_after_the_preview(tmp_path: Path) -> None:
    f = tmp_path / "app.py"
    f.write_text("x = 1\n", encoding="utf-8")
    call = ToolCall("write_file", {"path": "app.py", "content": "x = 2\n"})
    a, events, _ = _agent(tmp_path, call, lambda: f.write_text("x = 99  # user edit\n", encoding="utf-8"))
    a.run("change x")
    assert f.read_text(encoding="utf-8") == "x = 99  # user edit\n"            # the newer content survives
    assert not any(e.kind == "op_started" for e in events)                      # nothing ran
    assert any(e.kind == "warn" and "changed since" in e.message for e in events)


def test_write_refused_when_a_new_file_appeared_after_the_preview(tmp_path: Path) -> None:
    f = tmp_path / "new.py"
    call = ToolCall("write_file", {"path": "new.py", "content": "mine\n"})
    a, events, _ = _agent(tmp_path, call, lambda: f.write_text("theirs\n", encoding="utf-8"))
    a.run("create new.py")
    assert f.read_text(encoding="utf-8") == "theirs\n"
    assert not any(e.kind == "op_started" for e in events)


def test_unchanged_file_is_written_after_approval(tmp_path: Path) -> None:
    f = tmp_path / "app.py"
    f.write_text("x = 1\n", encoding="utf-8")
    call = ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})
    a, events, _ = _agent(tmp_path, call, lambda: None)
    a.run("change x")
    assert f.read_text(encoding="utf-8") == "x = 2\n"
    assert any(e.kind == "op_started" for e in events)


def test_action_hash_binds_the_file_content(tmp_path: Path) -> None:
    f = tmp_path / "app.py"
    hashes = []
    for content in ("x = 1\n", "x = 1 \n"):
        f.write_text(content, encoding="utf-8")
        call = ToolCall("write_file", {"path": "app.py", "content": "x = 2\n"})
        a, _, seen = _agent(tmp_path, call, lambda: None)
        a.mode = "ask"
        a.run("w")
        hashes.append(seen[0].action_hash)
    assert hashes[0] != hashes[1]


# ------------------------------------------------------------------ service-level helpers
class Model:
    """Fake model shared by all tasks and chat: records overlapping calls; each task writes one file."""
    active = 0
    max_active = 0
    lock = threading.Lock()
    delay = 0.05

    def __init__(self, **_):
        self.json_mode, self.num_ctx = False, 4096
        self.step = 0

    def chat(self, messages, tools):
        with Model.lock:
            Model.active += 1
            Model.max_active = max(Model.max_active, Model.active)
        try:
            time.sleep(Model.delay)
            if not tools:
                return ChatReply(content="chat answer")
            self.step += 1
            task = next(m["content"] for m in messages if m["role"] == "user")
            name = task.splitlines()[0].split()[-1]   # first line: the task (a file list follows)
            if self.step == 1 and not task.startswith("READ"):
                return ChatReply(content="", tool_calls=[ToolCall("write_file", {"path": name, "content": "ok\n"})])
            return ChatReply(content="done")
        finally:
            with Model.lock:
                Model.active -= 1

    def assistant_message(self, r):
        return {"role": "assistant", "content": r.content}

    def tool_result_message(self, n, o):
        return {"role": "tool", "content": o}


@pytest.fixture()
def mgr(tmp_path):
    Model.active = Model.max_active = 0
    m = SessionManager(client_factory=Model, store=Store(tmp_path / "h.db"))
    yield m
    for s in list(m.sessions.values()):
        m.stop(s.id)


def _settings(folder: Path, mode="ask"):
    folder.mkdir(exist_ok=True)
    return settings_store.Settings(model="m", workspace=str(folder), mode=mode, max_steps=4)


def _wait(m, sid, statuses, timeout=20.0):   # Windows CI runners are slow
    end = time.time() + timeout
    while time.time() < end:
        if m.get(sid).status in statuses:
            return m.get(sid)
        time.sleep(0.02)
    raise AssertionError(f"{sid} stayed {m.get(sid).status}, wanted {statuses}")


def _pending(m, sid, timeout=20.0) -> str:
    """The id the task is waiting on (set just after its status turns to waiting)."""
    end = time.time() + timeout
    while time.time() < end:
        pid = m.get(sid).pending_approval
        if pid:
            return pid
        time.sleep(0.02)
    raise AssertionError(f"{sid} has no pending approval")


# ------------------------------------------------------------------ (2) single-use approval ids
def test_an_approval_id_works_once(mgr, tmp_path) -> None:
    s = mgr.start("write a.py", _settings(tmp_path / "p"))
    _wait(mgr, s.id, {"waiting"})
    pid = _pending(mgr, s.id)
    mgr.answer(s.id, "yes", pid)
    with pytest.raises((ApprovalMismatch, ValueError)):
        mgr.answer(s.id, "yes", pid)
    _wait(mgr, s.id, {"done"})


# ------------------------------------------------------------------ (4) model shared while waiting
def test_chat_works_while_a_task_waits_for_approval(mgr, tmp_path) -> None:
    s = mgr.start("write a.py", _settings(tmp_path / "p"))
    _wait(mgr, s.id, {"waiting"})
    chat = ChatService(mgr)
    conv = chat.create("q")
    t0 = time.time()
    out = chat.send(conv["id"], "hello?", _settings(tmp_path / "p"))
    assert out["reply"]["content"] == "chat answer" and time.time() - t0 < 1.0
    mgr.answer(s.id, "yes", _pending(mgr, s.id))
    assert _wait(mgr, s.id, {"done"}).status == "done"
    assert Model.max_active == 1


def test_a_task_in_another_folder_runs_while_the_first_waits(mgr, tmp_path) -> None:
    a = mgr.start("write a.py", _settings(tmp_path / "p1"))
    _wait(mgr, a.id, {"waiting"})
    b = mgr.start("write b.py", _settings(tmp_path / "p2"))
    _wait(mgr, b.id, {"waiting"})                         # reached its own approval: it used the model
    for sid in (a.id, b.id):
        mgr.answer(sid, "yes", _pending(mgr, sid))
    _wait(mgr, a.id, {"done"})
    _wait(mgr, b.id, {"done"})
    assert Model.max_active == 1                          # never two model calls at once


# ------------------------------------------------------------------ (3) per-folder write lease
@pytest.mark.usefixtures("uncontained")
def test_a_second_writing_task_in_the_same_folder_waits_for_the_first(mgr, tmp_path) -> None:
    folder = tmp_path / "p"
    a = mgr.start("write a.py", _settings(folder))
    _wait(mgr, a.id, {"waiting"})
    b = mgr.start("write b.py", _settings(folder))
    time.sleep(0.5)
    assert mgr.get(b.id).status == "queued"               # blocked by the lease, not by the model
    assert not (folder / "b.py").exists()
    mgr.answer(a.id, "yes", _pending(mgr, a.id))
    _wait(mgr, a.id, {"done"})
    # b starts after a.py exists, so OMNI now sees a Python project and also asks before the final test run
    answered = set()   # ids are single-use: the status may still say "waiting" just after an answer
    end = time.time() + 30   # b also runs the project's real tests; slow under a loaded suite
    while mgr.get(b.id).status != "done" and time.time() < end:
        pid = mgr.get(b.id).pending_approval
        if mgr.get(b.id).status == "waiting" and pid and pid not in answered:
            answered.add(pid)
            mgr.answer(b.id, "yes", pid)
        time.sleep(0.05)
    assert mgr.get(b.id).status == "done"
    assert (folder / "a.py").exists() and (folder / "b.py").exists()


def test_nested_folders_share_one_write_lease(mgr, tmp_path) -> None:
    parent = tmp_path / "p"
    a = mgr.start("write a.py", _settings(parent))
    _wait(mgr, a.id, {"waiting"})
    b = mgr.start("write b.py", _settings(parent / "sub"))     # inside A's folder
    time.sleep(0.5)
    assert mgr.get(b.id).status == "queued"
    mgr.stop(b.id)
    _wait(mgr, b.id, {"stopped"})


def test_a_read_only_task_in_the_same_folder_is_not_blocked(mgr, tmp_path) -> None:
    folder = tmp_path / "p"
    a = mgr.start("write a.py", _settings(folder))
    _wait(mgr, a.id, {"waiting"})
    r = mgr.start("READ look at a.py", _settings(folder, mode="readonly"))
    assert _wait(mgr, r.id, {"done"}).status == "done"
    mgr.answer(a.id, "yes", _pending(mgr, a.id))
    _wait(mgr, a.id, {"done"})


# ------------------------------------------------------------------ Stop and lock bookkeeping
def test_stop_while_waiting_releases_everything(mgr, tmp_path) -> None:
    folder = tmp_path / "p"
    a = mgr.start("write a.py", _settings(folder))
    _wait(mgr, a.id, {"waiting"})
    t0 = time.time()
    mgr.stop(a.id)
    assert _wait(mgr, a.id, {"stopped"}).status == "stopped" and time.time() - t0 < 1.0
    assert not (folder / "a.py").exists()
    assert mgr._lock.acquire(timeout=1)                   # the model lock is free
    mgr._lock.release()
    b = mgr.start("write b.py", _settings(folder))        # and so is the folder
    _wait(mgr, b.id, {"waiting"})


def test_resume_waits_for_the_model_and_stop_still_works_then(mgr, tmp_path) -> None:
    a = mgr.start("write a.py", _settings(tmp_path / "p"))
    _wait(mgr, a.id, {"waiting"})
    assert mgr._lock.acquire(timeout=1)                   # someone else is using the model now
    try:
        mgr.answer(a.id, "yes", _pending(mgr, a.id))
        time.sleep(0.4)
        assert mgr.get(a.id).status in ("queued", "running")
        mgr.stop(a.id)
        assert _wait(mgr, a.id, {"stopped"}).status == "stopped"
    finally:
        mgr._lock.release()
