"""Benchmark harness (AC-01..03, AC-05, AC-06): runs the agent on fixture tasks and checks the result with the task's tests.

Each task lives in benchmarks/tasks/<language>/<id>/ with:
  task.md    - the instruction given to the agent
  meta.json  - {"category", "toolchain", "check": [argv], "protected": [paths], "quick": bool, "heldout": bool,
                "reference": [edits]}
Task sets: quick (subset of the development set), full (development set), heldout (never used for tuning: run it only to
confirm a change measured on the development set), all.
  fixture/   - the project the agent works on (no third-party dependencies)
"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent.events import Event
from agent.languages import BY_NAME, Language, output_language_guidance, toolchain_available
from agent.loop import Agent
from agent.tools import Toolbox

TASKS_DIR = Path(__file__).resolve().parent / "tasks"
CHECK_TIMEOUT_S = 300


@dataclass
class Task:
    id: str
    language: str
    category: str
    path: Path
    prompt: str
    check: list[Any]  # one argv, or a list of argvs run in order
    toolchain: str
    protected: list[str] = field(default_factory=list)
    quick: bool = False
    heldout: bool = False
    reference: list[dict[str, str]] = field(default_factory=list)

    @property
    def fixture(self) -> Path:
        return self.path / "fixture"


def load_tasks(base: Path = TASKS_DIR, task_set: str = "full", languages: list[str] | None = None) -> list[Task]:
    tasks = []
    for meta_path in sorted(base.glob("*/*/meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        folder = meta_path.parent
        task = Task(id=folder.name, language=folder.parent.name, category=meta["category"], path=folder,
                    prompt=(folder / "task.md").read_text(encoding="utf-8").strip(), check=list(meta["check"]),
                    toolchain=meta["toolchain"], protected=list(meta.get("protected", [])),
                    quick=bool(meta.get("quick")), reference=list(meta.get("reference", [])),
                    heldout=bool(meta.get("heldout")))
        if task_set == "heldout" and not task.heldout:
            continue
        if task_set in ("quick", "full") and task.heldout:
            continue
        if task_set == "quick" and not task.quick:
            continue
        if languages and task.language not in languages:
            continue
        tasks.append(task)
    return tasks


def _toolchain_ok(name: str) -> bool:
    lang = BY_NAME.get(name) or Language(name, (), (), (), name)
    return toolchain_available(lang)


def _check_argv(argv: list[str]) -> list[str]:
    if argv and argv[0] in ("python", "python3"):
        return [sys.executable, *argv[1:]]
    exe = shutil.which(argv[0]) if argv else None
    return [exe, *argv[1:]] if exe else argv


def run_check(task: Task, workdir: Path, restore: bool = True) -> tuple[bool, str]:
    """Restore protected test files from the original fixture (final grading), then run the check command."""
    for rel in task.protected if restore else []:
        src, dst = task.fixture / rel, workdir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    steps = task.check if task.check and isinstance(task.check[0], list) else [task.check]
    output = ""
    for argv in steps:  # e.g. compile then run; every step must succeed
        try:
            proc = subprocess.run(_check_argv(argv), cwd=str(workdir), capture_output=True, text=True,
                                  timeout=CHECK_TIMEOUT_S, shell=False)
        except subprocess.TimeoutExpired:
            return False, output + "check timed out"
        except OSError as exc:
            return False, output + f"check could not start: {exc}"
        output += proc.stdout + proc.stderr
        if proc.returncode != 0:
            return False, output[-2000:]
    return True, output[-2000:]


class _Recorder:
    """Event sink that counts edit outcomes for the first-try edit metric."""

    def __init__(self, cancel: threading.Event | None) -> None:
        self.cancel = cancel
        self.edit_results: list[bool] = []
        self._last_tool = ""

    def __call__(self, event: Event) -> None:
        if self.cancel is not None and self.cancel.is_set() and event.kind == "info":
            raise Cancelled()
        if event.kind == "tool_call":
            self._last_tool = event.data.get("tool", "")
        elif event.kind == "tool_result" and self._last_tool == "edit_file":
            self.edit_results.append(bool(event.data.get("ok")))


class Cancelled(Exception):
    pass


def run_task(task: Task, client_factory: Callable[[Task], Any], max_steps: int = 15,
             cancel: threading.Event | None = None, output_language: str = "", verify: bool = True,
             max_seconds: float | None = None) -> dict[str, Any]:
    if not _toolchain_ok(task.toolchain):
        return {"status": "skipped", "reason": f"toolchain '{task.toolchain}' not installed"}
    with tempfile.TemporaryDirectory(prefix="omni-bench-") as tmp:
        workdir = Path(tmp) / task.id
        shutil.copytree(task.fixture, workdir)
        client = client_factory(task)
        recorder = _Recorder(cancel)
        guidance = output_language_guidance(output_language, [{"language": task.language,
                                                               "test_command": " ".join(task.check[-1] if task.check and isinstance(task.check[0], list) else task.check)}])
        box = Toolbox(workdir)
        agent = Agent(client, box, mode="auto", sink=recorder, max_steps=max_steps, system_extra=guidance,
                      verifier=(lambda: run_check(task, workdir, restore=False)) if verify else None,
                      max_seconds=max_seconds)
        start = time.perf_counter()
        try:
            result = agent.run(task.prompt)
        except Cancelled:
            return {"status": "cancelled"}
        elapsed = time.perf_counter() - start
        passed, output = run_check(task, workdir)
        totals = getattr(client, "totals", {}) or {}
        gen_s = totals.get("gen_ns", 0) / 1e9
        return {
            "status": "pass" if passed else "fail",
            "agent_status": result.status,
            "agent_summary": result.summary[:500],
            "steps": result.steps,
            "tool_calls": result.tool_calls,
            "invalid_calls": agent.invalid_calls,
            "edits": len(recorder.edit_results),
            "first_try_edit": recorder.edit_results[0] if recorder.edit_results else None,
            "prompt_tokens": totals.get("prompt_tokens"),
            "gen_tokens": totals.get("gen_tokens"),
            "tokens_per_s": round(totals["gen_tokens"] / gen_s, 2) if gen_s else None,
            "time_s": round(elapsed, 2),
            "changed_files": result.changed_files,
            "check_output": output[-800:],
        }


def summarize(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ran = [r for r in results.values() if r["status"] in ("pass", "fail")]
    passed = sum(r["status"] == "pass" for r in ran)
    edits = [r["first_try_edit"] for r in ran if r.get("first_try_edit") is not None]
    return {
        "tasks": len(results), "ran": len(ran), "passed": passed,
        "skipped": sum(r["status"] == "skipped" for r in results.values()),
        "pass_rate": round(passed / len(ran), 3) if ran else None,
        "first_try_edit_rate": round(sum(edits) / len(edits), 3) if edits else None,
        "invalid_calls": sum(r.get("invalid_calls", 0) for r in ran),
        "time_s": round(sum(r.get("time_s", 0) for r in ran), 1),
    }


def run_benchmark(tasks: list[Task], client_factory: Callable[[Task], Any], model: str, seed: int = 42,
                  store=None, task_set: str = "full", settings: dict[str, Any] | None = None,
                  progress: Callable[[str], None] = print, cancel: threading.Event | None = None,
                  max_steps: int = 15, output_language: str = "", verify: bool = True,
                  max_seconds: float | None = None) -> dict[str, Any]:
    """Run tasks one at a time (sequential: one model run on an 8 GB machine) and record them."""
    run_id = store.start_run(model, task_set, seed, settings or {}) if store else None
    results: dict[str, dict[str, Any]] = {}
    started = time.perf_counter()
    for i, task in enumerate(tasks, 1):
        if cancel is not None and cancel.is_set():
            break
        done_time = time.perf_counter() - started
        eta = f", ~{done_time / (i - 1) * (len(tasks) - i + 1):.0f}s left" if i > 1 else ""
        progress(f"[{i}/{len(tasks)}] {task.language}/{task.id}{eta}")
        r = run_task(task, client_factory, max_steps=max_steps, cancel=cancel, output_language=output_language,
                     verify=verify, max_seconds=max_seconds)
        results[f"{task.language}/{task.id}"] = r
        progress(f"    -> {r['status']}" + (f" ({r.get('reason')})" if r.get("reason") else
                                             f" in {r.get('time_s')}s, {r.get('steps')} steps"))
        if store:
            store.add_result(run_id, f"{task.language}/{task.id}", task.language, task.category, r["status"], r)
    summary = summarize(results)
    if store:
        store.finish_run(run_id, summary)
    return {"run_id": run_id, "model": model, "seed": seed, "summary": summary, "results": results}
