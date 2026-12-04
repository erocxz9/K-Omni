"""Scripted fake model for CI (AC-12): reads the file, applies the task's reference edit, runs tests, finishes."""
from typing import Any

from agent.llm import ChatReply, ToolCall


class ScriptedLLM:
    json_mode = False
    num_ctx = 4096

    def __init__(self, reference: list[dict[str, str]], test_command: str = "") -> None:
        script: list[ChatReply] = []
        for edit in reference:
            script.append(ChatReply(tool_calls=[ToolCall("read_file", {"path": edit["path"]})]))
            script.append(ChatReply(tool_calls=[ToolCall("edit_file", {"path": edit["path"], "old_text": edit["old"],
                                                                       "new_text": edit["new"]})]))
        if test_command:
            script.append(ChatReply(tool_calls=[ToolCall("run_command", {"command": test_command})]))
        script.append(ChatReply(content="Applied the fix and ran the tests."))
        self.script = script
        self.totals = {"prompt_tokens": 0, "gen_tokens": 10 * len(script), "gen_ns": int(1e8) * len(script), "calls": 0}

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        self.totals["calls"] += 1
        return self.script.pop(0) if self.script else ChatReply(content="done")

    def assistant_message(self, reply: ChatReply) -> dict[str, Any]:
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name: str, output: str) -> dict[str, Any]:
        return {"role": "tool", "content": output}
