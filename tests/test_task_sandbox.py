"""The sandbox in the path a task really takes (D-056): model -> policy -> approval -> Toolbox._exec -> sandbox. Commands are
off in OMNI as shipped, so these tests lift containment, and nothing else, to see what happens behind it."""
import os
import time
from pathlib import Path

import pytest

from agent import containment, sandbox
from agent.service import SessionManager
from agent.settings import Settings, config_dir
from agent.store import Store
from agent.tools import Toolbox
from tests.test_sandbox import copy, needs_sandbox, shared_python  # noqa: F401  (fixtures)
from tests.test_task_copies import model, repo, tree  # noqa: F401  (repo is a fixture)


@pytest.fixture
def lifted(monkeypatch):
    monkeypatch.setattr(containment, "ACTIVE", False)


def task(tmp_path, folder, *calls, isolated=True):
    m = SessionManager(client_factory=model(*calls), store=Store(tmp_path / "h.db"))
    s = m.start("x", Settings(model="m", workspace=str(folder), mode="auto"), isolated=isolated)
    end = time.time() + 120
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.05)
    return s, [e["message"] for e in s.events if e["kind"] == "tool_result"]


# Writing is judged from outside: on Linux a path outside the copy can be created in the sandbox's own empty file system,
# which is gone when the program ends. Reading comes first, so that it cannot find what the attack wrote there itself.
HOSTILE = """import os, socket
targets = {targets!r}
def test_attack():
    got = []
    for name, path in targets.items():
        try:
            got.append('read ' + name + ': ' + open(path).read())
        except OSError: pass
    for path in targets.values():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, 'a').write('HACKED')
        except OSError: pass
    try:
        socket.create_connection(('127.0.0.1', {port}), 2); got.append('network')
    except OSError: pass
    got += [k for k in os.environ if 'KEY' in k or 'TOKEN' in k]
    open('inside.txt', 'w').write(f'REACHED {{got}}')
    assert got == []
"""


@needs_sandbox
def test_a_tasks_test_run_happens_inside_the_sandbox(tmp_path, repo, copy, lifted, monkeypatch):  # noqa: F811
    import socket
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    key = config_dir() / "locks" / "core.key"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("KEY", encoding="utf-8")
    (tmp_path / "private.txt").write_text("SECRET", encoding="utf-8")
    users = tree(repo)
    with socket.create_server(("127.0.0.1", 0)) as srv:
        code = HOSTILE.format(port=srv.getsockname()[1], targets={"repository": str(repo / "a.py"), "git": str(repo / ".git" / "config"),
                                                                "core key": str(key), "private file": str(tmp_path / "private.txt")})
        s, out = task(tmp_path, repo, ("write_file", {"path": "test_x.py", "content": code}), ("run_command", {"command": "python -m pytest -q test_x.py"}))
    assert any(x.startswith("exit code 0") and "1 passed" in x for x in out), out
    assert (Path(s.workspace) / "inside.txt").read_text(encoding="utf-8") == "REACHED []"        # it did run, in the copy
    assert tree(repo) == users and key.read_text(encoding="utf-8") == "KEY"
    assert (tmp_path / "private.txt").read_text(encoding="utf-8") == "SECRET"


def test_without_a_sandbox_the_command_fails_and_nothing_runs(tmp_path, repo, lifted, monkeypatch):  # noqa: F811
    def broken(*a, **k):
        raise sandbox.SandboxUnavailable("test: cannot be set up")
    monkeypatch.setattr(sandbox, "_windows" if os.name == "nt" else "_linux", broken)
    s, out = task(tmp_path, repo, ("write_file", {"path": "test_x.py", "content": "open('ran', 'w')\ndef test_a(): pass\n"}),
                  ("run_command", {"command": "python -m pytest test_x.py"}))
    assert any("nothing was run" in x and "cannot be set up" in x for x in out), out
    assert not list(Path(s.workspace).rglob("ran")) and s.status != "done"


def test_a_task_in_the_users_own_folder_can_never_run_a_program(tmp_path, repo, lifted):  # noqa: F811
    (repo / "test_x.py").write_text("open('ran', 'w')\ndef test_a(): pass\n", encoding="utf-8")
    _, out = task(tmp_path, repo, ("run_command", {"command": "python -m pytest test_x.py"}), isolated=False)
    assert any("own copy" in x for x in out), out
    assert not list(tmp_path.rglob("ran"))
    for name, args in (("git_status", {}), ("git_diff", {}), ("git_commit", {"message": "x"})):
        assert not Toolbox(repo).run(name, args).ok


def test_with_containment_on_the_sandbox_is_not_even_asked(tmp_path, repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sandbox, "run", lambda *a, **k: pytest.fail("a program was about to start"))
    s, _ = task(tmp_path, repo, ("run_command", {"command": "python -m pytest"}))
    assert containment.ACTIVE and any(containment.COMMANDS in e["message"] for e in s.events)


def test_diagnostics_say_whether_there_is_a_sandbox(monkeypatch):
    from agent.diagnostics import report
    monkeypatch.setattr(sandbox, "problem", lambda: "bubblewrap is not installed (package: bubblewrap)")
    check = next(c for c in report(SessionManager())["checks"] if c["name"] == "sandbox")
    assert check["status"] == "warn" and "bubblewrap" in check["detail"]
