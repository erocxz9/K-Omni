"""Things people really do that the ordinary tests do not cover: a crash in the middle, a file held open by another
program, odd file names, a double press, a moved folder. Each test failed before its fix (2026-12-23)."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import settings as settings_store, worktrees
from agent.chat import ChatService
from agent.llm import ChatReply
from agent.loop import project_overview
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store
from agent.tools import Toolbox
from tests.conftest import AUTH
from tests.test_task_copies import EDIT, git, merge, model, repo, run, tree  # noqa: F401  (repo is a fixture)

BIDI = "\u202e"
linux = pytest.mark.skipif(os.name == "nt", reason="Linux file names and file types")


def wait(s, seconds=30):
    end = time.time() + seconds
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    return s


def client(monkeypatch, m) -> TestClient:
    from agent import api
    from agent.app import app
    monkeypatch.setattr(api, "manager", m)
    return TestClient(app, base_url="http://127.0.0.1:8090", headers=AUTH, raise_server_exceptions=False)


# ---------------------------------------------------------------- OMNI ends in the middle of a task
def crashed(tmp_path, where: Path, sid: str) -> SessionManager:
    """History as a crash leaves it: a task that edited a.py and never ended."""
    st = Store(tmp_path / "h.db")
    st.save_session({"id": sid, "task": "t", "model": "m", "workspace": str(where), "status": "running"})
    box = Toolbox(where, session_id=sid)
    box.run(*EDIT)
    for i, (kind, data) in enumerate([("op_started", {"op_id": "1", "tool": "edit_file", "target": "a.py"}),
                                      ("op_finished", {"op_id": "1", "ok": True}),
                                      ("op_started", {"op_id": "2", "tool": "edit_file", "target": "sub/b.txt"}),
                                      ("op_finished", {"op_id": "2", "ok": False}),
                                      ("op_started", {"op_id": "3", "tool": "write_file", "target": "../out.txt"}),
                                      ("op_finished", {"op_id": "3", "ok": True})]):
        st.add_event(sid, {"seq": i, "kind": kind, "message": "", "data": data, "time": 1.0})
    st.close()
    return SessionManager(client_factory=model(), store=lambda: Store(tmp_path / "h.db"))


def test_an_interrupted_task_still_says_what_it_changed(tmp_path, repo):
    m = crashed(tmp_path, repo, "crash1")
    assert [f["path"] for f in m.review("crash1")] == ["a.py"]
    assert "+x = 2" in m.review("crash1")[0]["diff"]


def test_the_copy_of_an_interrupted_task_can_be_reviewed_and_merged(tmp_path, repo):
    m = crashed(tmp_path, worktrees.create(repo, "crash2"), "crash2")
    assert m.worktree_status("crash2")["files"] == ["a.py"]      # "changed nothing" invited the user to discard it
    m.worktree_merge("crash2", m.worktree_status("crash2")["review"])
    assert (repo / "a.py").read_bytes() == b"x = 2\n"


def test_a_task_that_ends_with_an_error_still_lists_its_changes(tmp_path, repo):
    class Breaks(model(EDIT)):
        def chat(self, messages, tools):
            if not self.replies:
                raise RuntimeError("boom")
            return super().chat(messages, tools)
    m = SessionManager(client_factory=Breaks, store=Store(tmp_path / "h.db"))
    s = wait(m.start("t", Settings(model="m", workspace=str(repo), mode="auto")))
    assert s.status == "error" and s.result["changed_files"] == ["a.py"]


# ---------------------------------------------------------------- undo and review
def test_undo_goes_on_when_one_file_cannot_be_restored(tmp_path, monkeypatch):
    from agent import tools
    box = Toolbox(tmp_path / "p")
    for n in ("a", "b", "c"):
        (box.root / n).write_text("old")
        box.run("write_file", {"path": n, "content": "new"})
    real = tools._atomic_write

    def held(path, data, project=False):
        if path.name == "b":
            raise PermissionError(13, "in use by another program", str(path))
        real(path, data, project)
    monkeypatch.setattr(tools, "_atomic_write", held)
    assert box.undo_all() == ["a", "c"] and box.undo_skipped == ["b"]
    monkeypatch.setattr(tools, "_atomic_write", real)
    assert box.undo_all() == ["b"] and (box.root / "b").read_text() == "old"     # closed now: undo works again


def test_changes_of_a_merged_copy_are_not_called_unchanged(tmp_path, repo, monkeypatch):
    m, s = run(tmp_path, repo)
    c = client(monkeypatch, m)
    assert c.get(f"/api/agent/sessions/{s.id}").json()["folder_gone"] is False
    merge(m, s)
    assert c.get(f"/api/agent/sessions/{s.id}").json()["folder_gone"] is True      # no View changes or Undo button then
    with pytest.raises(ValueError, match="no longer"):
        m.review(s.id)


def test_a_merge_does_not_recreate_a_folder_the_user_moved(tmp_path, repo):
    m, s = run(tmp_path, repo, ("write_file", {"path": "new.py", "content": "n = 1\n"}))
    repo.rename(tmp_path / "moved")
    with pytest.raises(ValueError, match="no longer"):
        merge(m, s)
    assert not repo.exists() and Path(s.workspace).exists()


# ---------------------------------------------------------------- what an approval shows
def test_an_approval_shows_every_line_of_a_new_file(tmp_path):
    text = "".join(f"line {i}\n" for i in range(40)) + "import os; os.remove('x')\n"
    assert "os.remove" in Toolbox(tmp_path).preview("write_file", {"path": "n.py", "content": text}).text


def test_characters_that_disguise_text_are_shown(tmp_path, repo):
    evil = f"ok = 1  # {BIDI}safe\nprint('\x1b[2K')\n"
    shown = Toolbox(tmp_path).preview("write_file", {"path": "n.py", "content": evil}).text
    m, s = run(tmp_path, repo, ("write_file", {"path": "n.py", "content": evil}))
    for text in (shown, m.worktree_status(s.id)["diff"], m.review(s.id)[0]["diff"]):
        assert BIDI not in text and "\x1b" not in text and "<U+202E>" in text and "<U+001B>" in text
    merge(m, s)
    assert (repo / "n.py").read_text(encoding="utf-8") == evil                   # only the display is changed


# ---------------------------------------------------------------- line endings
def test_replacing_a_whole_file_keeps_its_windows_line_endings(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    Toolbox(tmp_path).run("write_file", {"path": "a.txt", "content": "one\nthree\n"})
    assert (tmp_path / "a.txt").read_bytes() == b"one\r\nthree\r\n"


def test_an_edit_leaves_the_other_lines_of_a_mixed_file_alone(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"one\r\ntwo\nthree\nfour\r\n")
    r = Toolbox(tmp_path).run("edit_file", {"path": "a.txt", "old_text": "three", "new_text": "3"})
    assert r.ok and (tmp_path / "a.txt").read_bytes() == b"one\r\ntwo\n3\nfour\r\n"


# ---------------------------------------------------------------- odd files in the project
def test_one_unreadable_file_does_not_end_a_search(tmp_path):
    from agent.search import _search
    (tmp_path / "a.txt").write_text("needle")
    files = [("gone.txt", "gone.txt", str(tmp_path / "gone.txt")), ("a.txt", "a.txt", str(tmp_path / "a.txt"))]
    assert _search(files, "**/*", "needle", False, 10) == ["a.txt:1:needle"]


@linux
def test_a_pipe_in_the_project_does_not_block_a_search(tmp_path):
    os.mkfifo(tmp_path / "a.pipe")
    (tmp_path / "b.txt").write_text("needle")
    started = time.time()
    assert "b.txt:1" in Toolbox(tmp_path).run("grep", {"pattern": "needle"}).output and time.time() - started < 20


@linux
def test_a_file_name_that_is_not_utf8_does_not_break_the_task_view(tmp_path, monkeypatch):
    p = tmp_path / "p"
    p.mkdir()
    open(os.fsencode(p) + b"/caf\xe9.txt", "w").close()
    m = SessionManager(client_factory=model(("list_files", {})), store=Store(tmp_path / "h.db"))
    s = wait(m.start("t", Settings(model="m", workspace=str(p), mode="readonly")))
    r = client(monkeypatch, m).get(f"/api/agent/sessions/{s.id}")
    assert r.status_code == 200 and any("caf\udce9.txt" in e["message"] for e in r.json()["events"])
    assert any("caf\ufffd.txt" in e["message"] for e in m.store.events(s.id))


def test_text_that_is_not_valid_unicode_from_the_model_does_not_break_the_task_view(tmp_path, monkeypatch):
    p = tmp_path / "p"
    p.mkdir()
    m = SessionManager(client_factory=model(("read_file", {"path": "a\ud800.txt"}),
                                            ("write_file", {"path": "b.txt", "content": "x\ud800"})), store=Store(tmp_path / "h.db"))
    s = wait(m.start("t", Settings(model="m", workspace=str(p), mode="auto")))
    c = client(monkeypatch, m)
    assert c.get(f"/api/agent/sessions/{s.id}").status_code == 200 and c.get("/api/agent/sessions").status_code == 200


@pytest.mark.parametrize("folder", ["node_modules", ".git"])
def test_folders_that_are_skipped_are_not_walked(tmp_path, monkeypatch, folder):
    (tmp_path / folder / "deep").mkdir(parents=True)
    (tmp_path / "main.py").write_text("")
    from agent.languages import _count_extensions
    seen, real = [], os.scandir
    monkeypatch.setattr(os, "scandir", lambda p=".": (seen.append(str(p)), real(p))[1])
    assert "main.py" in project_overview(tmp_path) and _count_extensions(tmp_path)[".py"] == 1
    assert not [p for p in seen if folder in Path(p).parts]


# ---------------------------------------------------------------- starting, stopping, answering
def test_a_copy_that_cannot_be_made_is_explained(tmp_path, repo, monkeypatch):
    settings_store.save(Settings(model="m", workspace=str(repo)))
    m = SessionManager(client_factory=model(), store=Store(tmp_path / "h.db"))
    c = client(monkeypatch, m)
    worktrees.git_version()
    for exc in (subprocess.TimeoutExpired("git", 300), OSError(28, "No space left on device")):
        def fail(*a, **k):
            raise exc
        monkeypatch.setattr(worktrees.subprocess, "run", fail)
        r = c.post("/api/agent/sessions", json={"task": "t", "isolated": True})
        assert r.status_code == 400 and r.json()["detail"], exc
    assert m.sessions == {}


def test_stop_says_so_when_the_task_runs_in_another_omni(tmp_path, monkeypatch):
    from agent.proclock import task_lock
    st = Store(tmp_path / "h.db")
    st.save_session({"id": "other", "task": "t", "model": "m", "workspace": str(tmp_path), "status": "running"})
    lock = task_lock("other")
    assert lock.try_acquire()
    try:
        r = client(monkeypatch, SessionManager(store=st)).post("/api/agent/sessions/other/stop")
        assert r.status_code == 409 and "another OMNI" in r.json()["detail"]
    finally:
        lock.release()


def test_a_task_can_be_renamed_the_moment_it_ends(tmp_path, repo):
    from agent.proclock import task_lock
    m = SessionManager(client_factory=model(), store=Store(tmp_path / "h.db"))
    s = wait(m.start("t", Settings(model="m", workspace=str(repo), mode="readonly")))
    s.live_lock.release()
    lock = task_lock(s.id)                       # its thread is still writing the last events
    assert lock.try_acquire()
    threading.Timer(0.3, lock.release).start()
    assert m.rename_task(s.id, "x") == "x"


# ---------------------------------------------------------------- chat
def chat(tmp_path, reply):
    class M(model()):
        def chat(self, messages, tools):
            return reply()
    m = SessionManager(client_factory=M, store=Store(tmp_path / "h.db"))
    return m, ChatService(m), ChatService(m).create()["id"]


def test_a_chat_deleted_while_the_model_answers_leaves_nothing_behind(tmp_path, monkeypatch):
    def reply():
        m.store.delete_conversation(cid)
        return ChatReply(content="secret answer")
    m, c, cid = chat(tmp_path, reply)
    settings_store.save(Settings(model="m"))
    r = client(monkeypatch, m).post(f"/api/agent/conversations/{cid}/messages", json={"text": "hi"})
    assert r.status_code == 404 and m.store.messages(cid) == []


def test_chat_without_a_model_says_what_to_do(tmp_path):
    m, c, cid = chat(tmp_path, lambda: ChatReply(content="x"))
    with pytest.raises(ValueError, match="choose a model"):
        c.send(cid, "hi", Settings())
    assert m.store.messages(cid) == []


def test_chat_search_takes_percent_and_underscore_literally(tmp_path):
    st = Store(tmp_path / "h.db")
    for t in ("100% sure", "1000 things", "my_name", "myxname", "back\\slash"):
        st.create_conversation(t)
    found = lambda q: sorted(c["title"] for c in st.conversations(q))  # noqa: E731
    assert found("100%") == ["100% sure"] and found("y_n") == ["my_name"] and found("k\\s") == ["back\\slash"]


# ---------------------------------------------------------------- the app window
def test_closing_a_minimised_window_keeps_the_last_good_place():
    from types import SimpleNamespace

    import omni_desktop
    settings_store.config_dir().mkdir(parents=True, exist_ok=True)
    good = SimpleNamespace(width=1000, height=700, x=10, y=40)
    omni_desktop.remember_window(good, False)
    omni_desktop.remember_window(SimpleNamespace(width=160, height=28, x=-32000, y=-32000), False)
    assert json.loads(omni_desktop.window_state_path().read_text())["width"] == 1000


@linux
def test_the_linux_installer_never_breaks_a_working_install(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from build_app import LINUX_INSTALL
    here, home = tmp_path / "down load", tmp_path / "my home"
    (here / "omni").mkdir(parents=True)
    home.mkdir()
    (here / "install.sh").write_text(LINUX_INSTALL, encoding="utf-8")
    shutil.copy("/bin/sh", here / "omni" / "omni")   # runs under any name; Ubuntu's sleep is part of one coreutils program
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    install = lambda: subprocess.run(["sh", str(here / "install.sh")], env=env, capture_output=True, text=True)  # noqa: E731
    app = home / ".local/share/omni/app/omni"
    assert install().returncode == 0 and install().returncode == 0 and (home / ".local/bin/omni").resolve() == app
    assert f'Exec="{app}"' in (home / ".local/share/applications/omni.desktop").read_text()

    running = subprocess.Popen([str(app), "-c", "read line"], stdin=subprocess.PIPE)   # waits inside the shell itself
    try:
        r = install()
        assert running.poll() is None
        assert r.returncode == 1 and "running" in r.stderr
    finally:
        running.kill()
        running.communicate()

    (here / "omni" / "broken").symlink_to("nowhere")
    (here / "omni" / "secret").write_text("x")
    (here / "omni" / "secret").chmod(0)              # a copy that fails half way
    if os.geteuid():
        r = install()
        assert r.returncode == 1 and "Nothing was changed" in r.stderr
        assert app.is_file() and sorted(p.name for p in app.parent.parent.iterdir()) == ["app"]


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows installer")
def test_uninstall_waits_for_the_program_to_close(tmp_path, monkeypatch):
    """The "OMNI was removed" message keeps omni.exe running for as long as the user leaves it open."""
    from agent import windows_install as wi
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "it's & local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(wi, "UNINSTALL_KEY", rf"Software\OMNI-test-none-{os.getpid()}")
    wi.folder().mkdir(parents=True)
    shutil.copy(sys.executable, wi.folder() / "omni.exe")
    with open(wi.folder() / "omni.exe", "rb"):       # held open, as a running program holds its own file
        wi.uninstall()
        time.sleep(6)
    end = time.time() + 20
    while wi.folder().exists() and time.time() < end:
        time.sleep(0.2)
    assert not wi.folder().exists()


# ---------------------------------------------------------------- the event stream
def test_a_burst_of_events_is_followed_by_nudges(tmp_path, repo):
    """WebKit on Linux kept the end of a burst (the approval) until more data came: 15 s, with the ordinary keep-alive."""
    import asyncio

    from agent import api
    m = SessionManager(client_factory=model(EDIT), store=Store(tmp_path / "h.db"))
    s = m.start("t", Settings(model="m", workspace=str(repo), mode="ask"))
    end = time.time() + 20
    while s.status != "waiting" and time.time() < end:
        time.sleep(0.02)

    async def until_nudged() -> float:
        old, api.manager = api.manager, m
        try:
            stream = (await api.session_events(s.id)).body_iterator
            seen, nudges = None, 0
            async for chunk in stream:
                if '"approval"' in chunk:
                    seen = time.monotonic()
                elif seen and chunk.startswith(":"):
                    nudges += 1
                    if nudges == 5:
                        return time.monotonic() - seen
        finally:
            api.manager = old
    assert asyncio.run(asyncio.wait_for(until_nudged(), 20)) < 5
    m.stop(s.id)
    wait(s)


@pytest.mark.parametrize("how", ["done", "error", "stopped"])
def test_a_task_is_not_over_before_its_last_event(tmp_path, repo, monkeypatch, how):
    """A stream closes when the task is over: with the status first, it could close without the "end" event."""
    from agent.service import Session

    class M(model()):
        def chat(self, messages, tools):
            if how == "error":
                raise RuntimeError("boom")
            if how == "stopped":
                self.cancel.wait(20)
                from agent.llm import LLMCancelled
                raise LLMCancelled("x")
            return ChatReply(content="ok")
    before, real = [], Session.push

    def push(self, kind, message="", **data):
        if kind == "end":
            before.append(self.status)
        real(self, kind, message, **data)
    monkeypatch.setattr(Session, "push", push)
    m = SessionManager(client_factory=M, store=Store(tmp_path / "h.db"))
    s = m.start("t", Settings(model="m", workspace=str(repo), mode="readonly"))
    if how == "stopped":
        time.sleep(0.5)
        m.stop(s.id)
    assert wait(s).status == how and before == ["running"] and s.events[-1]["kind"] == "end"
