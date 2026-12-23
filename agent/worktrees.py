"""A task's own copy of the project (D-050). Shared by every front end through SessionManager.

Each isolated task gets a folder `tasks/<id>/` under the config folder:
  base.git    OMNI's private repository with the commit the task started from
  found/      the user's files that were not as in that commit (all of them if the folder is not a git repository)
  work/       a separate clone with those files on top: the only folder the task sees
  task.json   the user's folder, the starting commit, tracked files that were missing, and files merged so far
base.git and found/ together are what the task's work is compared with.

Trust rules: git runs in the user's repository twice, to copy the commit out and to list the files that are not ignored,
and never changes it. After the task starts, git never runs in `work/`: its files are read as plain bytes, so nothing the
task put there (config, hooks, attributes, filters) can run. A merge writes exactly the bytes the user reviewed and chose
into the user's folder, as ordinary uncommitted changes, and only over files that are still as they were when the task
started. The files it replaced are kept in `merged/<id>/`, so it can be undone.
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
from agent.tools import Toolbox, _atomic_write, _protected_name, visible

MIN_GIT = (2, 17)
MAX_FILES, MAX_BYTES = 50_000, 1024 ** 3   # of files that are not in the commit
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
                           capture_output=True, timeout=timeout, cwd=str(home or config_dir()), env=env,
                           creationflags=containment.NO_WINDOW)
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


def _repo_folder(path: str | Path) -> tuple[Path, bool]:
    """(the folder holding `.git`, True), or (`path`, False) outside a repository. Found by looking, not by asking git: a
    repository's core.worktree could name any other folder, and the merge writes here."""
    from agent.settings import validate_workspace
    p = Path(path).resolve()
    top = next((d for d in (p, *p.parents) if (d / ".git").exists()), None)
    return validate_workspace(str(top or p)), top is not None


def create(repo: str | Path, sid: str) -> Path:
    """A new copy for task `sid` of the user's folder as it is now. Returns the folder the task works in."""
    top, in_git = _repo_folder(repo)
    if in_git and git_version() < MIN_GIT:
        raise ValueError(f"isolated tasks need git {MIN_GIT[0]}.{MIN_GIT[1]} or newer; this computer has "
                         f"{'.'.join(map(str, git_version()))}")
    home = root() / sid
    base, work, commit = home / "base.git", home / "work", ""
    home.mkdir(parents=True)
    if os.name != "nt":   # it holds the user's files, private ones too (Windows: the settings folder is this user's own)
        home.chmod(0o700)
    try:
        if in_git:
            # --no-local: through git's own transfer, so no hard links and no shared object store
            _git("clone", "-q", "--bare", "--no-local", "--depth", "1", "--template=", "--", str(top), str(base), timeout=300, home=home)
            try:
                commit = _git(f"--git-dir={base}", "rev-parse", "--verify", "HEAD^{commit}", home=home).decode().strip()
            except RuntimeError:
                pass   # no commit yet: every file counts as not committed
        if commit:
            _git(f"--git-dir={base}", "remote", "remove", "origin", home=home)
            _git("clone", "-q", "--no-local", "--template=", "--", str(base), str(work), timeout=300, home=home)
            _git(f"--git-dir={work / '.git'}", "remote", "remove", "origin", home=home)
        else:
            work.mkdir()
        gone = _copy_uncommitted(top, in_git, work.resolve(), home)
        _save(home, {"repo": str(top), "commit": commit, "git": in_git, "gone": gone, "merged": []})
    except BaseException:
        _remove(home)
        raise
    return work.resolve()


def _save(home: Path, info: dict) -> None:
    _atomic_write(home / "task.json", json.dumps(info).encode())


def _copy_uncommitted(top: Path, in_git: bool, work: Path, home: Path) -> list[str]:
    """Put the user's files that differ from the commit into work/ and found/. Returns the tracked files that are missing
    in the user's folder. Links are not followed or copied, and ignored files are left out."""
    if in_git:
        def listed(*which: str) -> list[str]:
            out = _git(f"--git-dir={top / '.git'}", f"--work-tree={top}", "ls-files", "-z", *which, timeout=120, home=home)
            return sorted({os.fsdecode(f) for f in out.split(b"\0") if f})
        gone = [f for f in listed("--cached") if not os.path.lexists(top / f) and ".." not in PurePosixPath(f).parts]
        files = listed("--cached", "--others", "--exclude-standard")
    else:
        gone, files = [], [f for f, _, _ in Toolbox(top)._files(top, "**/*")]
    for rel in gone:
        if (work / rel).parent.resolve() == (work / rel).parent:
            (work / rel).unlink(missing_ok=True)
    count = total = 0
    real_parent = functools.cache(lambda d: d.resolve() == d)
    for rel in files:
        parts = PurePosixPath(rel).parts
        path, target = top / rel, work / rel
        if ".." in parts or any(map(_protected_name, parts)) or path.is_symlink() or not path.is_file() or not real_parent(path.parent):
            continue
        data = path.read_bytes()
        for link in (*reversed(target.parents), target):   # the commit had a link where the user now has a file or folder
            if link.is_relative_to(work) and link.is_symlink():
                link.unlink()
        if target.is_file() and _lf(target.read_bytes()) == _lf(data):
            continue
        count, total = count + 1, total + len(data)
        if count > MAX_FILES or total > MAX_BYTES:
            raise ValueError("this folder holds too many files that are not in a git commit to copy for a task (more than "
                             f"{MAX_FILES} files or {MAX_BYTES // 1024 ** 3} GB). Commit them, list them in .gitignore, or choose a smaller folder")
        for copy in (home / "found" / rel, target):
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(data)
        shutil.copymode(path, target)
    return gone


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


def _info(work: str | Path) -> dict:
    return json.loads((_home(work) / "task.json").read_text(encoding="utf-8"))


def repo_of(work: str | Path) -> Path:
    return Path(_info(work)["repo"])


def _plain_path(top: Path, rel: str) -> Path:
    """`rel` below `top`, refusing anything that is not an ordinary file path there: links, `..`, .git and .omni."""
    parts = PurePosixPath(rel).parts
    if not parts or rel != "/".join(parts) or ".." in parts or "\\" in rel or Path(rel).is_absolute() or rel.startswith("/"):
        raise ValueError(f"not a file inside the project: {rel}")
    box = Toolbox(top)
    try:
        path = box._path(rel)
    except ValueError:
        raise ValueError(f"{_shown(rel)} is behind a link that leads out of the project, and OMNI does not write there. "
                         "Untick it to merge the other files") from None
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
    home, info = _home(work), _info(work)
    if rel in info.get("gone", []):
        return None
    if (home / "found" / rel).is_file():
        return (home / "found" / rel).read_bytes()
    if not info["commit"]:
        return None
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
    for rel in sorted(set(edited) - set(_info(work).get("merged", []))):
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
    diffs = [(_shown(rel), _diff(_shown(rel), *c)) for rel, c in changes.items()]
    return {"path": str(work), "repo": info["repo"], "commit": info["commit"], "files": [_shown(f) for f in changes],
            "flagged": [_shown(f) for f in changes if CONTROL.search(f)],
            "diff": "".join(d for _, d in diffs), "changes": [{"path": p, "diff": d} for p, d in diffs],
            "review": _review_id(work, changes)}


def merge(work: str | Path, edited: list[str], review: str, chosen: list[int] | None = None) -> list[str]:
    """Write the reviewed changes into the user's folder: all of them, or those at the positions `chosen` in the review's
    list. Nothing is written unless every one can be. The copy goes once nothing in it is left to merge."""
    changes, top, info = _changes(work, edited), repo_of(work), _info(work)
    if not (top / ".git" if info.get("git", True) else top).exists():   # never write into (or create) a folder that only has the old name
        raise ValueError(f"your project is no longer at {top}, so nothing was merged. The task's copy is kept")
    if not review or review != _review_id(work, changes):
        raise ValueError("the task's files are not the ones you reviewed; look at the review again before merging")
    if not changes:
        raise ValueError("the task changed nothing, so there is nothing to merge")
    names = list(changes)
    if chosen is not None:
        if not chosen or not all(0 <= i < len(names) for i in chosen):
            raise ValueError("choose at least one of the reviewed files to merge")
        changes = {names[i]: changes[names[i]] for i in sorted(set(chosen))}

    def in_use(path: Path) -> ValueError:
        return ValueError(f"{_shown(path.relative_to(top).as_posix())} is open in another program or write-protected, so nothing was merged. "
                          "Close it there and merge again")

    def current(path: Path) -> bytes | None:
        try:
            return path.read_bytes() if path.is_file() else None
        except PermissionError as exc:   # the other program does not even let it be read
            raise in_use(path) from exc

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
        plan.append((rel, path, now, after))
    if blocked:
        raise ValueError("these files in your folder are not as they were when the task started, so nothing was merged: "
                         + ", ".join(map(_shown, blocked)) + ". The task's copy is kept.")
    new_folders = {d for _, path, _, _ in plan for d in path.parents if not d.exists()}
    _keep_for_undo(_home(work).name, top, [(rel, now, after) for rel, _, now, after in plan])
    done = []
    try:
        for _, path, now, after in plan:
            if current(path) != now:
                raise ValueError(f"{path.name} changed while merging; nothing was merged")
            done.append((path, now))
            _atomic_write(path, after, project=True)
    except BaseException as exc:
        stuck = []
        for path, now in reversed(done):   # every one, also when one of them cannot be written
            try:
                if now is None:
                    path.unlink(missing_ok=True)
                elif current(path) != now:
                    _atomic_write(path, now, project=True)
            except (OSError, ValueError):
                stuck.append(_shown(path.relative_to(top).as_posix()))
        for folder in sorted(new_folders, key=lambda d: len(d.parts), reverse=True):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        if stuck:   # the record for Undo stays: it holds what these files were
            raise ValueError(f"the merge failed ({exc}), and these files could not be put back: {', '.join(stuck)}. "
                             "Close them in other programs, then use Undo changes") from exc
        _forget_undo(_home(work).name, list(changes))
        if isinstance(exc, PermissionError):   # from writing the last one
            raise in_use(done[-1][0]) from exc
        raise
    if len(changes) == len(names):
        _remove(_home(work))
    else:
        _save(_home(work), {**info, "merged": info.get("merged", []) + list(changes)})
    return [_shown(f) for f in changes]


# ---- undoing a merge
def _undo_home(sid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise ValueError("not a task id")
    return config_dir() / "merged" / sid


def _undo_record(sid: str) -> dict:
    try:
        return json.loads((_undo_home(sid) / "undo.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _keep_for_undo(sid: str, top: Path, plan: list[tuple[str, bytes | None, bytes]]) -> None:
    """Before a merge writes: the bytes it will replace, and what it will write (a later edit of the user is never undone)."""
    record = _undo_record(sid) or {"repo": str(top), "files": {}}
    for rel, now, after in plan:
        kept = hashlib.sha256(rel.encode("utf-8", "surrogateescape")).hexdigest() if now is not None else ""
        if kept:
            _atomic_write(_undo_home(sid) / kept, now)
        record["files"][rel] = {"kept": kept, "merged": hashlib.sha256(after).hexdigest()}
    _atomic_write(_undo_home(sid) / "undo.json", json.dumps(record).encode())


def _forget_undo(sid: str, files: list[str]) -> None:
    record = _undo_record(sid)
    left = {rel: f for rel, f in record.get("files", {}).items() if rel not in files}
    if left:
        _atomic_write(_undo_home(sid) / "undo.json", json.dumps({**record, "files": left}).encode())
    else:
        shutil.rmtree(_undo_home(sid), ignore_errors=True)


def merged_repo(sid: str) -> Path | None:
    """The user's folder, if this task was merged into it and that can be undone."""
    record = _undo_record(sid)
    return Path(record["repo"]) if record else None


def undo_merge(sid: str) -> tuple[list[str], list[str]]:
    """Put back what a merge replaced. Returns (restored files, files kept because they changed since or are in use)."""
    record = _undo_record(sid)
    if not record:
        raise ValueError("this task has no merge that can be undone")
    top, restored, skipped = Path(record["repo"]), [], []
    for rel, f in record["files"].items():
        try:
            path = _plain_path(top, rel)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != f["merged"]:
                raise ValueError("changed after the merge")
            if f["kept"]:
                _atomic_write(path, (_undo_home(sid) / f["kept"]).read_bytes(), project=True)
            else:
                path.unlink()
            restored.append(rel)
        except (OSError, ValueError):
            skipped.append(rel)
    home = root() / sid
    if restored and owns(home / "work"):   # partly merged: these files can be reviewed and merged again
        info = _info(home / "work")
        _save(home, {**info, "merged": [f for f in info.get("merged", []) if f not in restored]})
    _forget_undo(sid, restored)
    return [_shown(f) for f in restored], [_shown(f) for f in skipped]


def forget(sid: str) -> None:
    """The task's record is deleted: what was kept to undo its merge goes too."""
    shutil.rmtree(_undo_home(sid), ignore_errors=True)


def discard(work: str | Path) -> None:
    """Remove the task's copy. The user's folder is not touched."""
    _remove(_home(work))
