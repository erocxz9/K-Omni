"""Fixes from the qwen3:4b baseline: step cap, thinking switch, timeout retry, test verification before 'done'."""
import json
from pathlib import Path
from unittest.mock import patch

from agent.llm import ChatReply, LLMTimeout, OllamaClient, ToolCall
from agent.loop import Agent
from agent.tools import Toolbox
from benchmarks.fake import ScriptedLLM
from benchmarks.harness import load_tasks, run_benchmark


class Script(ScriptedLLM):
    def __init__(self, replies) -> None:
        super().__init__([])
        self.script = list(replies)

    def chat(self, messages, tools):
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_ollama_payload_caps_step_and_disables_thinking() -> None:
    seen = {}

    def fake_post(self, path, payload):
        seen.update(payload)
        return {"message": {"content": "ok"}}

    with patch.object(OllamaClient, "_post", fake_post):
        OllamaClient(model="m", think="off").chat([{"role": "user", "content": "x"}], [])
    assert seen["think"] is False and seen["options"]["num_predict"] == 4096 and seen["keep_alive"] == "30m"
    seen.clear()
    with patch.object(OllamaClient, "_post", fake_post):
        OllamaClient(model="m", think="default", num_predict=0).chat([{"role": "user", "content": "x"}], [])
    assert "think" not in seen and "num_predict" not in seen["options"]


def test_timeout_retried_once(tmp_path: Path) -> None:
    llm = Script([LLMTimeout("slow"), ChatReply(content="done")])
    assert Agent(llm, Toolbox(tmp_path), mode="auto").run("t").status == "done"
    llm = Script([LLMTimeout("slow"), LLMTimeout("slow again")])
    assert Agent(llm, Toolbox(tmp_path), mode="auto").run("t").status == "error"


def test_verifier_sends_model_back_when_tests_fail(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    llm = Script([
        ChatReply(content="I fixed it."),  # premature: tests still fail
        ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})]),
        ChatReply(content="Now fixed."),
    ])
    state = {"calls": 0}

    def verify():
        state["calls"] += 1
        ok = (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 2\n"
        return ok, "" if ok else "FAIL: expected x == 2"

    result = Agent(llm, Toolbox(tmp_path), mode="auto", verifier=verify).run("make x 2")
    assert result.status == "done" and result.summary == "Now fixed." and state["calls"] == 2


def test_verifier_gives_up_after_retries(tmp_path: Path) -> None:
    llm = Script([ChatReply(content="done")] * 4)
    result = Agent(llm, Toolbox(tmp_path), mode="auto", verifier=lambda: (False, "FAIL")).run("t")
    assert result.status == "done"  # reported as done by the model; the benchmark check still grades it a fail


def test_benchmark_records_agent_summary() -> None:
    tasks = load_tasks(languages=["python"])[:1]
    out = run_benchmark(tasks, lambda t: ScriptedLLM(t.reference), "fake", progress=lambda m: None)
    r = next(iter(out["results"].values()))
    assert r["status"] == "pass" and r["agent_summary"]


def test_truncated_reply_is_not_final(tmp_path: Path) -> None:
    llm = Script([ChatReply(content="Okay, let me think about", truncated=True), ChatReply(content="done")])
    result = Agent(llm, Toolbox(tmp_path), mode="auto").run("t")
    assert result.status == "done" and result.summary == "done" and result.steps == 2
    llm = Script([ChatReply(content="hmm", truncated=True)] * 5)
    assert Agent(llm, Toolbox(tmp_path), mode="auto").run("t").status == "error"
