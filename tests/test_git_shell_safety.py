"""Git through run_command (Phase 0 finding C): commands that change git state are asked even in Auto mode, refused in
an OMNI-managed worktree at the execution boundary, and a merge carries only the files the task's tools edited, whatever
the task committed on its own. Every test runs the real path: Agent -> policy -> Toolbox -> subprocess."""
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent import worktrees
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store
from agent.tools import Toolbox

ID = ["-c", "user.name=t", "-c", "user.email=t@t"]


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *ID, *a], capture_output=True, text=True, check=True).stdout


def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


class Script:
    def __init__(self, replies):
        self.json_mode, self.num_ctx, self._r = False, 4096, list(replies)

    def chat(self, messages, tools):
        return self._r.pop(0) if self._r else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


def cmd(c):
    return ChatReply(tool_calls=[ToolCall("run_command", {"command": c})])


def run(path, commands, mode="auto", answer=False):
    asked, events = [], []
    Agent(Script([cmd(c) for c in commands]), Toolbox(path), mode=mode,
          approver=lambda r: asked.append(r) or answer, sink=events.append).run("do it")
    results = [e.message for e in events if e.kind in ("tool_result", "error", "warn")]
    return asked, results


def dirty(path):
    (path / "junk.bin").write_text("generated", encoding="utf-8")


MUTATIONS = ["git add -A", "git commit -am sneaky", "git stash", "git checkout -b other", "git branch -f main HEAD~0",
             "git update-ref refs/heads/x HEAD", "git merge HEAD", "git tag t1", "git rm a.py", "git restore a.py"]


@pytest.mark.parametrize("command", MUTATIONS + ["GIT commit -am sneaky", "git.exe commit -am sneaky",
                                                 f"{Path(sys.executable).parent / 'git.exe'} commit -am sneaky"])
@pytest.mark.usefixtures("uncontained")
def test_auto_mode_asks_before_a_git_change_and_no_means_it_does_not_run(tmp_path, command):
    r = repo(tmp_path)
    dirty(r)
    head, refs = git(r, "rev-parse", "HEAD"), git(r, "show-ref")
    asked, _ = run(r, [command])
    assert len(asked) == 1                                    # asked, although the mode is Auto
    assert git(r, "rev-parse", "HEAD") == head and git(r, "show-ref") == refs
    assert git(r, "status", "--porcelain") == "?? junk.bin\n"   # nothing staged, stashed or removed


@pytest.mark.usefixtures("uncontained")
def test_auto_mode_runs_an_approved_git_change(tmp_path):
    r = repo(tmp_path)
    for k in ("user.name", "user.email"):   # the command runs as typed, and a CI machine has no git identity
        git(r, "config", k, "t@t")
    (r / "a.py").write_text("x = 2\n", encoding="utf-8")
    head = git(r, "rev-parse", "HEAD")
    asked, _ = run(r, ["git commit -am approved"], answer=True)
    assert len(asked) == 1 and git(r, "rev-parse", "HEAD") != head


@pytest.mark.parametrize("command", ["git status", "git diff", "git log --oneline", "git show --stat"])
@pytest.mark.usefixtures("uncontained")
def test_read_only_git_runs_without_asking(tmp_path, command):
    asked, results = run(repo(tmp_path), [command])
    assert asked == [] and results and "exit code 0" in results[0]


@pytest.mark.parametrize("command", ["git status && git commit -am x", "git status ; git commit -am x",
                                     "git status | git commit -am x", "cmd /c git commit -am x",
                                     "powershell -c git commit -am x", "bash -c 'git commit -am x'",
                                     "wsl git commit -am x", "env git commit -am x", "git -C . commit -am x",
                                     "git -c alias.c=commit c -am x"])
def test_chained_and_wrapped_git_changes_never_run(tmp_path, command):
    r = repo(tmp_path)
    (r / "a.py").write_text("x = 2\n", encoding="utf-8")
    head = git(r, "rev-parse", "HEAD")
    run(r, [command], answer=True)                            # even when the user would approve
    assert git(r, "rev-parse", "HEAD") == head


@pytest.mark.parametrize("command", MUTATIONS)
@pytest.mark.usefixtures("uncontained")
def test_managed_worktree_refuses_git_changes_even_when_approved(tmp_path, command):
    r = repo(tmp_path)
    wt = worktrees.create(r, "t1")
    dirty(wt)
    heads = git(r, "show-ref")
    asked, results = run(wt, [command], answer=True)
    assert git(r, "show-ref") == heads                        # no branch of the user's repo moved
    assert any("managed worktree" in x for x in results)
    assert asked == []                                        # refused outright: no question that cannot matter


@pytest.mark.usefixtures("uncontained")
def test_managed_worktree_refuses_the_git_commit_tool_without_asking(tmp_path):
    wt = worktrees.create(repo(tmp_path), "t1")
    dirty(wt)
    asked, events = [], []
    Agent(Script([ChatReply(tool_calls=[ToolCall("git_commit", {"message": "x"})])]), Toolbox(wt), mode="ask",
          approver=lambda r: asked.append(r) or True, sink=events.append).run("do it")
    assert asked == [] and any("managed worktree" in e.message for e in events)


@pytest.mark.usefixtures("uncontained")
def test_managed_worktree_refusal_is_at_the_execution_boundary(tmp_path):
    wt = worktrees.create(repo(tmp_path), "t1")
    out = Toolbox(wt).run("run_command", {"command": "git commit --allow-empty -m direct"}).output
    assert "managed worktree" in out


@pytest.mark.usefixtures("uncontained")
def test_managed_worktree_still_allows_read_only_git(tmp_path):
    wt = worktrees.create(repo(tmp_path), "t1")
    assert "exit code 0" in Toolbox(wt).run("run_command", {"command": "git status"}).output


# ---------------------------------------------------------------- merge isolation
class TaskThatCommitsThroughAScript:
    """Edits a.py with its tools, then runs a script that stages and commits everything (no git in the command)."""
    def __init__(self, *a, **k):
        self.json_mode, self.num_ctx = False, 4096
        script = ("import subprocess\n"
                  "open('junk.bin', 'w').write('generated')\n"
                  "subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', 'add', '-A'])\n"
                  "subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@x', 'commit', '-qm', 'sneaky'])\n")
        self._r = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})]),
                   ChatReply(tool_calls=[ToolCall("write_file", {"path": "tool_commit.py", "content": script})]),
                   cmd("python tool_commit.py"), ChatReply(content="done")]

    def chat(self, messages, tools):
        return self._r.pop(0) if self._r else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


def isolated(tmp_path, client):
    r = repo(tmp_path)
    mgr = SessionManager(client_factory=client, store=Store(tmp_path / "h.db"))
    s = mgr.start("change x", Settings(model="m", workspace=str(r), mode="auto"), isolated=True)
    end = time.time() + 30
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.05)
    return r, mgr, s


@pytest.mark.usefixtures("uncontained")
def test_merge_carries_only_files_the_tools_edited_even_after_a_script_commits(tmp_path):
    r, mgr, s = isolated(tmp_path, TaskThatCommitsThroughAScript)
    assert "sneaky" in git(s.workspace, "log", "--oneline")   # the script did commit on the task branch
    st = mgr.worktree_status(s.id)
    assert st["files"] == ["a.py", "tool_commit.py"]          # what the review shows is what gets merged
    assert mgr.worktree_merge(s.id) == ["a.py", "tool_commit.py"]
    assert (r / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert not (r / "junk.bin").exists() and not (r / ".omni").exists()   # no generated file, no undo backup
    assert sorted(git(r, "ls-files").split()) == ["a.py", "tool_commit.py"]
    assert f"omni/{s.id}" not in git(r, "branch")


@pytest.mark.usefixtures("uncontained")
def test_merge_refuses_to_overwrite_an_untracked_user_file_and_says_so(tmp_path):
    class AddsNewFile(TaskThatCommitsThroughAScript):
        def __init__(self, *a, **k):
            super().__init__()
            self._r = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.py", "content": "task\n"})]),
                       ChatReply(content="done")]
    r, mgr, s = isolated(tmp_path, AddsNewFile)
    (r / "new.py").write_text("my own work\n", encoding="utf-8")
    with pytest.raises(ValueError, match="untracked.*new.py"):
        mgr.worktree_merge(s.id)
    assert (r / "new.py").read_text(encoding="utf-8") == "my own work\n"
    assert Path(s.workspace).exists()                         # the task's copy is kept, so nothing is lost
