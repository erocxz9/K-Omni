"""The app window on Linux: it runs in the system's Python, which has the GTK bindings, and the core stays in ours."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

import omni_desktop
from agent.settings import config_dir

ODD = "it's \"odd\""
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux window")


def test_the_window_continues_in_the_other_python_with_the_same_arguments(tmp_path, monkeypatch):
    (tmp_path / "gi").mkdir()
    (tmp_path / "gi" / "__init__.py").write_text("")
    (tmp_path / "gi" / "repository.py").write_text("class GLib:\n    set_prgname = print\n")
    (tmp_path / "omni_desktop.py").write_text("def main(args):\n    print(CORE_COMMAND, args)\n    return 7\n")
    started = {}

    def execve(program, argv, env):
        started.update(argv=argv, env=env)
    monkeypatch.setattr(omni_desktop, "SYSTEM_PYTHON", sys.executable)
    monkeypatch.setattr(omni_desktop, "WINDOW_CHECK", "pass")
    monkeypatch.setattr(omni_desktop.os, "execve", execve)
    monkeypatch.setattr(omni_desktop, "bundle_root", lambda: tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundled")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    omni_desktop.window_in_system_python(["--port", "5", ODD])
    assert "LD_LIBRARY_PATH" not in started["env"] and "_PYI_ARCHIVE_FILE" not in started["env"]
    r = subprocess.run(started["argv"], env=started["env"], capture_output=True, text=True)
    assert r.returncode == 7 and r.stdout == f"omni\n{[sys.executable]} {['--port', '5', ODD]}\n", r.stderr


def test_the_users_own_library_path_comes_back(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundled")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/users/own")
    env = omni_desktop.outside_env()
    assert env["LD_LIBRARY_PATH"] == "/users/own" and "LD_LIBRARY_PATH_ORIG" not in env


@pytest.mark.parametrize("python, check, reason", [("/nowhere/python3", "pass", "nowhere"),
                                                   (sys.executable, "import sys; sys.exit('no display')", "no display")])
def test_without_a_usable_window_it_says_why(monkeypatch, python, check, reason):
    monkeypatch.setattr(omni_desktop, "SYSTEM_PYTHON", python)
    monkeypatch.setattr(omni_desktop, "WINDOW_CHECK", check)
    monkeypatch.setattr(omni_desktop.os, "execve", lambda *a: pytest.fail("started a window"))
    assert reason in omni_desktop.window_in_system_python([])


def test_closing_reads_the_size_without_waiting_for_the_event_loop():
    class Waits(SimpleNamespace):
        width = height = x = y = property(lambda self: pytest.fail("this would hang on GTK"))
    config_dir().mkdir(parents=True, exist_ok=True)
    gtk = SimpleNamespace(get_size=lambda: (900, 700), get_position=lambda: (5, 6))
    omni_desktop.remember_window(Waits(native=gtk), False)
    assert json.loads(omni_desktop.window_state_path().read_text()) == {"width": 900, "height": 700, "x": 5, "y": 6, "maximized": False}


def test_the_core_is_started_with_our_own_python(monkeypatch):
    seen = []
    monkeypatch.setattr(omni_desktop, "CORE_COMMAND", ["/app/omni"])
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: seen.append(cmd))
    omni_desktop.start_core_process(dict(os.environ))
    assert seen == [["/app/omni", "--core"]]
