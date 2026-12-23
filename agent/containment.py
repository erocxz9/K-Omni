"""Containment (owner decision, 22 Dec 2026). A command a task runs can read OMNI's attach key, change the user's
repository and use the network, and git itself runs programs named in a repository's config, hooks and attributes. So
until the owner turns them on, OMNI starts neither for a task; behind this switch the sandbox is the only way in (D-056). The one git OMNI itself
starts is the fixed set of calls in agent/worktrees.py that make a task's own copy (D-050).

ACTIVE is a constant on purpose: no option, file or environment variable turns containment off.
"""
import os

ACTIVE = True
BLOCKED_TOOLS = frozenset({"run_command", "git_status", "git_diff", "git_commit"})
COMMANDS = ("running commands, tests and git is turned off in this version of OMNI; "
            "file tools still work. Run the project's tests yourself")
NO_TESTS = "Commands and tests cannot run in this task. Finish after editing and say that the tests were not run."
BENCHMARKS = "benchmarks with a real model are turned off in this version of OMNI: they run code the model wrote"

# What a child process may inherit: enough to find programs, folders and the locale. Never OMNI's token or API keys.
_KEEP = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PROGRAMFILES", "PROGRAMFILES(X86)",
         "PROGRAMDATA", "HOME", "HOMEDRIVE", "HOMEPATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME",
         "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "NODEFAULTCURRENTDIRECTORYINEXEPATH"}

# For every program OMNI starts itself: the core has no console, so Windows would open a terminal window for it.
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def refuse(reason: str) -> None:
    if ACTIVE:
        raise ValueError(reason)


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k.upper() in _KEEP}
