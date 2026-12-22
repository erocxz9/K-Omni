"""Phase 6b: validated workflow definitions run stage by stage, each stage limited to its own tools."""
import time
from typing import Any

import pytest

from agent import workflows
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store
from agent.tools import Toolbox

EDIT = ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})])


class Script:
    """Replies in order; records which tools each model call was offered."""
    replies: list = []
    offered: list = []

    def __init__(self, *a: Any, **k: Any) -> None:
        self.json_mode, self.num_ctx = False, 4096

    def chat(self, messages, tools):
        Script.offered.append({t["function"]["name"] for t in tools})
        return Script.replies.pop(0) if Script.replies else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


@pytest.mark.parametrize("wid", list(workflows.BUILTIN))
def test_builtin_workflows_are_valid_but_not_for_read_only_tasks(wid):
    assert workflows.validate(workflows.BUILTIN[wid], "ask") == []
    assert any("read-only" in e for e in workflows.validate(workflows.BUILTIN[wid], "readonly"))


def test_validator_rejects_unknown_tools_bad_order_and_duplicates():
    bad = {"id": "x", "version": "1", "name": "x", "methodology": 4, "stages": [
        {"id": "b", "tools": ["read_file"], "needs": ["a"]},
        {"id": "a", "tools": ["rm_rf"]},
        {"id": "a", "tools": ["read_file"]}]}
    errs = " | ".join(workflows.validate(bad))
    assert "does not come before" in errs and "unknown tool rm_rf" in errs and "appears twice" in errs


def test_a_stage_cannot_use_a_tool_outside_its_list(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    Script.replies, Script.offered = [EDIT, ChatReply(content="ok")], []
    Agent(Script(), Toolbox(tmp_path), mode="auto", allowed=set(workflows.READ)).run("x")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\n"     # refused even though the model asked
    assert "edit_file" not in Script.offered[0]


def test_workflow_runs_stages_in_order_and_records_them(tmp_path):
    proj = tmp_path / "proj"   # not tmp_path itself: the test config folder lives inside it (finding 4)
    proj.mkdir()
    (proj / "a.py").write_text("x = 1\n", encoding="utf-8")
    Script.replies = [ChatReply(content="findings: a.py sets x = 1"), EDIT, ChatReply(content="fixed")]
    Script.offered = []
    mgr = SessionManager(client_factory=Script, store=Store(tmp_path / "h.db"))
    s = mgr.start("set x to 2", Settings(model="m", workspace=str(proj), mode="auto", max_minutes=1),
                  workflow="test-driven-verify-retry")
    end = time.time() + 20
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.05)
    assert (proj / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert "edit_file" not in Script.offered[0] and "edit_file" in Script.offered[1]
    assert s.agent.max_seconds < 60                            # one time limit for the whole workflow
    wf = s.result["workflow"]
    assert wf["id"] == "test-driven-verify-retry" and [x["id"] for x in wf["stages"]] == ["understand", "implement"]
    assert [e["data"].get("stage") for e in s.events if e["data"].get("stage")][:1] == ["understand"]


def test_start_refuses_unknown_or_too_powerful_workflows(tmp_path):
    mgr = SessionManager(client_factory=Script, store=None)
    tmp_path = tmp_path / "proj"   # the test config folder lives inside the fixture folder (finding 4)
    tmp_path.mkdir()
    with pytest.raises(ValueError, match="unknown workflow"):
        mgr.start("x", Settings(model="m", workspace=str(tmp_path)), workflow="nope")
    with pytest.raises(ValueError, match="read-only"):
        mgr.start("x", Settings(model="m", workspace=str(tmp_path), mode="readonly"), workflow="plan-and-execute")


def test_tui_workflow_command_lists_sets_and_refuses():
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import OmniApp

    async def go():
        app = OmniApp()
        async with app.run_test(size=(160, 30)):
            app.slash("/workflow")
            app.slash("/workflow plan-and-execute")
            assert app.backend.workflow == "plan-and-execute" and "plan-and-execute" in app._status().plain
            app.slash("/workflow nope")
            assert app.backend.workflow == "plan-and-execute"
            app.slash("/workflow off")
            assert app.backend.workflow == ""
            texts = " ".join(m.plain for m in app.query(".msg"))
            assert "understand → implement" in texts and "unknown workflow" in texts
    asyncio.run(go())


def test_answer_starting_with_an_html_like_tag_is_shown_not_hidden():
    pytest.importorskip("textual")
    from rich.console import Console
    from agent.tui_app.app import Msg
    c = Console(width=80, record=True)
    c.print(Msg("assistant", "<finding>\nFiles: calc.py\n</finding>", markdown=True).body)
    out = c.export_text()
    assert "Files: calc.py" in out and "<finding>" in out
