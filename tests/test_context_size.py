"""The context: what one file read may use of it, what trimming counts, and the size OMNI picks for a computer."""
import json

import pytest

from agent import gpu
from agent import settings as settings_store
from agent.llm import ChatReply, OllamaClient, ToolCall
from agent.loop import Agent, compact_messages
from agent.providers import OpenAICompatClient
from agent.tools import Toolbox
from benchmarks.fake import ScriptedLLM

GB = 1024 ** 3
QWEN35 = {"qwen35.block_count": 32, "qwen35.attention.head_count_kv": 4, "qwen35.attention.key_length": 256,
          "qwen35.full_attention_interval": 4}
QWEN3_17 = {"qwen3.block_count": 28, "qwen3.attention.head_count_kv": 8, "qwen3.attention.key_length": 128}


# ---------------------------------------------------------------- one read never fills the context
class Reader(ScriptedLLM):
    """Reads what it is told to and keeps what it was sent."""
    assistant_message, json_mode = OllamaClient.assistant_message, False   # the calls are part of what is sent

    def __init__(self, num_ctx: int, *calls: ToolCall) -> None:
        super().__init__([])
        self.num_ctx, self.calls, self.got = num_ctx, list(calls), []

    def chat(self, messages, tools):
        if messages[-1]["role"] == "tool":
            self.got.append(messages[-1]["content"])
        return ChatReply(tool_calls=[self.calls.pop(0)]) if self.calls else ChatReply(content="done")


def test_a_long_file_is_read_in_parts_that_fit(tmp_path) -> None:
    lines = [f"line {n} " + "x" * 60 for n in range(1, 301)]
    (tmp_path / "long.py").write_text("\n".join(lines), encoding="utf-8")
    llm = Reader(4096, ToolCall("read_file", {"path": "long.py", "max_lines": 1000}))
    Agent(llm, Toolbox(tmp_path), mode="auto").run("t")
    first = llm.got[0]
    assert len(first) < 4096 * 3 * 0.5                       # room is left for the rest of the conversation
    assert first.splitlines()[1] == lines[0]                 # the start of the file is what comes first
    last = int(first.split("lines 1-")[1].split(" ")[0])     # the header names the lines that are really there
    assert first.splitlines()[last] == lines[last - 1] and f"start_line={last + 1}" in first

    llm = Reader(4096, ToolCall("read_file", {"path": "long.py", "start_line": last + 1}))
    Agent(llm, Toolbox(tmp_path), mode="auto").run("t")
    assert llm.got[0].splitlines()[1] == lines[last]         # nothing is lost between the parts


def test_a_larger_context_reads_more_at_once_and_a_short_file_is_whole(tmp_path) -> None:
    (tmp_path / "long.py").write_text("\n".join("x" * 70 for _ in range(150)), encoding="utf-8")
    llm = Reader(16384, ToolCall("read_file", {"path": "long.py"}))
    Agent(llm, Toolbox(tmp_path), mode="auto").run("t")
    assert "lines 1-150 of 150" in llm.got[0] and "start_line" not in llm.got[0]


def test_one_very_long_line_and_long_lists_are_cut_with_a_note(tmp_path) -> None:
    (tmp_path / "min.js").write_text("a" * 100_000, encoding="utf-8")
    for n in range(200):
        (tmp_path / f"a_rather_long_file_name_to_fill_the_list_{n:03}.txt").write_text("find me", encoding="utf-8")
    llm = Reader(4096, ToolCall("read_file", {"path": "min.js"}), ToolCall("list_files", {}),
                 ToolCall("grep", {"pattern": "find me", "max_results": 200}))
    Agent(llm, Toolbox(tmp_path), mode="auto").run("t")
    assert len(llm.got) == 3
    for got in llm.got:
        assert len(got) < 4096 * 3 * 0.5 and "not shown" in got
    assert "start_line" not in llm.got[0]                    # there is no next line to go on with


# ---------------------------------------------------------------- trimming counts and shortens what is really sent
def sent(client, big: str) -> list[dict]:
    call = ToolCall("write_file", {"path": "a.py", "content": big})
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for _ in range(3):
        messages += [client.assistant_message(ChatReply(tool_calls=[call])), client.tool_result_message("write_file", "wrote a.py")]
    return messages


@pytest.mark.parametrize("client", [OllamaClient("m"), OpenAICompatClient("m", "http://127.0.0.1:1/v1", "")], ids=["ollama", "openai"])
def test_older_edits_count_and_are_shortened(client) -> None:
    big = "y" * 7000
    messages = sent(client, big)
    assert len(json.dumps(messages)) > 21_000
    assert compact_messages(messages, 8600) is True
    assert len(json.dumps(messages)) < 8600
    args = messages[2]["tool_calls"][0]["function"]["arguments"]
    args = json.loads(args) if isinstance(args, str) else args   # still a valid call for this kind of server
    assert args["path"] == "a.py" and args["content"].startswith("yyy") and len(args["content"]) < 400
    assert messages[1]["content"] == "task"


def test_shortening_does_not_touch_the_recorded_call() -> None:
    call = ToolCall("write_file", {"path": "a.py", "content": "y" * 9000})   # history and the review use this object
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"},
                OllamaClient("m").assistant_message(ChatReply(tool_calls=[call])), {"role": "tool", "content": "ok"}]
    assert compact_messages(messages, 5000) is True
    assert call.arguments["content"] == "y" * 9000


def test_the_shown_context_includes_the_edits(tmp_path) -> None:
    seen = []
    llm = Reader(16384, ToolCall("write_file", {"path": "a.py", "content": "z" * 6000}))
    Agent(llm, Toolbox(tmp_path), mode="auto", sink=seen.append).run("t")
    used = [e.data["context_tokens_est"] for e in seen if e.kind == "metrics"]
    assert used[1] - used[0] >= 2000


# ---------------------------------------------------------------- planning
def test_estimate_for_a_model_with_full_attention_in_every_fourth_layer() -> None:
    """Measured on Kali: 32,768 instead of 4,096 took 0.6 GB more for qwen3.5:4b and 3.1 GB more for qwen3:1.7b."""
    more = 32768 - 4096
    assert 0.6 <= gpu.kv_bytes_per_token(QWEN35) * more / GB < 1.0
    assert 3.0 <= gpu.kv_bytes_per_token(QWEN3_17) * more / GB < 3.2


def test_without_an_nvidia_card_the_plan_uses_normal_memory() -> None:
    kv = gpu.kv_bytes_per_token(QWEN35)
    plan = gpu.plan(int(3.3e9), kv, None, 262144, ram=12 * GB)
    assert plan["recommended_ctx"] == 16384 and "memory" in plan["reason"]
    assert plan["fits"] is None and plan["current_fits"] is None      # these two speak of the graphics card
    assert gpu.plan(int(3.3e9), kv, None, 8192, ram=12 * GB)["recommended_ctx"] == 8192     # never more than the model takes
    small = gpu.plan(int(1.4e9), gpu.kv_bytes_per_token(QWEN3_17), None, 40960, ram=int(3.6 * GB))
    assert small["recommended_ctx"] == 8192
    assert gpu.plan(int(3.3e9), None, None, ram=12 * GB)["recommended_ctx"] == 4096          # shape unknown
    assert gpu.plan(int(3.3e9), kv, 4 * GB, 262144, ram=64 * GB)["fits"] is not None         # a card still decides


@pytest.mark.parametrize("card, total, expected", [(None, 15.6, 16384), (None, 7.7, 4096), ("nvidia-smi", 32, 4096)])
def test_default_context_of_a_computer(monkeypatch, card, total, expected) -> None:
    monkeypatch.setattr(gpu.shutil, "which", lambda name: card)
    monkeypatch.setattr(gpu, "detect_memory", lambda: {"total_bytes": int(total * GB), "available_bytes": GB})
    assert gpu.default_ctx() == expected


def test_default_context_when_memory_cannot_be_read(monkeypatch) -> None:
    monkeypatch.setattr(gpu.shutil, "which", lambda name: None)
    monkeypatch.setattr(gpu, "detect_memory", lambda: None)
    assert gpu.default_ctx() == 4096


def test_every_way_to_start_uses_the_same_default() -> None:
    from agent.api import SettingsIn
    from agent.cli import build_parser
    default = gpu.default_ctx()
    assert settings_store.Settings().num_ctx == SettingsIn().num_ctx == default
    assert build_parser().parse_args(["run", "t"]).num_ctx == default


def test_a_saved_context_is_kept() -> None:
    settings_store.save(settings_store.Settings(num_ctx=5120))
    assert settings_store.load().num_ctx == 5120
