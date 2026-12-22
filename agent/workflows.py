"""Workflow definitions (Phase 6b): validated data that SessionManager runs stage by stage.

Each stage runs the existing Agent loop with only its own tools; every tool call still goes through the normal
policy and approval path, so a workflow can never do more than the task's mode allows. Methodology numbers and
names are the authoritative ones in docs/OMNI_SPEC.md §5.4 / docs/LEARNING_METHODOLOGIES.md.
"""
from __future__ import annotations

from typing import Any

from agent.tools import SPECS_BY_NAME

READ = ["read_file", "list_files", "grep", "git_status", "git_diff"]
EDIT = READ + ["edit_file", "write_file", "run_command"]

BUILTIN: dict[str, dict[str, Any]] = {
    "test-driven-verify-retry": {
        "id": "test-driven-verify-retry", "version": "1.0.0", "name": "Test-driven verify & retry", "methodology": 4,
        "use_when": "bug fix, small feature (needs a project test command)",
        "stages": [
            {"id": "understand", "role": "researcher", "tools": READ,
             "instruction": "Only read. Find the code involved and the test that shows the problem. "
                            "Reply with short findings: files, functions, and what is wrong."},
            {"id": "implement", "role": "implementer", "tools": EDIT, "needs": ["understand"], "verify": True,
             "instruction": "Fix it using the findings.",
             "with_tests": "Run the project's tests and keep fixing until they pass."},
        ],
        "completion": "project tests pass",
    },
    "plan-and-execute": {
        "id": "plan-and-execute", "version": "1.0.0", "name": "Plan-and-execute / modular decomposition",
        "methodology": 7, "use_when": "changes that touch several places",
        "stages": [
            {"id": "plan", "role": "planner", "tools": READ,
             "instruction": "Only read. Write a short numbered plan: each step names the file and the change."},
            {"id": "execute", "role": "implementer", "tools": EDIT, "needs": ["plan"], "verify": True,
             "instruction": "Carry out the plan one step at a time, checking each step.",
             "with_tests": "Then run the tests."},
        ],
        "completion": "every plan step done and project tests pass",
    },
}

WRITES = {n for n, s in SPECS_BY_NAME.items() if s["kind"] != "read"}


def validate(d: dict[str, Any], mode: str = "ask") -> list[str]:
    """Problems with a definition; empty means it may run. Stages must come after the stages they need (so there
    are no cycles), use only known tools, and never need more than the task's mode allows."""
    errors = [f"missing {k}" for k in ("id", "version", "name", "methodology", "stages") if not d.get(k)]
    seen: set[str] = set()
    for st in d.get("stages") or []:
        sid = st.get("id", "?")
        if sid in seen:
            errors.append(f"stage {sid} appears twice")
        errors += [f"stage {sid}: unknown tool {t}" for t in st.get("tools", []) if t not in SPECS_BY_NAME]
        errors += [f"stage {sid} needs {n}, which does not come before it" for n in st.get("needs", []) if n not in seen]
        if not st.get("tools"):
            errors.append(f"stage {sid} has no tools")
        if mode == "readonly" and WRITES & set(st.get("tools", [])):
            errors.append(f"stage {sid} changes files, but the task is read-only")
        seen.add(sid)
    return errors


def get(wid: str, mode: str = "ask") -> dict[str, Any]:
    d = BUILTIN.get(wid)
    if d is None:
        raise ValueError(f"unknown workflow {wid}; choose one of: {', '.join(BUILTIN)}")
    problems = validate(d, mode)
    if problems:
        raise ValueError(f"workflow {wid} cannot run: {'; '.join(problems)}")
    return d
