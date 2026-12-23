"""Phase 6a: a task can run in its own git worktree; merge and discard are audited and leave the user's folder safe."""
import subprocess
from pathlib import Path
import time
from typing import Any

import pytest

from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store

ID = ["-c", "user.name=t", "-c", "user.email=t@t"]


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *ID, *a], capture_output=True, text=True, check=True).stdout


class Edit:
    def __init__(self, *a: Any, **k: Any) -> None:
        self.json_mode, self.num_ctx = False, 4096
        self._r = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1",
                                                                "new_text": "x = 2"})]), ChatReply(content="done")]

    def chat(self, messages, tools):
        return self._r.pop(0) if self._r else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def run(tmp_path, store=True):
    r = repo(tmp_path)
    mgr = SessionManager(client_factory=Edit, store=Store(tmp_path / "h.db") if store else None)
    s = mgr.start("change x", Settings(model="m", workspace=str(r), mode="auto"), isolated=True)
    end = time.time() + 20
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.05)
    return r, mgr, s


@pytest.mark.usefixtures("uncontained")
def test_task_list_shows_which_finished_tasks_still_keep_their_own_copy(tmp_path):
    from agent.tui_app.service import CoreBackend
    _, mgr, s = run(tmp_path)
    assert {r["id"]: r["kept_copy"] for r in mgr.listing()}[s.id] is True
    tui = CoreBackend("m", str(tmp_path), manager=mgr)
    s.title = "add input validation to the parser module"   # longer than the picker shows
    assert "copy kept" in next(i["title"] for i in tui.sessions() if i["id"] == s.id)[:40]   # Ctrl+S shows 40 chars
    mgr.worktree_discard(s.id)
    assert {r["id"]: r["kept_copy"] for r in mgr.listing()}[s.id] is False


def test_normal_tasks_have_no_worktree_actions(tmp_path):
    r = repo(tmp_path)
    mgr = SessionManager(client_factory=Edit, store=Store(tmp_path / "h.db"))
    s = mgr.start("change x", Settings(model="m", workspace=str(r), mode="auto"))
    end = time.time() + 20
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.05)
    with pytest.raises(ValueError, match="no copy of its own"):
        mgr.worktree_discard(s.id)


@pytest.mark.usefixtures("uncontained")
def test_approval_in_an_isolated_task_does_not_say_your_project_folder(tmp_path):
    r = repo(tmp_path)
    mgr = SessionManager(client_factory=Edit, store=Store(tmp_path / "h.db"))
    s = mgr.start("change x", Settings(model="m", workspace=str(r), mode="ask"), isolated=True)
    end = time.time() + 20
    while not s.pending_approval and time.time() < end:
        time.sleep(0.05)
    reason = [e for e in s.events if e["kind"] == "approval"][-1]["data"]["reason"]
    mgr.stop(s.id)
    assert "your project folder" not in reason and "copy" in reason
