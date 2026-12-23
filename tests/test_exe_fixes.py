"""Bugs found by testing the packaged exe (2026-12-05)."""
import sys
import threading
import time
from pathlib import Path

from agent import commands
from agent.commands import is_safe_command, parse_command


# ------------------------------------------------------------------ python must not mean omni.exe in the packaged app
def _frozen(monkeypatch, which):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\omni\omni.exe")
    monkeypatch.setattr(commands.shutil, "which", which)
    commands._python_cache.clear()


def test_packaged_app_runs_tests_with_the_real_python(monkeypatch) -> None:
    _frozen(monkeypatch, lambda name: r"C:\Python312\python.exe" if name == "python" else None)
    argv, err = parse_command("python -m pytest -q")
    assert err is None and argv[0] == r"C:\Python312\python.exe" and "omni" not in argv[0].lower()
    assert parse_command("pytest -q")[0][:3] == [r"C:\Python312\python.exe", "-m", "pytest"]
    assert is_safe_command(argv)


def test_packaged_app_never_uses_itself_as_python(monkeypatch) -> None:
    _frozen(monkeypatch, lambda name: r"C:\Apps\omni\omni.exe" if name == "python" else None)
    argv, err = parse_command("python -m pytest -q")
    assert argv is None and "Python" in err


def test_source_run_keeps_the_current_interpreter(monkeypatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    commands._python_cache.clear()
    assert parse_command("python -m pytest -q")[0][0] == sys.executable


# ------------------------------------------------------------------ Stop on a task that is queued behind another
def test_stop_applies_to_a_queued_task_at_once(tmp_path: Path) -> None:
    from agent import settings as settings_store
    from agent.llm import ChatReply
    from agent.service import SessionManager

    class Fake:
        def __init__(self, **_):
            self.json_mode, self.num_ctx = False, 4096

        def chat(self, messages, tools):
            return ChatReply(content="done")

        def assistant_message(self, r):
            return {"role": "assistant", "content": r.content}

        def tool_result_message(self, n, o):
            return {"role": "tool", "content": o}

    m = SessionManager(client_factory=Fake)
    (tmp_path / "proj").mkdir()               # not tmp_path itself: the test config folder lives inside it (finding 4)
    m._lock.acquire()                         # another task holds the model
    try:
        s = m.start("queued", settings_store.Settings(model="m", workspace=str(tmp_path / "proj"), mode="auto"))
        time.sleep(0.3)
        assert m.get(s.id).status == "queued"
        m.stop(s.id)
        end = time.time() + 2
        while time.time() < end and m.get(s.id).status == "queued":
            time.sleep(0.02)
        assert m.get(s.id).status == "stopped"
    finally:
        m._lock.release()
    assert not threading.active_count() > 50


def test_microsoft_store_python_placeholder_is_not_python(monkeypatch) -> None:
    stub = r"C:\Users\u\AppData\Local\Microsoft\WindowsApps\python.exe"
    _frozen(monkeypatch, lambda name: stub if name in ("python", "python3") else None)
    argv, err = parse_command("python -m pytest -q")
    assert argv is None and "Python" in err
    from agent import languages
    monkeypatch.setattr(languages.shutil, "which", lambda name: stub)
    assert languages.toolchain_available(languages.BY_NAME["python"]) is False
