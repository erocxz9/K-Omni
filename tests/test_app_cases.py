"""The test cases of the installed app (tests/app): one list for Windows, one for Linux. They need an installed app and a desktop,
see docs/TEST_STRATEGY.md. Here: the lists are complete, and a gap or a fault never looks like a pass in a report."""
import sys
import urllib.request
import json
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "app"))
import cases_linux  # noqa: E402
import cases_windows  # noqa: E402
import run  # noqa: E402
from model import EDITS, Model  # noqa: E402


@pytest.mark.parametrize("cases, letter", [(cases_windows.CASES, "W"), (cases_linux.CASES, "L")])
def test_each_system_has_a_list_of_its_own_without_gaps_or_doubles(cases, letter):
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids)) and {f"{letter}{n:02}" for n in range(1, 19)} <= set(ids)
    assert all(i.startswith(letter) for i in ids) and all(c.title and c.group and callable(c.run) for c in cases)


def test_the_report_is_about_one_system_and_names_what_failed_and_what_was_left_out():
    row = {"group": "g", "title": "t", "evidence": []}
    text = run.report({"system": {"name": "linux", "version": "1"}, "cases_sha256": "c", "seconds": 1, "started": "", "program_sha256": "0" * 64,
                       "real_settings_untouched": True, "cases": [
                           {**row, "id": "L01", "result": "failed", "reason": "the folder changed", "checks": [{"check": "x", "ok": False}]},
                           {**row, "id": "L02", "result": "not run", "reason": "left out by --only", "checks": []}]})
    assert "OMNI on linux" in text and "0 of 1 passed, 1 not run" in text and "the folder changed" in text
    assert "FAILED: x" in text and "left out by --only" in text


def test_the_scripted_model_answers_as_ollama_does():
    model = Model()
    try:
        def ask(messages, tools):
            r = urllib.request.Request(f"http://127.0.0.1:{model.port}/api/chat", json.dumps({"messages": messages, "tools": tools}).encode())
            with urllib.request.urlopen(r, timeout=10) as a:
                return json.load(a)["message"]
        user, tool = {"role": "user", "content": "do it"}, {"role": "tool", "content": "ok"}
        assert ask([user], [{}])["tool_calls"][0]["function"]["name"] == EDITS[0][0]
        assert "tool_calls" not in ask([user, *[tool] * len(EDITS)], [{}])
        assert "tool_calls" not in ask([user], [])   # a chat
        assert len(model.requests) == 3
    finally:
        model.off()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows gives the number of an ended process to the next one within seconds")
def test_the_runner_ends_only_omni_never_a_program_that_got_its_number(tmp_path):
    import os
    import shutil
    import subprocess
    import windows
    ping = shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", tmp_path / "omni.exe")
    other, omni = (subprocess.Popen([p, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL) for p in ("ping", ping))
    try:
        assert not windows.alive(other.pid) and windows.alive(omni.pid)
        windows.kill(other.pid)
        windows.kill(omni.pid)
        assert omni.wait(10) and other.poll() is None
    finally:
        other.kill()
        omni.kill()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktops")
def test_a_look_at_the_users_desktop_that_is_refused_is_an_error_not_an_empty_answer(monkeypatch):
    import ctypes
    import windows
    real = ctypes.WinDLL

    class NoDesktop:
        def __init__(self, name, **k):
            self._real = real(name, **k)
            self.OpenDesktopW = type("Refused", (), {"__call__": lambda *a: None})()

        def __getattr__(self, name):
            return getattr(self._real, name)
    monkeypatch.setattr(ctypes, "WinDLL", NoDesktop)
    with pytest.raises(OSError):
        windows.windows_of("ConsoleWindowClass", everywhere=True)


@pytest.mark.skipif(sys.platform != "win32", reason="records Windows memory faults")
def test_a_memory_fault_in_a_test_run_leaves_a_record_of_where_it_was(tmp_path):
    import subprocess
    code = ("import ctypes, pathlib, sys; from tests import crash_recorder as c; keep = c.install(pathlib.Path(sys.argv[1]))\n"
            "ctypes.CFUNCTYPE(None)(16)()")
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=Path(__file__).parent.parent, capture_output=True, timeout=60)
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.txt"))
    assert "access violation" in text and "thread began at" in text and "python" in text, (r.returncode, r.stderr)
