"""Repo audit 2026-12-12, findings 1, 2, 3 and 6 (findings 4 and 5 were fixed with R3, `ba0f434`)."""
import os
from pathlib import Path

import pytest

from agent.store import Store
from agent.tools import Toolbox
from tests.test_d038_safeguards import _pending, _settings, mgr  # noqa: F401  (mgr is a fixture)


# ------------------------------------------------------------------ 1: another process opening history
def test_opening_history_elsewhere_leaves_a_live_task_alone(mgr, tmp_path) -> None:
    s = mgr.start("WRITE a.txt", _settings(tmp_path / "w"))
    _pending(mgr, s.id)   # the task is live: it waits for approval
    other = Store(mgr.store.path)   # what the CLI or a terminal app does when it starts
    assert other.interrupt_unfinished() == []
    assert other.session(s.id)["status"] == "waiting"


def test_a_task_whose_process_is_gone_is_still_interrupted(tmp_path) -> None:
    st = Store(tmp_path / "h.db")
    st.save_session({"id": "dead1", "task": "t", "model": "m", "workspace": str(tmp_path), "status": "running"})
    assert st.interrupt_unfinished() == ["dead1"]


# ------------------------------------------------------------------ 2: grep through a symlink
@pytest.mark.skipif(os.name == "nt", reason="symlinks need extra privileges on Windows")
def test_grep_does_not_follow_a_symlink_out_of_the_folder(tmp_path) -> None:
    secret = tmp_path / "outside" / "id_rsa"
    secret.parent.mkdir()
    secret.write_text("PRIVATE KEY\n")
    root = tmp_path / "proj"
    root.mkdir()
    (root / "notes.txt").symlink_to(secret)
    out = Toolbox(root).run("grep", {"pattern": "PRIVATE"}).output
    assert "PRIVATE" not in out


# ------------------------------------------------------------------ 3: task list changing while it is read
class Growing:
    """Reading its status adds a task, as a request thread can do at any moment."""

    def __init__(self, tasks: dict) -> None:
        self.tasks = tasks

    @property
    def status(self) -> str:
        self.tasks[f"new{len(self.tasks)}"] = Growing(self.tasks)
        return "done"


def test_core_busy_survives_a_task_added_while_it_checks(monkeypatch) -> None:
    import omni_desktop
    from agent import api
    tasks: dict = {}
    tasks["a"] = Growing(tasks)
    monkeypatch.setattr(api.manager, "sessions", tasks)
    monkeypatch.setattr(omni_desktop, "windows_open", lambda: 0)
    assert omni_desktop.core_busy() is False


def test_quit_survives_a_task_added_while_it_checks(monkeypatch) -> None:
    from agent import api
    tasks: dict = {}
    tasks["a"] = Growing(tasks)
    monkeypatch.setattr(api.manager, "sessions", tasks)
    with pytest.raises(api.HTTPException) as err:   # not a core here, so Quit says so (400), never crashes
        api.quit_core()
    assert err.value.status_code == 400


# ------------------------------------------------------------------ 6: reading git's own files
def test_read_file_refuses_git_internals(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[remote]\nurl = https://user:token@example.com/r.git\n")
    res = Toolbox(tmp_path).run("read_file", {"path": ".git/config"})
    assert not res.ok and "token" not in res.output


def test_a_task_lock_being_deleted_counts_as_live(monkeypatch) -> None:
    """Windows: opening a file that is being deleted raises PermissionError (the task just ended). Found in a full run
    2026-12-18; before, the error escaped task_is_live and failed the archive/delete call."""
    from agent import proclock

    def busy(self):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(proclock.FileLock, "try_acquire", busy)
    assert proclock.task_is_live("abc") is True
