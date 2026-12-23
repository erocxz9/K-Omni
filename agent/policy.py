"""Approval policy: reads run freely; writes and commands need approval unless allowed."""
from dataclasses import dataclass
from typing import Any

from agent import containment
from agent.commands import changes_git, denial_reason, is_safe_command, is_test_command, parse_command


@dataclass
class Decision:
    action: str  # allow | ask | deny
    reason: str = ""
    tag: str = ""  # "test": a test run, approved once per task in Ask mode


MODES = ("ask", "auto", "readonly")


def decide(kind: str, name: str, args: dict[str, Any], mode: str = "ask") -> Decision:
    """kind is the tool's kind: read | write | command."""
    if containment.ACTIVE and name in containment.BLOCKED_TOOLS:
        return Decision("deny", containment.COMMANDS)
    if kind == "read":
        return Decision("allow")
    if name == "run_command":
        argv, error = parse_command(args.get("command", ""))
        if error or argv is None:
            return Decision("deny", error or "invalid command")
        reason = denial_reason(argv)
        if reason:
            return Decision("deny", reason)
        if is_test_command(argv) and mode == "readonly":
            return Decision("deny", "read-only mode: running tests executes project code")
        if is_test_command(argv) and mode == "ask":
            # test files are project code: a repository could run anything through them (D-029)
            return Decision("ask", "runs the project's test code; approved once for this task", tag="test")
        if is_safe_command(argv):
            return Decision("allow", "test or read-only command")
        if mode == "readonly":
            return Decision("deny", "read-only mode: only test and read-only git commands may run")
        if changes_git(argv):   # commits, branches and refs are shared with the user's repository: never silent
            return Decision("ask", "changes git state (staging, commits, branches, merges); asked even in Auto mode")
        return Decision("allow" if mode == "auto" else "ask")
    if mode == "readonly":
        return Decision("deny", "read-only mode: changes are not allowed")
    return Decision("allow" if mode == "auto" else "ask")
