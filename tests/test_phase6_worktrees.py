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
def test_isolated_task_leaves_user_folder_alone_until_merge(tmp_path):
    r, mgr, s = run(tmp_path)
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 1\n"
    (Path(s.workspace) / "__pycache__").mkdir()
    (Path(s.workspace) / "__pycache__" / "a.pyc").write_bytes(b"junk")   # e.g. left by a test run
    st = mgr.worktree_status(s.id)
    assert st["files"] == ["a.py"] and "+x = 2" in st["diff"] and st["branch"] == f"omni/{s.id}"
    assert ".omni" not in st["diff"]                       # undo backups are never part of the change
    assert mgr.worktree_merge(s.id) == ["a.py"]
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    kinds = [e["kind"] for e in mgr.store.audit_entries(s.id)]
    assert "worktree_merge" in kinds and mgr.store.verify_audit()["ok"]


@pytest.mark.usefixtures("uncontained")
def test_discard_removes_worktree_and_branch_and_is_audited(tmp_path):
    r, mgr, s = run(tmp_path)
    wt = s.workspace
    mgr.worktree_discard(s.id)
    assert not (tmp_path / wt).exists() and f"omni/{s.id}" not in git(r, "branch")
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 1\n"
    assert "worktree_discard" in [e["kind"] for e in mgr.store.audit_entries(s.id)]


@pytest.mark.usefixtures("uncontained")
def test_merge_refused_when_user_folder_has_uncommitted_changes(tmp_path):
    r, mgr, s = run(tmp_path)
    (r / "a.py").write_text("x = 9\n", encoding="utf-8")
    with pytest.raises(ValueError, match="uncommitted"):
        mgr.worktree_merge(s.id)
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 9\n"


@pytest.mark.usefixtures("uncontained")
def test_conflicting_merge_is_cancelled_and_folder_unchanged(tmp_path):
    r, mgr, s = run(tmp_path)
    (r / "a.py").write_text("x = 3\n", encoding="utf-8")
    git(r, "commit", "-qam", "user edit")
    with pytest.raises(RuntimeError, match="conflicts"):
        mgr.worktree_merge(s.id)
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 3\n" and not git(r, "status", "--porcelain").strip()
    assert "error" in [e["decision"] for e in mgr.store.audit_entries(s.id) if e["kind"] == "worktree_merge"]


@pytest.mark.usefixtures("uncontained")
def test_no_merge_or_discard_without_an_audit_log(tmp_path):
    _, mgr, s = run(tmp_path, store=False)
    for f in (mgr.worktree_merge, mgr.worktree_discard):
        with pytest.raises(ValueError, match="audit"):
            f(s.id)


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
    with pytest.raises(ValueError, match="worktree"):
        mgr.worktree_discard(s.id)


@pytest.mark.usefixtures("uncontained")
def test_tui_worktree_merge_asks_first_and_cancel_does_nothing():
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import OmniApp
    from agent.tui_app.review import ConfirmScreen

    async def go():
        app = OmniApp()
        async with app.run_test(size=(160, 30)) as pilot:
            app.slash("/isolate on")
            assert app.backend.isolated and "isolated" in app._status().plain
            app.slash("/worktree")
            assert app.backend.worktree_calls == ["status"]
            app.slash("/worktree merge")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("escape")                       # cancel: nothing merged
            await pilot.pause()
            assert app.backend.worktree_calls == ["status"]
            app.slash("/worktree discard")
            await pilot.pause()
            await pilot.click("#yes")
            await pilot.pause()
            assert app.backend.worktree_calls == ["status", "discard"]
    asyncio.run(go())


@pytest.mark.usefixtures("uncontained")
def test_merge_removes_the_worktree_and_its_branch(tmp_path):
    # audit finding 7 (seen live on Kali): merged tasks left their worktree behind in ~/.config/omni/worktrees
    r, mgr, s = run(tmp_path)
    wt = Path(s.workspace)
    assert mgr.worktree_merge(s.id) == ["a.py"]
    assert not wt.exists() and f"omni/{s.id}" not in git(r, "branch")
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 2\n"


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
