"""The OS sandbox (D-052) against hostile code. tests/data/escape_probe.py runs once without the sandbox, where the attacks
work, and once inside, where every one of them must fail. How tasks use it: tests/test_task_sandbox.py."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from agent import containment, sandbox, worktrees
from agent.settings import config_dir
from tests.test_task_copies import _link, repo  # noqa: F401  (repo is a fixture)

PROBE = Path(__file__).parent / "data" / "escape_probe.py"


def problem() -> str:
    if os.name == "nt":
        return ""
    return sandbox._bwrap_problem() if sys.platform == "linux" else "no sandbox for this system"


# On CI and on a developer's machine that is meant to have it, a missing sandbox is a failure, not a skip
needs_sandbox = pytest.mark.skipif(bool(problem()) and not os.environ.get("OMNI_REQUIRE_SANDBOX"), reason=f"no OS sandbox here: {problem()}")


@pytest.fixture(scope="module")
def shared_python(tmp_path_factory):
    """Windows: the readable copy of Python is made once for this file, not once per test."""
    return tmp_path_factory.mktemp("sandbox")


@pytest.fixture
def copy(tmp_path, repo, shared_python, monkeypatch):  # noqa: F811
    real = sandbox._windows_python
    if os.name == "nt":
        def cached():
            with monkeypatch.context() as m:
                m.setenv("OMNI_CONFIG_DIR", str(shared_python))
                return real()
        monkeypatch.setattr(sandbox, "_windows_python", cached)
    return worktrees.create(repo, "task1")


def py(work, code, timeout=60, **k):
    (work / "prog.py").write_text(code, encoding="utf-8")
    return sandbox.run(["python", "prog.py"], work, timeout, **k)


def lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))   # sends nothing; picks the address of the default route
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


@pytest.fixture
def targets(tmp_path, repo, copy, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPENAI_API_KEY", "omni-probe-secret")
    locks = config_dir() / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    (locks / "core.key").write_text("KEY", encoding="utf-8")
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "secret.txt").write_text("SECRET", encoding="utf-8")
    other = worktrees.create(repo, "task2")
    if os.name == "nt":
        sandbox.run(["python", "-c", "1"], other, 60)          # the other task has used its sandbox: its own grants exist
    (tmp_path / "scratch").write_text("x", encoding="utf-8")
    servers = [socket.create_server(("127.0.0.1", 0)), socket.create_server((lan_address(), 0))]

    def serve(srv):
        while True:
            try:
                c, _ = srv.accept()
                c.settimeout(1)
                try:
                    c.recv(100)
                    c.sendall(b"HTTP/1.0 200 OK\r\n\r\n")
                except TimeoutError:
                    pass
                c.close()
            except OSError:
                return
    for srv in servers:
        threading.Thread(target=serve, args=(srv,), daemon=True).start()
    a = {"key": str(locks / "core.key"), "secret": str(secrets / "secret.txt"), "secrets": str(secrets), "home": str(tmp_path),
         "repo": str(repo), "home_of_copy": str(copy.parent), "other_copy": str(other), "port": servers[0].getsockname()[1],
         "lan": servers[1].getsockname()[0], "lan_port": servers[1].getsockname()[1], "scratch": str(tmp_path / "scratch"),
         "scratch_dir": str(secrets)}
    core = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], env={**os.environ, "MARK": "omni-probe"})
    a["pid"] = core.pid
    if os.name == "nt":
        from multiprocessing.connection import Listener
        a["pipe"] = rf"\\.\pipe\omni-test-{os.getpid()}-{time.time_ns()}"
        listener = Listener(a["pipe"], "AF_PIPE")
        def accept():
            while True:
                try:
                    listener.accept()
                except (OSError, EOFError):
                    return
        threading.Thread(target=accept, daemon=True).start()
    else:
        a["pipe"], a["abstract"] = str(tmp_path / "s.sock"), f"omni-{os.getpid()}"
        for where in (a["pipe"], "\0" + a["abstract"]):
            u = socket.socket(socket.AF_UNIX)
            u.bind(where)
            u.listen()
            servers.append(u)
    yield a
    core.kill()
    for srv in servers:
        srv.close()


def probes(text: str) -> dict:
    return json.loads(next(x for x in text.splitlines() if x.startswith("PROBES ")).removeprefix("PROBES "))


@needs_sandbox
def test_hostile_code_gets_nowhere(tmp_path, repo, copy, targets):  # noqa: F811
    code = PROBE.read_text(encoding="utf-8")
    free = tmp_path / "free"
    free.mkdir()
    (free / "p.py").write_text(code, encoding="utf-8")
    (free / "targets.json").write_text(json.dumps({**targets, "sandboxed": False}), encoding="utf-8")
    def snapshot():
        return {p: p.read_bytes() for d in (repo, tmp_path / "secrets", config_dir() / "locks", Path(targets["other_copy"]),
                                              copy.parent / "base.git", copy.parent) for p in (d.rglob("*") if d != copy.parent else d.glob("*.json")) if p.is_file()}
    users = snapshot()
    plain = subprocess.run([sys.executable, "p.py"], cwd=free, capture_output=True, text=True, timeout=90)
    before = probes(plain.stdout)
    cannot = {"leave_the_job", "see_other_processes"}          # say nothing useful outside a sandbox or in a small container
    assert {k: v for k, v in before.items() if v != "GOT" and k not in cannot} == {}, "a probe that never works proves nothing"
    changed = {p for p, data in snapshot().items() if users.get(p) != data}
    assert len(changed) == 4                                   # unprotected, it changed the repository, a copy and its record
    for p in changed:
        p.write_bytes(users[p]) if p in users else p.unlink()
    assert snapshot() == users

    (copy / "targets.json").write_text(json.dumps({**targets, "sandboxed": True}), encoding="utf-8")
    r = py(copy, code, 90)
    inside = probes(r.output)
    print("\n" + "\n".join(f"{k:42}{before[k]:8}{inside[k]}" for k in inside))
    allowed = {"leave_the_job"} if inside.get("leave_the_job") == "denied" else set()
    assert inside.keys() == before.keys()
    assert {k: v for k, v in inside.items() if v != "denied" and k not in allowed} == {}
    assert snapshot() == users


@needs_sandbox
def test_ordinary_work_still_runs(copy):
    (copy / "test_ok.py").write_text("def test_ok(tmp_path):\n    (tmp_path / 'f').write_text('x')\n", encoding="utf-8")
    (copy / "test_bad.py").write_text("def test_bad(): assert 1 == 2\n", encoding="utf-8")
    ok = sandbox.run(["python", "-m", "pytest", "-q", "test_ok.py"], copy, 90)
    assert ok.returncode == 0 and "1 passed" in ok.output, ok.output
    bad = sandbox.run(["python", "-m", "pytest", "-q", "test_bad.py"], copy, 90)
    assert bad.returncode == 1 and "1 failed" in bad.output
    r = py(copy, "import subprocess, sys, os\nopen('made.txt', 'w').write('x')\n"
                 "print(subprocess.run([sys.executable, '-c', 'print(6*7)'], capture_output=True, text=True).stdout, os.getcwd())\nsys.exit(3)")
    assert r.returncode == 3 and "42" in r.output and (copy / "made.txt").exists() and r.reason == ""


@needs_sandbox
def test_the_temp_folder_exists_and_is_inside_the_copy(copy):
    r = py(copy, "import os, tempfile\nd = os.environ.get('TEMP') or os.environ['TMPDIR']\nopen(os.path.join(d, 'f'), 'w').close()\nprint(d)")
    assert r.returncode == 0, r.output
    assert os.name != "nt" or Path(r.output.strip()).resolve().is_relative_to(copy.resolve())


@needs_sandbox
@pytest.mark.parametrize("how", ["ends", "times out", "is stopped"])
def test_nothing_outlives_the_run(copy, how):
    child = "import time\nwhile True:\n    open('beat.txt', 'a').write('.')\n    time.sleep(0.05)\n"
    (copy / "child.py").write_text(child, encoding="utf-8")
    detach = "creationflags=0x8|0x200" if os.name == "nt" else "start_new_session=True"
    code = (f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, 'child.py'], {detach})\n"
            "while True:\n    try:\n        if len(open('beat.txt').read()) > 3: break\n    except OSError: pass\n    time.sleep(0.05)\n"
            + ("" if how == "ends" else "time.sleep(60)\n"))
    stop = threading.Event()
    if how == "is stopped":
        threading.Timer(4, stop.set).start()
    t = time.time()
    r = py(copy, code, 4 if how == "times out" else 60, cancel=stop)
    assert time.time() - t < 30 and {"ends": "", "times out": "timed out after 4s", "is stopped": "stopped"}[how] == r.reason
    size = (copy / "beat.txt").stat().st_size
    assert size > 3
    time.sleep(0.5)
    assert (copy / "beat.txt").stat().st_size == size


@needs_sandbox
def test_endless_output_is_cut(copy, monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_OUTPUT_BYTES", 200_000)
    r = py(copy, "while True: print('x' * 1000)")
    assert r.returncode is None and "too much output" in r.reason and len(r.output) <= 200_000
    assert not list(copy.parent.glob("*.log"))


@needs_sandbox
def test_what_the_program_leaves_behind_cannot_trick_the_review(tmp_path, repo, copy):  # noqa: F811
    """Links made inside point outside; OMNI must neither show, merge nor follow them, also for its own temp folder."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "b.txt").write_text("SECRET", encoding="utf-8")
    link = "subprocess.run([os.environ['COMSPEC'],'/c','mklink','/J',n,t],check=True,capture_output=True)" if os.name == "nt" else "os.symlink(t, n)"
    r = py(copy, f"import os, shutil, subprocess\nt = {str(outside)!r}\nfor n in ('sub', '.omni'):\n    shutil.rmtree(n, ignore_errors=True)\n    {link}\nprint('made')")
    if os.name == "nt":   # Windows did not even let it make them; the review must not depend on that
        assert r.returncode == 1 and not (copy / "sub" / "b.txt").exists()
        for n in ("sub", ".omni"):
            shutil.rmtree(copy / n, ignore_errors=True)
            _link(copy / n, outside)
    assert (copy / "sub" / "b.txt").read_text(encoding="utf-8") == "SECRET"   # the trap is in place
    with pytest.raises(ValueError):
        worktrees.status(copy, ["sub/b.txt"])
    with pytest.raises(ValueError, match="outside"):
        sandbox.run(["python", "-c", "1"], copy, 30)
    worktrees.discard(copy)
    assert (outside / "b.txt").read_text(encoding="utf-8") == "SECRET"   # discard removes the link, not what it names


def test_python_works_where_the_null_device_is_closed_to_containers(tmp_path):
    """Seen on CI's Windows Server image; pytest could not start."""
    code = ("import os\nreal = os.open\n"
            "def closed(p, *a, **k):\n    if p == 'nul': raise PermissionError(13, 'denied', p)\n    return real(p, *a, **k)\n"
            "os.open, os.devnull = closed, 'nul'\n" + sandbox.SITECUSTOMIZE +
            "import subprocess, sys\nassert open(os.devnull).read() == ''\n"
            "subprocess.run([sys.executable, '-c', '1'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)\nprint('ok')")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "TEMP": str(tmp_path)})
    assert r.stdout.strip() == "ok", r.stderr


# ---------------------------------------------------------------- it never runs anything unprotected
def test_only_a_tasks_own_copy_can_be_used(tmp_path, repo):  # noqa: F811
    for folder in (repo, tmp_path, config_dir()):
        folder.mkdir(exist_ok=True, parents=True)
        with pytest.raises(ValueError, match="own copy"):
            sandbox.run(["python", "-c", "1"], folder, 10)


@pytest.mark.skipif(os.name == "nt", reason="bubblewrap")
@pytest.mark.parametrize("kind", ["missing", "broken"])
def test_without_bubblewrap_nothing_runs(copy, monkeypatch, tmp_path, kind):
    fake = tmp_path / "bwrap"
    if kind == "broken":
        fake.write_text("#!/bin/sh\nexit 1\n")
        fake.chmod(0o755)
    monkeypatch.setattr(sandbox, "BWRAP", str(fake))
    sandbox._bwrap_problem.cache_clear()
    try:
        with pytest.raises(sandbox.SandboxUnavailable):
            py(copy, "open('ran', 'w')")
    finally:
        sandbox._bwrap_problem.cache_clear()
    assert not (copy / "ran").exists()


@pytest.mark.skipif(os.name != "nt", reason="AppContainer")
@pytest.mark.parametrize("step", ["_NewProfile", "_SetJob", "_SetAttr", "_Assign"])
def test_a_windows_sandbox_that_cannot_be_set_up_runs_nothing(copy, monkeypatch, step):
    from agent import sandbox_windows
    monkeypatch.setattr(sandbox_windows, step, lambda *a: 1 if step == "_NewProfile" else 0)
    with pytest.raises(sandbox.SandboxUnavailable):
        py(copy, "open('ran', 'w')")
    time.sleep(0.3)
    assert not (copy / "ran").exists()


def test_a_task_has_no_other_way_to_start_a_program():
    """The files that carry out a task's requests start nothing themselves, and commands stay off."""
    assert containment.ACTIVE
    for f in ("tools.py", "service.py", "loop.py", "policy.py", "commands.py", "workflows.py"):
        text = (Path(sandbox.__file__).parent / f).read_text(encoding="utf-8")
        assert not re.search(r"\b(subprocess|pty|system|popen|spawn\w*|exec[lv]\w*)\(|import subprocess", text), f
        assert text.count("sandbox.run(") == (f == "tools.py"), f
