"""Phase 2.1: store, language detection, safe test runners, output-language guidance, benchmark harness (fake model)."""
import json
import sys
from pathlib import Path

import pytest

from agent.commands import is_safe_command, parse_command
from agent.languages import detect, is_safe_test_form, output_language_guidance
from agent.llm import ChatReply
from agent.policy import decide
from agent.settings import Settings, validate
from agent.store import Store
from benchmarks.fake import ScriptedLLM
from benchmarks.harness import load_tasks, run_benchmark, run_check


class NoopLLM(ScriptedLLM):
    def __init__(self) -> None:
        super().__init__([])


def test_detect_languages(tmp_path: Path) -> None:
    (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "lib.rs").write_text("", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("", encoding="utf-8")
    langs = detect(tmp_path)
    assert langs[0]["language"] == "rust"
    assert langs[0]["test_command"] == "cargo test --offline"
    assert all(d["language"] != "javascript" for d in langs)  # node_modules ignored, no package.json


@pytest.mark.usefixtures("uncontained")
def test_safe_test_forms_are_network_free() -> None:
    assert is_safe_test_form("cargo", ["test", "--offline"])
    assert not is_safe_test_form("cargo", ["test"])  # could fetch crates
    assert is_safe_test_form("dotnet", ["test", "--no-restore"])
    assert not is_safe_test_form("dotnet", ["test"])
    assert is_safe_test_form("node", ["--test"])
    assert not is_safe_test_form("node", ["script.js"])
    argv, _ = parse_command("mvn -o test")
    assert is_safe_command(argv)
    assert decide("command", "run_command", {"command": "cargo build"}, "ask").action == "ask"
    assert decide("command", "run_command", {"command": "npm test"}, "auto").action == "deny"


def test_output_language_guidance_respects_project() -> None:
    detected = [{"language": "python", "test_command": "python -m pytest -q"}]
    text = output_language_guidance("Rust", detected)
    assert "keep existing code in python" in text and "Rust" in text
    assert "keep existing" not in output_language_guidance("Python 3.12", detected)
    assert output_language_guidance("Go", []) .startswith("Write new code in Go")
    assert output_language_guidance("", []) == ""


def test_settings_output_language() -> None:
    assert validate(Settings(output_language="Rust 2021")).output_language == "Rust 2021"
    with pytest.raises(ValueError):
        validate(Settings(output_language="x" * 81))


def test_store_round_trip(tmp_path: Path) -> None:
    store = Store(tmp_path / "omni.db")
    store.save_session({"id": "s1", "task": "t", "model": "m", "workspace": "w", "status": "done",
                        "result": {"summary": "ok"}, "created": 1.0},
                       [{"seq": 0, "kind": "info", "message": "hi", "data": {"a": 1}, "time": 2.0}])
    store.close()
    store = Store(tmp_path / "omni.db")  # survives a restart (FR-11)
    assert store.sessions()[0]["result"] == {"summary": "ok"}
    assert store.events("s1")[0]["data"] == {"a": 1}
    run = store.start_run("m", "quick", 42, {})
    store.add_result(run, "python/x", "python", "bug fix", "pass", {"steps": 3})
    store.finish_run(run, {"passed": 1})
    assert store.runs()[0]["summary"] == {"passed": 1}
    assert store.results(run)[0]["metrics"] == {"steps": 3}


def test_tasks_well_formed() -> None:
    tasks = load_tasks()
    assert len(tasks) >= 9
    assert {t.language for t in tasks} >= {"python", "javascript", "java", "rust", "csharp"}
    assert {t.language for t in load_tasks(task_set="quick")} == {t.language for t in tasks}
    for t in tasks:
        assert t.reference and t.protected and t.fixture.is_dir()
        for rel in t.protected:
            assert (t.fixture / rel).is_file()
        for edit in t.reference:
            assert (t.fixture / edit["path"]).read_text(encoding="utf-8").count(edit["old"]) == 1


def test_fake_model_passes_and_noop_fails(tmp_path: Path) -> None:
    tasks = load_tasks(languages=["python"])
    store = Store(tmp_path / "omni.db")
    good = run_benchmark(tasks, lambda t: ScriptedLLM(t.reference), "fake", store=store, progress=lambda m: None)
    assert good["summary"]["passed"] == len(tasks) and good["summary"]["first_try_edit_rate"] == 1.0
    assert len(store.results(good["run_id"])) == len(tasks)
    again = run_benchmark(tasks, lambda t: ScriptedLLM(t.reference), "fake", progress=lambda m: None)
    assert {k: v["status"] for k, v in again["results"].items()} == {k: v["status"] for k, v in good["results"].items()}
    bad = run_benchmark(tasks, lambda t: NoopLLM(), "noop", progress=lambda m: None)
    assert bad["summary"]["passed"] == 0  # unfixed fixtures really fail


def test_protected_tests_are_restored(tmp_path: Path) -> None:
    task = load_tasks(languages=["python"])[0]
    import shutil
    work = tmp_path / "w"
    shutil.copytree(task.fixture, work)
    test_file = work / task.protected[0]
    test_file.write_text("import unittest\n", encoding="utf-8")  # an agent "fixing" the tests by deleting them
    ok, _ = run_check(task, work)
    assert not ok


def test_missing_toolchain_is_skipped(monkeypatch) -> None:
    import benchmarks.harness as h
    monkeypatch.setattr(h, "_toolchain_ok", lambda name: False)
    out = run_benchmark(load_tasks(task_set="quick"), lambda t: ScriptedLLM(t.reference), "fake",
                        progress=lambda m: None)
    assert out["summary"]["ran"] == 0 and out["summary"]["skipped"] == out["summary"]["tasks"]
