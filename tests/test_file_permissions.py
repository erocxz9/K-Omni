"""Files OMNI edits keep their permissions and new files get the usual ones; OMNI's own files stay private."""
import os
import stat

import pytest

from agent import settings
from agent.settings import config_dir
from agent.tools import Toolbox

posix = pytest.mark.skipif(os.name == "nt", reason="Linux permission bits")


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def box(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return root, Toolbox(root)


def script(root, bits):
    f = root / "run.sh"
    f.write_bytes(b"echo old\n")
    f.chmod(bits)
    return f


def edit(tb):
    return tb.run("edit_file", {"path": "run.sh", "old_text": "old", "new_text": "new"})


def write(tb):
    return tb.run("write_file", {"path": "run.sh", "content": "echo new\n"})


@posix
@pytest.mark.parametrize("change", [edit, write])
@pytest.mark.parametrize("bits", [0o755, 0o700, 0o644, 0o664, 0o640, 0o600, 0o444])
def test_changing_a_file_and_undoing_it_keep_its_permissions(box, change, bits):
    root, tb = box
    f = script(root, bits)
    out = change(tb)
    assert out.ok, out.output
    assert f.read_bytes() == b"echo new\n" and oct(mode(f)) == oct(bits)
    tb.undo_all()
    assert f.read_bytes() == b"echo old\n" and oct(mode(f)) == oct(bits)


@posix
@pytest.mark.parametrize("umask, expected", [(0o022, 0o644), (0o002, 0o664), (0o077, 0o600)])
def test_a_new_file_follows_the_umask(box, umask, expected):
    root, tb = box
    before = os.umask(umask)
    try:
        assert tb.run("write_file", {"path": "sub/new.py", "content": "x = 1\n"}).ok
    finally:
        os.umask(before)
    assert oct(mode(root / "sub" / "new.py")) == oct(expected)


@pytest.mark.parametrize("change", [edit, write])
@pytest.mark.parametrize("step", ["replace", "fsync", pytest.param("chmod", marks=posix)])
def test_a_failed_change_leaves_the_file_as_it_was(box, monkeypatch, change, step):
    root, tb = box
    f = script(root, 0o755)
    before = mode(f)
    tb._remember(f)   # the undo copy is written first; this test is about the file itself

    def fail(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(os, step, fail)
    assert not change(tb).ok
    monkeypatch.undo()
    assert f.read_bytes() == b"echo old\n" and mode(f) == before
    assert sorted(p.name for p in root.iterdir()) == [".omni", "run.sh"]   # no temporary file left


@posix
def test_a_link_inside_the_project_stays_a_link_and_its_target_keeps_its_permissions(box):
    root, tb = box
    real = root / "real.sh"
    real.write_bytes(b"echo old\n")
    real.chmod(0o750)
    (root / "run.sh").symlink_to("real.sh")
    assert edit(tb).ok
    assert (root / "run.sh").is_symlink() and real.read_bytes() == b"echo new\n" and mode(real) == 0o750


@posix
def test_links_out_of_the_project_and_protected_folders_are_still_refused(box, tmp_path):
    root, tb = box
    outside = tmp_path / "outside.sh"
    outside.write_bytes(b"echo old\n")
    outside.chmod(0o755)
    (root / "run.sh").symlink_to(outside)
    (root / ".git").mkdir()
    (root / "alias").symlink_to(".git", target_is_directory=True)
    assert not edit(tb).ok and not write(tb).ok
    assert outside.read_bytes() == b"echo old\n" and mode(outside) == 0o755
    for path in (".git/config", ".omni/x", "alias/config"):
        assert not tb.run("write_file", {"path": path, "content": "x"}).ok
    assert not list((root / ".git").iterdir())


@posix
def test_omnis_own_files_stay_private(box, tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    root, tb = box
    script(root, 0o755)
    before = os.umask(0o022)
    try:
        assert edit(tb).ok
        settings.save(settings.Settings(model="a"))
        settings.save(settings.Settings(model="b"))
    finally:
        os.umask(before)
    own = [p for p in (root / ".omni").rglob("*") if p.is_file()] + [config_dir() / "settings.json",
                                                                       config_dir() / "settings.json.bak"]
    assert len(own) == 4 and {oct(mode(p)) for p in own} == {"0o600"}


@posix
def test_omnis_own_folder_is_closed_to_other_accounts_also_if_an_earlier_version_made_it(tmp_path, monkeypatch):
    """Found by the Linux test cases: chats, history and logs could be read where home folders are open to others."""
    from agent.store import Store
    folder = tmp_path / "omni"
    folder.mkdir(mode=0o755)
    folder.chmod(0o755)
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(folder))
    Store()
    assert folder.stat().st_mode & 0o777 == 0o700
