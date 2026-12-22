"""Phase 4 (approval/review) core pieces: the approval event says why, the final test result is reported either way,
and a read-only review shows exactly what a task changed (live and from history)."""
import pytest
import time
from typing import Any

from agent.demo import create_demo_project
from agent.languages import detect
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.service import SessionManager, project_verifier
from agent.settings import Settings
from agent.store import Store
from agent.tools import Toolbox


class Scripted:
    script: list = []

    def __init__(self, *a: Any, **k: Any) -> None:
        self.json_mode, self.num_ctx, self._r = False, 4096, list(type(self).script)

    def chat(self, messages, tools):
        return self._r.pop(0) if self._r else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


FIX = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "calc.py", "old_text": "return a - b",
                                                    "new_text": "return a + b"})]),
       ChatReply(tool_calls=[ToolCall("edit_file", {"path": "calc.py", "old_text": "return sum(numbers) / (len(numbers) + 1)",
                                                    "new_text": "return sum(numbers) / len(numbers)"})]),
       ChatReply(content="Fixed add and average.")]


def events_of(agent_run):
    seen = []
    return seen


def test_approval_event_carries_the_policy_reason(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    seen = []
    Scripted.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1",
                                                                   "new_text": "x = 2"})]), ChatReply(content="ok")]
    Agent(Scripted(), Toolbox(tmp_path), mode="ask", approver=lambda r: False, sink=seen.append).run("x")
    ev = next(e for e in seen if e.kind == "approval")
    assert ev.data.get("reason")


@pytest.mark.usefixtures("uncontained")
def test_passing_final_test_check_is_reported(tmp_path):
    create_demo_project(tmp_path)
    src = (tmp_path / "calc.py").read_text(encoding="utf-8")
    Scripted.script = FIX if "len(numbers) + 1" in src else FIX[:1] + FIX[2:]
    seen, box = [], Toolbox(tmp_path)
    r = Agent(Scripted(), box, mode="auto", sink=seen.append, verifier=project_verifier(box, detect(tmp_path))).run("fix")
    checks = [e for e in seen if e.data.get("tests") in ("passed", "failed")]
    assert r.status == "done" and checks and checks[-1].data["tests"] == "passed", (r.status, [e.message for e in seen])


def wait(s, end=10):
    t = time.time() + end
    while s.status not in ("done", "needs_review", "error", "stopped") and time.time() < t:
        time.sleep(0.02)


def test_review_shows_exact_diff_live_and_from_history(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "a.py").write_text("x = 1\n", encoding="utf-8")
    Scripted.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1",
                                                                   "new_text": "x = 2"})]),
                       ChatReply(tool_calls=[ToolCall("write_file", {"path": "new.txt", "content": "hi\n"})]),
                       ChatReply(content="ok")]
    mgr = SessionManager(client_factory=Scripted, store=Store(tmp_path / "h.db"))
    s = mgr.start("change", Settings(model="m:1", workspace=str(proj), mode="auto"))
    wait(s)
    live = {r["path"]: r["diff"] for r in mgr.review(s.id)}
    assert "-x = 1" in live["a.py"] and "+x = 2" in live["a.py"] and "+hi" in live["new.txt"]
    end = time.time() + 20   # status turns "done" just before history is written; a slow runner can read too early
    while not (mgr.store.session(s.id) or {}).get("finished") and time.time() < end:
        time.sleep(0.02)
    fresh = SessionManager(client_factory=Scripted, store=Store(tmp_path / "h.db"))   # after a restart
    stored = {r["path"]: r["diff"] for r in fresh.review(s.id)}
    assert stored == live
    assert (proj / "a.py").read_text() == "x = 2\n"   # review never changes files


def test_review_refuses_paths_outside_the_folder(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    mgr = SessionManager(client_factory=Scripted, store=Store(tmp_path / "h.db"))
    Scripted.script = [ChatReply(content="nothing")]
    s = mgr.start("look", Settings(model="m:1", workspace=str(proj), mode="auto"))
    wait(s)
    s.result = {**(s.result or {}), "changed_files": ["../outside.txt"]}   # tampered record
    (tmp_path / "outside.txt").write_text("secret", encoding="utf-8")
    assert all("secret" not in r["diff"] for r in mgr.review(s.id))
