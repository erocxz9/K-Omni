"""R3 slice A, step 1: the OMNI core runs as its own process, one per user, found through an OS lock."""
import http.client
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def start_core(env):
    return subprocess.Popen([sys.executable, str(ROOT / "omni_desktop.py"), "--core", "--port", "0"], cwd=str(ROOT),
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def wait_for_core(timeout=30):
    import omni_desktop
    end = time.time() + timeout
    while time.time() < end:
        info = omni_desktop.running_core()
        if info and info.get("port"):
            return info
        time.sleep(0.1)
    raise AssertionError("core did not start")


def hard_kill(pid):
    """Kill the core like a crash would (no cleanup). On Windows the venv python.exe is a launcher, so the core's own
    pid (from core.json) is killed, not the Popen pid."""
    import signal
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))   # Windows: SIGTERM is TerminateProcess


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    return dict(os.environ, OMNI_CONFIG_DIR=str(tmp_path / "cfg"))


def test_no_core_running_is_reported_as_none(env):
    import omni_desktop
    assert omni_desktop.running_core() is None


def test_one_core_per_user_and_a_crashed_core_never_blocks_the_next(env):
    import omni_desktop
    first = start_core(env)
    try:
        info = wait_for_core()
        c = http.client.HTTPConnection("127.0.0.1", info["port"], timeout=10)
        c.request("GET", "/api/agent/health", headers={"Host": f"127.0.0.1:{info['port']}"})
        assert c.getresponse().status in (401, 403)            # it answers, and still needs its token and session

        second = start_core(env)                                # a second core is refused
        out, err = second.communicate(timeout=60)
        assert second.returncode == 2 and "already running" in err and str(info["port"]) in err

        hard_kill(info["pid"])                                  # a crash: the OS frees the lock
        first.wait(timeout=30)
        end = time.time() + 10
        while omni_desktop.running_core() is not None and time.time() < end:
            time.sleep(0.1)
        assert omni_desktop.running_core() is None

        third = start_core(env)                                 # and the next core starts normally
        try:
            new = wait_for_core()
            assert new["pid"] != info["pid"]
            hard_kill(new["pid"])
        finally:
            third.wait(timeout=30)
    finally:
        if first.poll() is None:
            hard_kill(info["pid"])
            first.wait(timeout=30)


# ---- step 2: a window attaches to the running core with the per-user key, or starts a core first (owner choice)
import json  # noqa: E402


def post(port, path, body, cookie=""):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json", "x-omni-request": "1"}
    if cookie:
        h["Cookie"] = cookie
    c.request("POST", path, json.dumps(body), h)
    r = c.getresponse()
    return r.status, r.read().decode(), r.getheader("set-cookie")


def get(port, path, cookie):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request("GET", path, headers={"Host": f"127.0.0.1:{port}", "Cookie": cookie})
    r = c.getresponse()
    return r.status, r.read().decode()


def session_from(url):
    """What the app window does with its URL: trade the launch code for a session cookie."""
    port, code = int(url.split(":")[2].split("/")[0]), url.rsplit("launch=", 1)[1]
    status, _, cookie = post(port, "/api/session/start", {"code": code})
    assert status == 200 and cookie
    return port, cookie.split(";")[0]


def test_attach_with_the_key_gives_a_working_session_and_a_wrong_key_does_not(env):
    import omni_desktop
    core = start_core(env)
    try:
        info = wait_for_core()
        key_file = omni_desktop.core_key_path()
        assert key_file.is_file()
        if os.name != "nt":
            assert key_file.stat().st_mode & 0o077 == 0                 # only the user can read it
        assert post(info["port"], "/api/session/attach", {"key": "wrong"})[0] == 401
        port, cookie = session_from(omni_desktop.attach_url(info))
        assert get(port, "/api/health", cookie)[0] == 200
        audit = json.loads(get(port, "/api/audit", cookie)[1])
        attaches = [e["decision"] for e in audit["entries"] if e["kind"] == "desktop_attach"]
        assert sorted(attaches) == ["allow", "deny"]                    # both attempts are on record
    finally:
        hard_kill(wait_for_core()["pid"])
        core.wait(timeout=30)


def test_a_window_starts_a_core_when_none_runs_and_attaches_when_one_does(env):
    import omni_desktop
    url = omni_desktop.core_url(env=env)                                # no core yet: starts one, in the background
    first = wait_for_core()
    try:
        port, cookie = session_from(url)
        assert get(port, "/api/health", cookie)[0] == 200
        again = omni_desktop.core_url(env=env)                          # a second window attaches to the same core
        assert wait_for_core()["pid"] == first["pid"]
        port2, cookie2 = session_from(again)
        assert port2 == port and get(port2, "/api/health", cookie2)[0] == 200
    finally:
        hard_kill(first["pid"])


def test_the_page_reaches_only_the_folder_dialog_and_the_taskbar_flash_through_the_window_bridge():
    import omni_desktop
    api = omni_desktop.NativeApi()
    assert [n for n in dir(api) if not n.startswith("_")] == ["attention", "pick_folder"]   # pywebview exposes public names only
    with pytest.raises(RuntimeError):                                          # no window in this process: no dialog
        api.pick_folder("")
    api.attention()                                                            # and nothing to flash


# ---- step 3: a task started from one window stays with the core; a later window sees all of it
def put(port, path, body, cookie):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request("PUT", path, json.dumps(body), {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json",
                                               "x-omni-request": "1", "Cookie": cookie})
    r = c.getresponse()
    return r.status, r.read().decode()


def test_a_task_outlives_its_window_and_a_new_window_sees_every_event(env, tmp_path):
    import omni_desktop
    project = tmp_path / "proj"
    project.mkdir()
    port, first_window = session_from(omni_desktop.core_url(env=env))
    core = wait_for_core()
    try:
        dead = omni_desktop.free_port()                                 # nothing listens: the task ends quickly
        assert put(port, "/api/settings", {"model": "m:1", "workspace": str(project), "mode": "readonly",
                                           "base_url": f"http://127.0.0.1:{dead}"}, first_window)[0] == 200
        status, body, _ = post(port, "/api/sessions", {"task": "look around"}, first_window)
        assert status == 200
        sid = json.loads(body)["id"]
        del first_window                                                # the first window closes

        port2, second_window = session_from(omni_desktop.core_url(env=env))
        assert port2 == port and wait_for_core()["pid"] == core["pid"]  # same core, still running
        end = time.time() + 60
        while time.time() < end:
            task = json.loads(get(port, f"/api/sessions/{sid}", second_window)[1])
            if task["status"] not in ("queued", "running", "waiting"):
                break
            time.sleep(0.2)
        assert task["status"] in ("error", "done", "needs_review")
        events = [json.loads(line[6:]) for line in
                  get(port, f"/api/sessions/{sid}/events?format=envelope", second_window)[1].splitlines()
                  if line.startswith("data: ")]
        assert [e["sequence"] for e in events] == list(range(len(task["events"])))   # nothing lost or repeated
        assert events[-1]["type"] == "task.state_changed"
    finally:
        hard_kill(core["pid"])


# ---- step 4: the core stops by itself when no window is open and no task runs, and on an explicit Quit
import socket  # noqa: E402
import threading  # noqa: E402


def wait_gone(timeout=30):
    import omni_desktop
    end = time.time() + timeout
    while omni_desktop.running_core() is not None and time.time() < end:
        time.sleep(0.2)
    return omni_desktop.running_core() is None


def test_core_stops_when_idle_with_no_window_but_not_while_a_window_is_open(env):
    import omni_desktop
    env = dict(env, OMNI_CORE_IDLE_SECONDS="2")
    window = omni_desktop.window_lock()                                 # this test acts as an open window
    assert window.try_acquire()
    core = start_core(env)
    try:
        info = wait_for_core()
        time.sleep(6)                                                   # well past the idle limit
        assert omni_desktop.running_core()["pid"] == info["pid"]        # an open window keeps it alive
        window.release()                                                # the window closes
        assert wait_gone(), "idle core with no window did not stop"
        assert not omni_desktop.core_key_path().exists()                # and cleaned up after itself
        core.wait(timeout=30)
    finally:
        window.release()
        if omni_desktop.running_core():
            hard_kill(omni_desktop.running_core()["pid"])


def hanging_model_server():
    """Accepts connections and never answers: a task using it stays running."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    conns = []
    threading.Thread(target=lambda: [conns.append(srv.accept()) for _ in range(20)], daemon=True).start()
    return srv


def test_quit_is_refused_while_a_task_runs_and_stops_the_core_otherwise(env, tmp_path):
    import omni_desktop
    project = tmp_path / "proj"
    project.mkdir()
    port, cookie = session_from(omni_desktop.core_url(env=env))
    core = wait_for_core()
    srv = hanging_model_server()
    try:
        assert put(port, "/api/settings", {"model": "m:1", "workspace": str(project), "mode": "readonly",
                                           "base_url": f"http://127.0.0.1:{srv.getsockname()[1]}"}, cookie)[0] == 200
        sid = json.loads(post(port, "/api/sessions", {"task": "look around"}, cookie)[1])["id"]
        time.sleep(1)
        status, body, _ = post(port, "/api/quit", {}, cookie)
        assert status == 409 and "running" in body                     # Quit never kills a running task silently
        assert post(port, f"/api/sessions/{sid}/stop", {}, cookie)[0] == 200
        end = time.time() + 30
        while json.loads(get(port, f"/api/sessions/{sid}", cookie)[1])["status"] in ("queued", "running", "waiting") \
                and time.time() < end:
            time.sleep(0.2)
        assert post(port, "/api/quit", {}, cookie)[0] == 200
        assert wait_gone(), "core did not stop after Quit"
    finally:
        srv.close()
        if omni_desktop.running_core():
            hard_kill(core["pid"])


# ---- review fixes: a window that arrives while a core starts or stops
def test_reopening_right_after_quit_gets_a_new_working_core(env):
    import omni_desktop
    try:
        for pause in (0, 0.3, 0.9):
            port, cookie = session_from(omni_desktop.core_url(env=env))
            old = wait_for_core()["pid"]
            assert post(port, "/api/quit", {}, cookie)[0] == 200
            time.sleep(pause)
            port, cookie = session_from(omni_desktop.core_url(env=env))
            time.sleep(1.5)                                             # longer than the old core takes to stop
            assert get(port, "/api/health", cookie)[0] == 200
            assert wait_for_core()["pid"] != old
    finally:
        if omni_desktop.running_core():
            hard_kill(wait_for_core()["pid"])


def test_a_core_still_starts_when_a_window_is_probing_the_lock(env):
    import omni_desktop
    probe = omni_desktop.core_lock()
    assert probe.try_acquire()
    real_sleep, released = time.sleep, []
    threading.Thread(target=lambda: (real_sleep(0.3), probe.release(), released.append(1)), daemon=True).start()
    lock = omni_desktop.core_lock()
    original, omni_desktop.core_lock = omni_desktop.core_lock, lambda: lock
    original_serve, omni_desktop.serve = omni_desktop.serve, lambda *a: (_ for _ in ()).throw(RuntimeError("got the lock"))
    try:
        with pytest.raises(RuntimeError, match="got the lock"):
            omni_desktop.run_core(0)
    finally:
        omni_desktop.core_lock, omni_desktop.serve = original, original_serve
    assert released


@pytest.mark.skipif(os.name == "nt", reason="Windows does not delete a file another process has open")
def test_a_window_notices_when_the_core_deleted_its_lock_file(env, monkeypatch):
    import omni_desktop
    from agent.proclock import FileLock
    real, calls = FileLock.try_acquire, []

    def deleted_once(self):
        ok = real(self)
        if not calls:
            self._path().unlink()                                       # the core's probe deletes it just before our lock
        calls.append(1)
        return ok
    monkeypatch.setattr(FileLock, "try_acquire", deleted_once)
    lock = omni_desktop.hold_window_lock()
    monkeypatch.setattr(FileLock, "try_acquire", real)
    try:
        assert len(calls) == 2 and omni_desktop.windows_open() == 1
    finally:
        lock.release()


def test_quit_works_while_a_window_is_reading_the_core_file(env):
    import omni_desktop
    port, cookie = session_from(omni_desktop.core_url(env=env))
    pid = wait_for_core()["pid"]
    try:
        with open(omni_desktop.core_info_path(), "rb"):                 # Windows refuses to delete an open file
            assert post(port, "/api/quit", {}, cookie)[0] == 200
            time.sleep(2)
        assert wait_gone(), "core did not stop after Quit"
    finally:
        if omni_desktop.running_core():
            hard_kill(pid)


def test_a_window_can_tell_its_core_quit_from_a_crash(env):
    """After Quit the window closes; after a crash it says so (before: it kept showing a dead page)."""
    import omni_desktop
    try:
        port, cookie = session_from(omni_desktop.core_url(env=env))
        pid = wait_for_core()["pid"]
        assert omni_desktop.core_state(pid) == "running"
        assert post(port, "/api/quit", {}, cookie)[0] == 200
        assert wait_gone() and omni_desktop.core_state(pid) == "quit"
        session_from(omni_desktop.core_url(env=env))       # another window starts a new core: still not ours
        assert omni_desktop.core_state(pid) == "quit"
        pid2 = wait_for_core()["pid"]
        hard_kill(pid2)
        assert wait_gone() and omni_desktop.core_state(pid2) == "crashed"
    finally:
        if omni_desktop.running_core():
            hard_kill(wait_for_core()["pid"])
