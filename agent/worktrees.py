"""A task's own copy of the project (D-050). Shared by every front end through SessionManager.

Each isolated task gets a folder `tasks/<id>/` under the config folder:
  base.git    OMNI's private repository with the commit the task started from; what the task's work is compared with
  work/       a separate clone of it, the only folder the task sees
  task.json   the user's folder and the starting commit

Trust rules: git runs in the user's repository once, to copy the commit out, and never changes it. After the task starts,
git never runs in `work/`: its files are read as plain bytes, so nothing the task put there (config, hooks, attributes,
filters) can run. A merge writes exactly the bytes the user reviewed into the user's folder, as ordinary uncommitted
changes, and only over files that are still as they were when the task started.
"""
from __future__ import annotations

import difflib
import functools
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path, PurePosixPath

from agent import containment
from agent.settings import config_dir
from agent.tools import Toolbox, _atomic_write, visible

MIN_GIT = (2, 17)
OLD_COPY = ("this task's copy was made by an older OMNI and shares your repository's .git folder, so OMNI no longer "
            "reviews, merges or discards it. It is kept; use your own git to look at it: ")
# Files that make git, CI or an editor run things: shown first in a review.
CONTROL = re.compile(r"(^|/)(\.gitattributes|\.gitmodules|\.pre-commit-config\.yaml|\.envrc)$"
                     r"|(^|/)(\.github|\.githooks|\.husky|\.vscode|\.idea|\.devcontainer)/", re.IGNORECASE)


def root() -> Path:
    return config_dir() / "tasks"


def legacy_root() -> Path:
    return config_dir() / "worktrees"


def _git(*args: str, timeout: int = 60, home: Path | None = None) -> bytes:
    """The only git OMNI starts while containment is on. It ignores the user's and the system's git settings, runs no
    hook, and speaks no network protocol; a repository's own config can then name nothing that these commands run."""
    env = {**containment.clean_env(), "HOME": str(home or root()), "XDG_CONFIG_HOME": str(home or root()),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
           "GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1", "LC_ALL": "C"}
    try:
        p = subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", *args],
                           capture_output=True, timeout=timeout, cwd=str(home or config_dir()), env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"git {args[0]} did not finish within {timeout} s") from None
    if p.returncode:
        raise RuntimeError(f"git {args[0]} failed: {(p.stderr or p.stdout).decode('utf-8', 'replace').strip()[:300]}")
    return p.stdout


def parse_git_version(text: str) -> tuple[int, int]:
    m = re.search(r"(\d+)\.(\d+)", text)
    if not m:
        raise ValueError(f"could not read the git version from {text.strip()[:60]!r}")
    return int(m.group(1)), int(m.group(2))


@functools.cache
def git_version() -> tuple[int, int]:
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        return parse_git_version(_git("--version").decode("utf-8", "replace"))
    except (OSError, RuntimeError) as exc:   # not installed or not runnable
        raise ValueError(f"isolated tasks need git {MIN_GIT[0]}.{MIN_GIT[1]} or newer, and git could not be run ({exc})") from exc


def _repo_folder(path: str | Path) -> Path:
    """The folder holding `.git`, found by looking, not by asking git: a repository's core.worktree could name any other
    folder, and the merge writes here."""
    from agent.settings import validate_workspace
    p = Path(path).resolve()
    top = next((d for d in (p, *p.parents) if (d / ".git").exists()), None)
    if top is None:
        raise ValueError("isolated tasks need a git repository with at least one commit")
    return validate_workspace(str(top))


def create(repo: str | Path, sid: str) -> Path:
    """A new copy for task `sid` of the repository's last commit. Returns the folder the task works in."""
    if git_version() < MIN_GIT:
        raise ValueError(f"isolated tasks need git {MIN_GIT[0]}.{MIN_GIT[1]} or newer; this computer has "
                         f"{'.'.join(map(str, git_version()))}")
    top, home = _repo_folder(repo), root() / sid
    base, work = home / "base.git", home / "work"
    home.mkdir(parents=True)
    try:
        # --no-local: through git's own transfer, so no hard links and no shared object store
        _git("clone", "-q", "--bare", "--no-local", "--depth", "1", "--template=", "--", str(top), str(base), timeout=300, home=home)
        try:
            commit = _git(f"--git-dir={base}", "rev-parse", "--verify", "HEAD^{commit}", home=home).decode().strip()
        except RuntimeError:
            raise ValueError("isolated tasks need a git repository with at least one commit") from None
        _git(f"--git-dir={base}", "remote", "remove", "origin", home=home)
        _git("clone", "-q", "--no-local", "--template=", "--", str(base), str(work), timeout=300, home=home)
        _git(f"--git-dir={work / '.git'}", "remote", "remove", "origin", home=home)
        (home / "task.json").write_text(json.dumps({"repo": str(top), "commit": commit}), encoding="utf-8")
    except BaseException:
        _remove(home)
        raise
    return work.resolve()


def _remove(folder: Path) -> None:
    def writable_then_retry(func, path, _exc):   # git's object files are read-only, which Windows will not delete
        os.chmod(path, stat.S_IWRITE)
        func(path)
    shutil.rmtree(folder, onerror=writable_then_retry)


def is_legacy(path: str | Path) -> bool:
    p = Path(path).resolve()
    return p.parent == legacy_root().resolve() and (p / ".git").is_file()


def owns(path: str | Path) -> bool:
    """True if `path` is a task's own copy, from this OMNI or an older one."""
    p = Path(path).resolve()
    return (p.name == "work" and p.parent.parent == root().resolve() and (p.parent / "task.json").is_file()) or is_legacy(p)


def kept() -> list[str]:
    """Task ids of all copies on disk."""
    new = [p.name for p in root().iterdir() if owns(p / "work")] if root().is_dir() else []
    old = [p.name for p in legacy_root().iterdir() if owns(p)] if legacy_root().is_dir() else []
    return sorted(new + old)


def _home(work: str | Path) -> Path:
    if is_legacy(work):
        raise ValueError(OLD_COPY + str(work))
    if not owns(work):
        raise ValueError("this folder is not a task's own copy")
    return Path(work).resolve().parent


def _info(work: str | Path) -> dict[str, str]:
    return json.loads((_home(work) / "task.json").read_text(encoding="utf-8"))


def repo_of(work: str | Path) -> Path:
    return Path(_info(work)["repo"])


def _plain_path(top: Path, rel: str) -> Path:
    """`rel` below `top`, refusing anything that is not an ordinary file path there: links, `..`, .git and .omni."""
    parts = PurePosixPath(rel).parts
    if not parts or rel != "/".join(parts) or ".." in parts or "\\" in rel or Path(rel).is_absolute() or rel.startswith("/"):
        raise ValueError(f"not a file inside the project: {rel}")
    box = Toolbox(top)
    path = box._path(rel)
    if path != box.root.joinpath(*parts):   # resolving changed it, so a link (or another spelling) is on the way
        raise ValueError(f"a link or another name is in the way of {rel}")
    if os.path.lexists(path) and not path.is_file():
        raise ValueError(f"not a regular file: {rel}")
    box._check_writable(path)
    return path


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _base(work: str | Path, rel: str) -> bytes | None:
    """The file as the task found it, from OMNI's private repository; None if the task created it."""
    home = _home(work)
    entry = _git("--literal-pathspecs", f"--git-dir={home / 'base.git'}", "ls-tree", "-z", "HEAD", "--", rel, home=home)
    if not entry:
        return None
    mode, kind, sha = entry.split(b"\t")[0].decode().split()
    if kind != "blob" or mode == "120000":
        raise ValueError(f"not a regular file in the project: {rel}")
    return _git(f"--git-dir={home / 'base.git'}", "cat-file", "blob", sha, home=home)


def _changes(work: str | Path, edited: list[str]) -> dict[str, tuple[bytes | None, bytes]]:
    """{file: (as the task found it, as the task left it)} for the files the task's tools edited and really changed."""
    out = {}
    for rel in sorted(set(edited)):
        path = _plain_path(Path(work), rel)
        if not path.is_file():
            raise ValueError(f"{rel} is no longer in the task's copy")
        before, after = _base(work, rel), path.read_bytes()
        if before is None or _lf(before) != _lf(after):
            out[rel] = (before, after)
    return out


def _review_id(work: str | Path, changes: dict[str, tuple[bytes | None, bytes]]) -> str:
    h = hashlib.sha256(json.dumps(_info(work), sort_keys=True).encode())
    for rel, (_, after) in changes.items():
        h.update(json.dumps([rel, hashlib.sha256(after).hexdigest()]).encode())
    return h.hexdigest()


def _shown(rel: str) -> str:
    """A file name as text: Linux allows names that are not valid UTF-8, which JSON cannot carry."""
    return visible(rel.encode("utf-8", "surrogateescape").decode("utf-8", "replace"))


def _diff(rel: str, before: bytes | None, after: bytes) -> str:
    try:
        old, new = ("" if before is None else _lf(before).decode("utf-8")), _lf(after).decode("utf-8")
    except UnicodeDecodeError:
        return f"{rel}: binary file, {len(after)} bytes\n"
    lines = difflib.unified_diff(old.splitlines(), new.splitlines(), "/dev/null" if before is None else f"a/{rel}", f"b/{rel}", lineterm="")
    return visible("\n".join(lines)) + "\n"


def status(work: str | Path, edited: list[str]) -> dict:
    """What the task changed, for the user to review. `review` stands for exactly these bytes: merge() wants it back."""
    changes, info = _changes(work, edited), _info(work)
    return {"path": str(work), "repo": info["repo"], "commit": info["commit"], "files": [_shown(f) for f in changes],
            "flagged": [_shown(f) for f in changes if CONTROL.search(f)],
            "diff": "".join(_diff(_shown(rel), *c) for rel, c in changes.items()), "review": _review_id(work, changes)}


def merge(work: str | Path, edited: list[str], review: str) -> list[str]:
    """Write the reviewed changes into the user's folder. Nothing is written unless every file can be."""
    changes, top = _changes(work, edited), repo_of(work)
    if not (top / ".git").exists():   # never write into (or create) a folder that only has the old name
        raise ValueError(f"your project is no longer at {top}, so nothing was merged. The task's copy is kept")
    if not review or review != _review_id(work, changes):
        raise ValueError("the task's files are not the ones you reviewed; look at the review again before merging")
    if not changes:
        raise ValueError("the task changed nothing, so there is nothing to merge")

    def current(path: Path) -> bytes | None:
        return path.read_bytes() if path.is_file() else None

    plan, blocked = [], []
    for rel, (before, after) in changes.items():
        path = _plain_path(top, rel)
        now = current(path)
        if (now is None) != (before is None) or (now is not None and _lf(now) != _lf(before)):
            blocked.append(rel)
            continue
        if now is not None and b"\r\n" in now and b"\r\n" not in after:      # the user's copy has Windows line endings
            after = after.replace(b"\n", b"\r\n")
        elif now is not None and b"\r\n" not in now and b"\r\n" not in before:
            after = _lf(after)
        plan.append((path, now, after))
    if blocked:
        raise ValueError("these files in your folder are not as they were in the commit the task started from, so nothing was merged: "
                         + ", ".join(map(_shown, blocked)) + ". The task's copy is kept.")
    new_folders = {d for path, _, _ in plan for d in path.parents if not d.exists()}
    done = []
    try:
        for path, now, after in plan:
            if current(path) != now:
                raise ValueError(f"{path.name} changed while merging; nothing was merged")
            done.append((path, now))
            _atomic_write(path, after, project=True)
    except BaseException:
        for path, now in reversed(done):
            if now is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_write(path, now, project=True)
        for folder in sorted(new_folders, key=lambda d: len(d.parts), reverse=True):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        raise
    _remove(_home(work))
    return [_shown(f) for f in changes]


def discard(work: str | Path) -> None:
    """Remove the task's copy. The user's folder is not touched."""
    _remove(_home(work))
