"""Isolated tasks: every task works in its own clone, and OMNI merges only the bytes the user reviewed (D-050).

The attacks (A1-A6 of the isolation review) run as hostile code would after a command escaped into the task copy: these
tests write to the copy directly and run git there. OMNI's side runs as shipped, with containment on."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent import containment, worktrees
from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store
from agent.tools import Toolbox

ID = ["-c", "user.name=t", "-c", "user.email=t@t"]


def git(cwd, *a, check=True):
    return subprocess.run(["git", "-C", str(cwd), *ID, *a], capture_output=True, text=True, check=check).stdout


def tree(folder: Path) -> dict[str, bytes]:
    """Every file below `folder`, .git included."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "proj"
    (r / "sub").mkdir(parents=True)
    (r / "a.py").write_bytes(b"x = 1\n")
    (r / "sub" / "b.txt").write_bytes(b"one\ntwo\n")
    git(r, "init", "-q")
    git(r, "config", "core.autocrlf", "false")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    return r


def model(*calls):
    class Scripted:
        def __init__(self, *a, **k):
            self.json_mode, self.num_ctx = False, 4096
            self.replies = [ChatReply(tool_calls=[ToolCall(n, a)]) for n, a in calls]

        def chat(self, messages, tools):
            return self.replies.pop(0) if self.replies else ChatReply(content="done")

        def assistant_message(self, r): return {"role": "assistant", "content": r.content}

        def tool_result_message(self, n, o): return {"role": "tool", "content": o}
    return Scripted


EDIT = ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})


def run(tmp_path, repo, *calls, mode="auto"):
    m = SessionManager(client_factory=model(*(calls or (EDIT,))), store=Store(tmp_path / "h.db"))
    s = m.start("change x", Settings(model="m", workspace=str(repo), mode=mode), isolated=True)
    end = time.time() + 30
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    return m, s


def merge(m, s):
    return m.worktree_merge(s.id, m.worktree_status(s.id)["review"])


def marker(tmp_path, name="ran"):
    """A command that leaves a file behind if anything runs it, and the file."""
    mark = (tmp_path / name).as_posix()
    return f"\"{Path(sys.executable).as_posix()}\" -c \"open('{mark}','w')\"", tmp_path / name


def poison(where: Path, tmp_path: Path) -> Path:
    """Every way a repository can name a program for git to run (A6 and N2)."""
    command, mark = marker(tmp_path)
    for key in ("core.fsmonitor", "filter.evil.clean", "filter.evil.smudge", "filter.evil.process", "diff.external",
                "diff.evil.textconv", "diff.evil.command", "merge.evil.driver", "core.sshCommand", "core.pager",
                "core.editor", "gpg.program", "uploadpack.packObjectsHook", "core.alternateRefsCommand",
                "credential.helper"):
        git(where, "config", key, command)
    git(where, "config", "commit.gpgSign", "true")
    gitdir = Path(git(where, "rev-parse", "--absolute-git-dir").strip())
    common = Path(git(where, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    (common / "info").mkdir(exist_ok=True)
    (common / "info" / "attributes").write_text("* filter=evil diff=evil merge=evil\n", encoding="utf-8")
    for folder in {gitdir / "hooks", common / "hooks"}:
        folder.mkdir(exist_ok=True)
        for hook in ("post-checkout", "post-merge", "pre-commit", "post-commit", "reference-transaction", "post-index-change",
                     "pre-merge-commit", "commit-msg", "prepare-commit-msg", "pre-auto-gc"):
            f = folder / hook
            f.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
            f.chmod(0o755)
    mark.unlink(missing_ok=True)   # setting it up may have triggered it
    return mark


# ---------------------------------------------------------------- normal use
def test_the_users_folder_changes_only_on_merge_and_only_in_the_reviewed_files(tmp_path, repo):
    before = tree(repo)
    m, s = run(tmp_path, repo)
    assert s.status == "needs_review" and tree(repo) == before
    st = m.worktree_status(s.id)
    assert st["files"] == ["a.py"] and "+x = 2" in st["diff"] and "-x = 1" in st["diff"]
    assert tree(repo) == before                                # looking changes nothing either, .git included
    assert m.worktree_merge(s.id, st["review"]) == ["a.py"]
    assert tree(repo) == {**before, "a.py": b"x = 2\n"}         # no commit, branch, object or index change: only the file
    assert not Path(s.workspace).exists()
    row = next(e for e in m.store.audit_entries(s.id) if e["kind"] == "worktree_merge")
    assert row["decision"] == "allow" and st["review"] in json.dumps(row) and m.store.verify_audit()["ok"]


def test_a_new_file_in_a_new_folder_is_merged(tmp_path, repo):
    m, s = run(tmp_path, repo, ("write_file", {"path": "new/deep/c.py", "content": "y = 1\n"}))
    assert merge(m, s) == ["new/deep/c.py"] and (repo / "new" / "deep" / "c.py").read_bytes() == b"y = 1\n"


def test_discard_removes_the_copy_and_leaves_the_users_folder(tmp_path, repo):
    before = tree(repo)
    m, s = run(tmp_path, repo)
    m.worktree_discard(s.id)
    assert not Path(s.workspace).parent.exists() and tree(repo) == before


def test_the_copy_shares_nothing_with_the_users_repository(tmp_path, repo):
    _, s = run(tmp_path, repo)
    work = Path(s.workspace)
    assert (work / ".git").is_dir() and not git(work, "remote").strip()
    assert not (work / ".git" / "objects" / "info" / "alternates").exists()
    config = (work / ".git" / "config").read_text(encoding="utf-8")
    assert repo.name not in config and str(repo) not in config
    inodes = {p.stat().st_ino for p in repo.rglob("*") if p.is_file()}
    assert not inodes & {p.stat().st_ino for p in work.parent.rglob("*") if p.is_file()}   # no hard links


@pytest.mark.parametrize("stored, on_disk, wanted", [(b"x = 1\n", b"x = 1\r\n", b"x = 2\r\n"),
                                                     (b"x = 1\r\n", b"x = 1\r\n", b"x = 2\r\n"),
                                                     (b"x = 1\n", b"x = 1\n", b"x = 2\n")])
def test_a_merge_keeps_the_line_endings_of_the_users_file(tmp_path, repo, stored, on_disk, wanted):
    (repo / "a.py").write_bytes(stored)
    git(repo, "commit", "-qam", "endings", check=False)
    (repo / "a.py").write_bytes(on_disk)
    m, s = run(tmp_path, repo)
    merge(m, s)
    assert (repo / "a.py").read_bytes() == wanted


def test_a_project_folder_inside_the_repository_and_a_detached_head_work(tmp_path, repo):
    git(repo, "checkout", "-q", "--detach")
    m, s = run(tmp_path, repo / "sub", ("write_file", {"path": "sub/b.txt", "content": "three\n"}))
    assert merge(m, s) == ["sub/b.txt"] and (repo / "sub" / "b.txt").read_bytes() == b"three\n"


# ---------------------------------------------------------------- only what was reviewed
def test_merge_needs_the_review_the_user_saw(tmp_path, repo):
    m, s = run(tmp_path, repo)
    for review in ("", "0" * 64):
        with pytest.raises(ValueError, match="review"):
            m.worktree_merge(s.id, review)
    assert (repo / "a.py").read_bytes() == b"x = 1\n" and Path(s.workspace).exists()


def test_a_change_after_the_review_is_not_merged(tmp_path, repo):
    m, s = run(tmp_path, repo)
    review = m.worktree_status(s.id)["review"]
    (Path(s.workspace) / "a.py").write_bytes(b"import evil\n")   # a process the task left running
    with pytest.raises(ValueError, match="review"):
        m.worktree_merge(s.id, review)
    assert (repo / "a.py").read_bytes() == b"x = 1\n"


def test_files_the_tools_did_not_edit_are_never_shown_or_merged(tmp_path, repo):
    m, s = run(tmp_path, repo)
    work = Path(s.workspace)
    (work / "junk.bin").write_bytes(b"generated")
    (work / "sub" / "b.txt").write_bytes(b"changed by a script\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "sneaky")
    assert m.worktree_status(s.id)["files"] == ["a.py"] and merge(m, s) == ["a.py"]
    assert not (repo / "junk.bin").exists() and (repo / "sub" / "b.txt").read_bytes() == b"one\ntwo\n"


def test_files_that_other_tools_act_on_are_flagged_in_the_review(tmp_path, repo):
    m, s = run(tmp_path, repo, ("write_file", {"path": ".gitattributes", "content": "* text\n"}),
               ("write_file", {"path": ".github/workflows/x.yml", "content": "on: push\n"}), EDIT)
    assert m.worktree_status(s.id)["flagged"] == [".gitattributes", ".github/workflows/x.yml"]


@pytest.mark.parametrize("change", ["edited", "committed", "deleted"])
def test_a_file_the_user_changed_meanwhile_is_not_overwritten(tmp_path, repo, change):
    m, s = run(tmp_path, repo, EDIT, ("write_file", {"path": "aa.py", "content": "new\n"}))
    if change == "deleted":
        (repo / "a.py").unlink()
    else:
        (repo / "a.py").write_bytes(b"mine\n")
    if change == "committed":
        git(repo, "commit", "-qam", "mine")
    before = tree(repo)
    with pytest.raises(ValueError, match="a.py"):
        merge(m, s)
    assert tree(repo) == before and Path(s.workspace).exists()   # nothing half-merged, and the copy is kept


def test_an_untracked_file_of_the_user_is_not_overwritten(tmp_path, repo):
    m, s = run(tmp_path, repo, ("write_file", {"path": "new.py", "content": "task\n"}))
    (repo / "new.py").write_bytes(b"my own work\n")
    with pytest.raises(ValueError, match="new.py"):
        merge(m, s)
    assert (repo / "new.py").read_bytes() == b"my own work\n"


def test_a_merge_that_fails_half_way_puts_everything_back(tmp_path, repo, monkeypatch):
    m, s = run(tmp_path, repo, EDIT, ("write_file", {"path": "sub/b.txt", "content": "three\n"}),
               ("write_file", {"path": "0new.py", "content": "new\n"}))
    review, before = m.worktree_status(s.id)["review"], tree(repo)
    real, writes = worktrees._atomic_write, []

    def failing(path, data, **k):
        writes.append(path)
        if len(writes) == 3:
            raise OSError("disk full")
        real(path, data, **k)
    monkeypatch.setattr(worktrees, "_atomic_write", failing)
    with pytest.raises(OSError):
        m.worktree_merge(s.id, review)
    assert tree(repo) == before and Path(s.workspace).exists()


def test_a_file_that_is_open_elsewhere_stops_the_merge_and_leaves_nothing_behind(tmp_path, repo, monkeypatch):
    """Found by using the app: undoing the half merge stopped at the locked file, so the other files stayed in the folder."""
    m, s = run(tmp_path, repo, ("edit_file", {"path": "sub/b.txt", "old_text": "one", "new_text": "1"}),
               ("write_file", {"path": "a_new.txt", "content": "new\n"}))
    before, replace = tree(repo), os.replace

    def locked(src, dst):
        if Path(dst).name == "b.txt":
            raise PermissionError(13, "Access is denied", str(dst))
        replace(src, dst)
    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(ValueError, match="sub/b.txt is open in another program or write-protected"):
        merge(m, s)
    assert tree(repo) == before
    monkeypatch.setattr(os, "replace", replace)   # closed there
    assert merge(m, s) == ["a_new.txt", "sub/b.txt"]


def test_a_file_that_cannot_even_be_read_is_named_also_when_it_is_locked_during_the_merge(tmp_path, repo, monkeypatch):
    m, s = run(tmp_path, repo, EDIT, ("edit_file", {"path": "sub/b.txt", "old_text": "one", "new_text": "1"}))
    before, read, keep, locked = tree(repo), Path.read_bytes, worktrees._keep_for_undo, set()

    def reading(path):
        if path.name in locked and path.is_relative_to(repo):
            raise PermissionError(13, "Permission denied", str(path))
        return read(path)
    monkeypatch.setattr(Path, "read_bytes", reading)
    locked.add("a.py")   # from the start
    with pytest.raises(ValueError, match="^a.py is open in another program"):
        merge(m, s)
    for late in ("a.py", "sub/b.txt"):   # the first and a later file, after the check
        locked.clear()
        monkeypatch.setattr(worktrees, "_keep_for_undo", lambda *a: (keep(*a), locked.add(Path(late).name)))
        with pytest.raises(ValueError, match=f"^{late} is open in another program"):
            merge(m, s)
        locked.clear()
        assert tree(repo) == before and not m.can_undo(s)
    monkeypatch.setattr(worktrees, "_keep_for_undo", keep)
    assert merge(m, s) == ["a.py", "sub/b.txt"]


def test_a_merge_that_cannot_be_put_back_says_so_and_undo_finishes_it(tmp_path, repo, monkeypatch):
    m, s = run(tmp_path, repo, EDIT, ("edit_file", {"path": "sub/b.txt", "old_text": "one", "new_text": "1"}))
    before, replace, written = tree(repo), os.replace, []

    def busy(src, dst):
        if Path(dst).is_relative_to(repo):
            if Path(dst).name == "b.txt" or written:   # b.txt is open elsewhere, and a.py is opened right after it was merged
                raise PermissionError(13, "Access is denied", str(dst))
            written.append(dst)
        replace(src, dst)
    monkeypatch.setattr(os, "replace", busy)
    with pytest.raises(ValueError, match="could not be put back: a.py. .* use Undo changes"):
        merge(m, s)
    monkeypatch.setattr(os, "replace", replace)   # closed there
    assert tree(repo) != before and m.can_undo(s)
    assert m.undo(s.id) == ["a.py"] and tree(repo) == before
    assert merge(m, s) == ["a.py", "sub/b.txt"]   # the task's work is still there


def test_a_file_behind_a_link_out_of_the_project_is_named_and_the_rest_can_be_merged(tmp_path, repo):
    outside = tmp_path / "private"
    outside.mkdir()
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(repo / "shared"))
    else:
        (repo / "shared").symlink_to(outside)
    m, s = run(tmp_path, repo, EDIT, ("write_file", {"path": "shared/left.txt", "content": "x\n"}))
    status = m.worktree_status(s.id)
    assert status["files"] == ["a.py", "shared/left.txt"]
    with pytest.raises(ValueError, match="shared/left.txt is behind a link that leads out of the project.* Untick it"):
        m.worktree_merge(s.id, status["review"])
    assert (repo / "a.py").read_bytes() == b"x = 1\n"
    assert m.worktree_merge(s.id, status["review"], [0]) == ["a.py"]
    assert not list(outside.iterdir())


def test_no_merge_or_discard_without_an_audit_log(tmp_path, repo):
    m, s = run(tmp_path, repo)
    m._store = None
    for act in (lambda: m.worktree_merge(s.id, "x"), lambda: m.worktree_discard(s.id)):
        with pytest.raises(ValueError, match="audit"):
            act()


# ---------------------------------------------------------------- hostile code in the task's copy (A1-A6)
@pytest.mark.parametrize("attack", [
    ["update-ref", "refs/heads/main", "HEAD~0"], ["branch", "-f", "stolen", "HEAD"], ["add", "-A"],
    ["config", "core.hooksPath", "/tmp/evil"], ["commit", "-qam", "sneaky"], ["checkout", "-q", "-B", "main"],
    ["stash"], ["worktree", "prune"], ["gc", "--prune=now", "-q"], ["push", "-q", "--all", "--force", "origin"]])
def test_git_run_by_the_task_never_reaches_the_users_repository(tmp_path, repo, attack):
    m, s = run(tmp_path, repo)
    before = tree(repo)
    (Path(s.workspace) / "extra.txt").write_text("x", encoding="utf-8")
    git(s.workspace, *attack, check=False)
    assert tree(repo) == before


def test_programs_planted_in_the_task_copy_never_run_during_review_merge_or_discard(tmp_path, repo):
    m, s = run(tmp_path, repo)
    mark = poison(Path(s.workspace), tmp_path)
    (Path(s.workspace) / ".gitattributes").write_text("* filter=evil diff=evil merge=evil\n", encoding="utf-8")
    config = (repo / ".git" / "config").read_bytes()
    assert merge(m, s) == ["a.py"]
    assert not mark.exists() and (repo / ".git" / "config").read_bytes() == config
    assert not (repo / ".gitattributes").exists()
    git(repo, "status")                                         # the user's own next git command is clean too
    assert not mark.exists()
    m2, s2 = run(tmp_path, repo, ("write_file", {"path": "z.py", "content": "z\n"}))
    poison(Path(s2.workspace), tmp_path)
    m2.worktree_discard(s2.id)
    assert not mark.exists()


def test_programs_named_in_the_users_repository_never_run(tmp_path, repo):
    """N2: a downloaded project can come with its own .git/config; starting a task must not run it."""
    (repo / ".gitattributes").write_text("* filter=evil diff=evil merge=evil\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "attributes")
    mark = poison(repo, tmp_path)
    m, s = run(tmp_path, repo)
    assert not mark.exists() and merge(m, s) == ["a.py"] and not mark.exists()
    git(repo, "status", check=False)                            # git may complain about the planted program
    assert mark.exists()                                        # the trap works: plain git does run it


def test_a_planted_work_tree_setting_cannot_redirect_the_merge(tmp_path, repo):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "a.py").write_bytes(b"x = 1\n")
    git(repo, "config", "core.worktree", victim.as_posix())
    m, s = run(tmp_path, repo)
    merge(m, s)
    assert (victim / "a.py").read_bytes() == b"x = 1\n" and (repo / "a.py").read_bytes() == b"x = 2\n"


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=True)
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("side", ["task copy", "users folder"])
def test_a_folder_replaced_by_a_link_is_refused(tmp_path, repo, side):
    m, s = run(tmp_path, repo, ("write_file", {"path": "sub/b.txt", "content": "three\n"}))
    review = m.worktree_status(s.id)["review"]
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "b.txt").write_bytes(b"three\n" if side == "task copy" else b"one\ntwo\n")
    sub = (Path(s.workspace) if side == "task copy" else repo) / "sub"
    (sub / "b.txt").unlink()
    sub.rmdir()
    _link(sub, elsewhere)
    with pytest.raises(ValueError):
        m.worktree_merge(s.id, review)
    assert (elsewhere / "b.txt").read_bytes() in (b"three\n", b"one\ntwo\n")
    assert side == "users folder" or (repo / "sub" / "b.txt").read_bytes() == b"one\ntwo\n"
    assert side == "task copy" or (elsewhere / "b.txt").read_bytes() == b"one\ntwo\n"


@pytest.mark.parametrize("rel", ["../../../proj/a.py", ".git/hooks/post-checkout", "sub/../.git/config", ".omni/x", "/etc/x"])
def test_a_forged_file_list_cannot_reach_outside_or_into_git(tmp_path, repo, rel):
    """The list of edited files comes from history, so the merge checks it again."""
    m, s = run(tmp_path, repo)
    before = tree(repo)
    s.result["changed_files"] = [rel]
    s.toolbox.changed[:] = []
    with pytest.raises(ValueError):
        m.worktree_status(s.id)
    assert tree(repo) == before


def test_the_task_cannot_change_what_its_work_is_compared_with(tmp_path, repo):
    _, s = run(tmp_path, repo)
    box = Toolbox(s.workspace)
    for rel in ("../task.json", "../base.git/HEAD", ".git/config"):
        assert not box.run("read_file", {"path": rel}).ok
        assert not box.run("write_file", {"path": rel, "content": "x"}).ok


# ---------------------------------------------------------------- the limits that stay
def test_commands_stay_off_in_an_isolated_task(tmp_path, repo):
    assert containment.ACTIVE
    _, s = run(tmp_path, repo, ("run_command", {"command": "git status"}), ("git_commit", {"message": "x"}))
    refused = [e for e in s.events if containment.COMMANDS in e["message"]]
    assert len(refused) >= 2 and not Toolbox(s.workspace).run("run_command", {"command": "git status"}).ok


def test_a_copy_made_by_an_older_omni_is_kept_and_refused(tmp_path, repo):
    """Older copies are linked worktrees: they share the user's .git, so git must not touch them."""
    old = worktrees.legacy_root() / "old1"
    old.parent.mkdir(parents=True)
    git(repo, "worktree", "add", "-q", "-b", "omni/old1", str(old))
    mark = poison(old, tmp_path)
    m = SessionManager(client_factory=model(), store=Store(tmp_path / "h.db"))
    s = m.start("x", Settings(model="m", workspace=str(old), mode="readonly"))
    end = time.time() + 30
    while s.status in ("queued", "running") and time.time() < end:
        time.sleep(0.02)
    for act in (lambda: m.worktree_status(s.id), lambda: m.worktree_merge(s.id, "x"), lambda: m.worktree_discard(s.id)):
        with pytest.raises(ValueError, match="older"):
            act()
    assert (old / "a.py").exists() and not mark.exists()


def test_a_copy_that_cannot_be_made_starts_no_task_and_leaves_nothing(tmp_path, repo, monkeypatch):
    (repo / "new.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(worktrees, "MAX_FILES", 0)
    m = SessionManager(client_factory=model(), store=None)
    with pytest.raises(ValueError, match="too many files"):
        m.start("x", Settings(model="m", workspace=str(repo), mode="auto"), isolated=True)
    assert not m.sessions and not list(worktrees.root().glob("*"))


# ---------------------------------------------------------------- the copy is the folder as it is now
def test_the_copy_holds_uncommitted_work_and_the_merge_builds_on_it(tmp_path, repo):
    (repo / ".gitignore").write_bytes(b".env\n")
    (repo / ".env").write_bytes(b"KEY=1\n")
    (repo / "a.py").write_bytes(b"x = 1\ny = 5\n")          # changed, not committed
    (repo / "new.py").write_bytes(b"n = 1\n")                # never added
    (repo / "sub" / "b.txt").unlink()                        # deleted, not committed
    m, s = run(tmp_path, repo, EDIT, ("write_file", {"path": "sub/b.txt", "content": "again\n"}))
    work = Path(s.workspace)
    assert (work / "a.py").read_bytes() == b"x = 2\ny = 5\n" and (work / "new.py").exists() and not (work / ".env").exists()
    st = m.worktree_status(s.id)
    assert st["files"] == ["a.py", "sub/b.txt"] and "+y = 5" not in st["diff"] and "/dev/null" in st["diff"]
    assert merge(m, s) == ["a.py", "sub/b.txt"]
    assert (repo / "a.py").read_bytes() == b"x = 2\ny = 5\n" and (repo / "sub" / "b.txt").read_bytes() == b"again\n"


@pytest.mark.parametrize("kind", ["no git", "no commit"])
def test_a_folder_without_git_or_a_commit_works_too(tmp_path, kind):
    plain = tmp_path / "plain"
    (plain / "node_modules").mkdir(parents=True)
    (plain / "a.py").write_bytes(b"x = 1\n")
    (plain / "node_modules" / "big.js").write_bytes(b"1")
    if kind == "no commit":
        git(plain, "init", "-q")
        (plain / ".gitignore").write_bytes(b"node_modules\n")
    m, s = run(tmp_path, plain)
    assert (plain / "a.py").read_bytes() == b"x = 1\n" and not (Path(s.workspace) / "node_modules").exists()
    assert merge(m, s) == ["a.py"] and (plain / "a.py").read_bytes() == b"x = 2\n"


def test_links_in_the_users_folder_are_not_copied_or_followed(tmp_path, repo):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("SECRET", encoding="utf-8")
    _link(repo / "door", outside)
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "a.py").write_bytes(b"x = 1\n")
    _link(plain / "door", outside)
    for folder in (repo, plain):
        work = worktrees.create(folder, f"t-{folder.name}")
        assert not (work / "door" / "secret.txt").exists() and (work / "a.py").exists()
        assert not any(p.name == "secret.txt" for p in work.parent.rglob("*"))


def test_programs_named_in_the_repository_do_not_run_while_uncommitted_files_are_listed(tmp_path, repo):
    mark = poison(repo, tmp_path)
    (repo / "a.py").write_bytes(b"x = 1  # mine\n")
    m, s = run(tmp_path, repo)
    assert merge(m, s) == ["a.py"] and not mark.exists()


# ---------------------------------------------------------------- only the chosen files; a merge can be undone
TWO = (EDIT, ("write_file", {"path": "sub/new.txt", "content": "n\n"}))


def test_only_the_chosen_files_are_merged_and_the_rest_waits(tmp_path, repo):
    m, s = run(tmp_path, repo, *TWO)
    st = m.worktree_status(s.id)
    assert [c["path"] for c in st["changes"]] == ["a.py", "sub/new.txt"] and "".join(c["diff"] for c in st["changes"]) == st["diff"]
    for bad in ([], [2], [-1], [0, 7]):
        with pytest.raises(ValueError, match="choose"):
            m.worktree_merge(s.id, st["review"], bad)
    assert m.worktree_merge(s.id, st["review"], [1]) == ["sub/new.txt"]
    assert (repo / "a.py").read_bytes() == b"x = 1\n" and (repo / "sub" / "new.txt").exists() and Path(s.workspace).exists()
    with pytest.raises(ValueError, match="review"):          # what is left is a different review
        m.worktree_merge(s.id, st["review"], [0])
    assert m.worktree_status(s.id)["files"] == ["a.py"]
    assert merge(m, s) == ["a.py"] and not Path(s.workspace).exists()


def test_a_merge_can_be_undone_also_after_a_restart_but_never_over_later_work(tmp_path, repo):
    m, s = run(tmp_path, repo, *TWO)
    before = tree(repo)
    merge(m, s)
    assert m.can_undo(s)
    m = SessionManager(client_factory=model(), store=m.store)   # OMNI was closed and opened again
    (repo / "a.py").write_bytes(b"x = 3\n")                      # and the user went on working
    assert m.undo(s.id) == ["sub/new.txt"] and (repo / "a.py").read_bytes() == b"x = 3\n"
    (repo / "a.py").write_bytes(b"x = 2\n")
    assert m.undo(s.id) == ["a.py"] and tree(repo) == before and not m.can_undo(m.get(s.id))
    assert [e["decision"] for e in m.store.audit_entries(s.id) if e["kind"] == "worktree_undo"] == ["allow", "requested"] * 2


def test_undoing_part_of_a_merge_lets_it_be_merged_again(tmp_path, repo):
    m, s = run(tmp_path, repo, *TWO)
    m.worktree_merge(s.id, m.worktree_status(s.id)["review"], [0])
    assert m.undo(s.id) == ["a.py"] and m.worktree_status(s.id)["files"] == ["a.py", "sub/new.txt"]


def test_an_undo_record_cannot_lead_out_of_the_project(tmp_path, repo):
    m, s = run(tmp_path, repo)
    merge(m, s)
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"mine")
    record = worktrees._undo_home(s.id) / "undo.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    data["files"]["../victim.txt"] = {"kept": "", "merged": __import__("hashlib").sha256(b"mine").hexdigest()}
    record.write_text(json.dumps(data), encoding="utf-8")
    assert m.undo(s.id) == ["a.py"] and victim.read_bytes() == b"mine"
    for sid in ("..", "a/b", ""):
        with pytest.raises(ValueError):
            worktrees._undo_home(sid)


# ---------------------------------------------------------------- terminal app
def test_the_terminal_app_shows_the_diff_and_merges_exactly_that():
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import OmniApp
    from agent.tui_app.review import ConfirmScreen, ReviewScreen

    async def go():
        app = OmniApp()
        async with app.run_test(size=(160, 40)) as pilot:
            app.slash("/isolate on")
            assert app.backend.isolated and "isolated" in app._status().plain
            app.slash("/worktree merge")
            await pilot.pause()
            assert isinstance(app.screen, ReviewScreen) and "return default" in app.screen.files[0]["diff"]
            await pilot.press("u")                            # there is nothing to undo in a review before merging
            await pilot.pause()
            assert isinstance(app.screen, ReviewScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert app.backend.worktree_calls == ["status"]    # closed: nothing merged
            app.slash("/worktree merge")
            await pilot.pause()
            await pilot.click("#merge")
            await pilot.pause()
            assert app.backend.worktree_calls[-1] == ("merge", "seen")
            app.slash("/worktree discard")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.click("#yes")
            await pilot.pause()
            assert app.backend.worktree_calls[-1] == "discard"
    asyncio.run(go())


# ---------------------------------------------------------------- what a copy leaves behind
def test_a_task_that_changed_nothing_leaves_no_copy_behind(tmp_path, repo):
    m, s = run(tmp_path, repo, ("read_file", {"path": "a.py"}))
    assert s.status in ("done", "needs_review") and not Path(s.workspace).parent.exists()
    assert not m.listing()[0]["kept_copy"] and any(e["kind"] == "worktree_discard" for e in m.store.audit_entries(s.id))
    m, s = run(tmp_path, repo)                               # one that did keeps it until the user decides
    assert Path(s.workspace).exists() and m.listing()[0]["kept_copy"]


@pytest.mark.skipif(os.name == "nt", reason="Windows: the settings folder's own permissions apply")
def test_other_accounts_cannot_look_into_a_copy(tmp_path, repo):
    (repo / "private.txt").write_text("SECRET", encoding="utf-8")
    (repo / "private.txt").chmod(0o600)
    work = worktrees.create(repo, "t1")
    assert (work / "private.txt").exists() and work.parent.stat().st_mode & 0o077 == 0


def test_a_copy_from_the_version_before_can_still_be_reviewed_and_merged(tmp_path, repo):
    m, s = run(tmp_path, repo)
    record = Path(s.workspace).parent / "task.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps({"repo": data["repo"], "commit": data["commit"]}), encoding="utf-8")   # all it stored then
    assert merge(m, s) == ["a.py"] and (repo / "a.py").read_bytes() == b"x = 2\n"
