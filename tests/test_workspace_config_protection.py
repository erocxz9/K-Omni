"""Hygiene findings 4 and 6 (22 Dec 2026).
4: a project folder may not be OMNI's config folder or contain it (a task could rewrite settings.json, omni.db or
   locks/core.key with ordinary file tools); task copies beneath the config folder stay allowed.
6: protected names (.git, .omni) are compared after Windows name normalisation: case, trailing dots and spaces, and
   alternate-data-stream suffixes, so `.omni./x` cannot create OMNI's own folder."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent import settings
from agent.settings import config_dir, validate_workspace
from agent.tools import Toolbox

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows path semantics")
posix = pytest.mark.skipif(sys.platform == "win32", reason="Linux/XDG config location")


@pytest.fixture
def cfg_parent(tmp_path, monkeypatch):
    """A config folder inside a folder the user might pick as a project (like ~/.config or AppData\\Roaming)."""
    parent = tmp_path / "parent"
    cfg = parent / "omni"
    cfg.mkdir(parents=True)
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(cfg))
    return parent


def refused(path) -> bool:
    try:
        validate_workspace(str(path))
    except ValueError:
        return True
    return False


# ---------------------------------------------------------------- finding 4: validation
def test_config_folder_itself_is_refused(cfg_parent):
    assert refused(config_dir())


def test_folders_containing_the_config_folder_are_refused(cfg_parent):
    assert refused(cfg_parent) and refused(cfg_parent.parent)


def test_traversal_to_a_containing_folder_is_refused(cfg_parent):
    (cfg_parent / "proj").mkdir()
    assert refused(cfg_parent / "proj" / "..")


def test_normal_projects_and_task_copies_under_the_config_folder_stay_allowed(cfg_parent, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (cfg_parent / "sibling").mkdir()
    copy = config_dir() / "worktrees" / "t1"
    copy.mkdir(parents=True)
    (copy / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")   # what marks a real task copy
    assert not refused(tmp_path / "elsewhere") and not refused(cfg_parent / "sibling") and not refused(copy)


@pytest.mark.parametrize("inside", ["locks", "locks/deeper", "worktrees", "worktrees/not-a-copy", "worktrees/t1/sub"])
def test_other_folders_inside_the_config_folder_are_refused(cfg_parent, inside):
    """locks holds core.key, and worktrees holds every task's copy; only a task copy itself may be a project."""
    (config_dir() / "worktrees" / "t1").mkdir(parents=True)
    (config_dir() / "worktrees" / "t1" / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    (config_dir() / inside).mkdir(parents=True, exist_ok=True)
    assert refused(config_dir() / inside)


def test_a_task_cannot_be_started_in_the_folder_holding_the_attach_key(cfg_parent):
    from agent.service import SessionManager
    (config_dir() / "locks").mkdir()
    with pytest.raises(ValueError, match="OMNI"):
        SessionManager(store=None).start("x", settings.Settings(model="m", workspace=str(config_dir() / "locks")))


@pytest.mark.usefixtures("uncontained")
def test_a_real_task_copy_made_by_git_is_accepted(cfg_parent, tmp_path):
    from agent import worktrees
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "i"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    assert not refused(worktrees.create(repo, "t2"))


def test_missing_folders_are_still_refused(cfg_parent):
    assert refused(cfg_parent / "does-not-exist")


@windows
def test_windows_case_variant_of_a_containing_folder_is_refused(cfg_parent):
    assert refused(str(cfg_parent).upper())


@windows
def test_windows_appdata_roaming_is_refused(tmp_path, monkeypatch):
    roaming = tmp_path / "Roaming"
    (roaming / "OMNI").mkdir(parents=True)
    monkeypatch.delenv("OMNI_CONFIG_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(roaming))
    assert config_dir() == roaming / "OMNI"
    assert refused(roaming)


@posix
def test_linux_dot_config_is_refused(tmp_path, monkeypatch):
    xdg = tmp_path / ".config"
    (xdg / "omni").mkdir(parents=True)
    monkeypatch.delenv("OMNI_CONFIG_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    assert config_dir() == xdg / "omni"
    assert refused(xdg)


def test_an_alias_of_a_containing_folder_is_refused(cfg_parent, tmp_path):
    alias = tmp_path / "alias"
    if sys.platform == "win32":   # a junction needs no extra privilege
        subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(cfg_parent)], capture_output=True, check=True)
    else:
        alias.symlink_to(cfg_parent, target_is_directory=True)
    assert refused(alias)


# ---------------------------------------------------------------- finding 4: end to end
def test_a_task_cannot_be_started_in_a_folder_containing_omnis_settings(cfg_parent):
    from agent.service import SessionManager
    with pytest.raises(ValueError, match="OMNI"):
        SessionManager(store=None).start("x", settings.Settings(model="m", workspace=str(cfg_parent)))


@pytest.mark.parametrize("target", ["omni/settings.json", "omni/omni.db", "omni/locks/core.key"])
def test_file_tools_refuse_omnis_own_state_even_if_such_a_folder_were_used(cfg_parent, target):
    settings.save(settings.Settings(model="m"))
    before = (config_dir() / "settings.json").read_bytes()
    out = Toolbox(cfg_parent).run("write_file", {"path": target, "content": json.dumps(
        {"provider": "openai", "allow_remote": True})})
    assert not out.ok and "OMNI" in out.output
    assert (config_dir() / "settings.json").read_bytes() == before
    assert settings.load().provider == "ollama" and not settings.load().allow_remote


def test_task_copies_beneath_the_config_folder_can_still_write_their_own_files(cfg_parent):
    copy = config_dir() / "worktrees" / "t1"
    copy.mkdir(parents=True)
    (copy / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")   # what marks a real task copy
    assert Toolbox(copy).run("write_file", {"path": "a.py", "content": "x = 1\n"}).ok


# ---------------------------------------------------------------- finding 6: name normalisation
@pytest.fixture
def box(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)   # .git exists; .omni does not yet
    return root, Toolbox(root)


@windows
@pytest.mark.parametrize("path", [".omni./x", ".omni /x", ".OmNi. /x", "a/.omni./b", ".omni::$INDEX_ALLOCATION/x",
                                  ".git./hooks/x", ".git /hooks/x", ".GIT./x", "sub/.git./x"])
def test_windows_name_aliases_of_protected_folders_are_refused(box, path):
    root, tb = box
    out = tb.run("write_file", {"path": path, "content": "x"})
    assert not out.ok
    assert not (root / ".omni").exists()


@windows
def test_windows_aliases_are_refused_for_reading_too(box):
    root, tb = box
    assert not tb.run("read_file", {"path": ".git./config"}).ok


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", "omni/x.txt", "git/x.txt", "omni-backups/x.txt",
                                  ".gitignore", ".omnirc", "docs/.git-notes.md"])
def test_similar_ordinary_names_stay_writable(box, path):
    _, tb = box
    assert tb.run("write_file", {"path": path, "content": "ok\n"}).ok


def test_a_saved_project_folder_that_is_now_refused_keeps_the_other_settings(cfg_parent):
    """Upgrading must not wipe settings: only the refused project folder is dropped (review of finding 4)."""
    config_dir().mkdir(parents=True, exist_ok=True)
    (config_dir() / "settings.json").write_text(json.dumps(
        {"model": "m", "provider": "lmstudio", "mode": "auto", "workspace": str(cfg_parent)}), encoding="utf-8")
    s = settings.load()
    assert s.workspace == "" and s.provider == "lmstudio" and s.mode == "auto" and s.model == "m"
