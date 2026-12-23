"""Security remediation plan, independent small fixes (22 Dec 2026): P1-4 protected folders at any depth and in any
letter case, P1-6 non-ASCII names in the review, P1-7 git version floor, P2-8 the jail lives in agent/, P2-9 the
memory warning does not stall a task start, P2-10 diagnostics ignore running task copies, P2-11 git output in English."""
import os
import re
import sys
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import worktrees
from agent.tools import Toolbox

ID = ["-c", "user.name=t", "-c", "user.email=t@t"]


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *ID, *a], capture_output=True, text=True, check=True).stdout


def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


# ---------------------------------------------------------------- P1-4
@pytest.mark.parametrize("path", ["vendor/lib/.git/hooks/pre-commit", ".OMNI/backups/x", "a/.omni/b", "sub/.Git/config"])
def test_protected_folders_are_refused_at_any_depth_and_in_any_case(tmp_path, path):
    r = repo(tmp_path)
    (r / "vendor" / "lib").mkdir(parents=True)
    git(r / "vendor" / "lib", "init", "-q")             # a nested repository with its own hooks folder
    tb = Toolbox(r)
    wrote = tb.run("write_file", {"path": path, "content": "#!/bin/sh\necho pwned\n"})
    assert not wrote.ok and "protected" in wrote.output
    assert not (r / path).exists()


def test_reading_a_nested_git_folder_is_refused_and_ordinary_names_still_work(tmp_path):
    r = repo(tmp_path)
    (r / "vendor" / "lib").mkdir(parents=True)
    git(r / "vendor" / "lib", "init", "-q")
    tb = Toolbox(r)
    assert "protected" in tb.run("read_file", {"path": "vendor/lib/.git/config"}).output
    for ok_path in ("git/notes.txt", ".github/workflows/ci.yml", "omni/x.txt"):
        assert tb.run("write_file", {"path": ok_path, "content": "fine\n"}).ok


# ---------------------------------------------------------------- P1-6
@pytest.mark.usefixtures("uncontained")
def test_review_lists_non_ascii_file_names_as_they_are(tmp_path):
    wt = worktrees.create(repo(tmp_path), "t1")
    (wt / "café.py").write_text("x\n", encoding="utf-8")
    assert worktrees.status(wt, ["café.py"])["files"] == ["café.py"]


# ---------------------------------------------------------------- P1-7
@pytest.mark.parametrize("text, version", [("git version 2.56.1.windows.1", (2, 56)), ("git version 2.17.1", (2, 17)),
                                           ("git version 2.51.0", (2, 51)), ("git version 1.8.3.1", (1, 8))])
def test_git_version_is_read_from_the_usual_forms(text, version):
    assert worktrees.parse_git_version(text) == version


def test_isolated_tasks_are_refused_on_a_git_older_than_the_floor(tmp_path, monkeypatch):
    r = repo(tmp_path)
    monkeypatch.setattr(worktrees, "git_version", lambda: (2, 16))
    with pytest.raises(ValueError, match=r"git 2\.17"):
        worktrees.create(r, "t1")
    assert "omni/t1" not in git(r, "branch")


# ---------------------------------------------------------------- P2-8
def test_the_product_imports_nothing_from_the_legacy_core_package():
    agent = Path(__file__).resolve().parents[1] / "agent"
    offenders = [p.name for p in agent.rglob("*.py")
                 if re.search(r"^\s*(from|import)\s+core(\.|\s|$)", p.read_text(encoding="utf-8"), re.M)]
    assert offenders == []


# ---------------------------------------------------------------- P2-9
def test_the_memory_warning_waits_at_most_half_a_second_for_ollama(monkeypatch):
    from agent import ollama_admin
    from agent.service import SessionManager
    seen = []

    def fake_get(path, timeout=5):
        seen.append(timeout)
        raise OSError("refused")
    monkeypatch.setattr(ollama_admin, "_get", fake_get)
    SessionManager(store=None)._warn_low_memory(SimpleNamespace(push=lambda *a, **k: None), "m")
    assert seen and max(seen) <= 0.5


# ---------------------------------------------------------------- P2-10
@pytest.mark.usefixtures("uncontained")
def test_diagnostics_do_not_count_a_running_tasks_copy_as_kept(tmp_path):
    from agent.diagnostics import report
    from agent.service import SessionManager
    m = SessionManager(store=None)
    worktrees.create(repo(tmp_path), "t1")
    m.sessions["t1"] = SimpleNamespace(status="running")
    check = lambda: next(c for c in report(m)["checks"] if c["name"] == "task copies")
    assert check()["status"] == "ok"
    m.sessions["t1"].status = "done"
    assert check()["status"] == "warn"


# ---------------------------------------------------------------- P2-11
@pytest.mark.usefixtures("uncontained")
def test_omni_runs_git_with_english_messages(monkeypatch, tmp_path):
    seen = {}
    real = subprocess.run

    def spy(argv, **kw):
        seen.update(kw.get("env") or {})
        return real(argv, **kw)
    monkeypatch.setattr(worktrees.subprocess, "run", spy)
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    worktrees._git("--version", home=tmp_path)
    assert seen.get("LC_ALL") == "C"                    # errors shown to the user are in one language


# ---------------------------------------------------------------- review additions (22 Dec, hygiene remediation)
def test_malformed_git_version_output_gives_a_clear_error():
    with pytest.raises(ValueError, match="could not read the git version"):
        worktrees.parse_git_version("not git at all")


def test_missing_git_gives_a_clear_error_for_isolated_tasks(tmp_path, monkeypatch):
    def no_git(*a, **k):
        raise FileNotFoundError("git")
    worktrees.git_version.cache_clear()
    monkeypatch.setattr(worktrees, "_git", no_git)
    (tmp_path / "p" / ".git").mkdir(parents=True)
    try:
        with pytest.raises(ValueError, match="need git"):
            worktrees.create(tmp_path / "p", "t1")
    finally:
        worktrees.git_version.cache_clear()


@pytest.mark.parametrize("status, kept", [("queued", False), ("running", False), ("waiting", False), ("done", True),
                                          ("error", True), ("interrupted", True), ("stopped", True),
                                          ("needs_review", True)])
@pytest.mark.usefixtures("uncontained")
def test_diagnostics_count_every_finished_state_as_kept_and_no_unfinished_one(tmp_path, status, kept):
    from agent.diagnostics import report
    from agent.service import SessionManager
    m = SessionManager(store=None)
    worktrees.create(repo(tmp_path), "t1")
    m.sessions["t1"] = SimpleNamespace(status=status)
    c = next(c for c in report(m)["checks"] if c["name"] == "task copies")
    assert (c["status"] == "warn") is kept


def test_a_slow_ollama_does_not_break_the_task_start(monkeypatch):
    from agent import ollama_admin
    from agent.service import SessionManager

    def slow(path, timeout=5):
        raise TimeoutError("timed out")
    monkeypatch.setattr(ollama_admin, "_get", slow)
    SessionManager(store=None)._warn_low_memory(SimpleNamespace(push=lambda *a, **k: None), "m")   # no exception


@pytest.mark.skipif(sys.platform == "win32", reason="Windows file names are always Unicode")
@pytest.mark.usefixtures("uncontained")
def test_non_utf8_file_names_are_listed_with_a_replacement_character(tmp_path):
    wt = worktrees.create(repo(tmp_path), "t1")
    name = os.fsdecode(b"caf\xe9.py")                   # surrogate-escaped on Linux
    (wt / name).write_bytes(b"x\n")
    st = worktrees.status(wt, [name])
    assert len(st["files"]) == 1 and "\ufffd" in st["files"][0]
    str(st).encode("utf-8")                             # the desktop app gets this as JSON
    user = worktrees.repo_of(wt)
    assert worktrees.merge(wt, [name], st["review"]) == st["files"] and (user / name).read_bytes() == b"x\n"
