"""Finding 2: the cross-process write lease on a project folder. Policy: the same folder, a folder inside it, or a folder
containing it are refused while another process holds the lease; sibling and unrelated folders run concurrently."""
import os
import subprocess
import sys
import textwrap

import pytest

from agent.proclock import folder_lock

HOLDER = textwrap.dedent("""
    import sys
    from agent.proclock import folder_lock
    lease = folder_lock(sys.argv[1])
    print("held" if lease.try_acquire() else "busy", flush=True)
    sys.stdin.readline()          # hold until the test says stop (or kills us)
""")


@pytest.fixture
def holder():
    procs = []

    def start(path):
        p = subprocess.Popen([sys.executable, "-c", HOLDER, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, env={**os.environ, "PYTHONPATH": os.getcwd()})
        assert p.stdout.readline().strip() == "held"
        procs.append(p)
        return p
    yield start
    for p in procs:
        p.kill()
        p.wait()


def can_take(path) -> bool:
    lease = folder_lock(str(path))
    ok = lease.try_acquire()
    if ok:
        lease.release()
    return ok


def test_same_parent_and_child_folders_are_exclusive_across_processes(tmp_path, holder):
    proj, sub = tmp_path / "proj", tmp_path / "proj" / "sub"
    sub.mkdir(parents=True)
    holder(proj)
    assert not can_take(proj) and not can_take(sub)


def test_parent_is_refused_while_another_process_holds_a_child(tmp_path, holder):
    sub = tmp_path / "proj" / "sub"
    sub.mkdir(parents=True)
    holder(sub)
    assert not can_take(tmp_path / "proj")


def test_sibling_and_unrelated_folders_run_concurrently(tmp_path, holder):
    for d in ("proj/a", "proj/b", "other"):
        (tmp_path / d).mkdir(parents=True)
    holder(tmp_path / "proj" / "a")
    assert can_take(tmp_path / "proj" / "b") and can_take(tmp_path / "other")


def test_lease_is_free_again_after_the_holder_process_dies(tmp_path, holder):
    proj = tmp_path / "proj"
    (proj / "sub").mkdir(parents=True)
    p = holder(proj)
    p.kill()
    p.wait()
    assert can_take(proj) and can_take(proj / "sub")


def test_release_after_an_exception_frees_the_folder(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    lease = folder_lock(str(proj))
    with pytest.raises(RuntimeError):
        assert lease.try_acquire()
        try:
            raise RuntimeError("task failed")
        finally:
            lease.release()
    assert can_take(proj) and can_take(tmp_path)
