"""What a task can access (OMNI-CHAT-005).

Built once, when the task starts, from the same settings object the task runs with, so later changes to the global
settings never change what a running task reports. Every rule is asked of `policy.decide` with the task's mode;
nothing here grants or changes a permission. No key values or key names, and no path except the project folder.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from agent.commands import DENY_EXECUTABLES, DENY_GIT
from agent.policy import decide
from agent.providers import PRESETS
from agent.settings import Settings
from agent.tools import TOOL_SPECS

# shortcut: policy decides each real command; these examples stand for their group. Tests pin them to decide().
EXAMPLE_COMMANDS = {"test_commands": "python -m pytest", "readonly_git": "git status", "other_commands": "make build"}


def _endpoint(url: str) -> str:
    """scheme://host[:port] only: no user, password, path or query."""
    try:
        p = urlsplit(url)
        port = f":{p.port}" if p.port else ""
    except ValueError:
        return ""
    return f"{p.scheme}://{p.hostname}{port}" if p.scheme and p.hostname else ""


def rules(mode: str) -> dict[str, str]:
    return {"read_files": decide("read", "read_file", {}, mode).action,
            "change_files": decide("write", "write_file", {}, mode).action,
            "commit": decide("command", "git_commit", {}, mode).action,
            **{k: decide("command", "run_command", {"command": c}, mode).action for k, c in EXAMPLE_COMMANDS.items()},
            "outside_folder": "deny"}   # the toolbox jail refuses every path outside the project folder


def access_summary(settings: Settings, workspace: str) -> dict[str, Any]:
    mode = settings.mode
    preset = PRESETS.get(settings.provider)
    tools: dict[str, list[str]] = {"read": [], "write": [], "command": []}
    for spec in TOOL_SPECS:
        tools[spec["kind"]].append(spec["name"])
    return {"workspace": workspace, "provider": settings.provider, "model": settings.model,
            "remote": bool(preset and preset.remote),
            "endpoint": _endpoint(settings.base_url or (preset.base_url if preset else "")),
            "mode": mode, "max_steps": settings.max_steps, "max_minutes": settings.max_minutes,
            "tools": tools, "rules": rules(mode),
            "always_denied": {"programs": sorted(DENY_EXECUTABLES), "git": sorted(DENY_GIT)}}
