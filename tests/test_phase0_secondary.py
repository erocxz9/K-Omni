"""Phase 0 secondary defects: CLI option prefixes, diagnostics model and kept task copies, git < 2.31."""
import subprocess

import pytest

from agent import settings, worktrees
from agent.cli import build_parser
from agent.service import SessionManager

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


@pytest.mark.parametrize("argv", [["run", "--mode", "readonly", "fix it"], ["run", "--read", "fix it"],
                                  ["tui", "--mode", "auto"], ["demo", "--y"]])
def test_cli_refuses_shortened_or_unknown_options_instead_of_guessing(argv):
    with pytest.raises(SystemExit):        # "--mode readonly" used to become --model readonly, read-only left off
        build_parser().parse_args(argv)


def test_cli_full_option_names_still_work():
    a = build_parser().parse_args(["run", "--readonly", "--model", "m", "fix it"])
    assert a.readonly and a.model == "m"


def test_terminal_app_diagnostics_show_the_model_in_use_not_the_saved_one():
    from agent.tui_app.service import CoreBackend
    settings.save(settings.Settings(model="saved:4b"))
    b = CoreBackend("active:1b", ".", manager=SessionManager(store=None))
    detail = next(c["detail"] for c in b.diagnostics()["checks"] if c["name"] == "model")
    assert detail.startswith("active:1b")


@pytest.mark.usefixtures("uncontained")
def test_diagnostics_list_kept_task_copies(tmp_path):
    from agent.diagnostics import report
    m = SessionManager(store=None)
    check = lambda: next(c for c in report(m)["checks"] if c["name"] == "task copies")
    assert check()["status"] == "ok"
    worktrees.create(repo(tmp_path), "t1")
    assert check()["status"] == "warn" and "1 kept" in check()["detail"]


@pytest.mark.usefixtures("uncontained")
def test_repo_of_does_not_need_git_2_31(tmp_path, monkeypatch):
    r = repo(tmp_path)
    wt = worktrees.create(r, "t1")
    real = worktrees._git

    def old_git(cwd, *args, **k):          # git 2.30 and older do not know --path-format
        assert "--path-format=absolute" not in args
        return real(cwd, *args, **k)
    monkeypatch.setattr(worktrees, "_git", old_git)
    assert worktrees.repo_of(wt).resolve() == r.resolve()
