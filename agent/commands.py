"""Command parsing and allow/deny rules. Commands never run through a shell."""
import os
import shlex
import shutil
import sys
from pathlib import Path

CHAIN_TOKENS = {"&&", "||", "|", ";", ">", ">>", "<", "&", "2>&1"}
DENY_EXECUTABLES = {
    "rm", "rmdir", "del", "erase", "rd", "format", "mkfs", "dd", "shutdown", "reboot",
    "powershell", "pwsh", "cmd", "bash", "sh", "zsh", "curl", "wget", "nc", "ncat", "ssh",
    "scp", "sudo", "su", "chmod", "chown", "reg", "diskpart", "taskkill", "kill", "pkill",
    "pip", "pip3", "npm", "npx",
    # wrappers that run another command, which would hide it from these rules
    "wsl", "env", "dash", "fish", "ksh", "busybox", "wscript", "cscript", "mshta", "runas",
}
DENY_GIT = {"push", "reset", "clean", "rebase", "filter-branch", "remote", "config", "gc"}
SAFE_GIT = {"status", "diff", "log", "show"}


def split_command(command: str) -> list[str]:
    """Split a command string into argv (Windows-aware)."""
    if os.name == "nt":
        parts = shlex.split(command, posix=False)
        return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    return shlex.split(command)


def _exe_name(token: str) -> str:
    name = Path(token.replace("\\", "/")).name.lower()
    for suffix in (".exe", ".bat", ".cmd", ".ps1", ".com"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


_python_cache: dict[str, str | None] = {}


def python_executable() -> str | None:
    """The Python that runs project tests. From source: the current interpreter. In the packaged app sys.executable is
    omni.exe itself, so the user's own Python on PATH is used instead (never OMNI)."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    if "python" not in _python_cache:
        me = os.path.normcase(os.path.abspath(sys.executable))
        found = None
        for name in ("python", "python3", "py"):
            path = shutil.which(name)
            from agent.languages import is_store_placeholder
            if path and os.path.normcase(os.path.abspath(path)) != me and not is_store_placeholder(path):
                found = path
                break
        _python_cache["python"] = found
    return _python_cache["python"]


def parse_command(command: str) -> tuple[list[str] | None, str | None]:
    """Return (argv, error). Maps python/pytest to the running interpreter."""
    try:
        argv = split_command(command)
    except ValueError as exc:
        return None, f"could not parse command: {exc}"
    if not argv:
        return None, "empty command"
    chained = [a for a in argv if a in CHAIN_TOKENS]
    if chained:
        return None, f"'{chained[0]}' is not supported: run one command at a time, with no pipes or redirects"
    exe = _exe_name(argv[0])
    if exe in ("python", "python3", "py", "pytest"):
        python = python_executable()
        if not python:
            return None, "Python is not installed or not on PATH, so this command cannot run"
        argv = [python] + argv[1:] if exe != "pytest" else [python, "-m", "pytest"] + argv[1:]
    return argv, None


def denial_reason(argv: list[str]) -> str | None:
    """Return why this argv is never allowed, or None."""
    exe = _exe_name(argv[0])
    if exe in DENY_EXECUTABLES:
        return f"'{exe}' is blocked (shells, deletion, network and package tools are not allowed)"
    if argv[1:3] == ["-m", "pip"]:
        return "'pip' is blocked (no package installation)"
    if exe == "git":
        if len(argv) > 1 and argv[1].startswith("-"):  # -C/-c take a value that would hide the subcommand
            return "git options before the subcommand are blocked"
        sub = next((a for a in argv[1:] if not a.startswith("-")), "")
        if sub in DENY_GIT:
            return f"'git {sub}' is blocked"
    return None


def is_test_command(argv: list[str]) -> bool:
    """A safe command that executes project code (a test runner), as opposed to reading git state."""
    if not argv or not is_safe_command(argv):
        return False
    if _exe_name(argv[0]) == "git" or argv[1:] == ["--version"]:
        return False
    return True


def is_safe_command(argv: list[str]) -> bool:
    """Commands that only run tests or read git state may run without approval."""
    if argv[0] == python_executable():
        return argv[1:3] in (["-m", "pytest"], ["-m", "unittest"]) or argv[1:] == ["--version"]
    if _exe_name(argv[0]) == "git":
        sub = next((a for a in argv[1:] if not a.startswith("-")), "")
        # --output writes a file anywhere; --ext-diff runs a configured program
        return sub in SAFE_GIT and not any(a.startswith(("--output", "--ext-diff")) for a in argv[1:])
    from agent.languages import is_safe_test_form  # network-free test runners (SR-04)
    return is_safe_test_form(_exe_name(argv[0]), argv[1:])


def changes_git(argv: list[str]) -> bool:
    """Any git command except the read-only allowlist (staging, commits, branches, refs, merges, stash, aliases...).
    An allowlist, so a subcommand or alias nobody listed is still treated as a change."""
    exe = _exe_name(argv[0])
    return (exe == "git" or exe.startswith("git-")) and not is_safe_command(argv)
