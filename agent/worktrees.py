"""Isolated git worktrees for tasks (Phase 6a). Shared by every front end through SessionManager.

A task can run in its own checkout on branch `omni/<task id>`, kept under the config folder, so the user's folder is
untouched until they merge. Merge and discard are only called by SessionManager after the user confirmed, and are
written to the audit log there. Git runs with argument lists (no shell). OMNI's own `.omni/` folder (undo backups)
is never committed, and nor is anything else the task did not edit itself (test caches, build output).
"""
from __future__ import annotations

import functools
import re
import subprocess
from pathlib import Path

from agent import containment
from agent.settings import config_dir


MIN_GIT = (2, 17)   # git worktree remove


def _git(cwd: Path | str, *args: str, check: bool = True) -> str:
    containment.refuse(containment.COPIES)
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, shell=False, timeout=60,
                       encoding="utf-8", errors="replace", env={**containment.clean_env(), "LC_ALL": "C"})   # messages are parsed
    if check and p.returncode:
        raise RuntimeError(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def root() -> Path:
    return config_dir() / "worktrees"


def parse_git_version(text: str) -> tuple[int, int]:
    m = re.search(r"(\d+)\.(\d+)", text)
    if not m:
        raise ValueError(f"could not read the git version from {text.strip()[:60]!r}")
    return int(m.group(1)), int(m.group(2))


@functools.cache
def git_version() -> tuple[int, int]:
    try:
        return parse_git_version(_git(".", "--version"))
    except (OSError, RuntimeError) as exc:   # not installed or not runnable
        raise ValueError(f"isolated tasks need git {MIN_GIT[0]}.{MIN_GIT[1]} or newer, and git could not be run ({exc})") from exc


def create(repo: str | Path, sid: str) -> Path:
    """New worktree for task `sid` at the repo's current commit. The repo must be a git repo with a commit."""
    if git_version() < MIN_GIT:
        raise ValueError(f"isolated tasks need git {MIN_GIT[0]}.{MIN_GIT[1]} or newer; this computer has "
                         f"{'.'.join(map(str, git_version()))}")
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
    common = Path(_git(wt, "rev-parse", "--git-common-dir").strip())   # may be relative; --path-format needs git 2.31
    return (common if common.is_absolute() else Path(wt) / common).resolve().parent


def _branch(wt: str | Path) -> str:
    return _git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip()


def _base(wt: str | Path) -> str:
    return _git(wt, "merge-base", "HEAD", _git(repo_of(wt), "rev-parse", "HEAD").strip()).strip()


def status(wt: str | Path, edited: list[str]) -> dict:
    """Branch, the user's folder, changed files and the diff against where the task started. Only `edited` (the
    files the task's tools changed) are staged, in the task's own checkout; the user's folder is not touched."""
    base = _base(wt)
    _git(wt, "read-tree", base)   # start from where the task began, so anything it committed itself is left out
    if edited:
        _git(wt, "add", "-A", "--", *edited)
    files = [f for f in _git(wt, "diff", "--cached", "--name-only", "-z", base).split("\0") if f]   # -z: names as-is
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
    tracked = set(_git(repo, "ls-files", "-z").split("\0"))
    clash = [f for f in files if f not in tracked and (repo / f).exists()]   # git would refuse, or overwrite if ignored
    if clash:
        raise ValueError("these untracked files in your folder would be overwritten: " + ", ".join(clash)
                         + "; move or commit them first. The task's copy is kept.")
    ident = [] if _git(wt, "config", "user.email", check=False).strip() else \
        ["-c", "user.name=OMNI", "-c", "user.email=omni@localhost"]
    # A new commit on top of the task's starting point holding exactly the reviewed files; commits the task made on
    # its branch by other means (a script running git) are not part of it.
    commit = _git(wt, *ident, "commit-tree", _git(wt, "write-tree").strip(), "-p", _base(wt), "-m", message).strip()
    try:
        _git(repo, *ident, "merge", "--no-ff", "--no-edit", commit)
    except RuntimeError as exc:
        _git(repo, "merge", "--abort", check=False)
        if "conflict" in str(exc).lower():
            raise RuntimeError("the merge had conflicts and was cancelled; your folder is unchanged") from None
        raise RuntimeError(f"the merge failed and was cancelled; your folder is unchanged ({exc})") from None
    branch = _branch(wt)
    _git(repo, "worktree", "remove", "--force", str(wt))   # merged: nothing is left in it (audit finding 7)
    _git(repo, "branch", "-D", branch)                     # its tip is not merged (only the reviewed files are)
    return files


def discard(wt: str | Path) -> None:
    """Remove the worktree and its branch. The user's folder is not touched."""
    repo, branch = repo_of(wt), _branch(wt)
    _git(repo, "worktree", "remove", "--force", str(wt))
    _git(repo, "branch", "-D", branch)
