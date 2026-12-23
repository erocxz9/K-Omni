"""OS sandbox for programs a task starts (D-052). Toolbox._exec, the one place a task can start a program, has no other
way to do it (D-056). Commands themselves stay off (agent/containment.py) until the owner turns them on.

A program in here can change one folder, the task's own copy. It cannot read the user's files or OMNI's settings, reach
any network (this computer's own ports included), or open other processes, and nothing it starts outlives run().
  Windows  an AppContainer without capabilities, in a job object
  Linux    bubblewrap with every namespace unshared and only the system folders and the language runtime visible
There is no fallback: if the sandbox cannot be set up, run() raises SandboxUnavailable and nothing is started.
Not limited: CPU time (only the timeout) and, on Linux, memory; disk use only through the size of the output.
"""
from __future__ import annotations

import functools
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from agent.worktrees import is_legacy, owns

MAX_OUTPUT_BYTES = 20_000_000
MAX_PROCESSES = 64
MAX_MEMORY = 4 * 1024 ** 3


class SandboxUnavailable(RuntimeError):
    pass


def problem() -> str:
    """Why there can be no sandbox on this computer; "" if nothing is known to be in the way."""
    if os.name == "nt":
        return ""
    return _bwrap_problem() if sys.platform == "linux" else "there is no sandbox for this system"


@dataclass
class Result:
    returncode: int | None   # None: ended by the timeout, Stop or the output limit
    output: str
    reason: str = ""


def run(argv: list[str], work: str | Path, timeout: float, cancel: threading.Event | None = None) -> Result:
    """Run `argv` (no shell) in the task copy `work`. "python" means the Python that runs project tests."""
    work = Path(work).resolve()
    if not owns(work) or is_legacy(work):
        raise ValueError("programs run only in a task's own copy")
    home, name = work.parent, uuid.uuid4().hex
    tmp = work / ".omni" / "tmp"   # .omni is never reviewed or merged
    if not tmp.resolve().is_relative_to(work):   # an earlier program may have left a link there
        raise ValueError("the task's .omni folder leads outside its copy")
    tmp.mkdir(parents=True, exist_ok=True)
    log = home / f"{name}.log"   # beside the copy: the program gets the open file, not the folder
    try:
        with open(log, "xb") as out:
            start = _windows if os.name == "nt" else _linux
            code, reason = start(argv, work, tmp, out, _watch(timeout, cancel, log))
        with open(log, "rb") as fh:
            return Result(code, fh.read(MAX_OUTPUT_BYTES).decode("utf-8", "replace"), reason)
    finally:
        log.unlink(missing_ok=True)


def _watch(timeout: float, cancel: threading.Event | None, log: Path):
    end = time.monotonic() + timeout

    def why_stop() -> str:
        if cancel is not None and cancel.is_set():
            return "stopped"
        if time.monotonic() > end:
            return f"timed out after {timeout:g}s"
        return "wrote too much output" if log.stat().st_size > MAX_OUTPUT_BYTES else ""
    return why_stop


def _is_python(name: str) -> bool:
    """The Python for project code, by name or as the full path that agent.commands.parse_command puts there."""
    from agent.commands import python_executable
    return name in ("python", "python3") or name == python_executable()


def _python() -> tuple[Path, Path, list[Path]]:
    """(interpreter, its installation, its package folders) of the Python that runs project tests."""
    from agent.commands import python_executable
    exe = python_executable()
    if not exe:
        raise SandboxUnavailable("no Python found to run the project's code")
    code = "import sys,site;print(sys.executable);print(sys.base_prefix);print('\\n'.join(p for p in sys.path if p.endswith('-packages')))"
    from agent import containment
    out = subprocess.run([exe, "-I", "-c", code], capture_output=True, text=True, timeout=30, env=containment.clean_env(),
                         creationflags=containment.NO_WINDOW)
    lines = out.stdout.splitlines()
    if out.returncode or len(lines) < 2:
        raise SandboxUnavailable("the Python for project code could not be started")
    return Path(lines[0]), Path(lines[1]).resolve(), [Path(x).resolve() for x in lines[2:] if Path(x).is_dir()]


# ---------------------------------------------------------------- Linux
BWRAP = "/usr/bin/bwrap"   # a fixed path: PATH may hold a folder the user's projects can write to


@functools.cache
def _bwrap_problem() -> str:
    if not os.path.isfile(BWRAP):
        return "bubblewrap is not installed (package: bubblewrap)"
    p = subprocess.run([BWRAP, "--unshare-all", "--ro-bind", "/", "/", "/bin/true"], capture_output=True, text=True, timeout=20)
    return "" if p.returncode == 0 else f"bubblewrap cannot create a sandbox here: {p.stderr.strip()[:200]}"


def _linux(argv: list[str], work: Path, tmp: Path, out, why_stop) -> tuple[int | None, str]:
    if problem():
        raise SandboxUnavailable(problem())
    see: list[Path] = []
    env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": "/tmp", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    if _is_python(argv[0]):
        exe, base, packages = _python()
        argv = [str(exe.resolve()), *argv[1:]]
        see = [base, *packages]
        env["PYTHONPATH"] = os.pathsep.join(map(str, packages))
    home = Path.home().resolve()
    see = [p for p in see if not p.is_relative_to("/usr") and p != home and p not in home.parents]
    system = [x for d in ("/bin", "/sbin", "/lib", "/lib64") if os.path.lexists(d)
              for x in (("--symlink", os.readlink(d), d) if os.path.islink(d) else ("--ro-bind", d, d))]
    cmd = [BWRAP, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
           "--ro-bind", "/usr", "/usr", *system, "--ro-bind-try", "/etc/alternatives", "/etc/alternatives",
           "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for path in see:
        cmd += ["--ro-bind", str(path), str(path)]
    cmd += ["--bind", str(work), str(work), "--chdir", str(work)]
    for k, v in env.items():
        cmd += ["--setenv", k, v]
    p = subprocess.Popen([*cmd, "--", *argv], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env={}, close_fds=True)
    try:   # killing bwrap ends its process namespace, and with it everything the program started
        while p.poll() is None:
            reason = why_stop()
            if reason:
                return None, reason
            time.sleep(0.02)
        return p.returncode, ""
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()


# ---------------------------------------------------------------- Windows
# Runs at the start of every Python in the sandbox.
#  * Mode 0o700 on Windows means "only this user", which leaves out the sandbox's own identity: tempfile would make
#    folders it cannot open. They are inside the task's copy, so ordinary permissions are right.
#  * Some Windows versions (Server images) do not let a container open the null device, which pytest and subprocess use.
#    shortcut: the stand-in file keeps what is written to it, fine until a program relies on reading nothing back.
SITECUSTOMIZE = """import os
_mkdir = os.mkdir


def mkdir(path, mode=0o777, *, dir_fd=None):
    _mkdir(path)


os.mkdir = mkdir
try:
    os.close(os.open(os.devnull, os.O_RDWR))
except OSError:
    os.devnull = os.path.join(os.environ["TEMP"], "null")
    os.close(os.open(os.devnull, os.O_RDWR | os.O_CREAT))
"""


def _windows(argv: list[str], work: Path, tmp: Path, out, why_stop) -> tuple[int | None, str]:
    from agent.sandbox_windows import launch
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env = {"SYSTEMROOT": root, "SYSTEMDRIVE": os.path.splitdrive(root)[0], "WINDIR": root, "PATHEXT": ".COM;.EXE",
           "COMSPEC": rf"{root}\System32\cmd.exe", "PATH": rf"{root}\System32;{root}", "TEMP": str(tmp), "TMP": str(tmp),
           "USERPROFILE": str(work), "HOME": str(work), "APPDATA": str(tmp), "LOCALAPPDATA": str(tmp),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "NoDefaultCurrentDirectoryInExePath": "1"}
    if _is_python(argv[0]):
        argv = [str(_windows_python()), *argv[1:]]
    else:
        found = shutil.which(argv[0])
        if not found:
            raise FileNotFoundError(argv[0])
        argv = [found, *argv[1:]]
        env["PATH"] += os.pathsep + os.path.dirname(found)
    return launch(argv, work, env, out, why_stop, MAX_PROCESSES, MAX_MEMORY)


def _windows_python() -> Path:
    """A copy of the Python installation that sandboxed programs may read. Its permissions are widened, never those of the
    user's own installation; a sandboxed program cannot change it."""
    from agent import containment
    from agent.sandbox_windows import let_sandboxes_read
    from agent.settings import config_dir
    exe, base, packages = _python()
    stamp = hashlib.sha256("\n".join([str(base), *(f"{p}:{p.stat().st_mtime_ns}" for p in (base, *packages))]).encode()).hexdigest()[:16]
    target = config_dir() / "sandbox" / f"python-{stamp}"
    if (target / "ready").exists():
        return target / "python.exe"
    part = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}")
    skip = shutil.ignore_patterns("test", "tests", "Doc", "tcl", "include", "libs", "Scripts")
    try:
        shutil.copytree(base, part, ignore=skip)
        for p in packages:
            if not p.is_relative_to(base):
                shutil.copytree(p, part / "Lib" / "site-packages", dirs_exist_ok=True)
        (part / "Lib" / "site-packages" / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
        # sandboxed programs cannot store compiled files there, and compiling on every start takes a minute
        subprocess.run([str(part / "python.exe"), "-I", "-m", "compileall", "-q", "-j", "4", str(part / "Lib")],
                       capture_output=True, timeout=300, env=containment.clean_env(), creationflags=containment.NO_WINDOW)
        let_sandboxes_read(part)
        (part / "ready").touch()
        try:
            part.rename(target)
        except OSError:   # another task made it at the same moment
            if not (target / "ready").exists():
                raise
    finally:
        shutil.rmtree(part, ignore_errors=True)
    return target / "python.exe"


