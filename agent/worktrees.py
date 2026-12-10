"""Isolated git worktrees for tasks (Phase 6a). Shared by every front end through SessionManager.

A task can run in its own checkout on branch `omni/<task id>`, kept under the config folder, so the user's folder is
untouched until they merge. Merge and discard are only called by SessionManager after the user confirmed, and are
written to the audit log there. Git runs with argument lists (no shell). OMNI's own `.omni/` folder (undo backups)
is never committed, and nor is anything else the task did not edit itself (test caches, build output).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from agent.settings import config_dir


def _git(cwd: Path | str, *args: str, check: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, shell=False, timeout=60)
    if check and p.returncode:
        raise RuntimeError(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def root() -> Path:
    return config_dir() / "worktrees"


def create(repo: str | Path, sid: str) -> Path:
    """New worktree for task `sid` at the repo's current commit. The repo must be a git repo with a commit."""
    top = Path(_git(repo, "rev-parse", "--show-toplevel").strip()).resolve()
    _git(top, "rev-parse", "--verify", "HEAD")   # an empty repo has nothing to branch from
    path = root() / sid
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(top, "worktree", "add", "-b", f"omni/{sid}", str(path), "HEAD")
    return path


def owns(path: str | Path) -> bool:
    """True if `path` is one of OMNI's task worktrees (so merge/discard may act on it)."""
    p = Path(path).resolve()
    return p.parent == root().resolve() and (p / ".git").is_file()


def repo_of(wt: str | Path) -> Path:
    return Path(_git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()).parent


def _branch(wt: str | Path) -> str:
    return _git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip()


def _base(wt: str | Path) -> str:
    return _git(wt, "merge-base", "HEAD", _git(repo_of(wt), "rev-parse", "HEAD").strip()).strip()


def status(wt: str | Path, edited: list[str]) -> dict:
    """Branch, the user's folder, changed files and the diff against where the task started. Only `edited` (the
    files the task's tools changed) are staged, in the task's own checkout; the user's folder is not touched."""
    base = _base(wt)
    _git(wt, "reset", "-q")
    if edited:
        _git(wt, "add", "-A", "--", *edited)
    files = [f for f in _git(wt, "diff", "--cached", "--name-only", base).splitlines() if f]
    return {"branch": _branch(wt), "path": str(wt), "repo": str(repo_of(wt)), "files": files,
            "diff": _git(wt, "diff", "--cached", base)}


def merge(wt: str | Path, message: str, edited: list[str]) -> list[str]:
    """Commit the task's changes on its branch and merge it into the user's current branch. Refuses when the
    user's folder has uncommitted changes; a conflict is aborted, leaving the user's folder as it was."""
    repo = repo_of(wt)
    if _git(repo, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("your folder has uncommitted changes; commit or stash them first")
    files = status(wt, edited)["files"]
    if not files:
        raise ValueError("the task changed nothing, so there is nothing to merge")
    ident = [] if _git(wt, "config", "user.email", check=False).strip() else \
        ["-c", "user.name=OMNI", "-c", "user.email=omni@localhost"]
    if _git(wt, "diff", "--cached", "--name-only").strip():
        _git(wt, *ident, "commit", "-q", "-m", message)
    try:
        _git(repo, *ident, "merge", "--no-ff", "--no-edit", _branch(wt))
    except RuntimeError:
        _git(repo, "merge", "--abort", check=False)
        raise RuntimeError("the merge had conflicts and was cancelled; your folder is unchanged") from None
    branch = _branch(wt)
    _git(repo, "worktree", "remove", "--force", str(wt))   # merged: nothing is left in it (audit finding 7)
    _git(repo, "branch", "-d", branch)                     # -d: git refuses if the branch were not merged
    return files


def discard(wt: str | Path) -> None:
    """Remove the worktree and its branch. The user's folder is not touched."""
    repo, branch = repo_of(wt), _branch(wt)
    _git(repo, "worktree", "remove", "--force", str(wt))
    _git(repo, "branch", "-D", branch)
