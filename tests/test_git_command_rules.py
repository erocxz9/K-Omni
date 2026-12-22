"""Git commands: read-only forms cannot write files, and global options cannot hide a blocked subcommand."""
import pytest

from agent.policy import decide


@pytest.mark.parametrize("command", [
    "git diff --output=../outside.txt",
    "git log --output=C:/x.txt",
    "git diff --ext-diff",
])
def test_read_only_git_that_writes_or_runs_programs_is_not_auto_allowed(command):
    for mode in ("ask", "readonly"):
        assert decide("command", "run_command", {"command": command}, mode).action != "allow", (command, mode)


@pytest.mark.parametrize("command", [
    "git -C . push",
    "git -c alias.x=!calc x",
    "git --git-dir=.git push",
])
def test_git_global_options_are_denied(command):
    assert decide("command", "run_command", {"command": command}, "auto").action == "deny"


@pytest.mark.usefixtures("uncontained")
def test_plain_read_only_git_still_runs_freely():
    for command in ("git status", "git diff --stat", "git log -n 5"):
        assert decide("command", "run_command", {"command": command}, "ask").action == "allow", command
