"""Workspace-jailed tools the model can call. Every path goes through resolve_inside."""
import difflib
import hashlib
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from typing import Any

from agent import containment
from agent.commands import changes_git, parse_command
from agent.search import search

def resolve_inside(path: str | Path, root: Path) -> Path:
    """Resolve path (absolute or relative to root); raise ValueError if it leaves root (symlinks and '..' followed)."""
    base = root.resolve()
    candidate = Path(path)
    target = (candidate if candidate.is_absolute() else base / candidate).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"Path '{path}' escapes workspace '{base}'")
    return target


IGNORED_DIRS = {".git", ".omni", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache", "dist", "build"}
PROTECTED_DIRS = {".git", ".omni"}


def _protected_name(part: str) -> bool:
    name = part.casefold()
    if os.name == "nt":   # Windows drops trailing dots and spaces and reads "name:stream" as the folder "name"
        name = name.split(":", 1)[0].rstrip(". ")
    return name in PROTECTED_DIRS
MAX_READ_BYTES = 200_000
MAX_WRITE_BYTES = 500_000
MAX_OUTPUT = 4000


@dataclass
class ToolResult:
    ok: bool
    output: str


def visible(text: str) -> str:
    """`text` for a person to review: characters that hide or reorder what follows them (terminal control codes, text
    direction overrides) are written out. Only for display; files keep their exact content."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", lambda m: f"<U+{ord(m[0]):04X}>", text)


@dataclass
class Preview:
    text: str = ""
    error: str | None = None

    def __post_init__(self) -> None:
        self.text = visible(self.text)


def _spec(name: str, kind: str, description: str, props: dict[str, str], required: list[str]) -> dict[str, Any]:
    properties = {k: {"type": v.split(":")[0], "description": v.split(":", 1)[1]} for k, v in props.items()}
    return {"name": name, "kind": kind, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}


TOOL_SPECS: list[dict[str, Any]] = [
    _spec("read_file", "read", "Read a text file.",
          {"path": "string:file path", "start_line": "integer:first line (default 1)",
           "max_lines": "integer:lines to read (default 200)"}, ["path"]),
    _spec("list_files", "read", "List files matching a glob such as '*.py' or 'src/**/*.js'.",
          {"pattern": "string:glob (default **/*)", "max_results": "integer:limit (default 200)"}, []),
    _spec("grep", "read", "Search file contents with a regular expression.",
          {"pattern": "string:regex", "path": "string:folder (default .)", "glob": "string:file filter e.g. *.py",
           "ignore_case": "boolean:case-insensitive", "max_results": "integer:limit (default 50)"}, ["pattern"]),
    _spec("edit_file", "write", "Replace text in a file. old_text must match exactly once.",
          {"path": "string:file path", "old_text": "string:exact text to replace",
           "new_text": "string:replacement"}, ["path", "old_text", "new_text"]),
    _spec("write_file", "write", "Create or overwrite a whole file.",
          {"path": "string:file path", "content": "string:full file content"}, ["path", "content"]),
    _spec("run_command", "command", "Run one command (no shell, no pipes). Tests: 'python -m unittest'.",
          {"command": "string:command line", "timeout": "integer:seconds (default 120, max 300)"}, ["command"]),
    _spec("git_status", "read", "Show git branch and changed files.", {}, []),
    _spec("git_diff", "read", "Show uncommitted changes.",
          {"path": "string:optional file", "staged": "boolean:show staged changes"}, []),
    _spec("git_commit", "command", "Stage all changes and commit.", {"message": "string:commit message"}, ["message"]),
]
SPECS_BY_NAME = {s["name"]: s for s in TOOL_SPECS}
IN_WORKTREE = ("error: git_commit is not available in an OMNI managed worktree. When you merge the task, OMNI commits "
               "the files the task edited; finish the task without committing.")
IN_WORKTREE_GIT = ("error: commands that change git state are not available in an OMNI managed worktree (its branches "
                   "are shared with the user's repository). Read-only git (status, diff, log, show) works; when you "
                   "merge the task, OMNI commits the files the task edited.")


def native_tool_schemas() -> list[dict[str, Any]]:
    """Tool definitions in the shape Ollama's chat API expects."""
    return [{"type": "function", "function": {"name": s["name"], "description": s["description"],
                                              "parameters": s["parameters"]}} for s in TOOL_SPECS
            if not (containment.ACTIVE and s["name"] in containment.BLOCKED_TOOLS)]


def _fit(text: str, limit: int) -> str:
    """The start of a list, whole lines only, if it is longer than one answer may be (0 = no limit)."""
    if not limit or len(text) <= limit:
        return text
    kept = text[:limit].rpartition("\n")[0] or text[:limit]
    return kept + "\n[the rest is not shown: too long for the model's context; ask for less]"


def _truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    return text if len(text) <= limit else "...[truncated]...\n" + text[-limit:]


def _atomic_write(path: Path, data: bytes, project: bool = False) -> None:
    """Replace a file in one step. OMNI's own files are private to the user (mkstemp gives 0600); a `project` file
    keeps its permissions, and a new one gets those of any new file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if project and not path.exists():
        tmp = str(path.parent / f".omni-tmp-{uuid.uuid4().hex}")
        out = open(tmp, "xb")   # the system applies the umask; reading it here would affect other threads
    else:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".omni-tmp-")
        out = os.fdopen(fd, "wb")
    try:
        with out as fh:
            fh.write(data)
            fh.flush()
            if project and os.name != "nt" and path.exists():
                os.chmod(tmp, path.stat().st_mode & 0o777)   # setuid/setgid are dropped, as on any write
            os.fsync(fh.fileno())   # the new content is on disk before it takes the old file's place
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:   # Windows: someone is reading the old file at this moment
                if attempt == 19:
                    raise
                time.sleep(0.025)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class Toolbox:
    def __init__(self, root: str | Path, session_id: str | None = None) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id or time.strftime("%Y%m%d-%H%M%S")
        self.changed: list[str] = []
        self._originals: dict[Path, bytes | None] = {}
        self._written: dict[Path, str] = {}   # SHA-256 of what this session last wrote, per file
        self.undo_skipped: list[str] = []
        self.cancel: threading.Event | None = None   # the task's Stop; ends a running search
        self.max_read = 0   # most characters of one read, list or search; the agent sets it from the model's context

    # ---- helpers
    def _path(self, rel: str) -> Path:
        return resolve_inside(rel, self.root)

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path != self.root else "."

    def _check_writable(self, path: Path, verb: str = "modified") -> None:
        # any depth (nested repositories have hooks too), compared the way the OS reads the name
        hit = next((p for p in path.relative_to(self.root).parts if _protected_name(p)), None)
        if hit:
            raise ValueError(f"'{hit}' is protected and cannot be {verb}")
        from agent.settings import config_dir, is_within
        cfg = config_dir().expanduser().resolve()
        if is_within(path, cfg) and not self._in_managed_worktree():   # task copies live beneath the config folder
            raise ValueError(f"OMNI's own settings folder is protected and cannot be {verb}")

    def _files(self, base: Path, pattern: str) -> list[tuple[str, str, str]]:
        """Files under `base` for agent.search: (path from base, path to show, full path)."""
        norm = pattern.replace("\\", "/")
        # Path.is_absolute() is False for "/etc/*" on Windows, so also reject rooted and drive-letter patterns.
        if ".." in norm.split("/") or Path(pattern).is_absolute() or norm.startswith("/") or ":" in norm:
            raise ValueError("glob patterns must be relative and must not contain '..'")
        out = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            for name in sorted(filenames):
                full = Path(dirpath) / name
                if full.is_symlink() and self.root not in full.resolve().parents:   # a link out of the folder
                    continue
                out.append((full.relative_to(base).as_posix(), self._rel(full), str(full)))
        return out

    def _remember(self, path: Path) -> None:
        if path in self._originals:
            return
        original = path.read_bytes() if path.is_file() else None
        self._originals[path] = original
        if original is not None:
            backups = self.root / ".omni" / "backups"
            if not (backups / ".gitignore").exists():   # keeps old versions of files out of the user's `git add -A`
                _atomic_write(backups / ".gitignore", b"*\n")
            backup = backups / self.session_id / path.relative_to(self.root)
            _atomic_write(backup, original)

    def _mark_changed(self, path: Path) -> None:
        self._written[path] = hashlib.sha256(path.read_bytes()).hexdigest()  # Undo keeps the file if this changes
        rel = self._rel(path)
        if rel not in self.changed:
            self.changed.append(rel)

    def undo_all(self) -> list[str]:
        """Restore every file changed in this session to its original bytes."""
        restored, self.undo_skipped = [], []
        failed = {}
        for path, original in self._originals.items():
            try:
                now = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
                if path in self._written and now != self._written[path]:   # edited after the task: never overwrite
                    self.undo_skipped.append(self._rel(path))
                    continue
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, original, project=True)
            except OSError:   # open in another program, or read-only: restore the others; Undo can be used again
                failed[path] = original
                self.undo_skipped.append(self._rel(path))
                continue
            restored.append(self._rel(path))
        self._originals = failed
        self._written = {p: h for p, h in self._written.items() if p in failed}
        self.changed[:] = [self._rel(p) for p in failed]
        return restored

    # ---- edit planning (shared by preview and apply)
    def _read_text(self, path: Path) -> str:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n")

    def _plan_edit(self, args: dict[str, Any]) -> tuple[Path, str, str]:
        """(file, its text now, its text after). Line endings are kept: only the replaced lines are written anew."""
        path = self._path(args["path"])
        self._check_writable(path)
        if not path.is_file():
            raise ValueError(f"file not found: {args['path']} (use write_file to create a new file)")
        old = args["old_text"].replace("\r\n", "\n")
        new = args["new_text"].replace("\r\n", "\n")
        if not old:
            raise ValueError("old_text is empty; use write_file to create or replace a whole file")
        if old == new:
            raise ValueError("old_text and new_text are identical; nothing to change")
        raw = path.read_bytes().decode("utf-8")
        text = raw.replace("\r\n", "\n")
        count = text.count(old)
        if count == 0:
            raise ValueError("old_text was not found. It must match the file exactly, including spaces and "
                             "indentation. Current file content:\n" + _truncate(text, 3000))
        if count > 1:
            raise ValueError(f"old_text matches {count} places; include more surrounding lines so it matches once")
        hit = re.search(re.escape(old).replace("\\\n", "\r?\n"), raw)
        around = hit[0] if "\n" in hit[0] else raw   # the lines replaced decide the ending; else the whole file does
        if around.count("\r\n") * 2 > around.count("\n"):
            new = new.replace("\n", "\r\n")
        return path, raw, raw[:hit.start()] + new + raw[hit.end():]

    # ---- preview (for approval prompts)
    def preview(self, name: str, args: dict[str, Any]) -> Preview:
        try:
            if name == "edit_file":
                path, before, after = self._plan_edit(args)
                diff = difflib.unified_diff(before.splitlines(), after.splitlines(),
                                            f"a/{self._rel(path)}", f"b/{self._rel(path)}", lineterm="")
                return Preview("\n".join(diff))
            if name == "write_file":
                path = self._path(args["path"])
                self._check_writable(path)
                if path.is_file():
                    before = self._read_text(path)
                    diff = difflib.unified_diff(before.splitlines(), args["content"].splitlines(),
                                                f"a/{self._rel(path)}", f"b/{self._rel(path)}", lineterm="")
                    return Preview("\n".join(diff) or "(no changes)")
                lines = args["content"].splitlines()
                return Preview(f"new file {self._rel(path)} ({len(lines)} lines)\n" + "\n".join(lines))
            if name == "run_command":
                argv, error = parse_command(args["command"])
                if argv and changes_git(argv) and self._in_managed_worktree():
                    return Preview(error=IN_WORKTREE_GIT)   # refused before any approval is asked
                return Preview(" ".join(argv or []), error)
            if name == "git_commit":
                if self._in_managed_worktree():
                    return Preview(error=IN_WORKTREE)   # refused before any approval is asked
                return Preview(f"commit message: {args['message']}\n" + self.git_status({}).output)
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            return Preview(error=str(exc))
        return Preview()

    # ---- tools
    def run(self, name: str, args: dict[str, Any]) -> ToolResult:
        handler = getattr(self, name, None)
        if name not in SPECS_BY_NAME or handler is None:
            return ToolResult(False, f"unknown tool '{name}'")
        try:
            if self.root.resolve() != self.root:   # replaced by a link since the task started
                raise ValueError("the project folder was changed while the task was running")
            return handler(args)
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            return ToolResult(False, f"error: {exc}")

    def read_file(self, args: dict[str, Any]) -> ToolResult:
        path = self._path(args["path"])
        self._check_writable(path, "read")   # .git/config can hold credentials; git_status/git_diff cover git
        if not path.is_file():
            return ToolResult(False, f"error: file not found: {args['path']}")
        if path.stat().st_size > MAX_READ_BYTES:
            return ToolResult(False, f"error: file is larger than {MAX_READ_BYTES} bytes; use grep instead")
        lines = self._read_text(path).split("\n")
        start = max(int(args.get("start_line", 1)), 1)
        limit = max(int(args.get("max_lines", 200)), 1)
        chunk, note = lines[start - 1:start - 1 + limit], ""
        if self.max_read and len("\n".join(chunk)) > self.max_read:
            kept = sum(end <= self.max_read for end in accumulate(len(line) + 1 for line in chunk))
            if kept:
                chunk = chunk[:kept]
                note = f"\n[more follows: read again with start_line={start + kept}]"
            else:
                chunk = [chunk[0][:self.max_read]]
                note = f"\n[line {start} is {len(lines[start - 1])} characters long; the rest of it is not shown, use grep]"
        header = f"[{self._rel(path)} lines {start}-{start + len(chunk) - 1} of {len(lines)}]"
        return ToolResult(True, header + "\n" + "\n".join(chunk) + note)

    def list_files(self, args: dict[str, Any]) -> ToolResult:
        limit = int(args.get("max_results", 200))
        pattern = args.get("pattern", "**/*")
        found = search(self._files(self.root, pattern), pattern.replace("\\", "/"), cancel=self.cancel)
        shown = found[:limit]
        note = f"\n[{len(found) - limit} more not shown]" if len(found) > limit else ""
        return ToolResult(True, _fit("\n".join(shown) or "(no matching files)", self.max_read) + note)

    def grep(self, args: dict[str, Any]) -> ToolResult:
        base = self._path(args.get("path", "."))
        self._check_writable(base, "read")
        if not base.is_dir():
            return ToolResult(False, f"error: not a folder: {args.get('path')}")
        limit, glob = int(args.get("max_results", 50)), args.get("glob", "**/*")
        hits = search(self._files(base, glob), glob.replace("\\", "/"), args["pattern"], bool(args.get("ignore_case")),
                      limit, self.cancel)
        note = f"\n[stopped at {limit} results]" if len(hits) >= limit else ""
        return ToolResult(True, _fit("\n".join(hits) or "(no matches)", self.max_read) + note)

    def edit_file(self, args: dict[str, Any]) -> ToolResult:
        path, _before, after = self._plan_edit(args)
        self._remember(path)
        _atomic_write(path, after.encode("utf-8"), project=True)
        self._mark_changed(path)
        return ToolResult(True, f"edited {self._rel(path)}")

    def write_file(self, args: dict[str, Any]) -> ToolResult:
        path = self._path(args["path"])
        self._check_writable(path)
        data = args["content"].encode("utf-8")
        if path.is_file() and b"\r\n" not in data:
            now = path.read_bytes()
            if 0 < now.count(b"\n") == now.count(b"\r\n"):   # a file with Windows line endings keeps them
                data = data.replace(b"\n", b"\r\n")
        if len(data) > MAX_WRITE_BYTES:
            return ToolResult(False, f"error: content larger than {MAX_WRITE_BYTES} bytes")
        if path.is_dir():
            return ToolResult(False, "error: path is a folder")
        self._remember(path)
        _atomic_write(path, data, project=True)
        self._mark_changed(path)
        return ToolResult(True, f"wrote {self._rel(path)} ({len(data)} bytes)")

    def _exec(self, argv: list[str], timeout: int) -> ToolResult:
        """The only way a task can start a program: refused while containment is on (it is), and otherwise only inside the
        OS sandbox, in the task's own copy. No sandbox, no program: there is no other branch."""
        containment.refuse(containment.COMMANDS)
        from agent import sandbox
        try:
            done = sandbox.run(argv, self.root, timeout, self.cancel)
        except sandbox.SandboxUnavailable as exc:
            return ToolResult(False, f"error: nothing was run, because the sandbox could not be started: {exc}")
        except FileNotFoundError:
            return ToolResult(False, f"error: command not found: {argv[0]}")
        if done.returncode is None:
            return ToolResult(False, f"error: command {done.reason}\n{_truncate(done.output)}")
        return ToolResult(True, f"exit code {done.returncode}\noutput:\n{_truncate(done.output)}")

    def run_command(self, args: dict[str, Any]) -> ToolResult:
        argv, error = parse_command(args["command"])
        if error or argv is None:
            return ToolResult(False, f"error: {error}")
        if changes_git(argv) and self._in_managed_worktree():   # enforced here, not only by the approval policy
            return ToolResult(False, IN_WORKTREE_GIT)
        timeout = min(max(int(args.get("timeout", 120)), 1), 300)
        return self._exec(argv, timeout)

    def _git(self, argv: list[str]) -> ToolResult:
        if not (self.root / ".git").exists():
            return ToolResult(False, "error: this workspace is not a git repository")
        return self._exec(["git", *argv], 60)

    def git_status(self, args: dict[str, Any]) -> ToolResult:
        return self._git(["status", "--short", "--branch"])

    def git_diff(self, args: dict[str, Any]) -> ToolResult:
        cmd = ["diff"] + (["--staged"] if args.get("staged") else [])
        if args.get("path"):
            cmd += ["--", self._rel(self._path(args["path"]))]
        res = self._git(cmd)
        return ToolResult(res.ok, _truncate(res.output, 6000))

    def _git_identity_args(self) -> list[str]:
        if "@" in self._exec(["git", "config", "user.email"], 10).output:
            return []
        return ["-c", "user.name=OMNI Agent", "-c", "user.email=omni@local"]

    def _in_managed_worktree(self) -> bool:
        from agent import worktrees
        return worktrees.owns(self.root)

    def git_commit(self, args: dict[str, Any]) -> ToolResult:
        if self._in_managed_worktree():
            return ToolResult(False, IN_WORKTREE)
        if not (self.root / ".git").exists():
            return ToolResult(False, "error: this workspace is not a git repository")
        staged = self._exec(["git", "add", "-A", "--", ".", ":(exclude).omni"], 60)
        if "exit code 0" not in staged.output:
            return ToolResult(False, staged.output)
        res = self._exec(["git", *self._git_identity_args(), "commit", "-m", args["message"]], 60)
        return ToolResult(res.ok and res.output.startswith("exit code 0"), res.output)
