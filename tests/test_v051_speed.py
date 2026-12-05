"""v0.5b speed work: stable-prefix compaction (PF-04), project overview (PF-05), time budget (PF-08),
RAM/disk detection (OMNI-RES-001), development and held-out task sets."""
import time
from pathlib import Path

import pytest

from agent import gpu
from agent import settings as settings_store
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent, compact_messages, project_overview
from agent.tools import Toolbox
from benchmarks.fake import ScriptedLLM
from benchmarks.harness import load_tasks


def test_compaction_trims_well_below_budget_once() -> None:
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    msgs += [{"role": "tool", "content": "x" * 1000} for _ in range(10)]
    assert compact_messages(msgs, 9000) is True
    total = sum(len(m["content"]) for m in msgs)
    assert total <= 9000 * 0.6
    before = [m["content"] for m in msgs]
    msgs.append({"role": "tool", "content": "y" * 1000})        # the next step adds one more result
    assert compact_messages(msgs, 9000) is False                # still under budget: prefix left untouched
    assert [m["content"] for m in msgs[:-1]] == before
    assert msgs[1]["content"] == "task"                         # the task itself is never trimmed


def test_project_overview_lists_files_and_skips_noise(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x", encoding="utf-8")
    (tmp_path / "node_modules" / "lib").mkdir(parents=True)
    (tmp_path / "node_modules" / "lib" / "big.js").write_text("x", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("x", encoding="utf-8")
    text = project_overview(tmp_path)
    assert "src/app.py" in text and "node_modules" not in text and ".git" not in text
    for i in range(70):
        (tmp_path / f"f{i:02}.txt").write_text("x", encoding="utf-8")
    assert "more files not shown" in project_overview(tmp_path, limit=60)


class Slow(ScriptedLLM):
    num_ctx = 4096

    def __init__(self) -> None:
        super().__init__([])
        self.first = ""

    def chat(self, messages, tools):
        self.first = self.first or messages[1]["content"]
        time.sleep(0.3)
        return ChatReply(tool_calls=[ToolCall("list_files", {"path": "."})])


def test_time_budget_stops_the_task(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    llm = Slow()
    result = Agent(llm, Toolbox(tmp_path), mode="auto", max_seconds=0.5, max_steps=50).run("t")
    assert result.status == "time_limit" and result.steps < 10
    assert "a.py" in llm.first                                    # overview was in the first message


def test_max_minutes_validated() -> None:
    assert settings_store.validate(settings_store.Settings(max_minutes=0)).max_minutes == 0
    with pytest.raises(ValueError):
        settings_store.validate(settings_store.Settings(max_minutes=1000))


def test_memory_and_disk_detection(tmp_path: Path) -> None:
    ram = gpu.detect_memory()
    assert ram is None or 0 < ram["available_bytes"] <= ram["total_bytes"]
    disk = gpu.detect_disk(tmp_path)
    assert disk and 0 < disk["free_bytes"] <= disk["total_bytes"]
    low = {"total_bytes": 8 * gpu.GB, "available_bytes": int(0.6 * gpu.GB)}
    assert "Close other apps" in gpu.memory_advice(int(2.5 * gpu.GB), low)
    assert gpu.memory_advice(int(2.5 * gpu.GB), {"total_bytes": 8 * gpu.GB, "available_bytes": 5 * gpu.GB}) == ""


def test_heldout_set_is_separate() -> None:
    full = {t.id for t in load_tasks(task_set="full")}
    held = {t.id for t in load_tasks(task_set="heldout")}
    quick = {t.id for t in load_tasks(task_set="quick")}
    assert held and not (held & full) and not (held & quick) and quick <= full
    assert {t.id for t in load_tasks(task_set="all")} == full | held


def test_usable_vram_excludes_other_programs_but_not_ollama() -> None:
    card = {"name": "x", "total_bytes": 4 * gpu.GB, "used_bytes": int(1.3 * gpu.GB)}
    assert gpu.usable_vram(card, []) == 4 * gpu.GB - int(1.3 * gpu.GB)
    loaded = [{"name": "qwen3:4b", "vram_bytes": int(1.0 * gpu.GB)}]   # Ollama's own model is reclaimable
    assert gpu.usable_vram(card, loaded) == 4 * gpu.GB - int(0.3 * gpu.GB)
    assert gpu.usable_vram(None, []) is None
    kv = 2 * 36 * 8 * 128 * 2
    assert gpu.plan(2_497_293_931, kv, gpu.usable_vram(card, []), 40960, 4096)["current_fits"] is False
