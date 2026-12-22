"""Finding 3: git_commit is refused inside an OMNI-managed worktree (merge makes the commit, with only the files the task
edited), in every mode, and still works in a normal repository under its usual approval."""
import subprocess
from typing import Any

import pytest

from agent import worktrees
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.tools import Toolbox

ID = ["-c", "user.name=t", "-c", "user.email=t@t"]
COMMIT = ChatReply(tool_calls=[ToolCall("git_commit", {"message": "agent commit"})])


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


def run(path, mode):
    asked, events = [], []
    Agent(Script([COMMIT]), Toolbox(path), mode=mode, approver=lambda r: asked.append(r) or True,
          sink=events.append).run("commit")
    return asked, events


@pytest.mark.parametrize("mode", ["auto", "ask"])
@pytest.mark.usefixtures("uncontained")
def test_git_commit_is_refused_in_a_managed_worktree(tmp_path, mode):
    wt = worktrees.create(repo(tmp_path), "t1")
    (wt / "__pycache__").mkdir()
    (wt / "__pycache__" / "a.pyc").write_bytes(b"junk")        # build output the commit tool would have staged
    before = git(wt, "rev-parse", "HEAD")
    asked, _ = run(wt, mode)
    assert git(wt, "rev-parse", "HEAD") == before              # nothing committed, so no junk on the task branch
    assert asked == []                                          # refused before the user is even asked
    assert "managed worktree" in Toolbox(wt).run("git_commit", {"message": "x"}).output


@pytest.mark.usefixtures("uncontained")
def test_git_commit_still_works_in_a_normal_repository(tmp_path):
    r = repo(tmp_path)
    (r / "a.py").write_text("x = 2\n", encoding="utf-8")
    before = git(r, "rev-parse", "HEAD")
    asked, _ = run(r, "ask")
    assert len(asked) == 1                                      # the usual approval still applies
    assert git(r, "rev-parse", "HEAD") != before
