"""Audit findings 1-3 (22 Dec 2026): remote off means loopback only, a search can never freeze OMNI, and a damaged
history database never breaks the app or gets replaced. OMNI runs as shipped here (containment on)."""
import http.server
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import api, settings
from agent.llm import ChatReply, LLMError, ToolCall
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store, default_path
from agent.tools import Toolbox
from tests.conftest import AUTH

FAR = "https://models.example.com/v1"      # never contacted: every test expects a refusal before any connection
LAN = "http://192.168.1.50:1234/v1"


class Scripted:
    script: list = []

    def __init__(self, *a, **k):
        self.json_mode, self.num_ctx = False, 4096

    def chat(self, messages, tools):
        return Scripted.script.pop(0) if Scripted.script else ChatReply(content="done")

    def assistant_message(self, r): return {"role": "assistant", "content": r.content}

    def tool_result_message(self, n, o): return {"role": "tool", "content": o}


@pytest.fixture
def client(monkeypatch):
    from agent.app import create_app
    Scripted.script = []
    monkeypatch.setattr(api, "manager", SessionManager(client_factory=Scripted, store=Store))
    return TestClient(create_app(), base_url="http://127.0.0.1", headers=AUTH, raise_server_exceptions=False)


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "proj"
    p.mkdir()
    return p


def finish(s, seconds=30):
    end = time.time() + seconds
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    return s


# ---------------------------------------------------------------- 1: remote endpoints
@pytest.mark.parametrize("provider", ["ollama", "ollama-openai", "lmstudio", "llamacpp", "vllm"])
@pytest.mark.parametrize("url", [FAR, LAN, "http://0.0.0.0:1234/v1", "http://localhost.example.com/v1",
                                 "http://127.0.0.1@models.example.com/v1", "http://127.0.0.1.example.com/v1"])
def test_a_local_provider_name_does_not_make_another_computer_local(provider, url):
    with pytest.raises(ValueError, match="Allow remote models"):
        settings.validate(Settings(model="m", provider=provider, base_url=url))
    assert settings.validate(Settings(model="m", provider=provider, base_url=url, allow_remote=True)).base_url == url


@pytest.mark.parametrize("url", ["http://127.0.0.1:1234/v1", "http://localhost:1234/v1", "http://[::1]:1234/v1", ""])
def test_loopback_addresses_stay_usable_with_remote_off(url):
    assert settings.validate(Settings(model="m", provider="lmstudio", base_url=url)).base_url == url


def test_localhost_counts_only_if_it_really_is_this_computer(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("203.0.113.9", 0))])
    with pytest.raises(ValueError, match="Allow remote models"):
        settings.validate(Settings(model="m", provider="lmstudio", base_url="http://localhost:1234/v1"))


@pytest.mark.parametrize("fields, env", [({"provider": "lmstudio", "base_url": FAR}, ""), ({"provider": "openai"}, ""),
                                         ({"provider": "ollama"}, "http://192.168.1.50:11434")])
def test_the_core_refuses_before_any_client_exists_even_with_a_custom_factory(fields, env, monkeypatch, proj):
    """The classic terminal app passes its own factory, which used to skip the check."""
    if env:
        monkeypatch.setenv("OLLAMA_API_BASE", env)
    built = []
    m = SessionManager(client_factory=lambda **k: built.append(k) or Scripted(), store=None)
    s = finish(m.start("x", Settings(model="m", workspace=str(proj), mode="auto", **fields)))
    assert s.status == "error" and "Allow remote models" in s.result["summary"] and not built
    assert s.access["remote"] is True      # the panel must not say "on this PC"


def test_chat_is_refused_too(client):
    m = api.manager
    from agent.chat import ChatService
    svc = ChatService(m)
    cid = svc.create()["id"]
    with pytest.raises((ValueError, LLMError), match="Allow remote models"):
        svc.send(cid, "hi", Settings(model="m", provider="lmstudio", base_url=FAR))


def test_model_lists_are_not_fetched_from_another_computer(client, monkeypatch):
    from agent import llm
    monkeypatch.setattr(llm, "open_url", lambda *a, **k: pytest.fail("a connection was attempted"), raising=False)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("a connection was attempted"))
    r = client.get("/api/agent/providers/lmstudio/models", params={"base_url": FAR})
    assert r.status_code == 403 and "Allow remote models" in r.json()["detail"]
    monkeypatch.setenv("OLLAMA_API_BASE", "http://192.168.1.50:11434")
    assert client.get("/api/agent/models").status_code == 503
    h = client.get("/api/agent/health").json()["ollama"]
    assert h["ok"] is False and h["remote"] is True and "Allow remote models" in h["error"]


def test_a_saved_remote_address_is_dropped_on_load_and_nothing_else(proj):
    settings.save(Settings(model="m"))
    f = settings._path()
    f.write_text(json.dumps({"model": "m", "provider": "lmstudio", "base_url": FAR, "workspace": str(proj),
                             "mode": "auto"}), encoding="utf-8")
    s = settings.load()
    assert (s.base_url, s.provider, s.mode, s.workspace, s.allow_remote) == ("", "lmstudio", "auto", str(proj.resolve()), False)


def test_terminal_apps_follow_the_saved_choice(proj):
    from agent.tui_app.service import CoreBackend
    b = CoreBackend("m", str(proj), provider="openai", manager=SessionManager(client_factory=Scripted, store=None))
    assert b.settings().allow_remote is False
    settings.save(Settings(model="m", allow_remote=True))
    assert b.settings().allow_remote is True


@pytest.fixture
def listener():
    """A stand-in for another machine, on loopback: records every request it receives."""
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.rfile.read(int(self.headers.get("content-length") or 0)).decode())
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"models": []}')

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()


@pytest.mark.parametrize("kind", ["ollama", "lmstudio"])
def test_a_proxy_never_sees_requests_for_this_computer(listener, monkeypatch, kind):
    """With HTTP_PROXY set, chat requests to a loopback server went to the proxy, code included."""
    from agent.providers import make_client
    proxy, seen = listener
    for k in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(k, proxy)
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("urllib.request._opener", None)   # urllib keeps the proxies it saw at its first request
    c = make_client(kind, "m", "http://127.0.0.1:9/v1")
    for call in (lambda: c.chat([{"role": "user", "content": "SECRET CODE"}], []), c.list_models):
        with pytest.raises(LLMError):
            call()
    c.cancel = threading.Event()
    with pytest.raises(LLMError):
        c.chat([{"role": "user", "content": "SECRET CODE"}], [])
    assert seen == []


def test_a_local_server_cannot_redirect_requests_elsewhere(listener, monkeypatch):
    target, seen = listener

    class R(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", target + "/elsewhere")
            self.end_headers()

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), R)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from agent.providers import make_client
    with pytest.raises(LLMError):
        make_client("lmstudio", "m", f"http://127.0.0.1:{srv.server_port}/v1").list_models()
    srv.shutdown()
    assert seen == []


# ---------------------------------------------------------------- 2: searches
SLOW = "a" * 40 + "!"
PATHOLOGICAL = ["(a+)+$", "(a|aa)+$", "(a|a)*$", "(?:a*)*$", "(a*a*)*b", "((a+)b?)+$", r"(\w+\s?)+:$", "^(([a-z])+.)+[A-Z]([a-z])+$"]


@pytest.fixture
def short(monkeypatch):
    from agent import search
    monkeypatch.setattr(search, "SECONDS", 3)


@pytest.mark.parametrize("pattern", PATHOLOGICAL)
def test_a_slow_pattern_is_stopped_and_other_threads_keep_running(proj, short, pattern):
    (proj / "l.txt").write_text(SLOW + "\n", encoding="utf-8")
    gaps, done = [], threading.Event()

    def tick():
        last = time.perf_counter()
        while not done.is_set():
            time.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now
    t = threading.Thread(target=tick)
    t.start()
    started = time.perf_counter()
    out = Toolbox(proj).run("grep", {"pattern": pattern})
    took = time.perf_counter() - started
    done.set()
    t.join()
    assert took < 8 and max(gaps) < 1.5
    assert not out.ok and "too long" in out.output or took < 3   # a pattern Python handles fast is simply answered


def test_a_slow_file_pattern_is_stopped_too(proj, short):
    (proj / ("a" * 80)).write_text("x", encoding="utf-8")
    slow = "*a" * 28 + "b"
    for name, args in (("list_files", {"pattern": slow}), ("grep", {"pattern": "x", "glob": slow})):
        started = time.perf_counter()
        out = Toolbox(proj).run(name, args)
        assert time.perf_counter() - started < 8
        assert not out.ok and "too long" in out.output


def test_stop_ends_a_running_search_at_once(proj):
    (proj / "l.txt").write_text(SLOW + "\n", encoding="utf-8")
    Scripted.script = [ChatReply(tool_calls=[ToolCall("grep", {"pattern": "(a+)+$"})])]
    m = SessionManager(client_factory=Scripted, store=None)
    s = m.start("x", Settings(model="m", workspace=str(proj), mode="auto"))
    end = time.time() + 15
    while not any(e["kind"] == "tool_call" for e in s.events) and time.time() < end:
        time.sleep(0.02)
    time.sleep(1)
    assert s.status == "running"
    started = time.perf_counter()
    m.stop(s.id)
    assert finish(s, 10).status == "stopped" and time.perf_counter() - started < 3


def test_no_search_process_is_left_behind(proj, short):
    import multiprocessing
    (proj / "l.txt").write_text(SLOW, encoding="utf-8")
    Toolbox(proj).run("grep", {"pattern": "(a+)+$"})
    assert not multiprocessing.active_children()


def test_normal_regular_expressions_still_work(proj):
    (proj / "src").mkdir()
    (proj / "a.py").write_text("def get_name(self):\n    return 'x'\nTODO: fix fix this\n", encoding="utf-8")
    (proj / "src" / "b.js").write_text("const URL = 'http://h/p';\n// todo later\n", encoding="utf-8")
    (proj / "bin.dat").write_bytes(b"\0TODO")
    b = Toolbox(proj)

    def hits(pattern, **k):
        out = b.run("grep", {"pattern": pattern, **k})
        assert out.ok, out.output
        return out.output.splitlines()
    assert hits(r"def (\w+)\((?=self)") == ["a.py:1:def get_name(self):"]            # group, look-ahead
    assert hits(r"\b(\w+) \1\b") == ["a.py:3:TODO: fix fix this"]                    # back-reference
    assert hits(r"(?<=http://)\w+") == ["src/b.js:1:const URL = 'http://h/p';"]      # look-behind
    assert hits("todo", ignore_case=True) == ["a.py:3:TODO: fix fix this", "src/b.js:2:// todo later"]
    assert hits("t", max_results=1, ignore_case=True)[-1] == "[stopped at 1 results]"
    assert hits("todo", glob="*.js", path="src") == ["src/b.js:2:// todo later"]
    assert hits(r"(?:[a-z]+_)*name") == ["a.py:1:def get_name(self):"]               # nested repeat, harmless
    assert hits("nothing-here") == ["(no matches)"]
    bad = b.run("grep", {"pattern": "("})
    assert not bad.ok and bad.output.startswith("error:")
    assert b.run("list_files", {"pattern": "**/*.js"}).output == "src/b.js"
    assert b.run("list_files", {"pattern": "?.py"}).output == "a.py"
    assert b.run("list_files", {"max_results": 1}).output == "a.py\n[2 more not shown]"


# ---------------------------------------------------------------- 3: damaged history
def damage(kind: str) -> bytes:
    path = default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "not a database":
        path.write_bytes(b"this is not a database at all. " * 200)
    else:   # a real history file with pages overwritten in the middle
        st = Store()
        for i in range(300):
            st.save_session({"id": f"s{i}", "task": "x" * 400, "model": "m", "workspace": "w", "status": "done"})
        st.close()
        data = bytearray(path.read_bytes())
        for page in range(3, len(data) // 4096 - 1, 2):
            data[page * 4096: page * 4096 + 2048] = b"\xa5" * 2048
        path.write_bytes(data)
    return path.read_bytes()


@pytest.mark.parametrize("kind", ["not a database", "damaged pages"])
def test_a_damaged_history_never_breaks_the_app_and_is_kept(client, proj, kind):
    before = damage(kind)
    files = sorted(p.name for p in default_path().parent.glob("omni.db*"))
    health = client.get("/api/agent/health")
    assert health.status_code == 200
    history = health.json()["history"]
    assert history["ok"] is False and "damaged" in history["error"] and str(default_path()) in history["error"]
    assert not history["backup"]           # nothing offers to replace the file
    checks = {c["name"]: c for c in client.get("/api/agent/diagnostics").json()["checks"]}
    assert checks["history"]["status"] == "error" and checks["audit log"]["status"] == "error"
    for path, empty in (("sessions", "sessions"), ("history", "sessions"), ("conversations", "conversations"), ("audit", "entries")):
        r = client.get("/api/agent/" + path)
        assert r.status_code == 200 and r.json()[empty] == [], path
    for call in (client.post("/api/agent/conversations", json={"title": "t"}), client.get("/api/agent/conversations/x"),
                 client.post("/api/agent/conversations/x/messages", json={"text": "hi"})):
        assert call.status_code == 503 and "history" in call.json()["detail"]
    client.put("/api/agent/settings", json={"model": "m", "workspace": str(proj), "mode": "auto"})
    sid = client.post("/api/agent/sessions", json={"task": "x"}).json()["id"]   # tasks still run
    assert finish(api.manager.get(sid)).status == "done"
    assert client.post("/api/agent/recovery/restore-backup").status_code == 409
    assert default_path().read_bytes() == before
    assert sorted(p.name for p in default_path().parent.glob("omni.db*")) == files   # nothing moved, copied or replaced


def test_damage_found_while_running_turns_history_off_instead_of_crashing(client, monkeypatch):
    st = api.manager.store
    assert client.get("/api/agent/sessions").status_code == 200

    def broken(*a, **k):
        raise sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(st, "_all", broken)
    first = client.get("/api/agent/conversations")
    assert first.status_code == 503 and "damaged" in first.json()["detail"]
    assert client.get("/api/agent/conversations").json() == {"conversations": []}
    assert client.get("/api/agent/health").json()["history"]["ok"] is False


def test_diagnostics_report_damage_found_while_checking(client, monkeypatch):
    st = api.manager.store
    monkeypatch.setattr(st, "_all", lambda *a, **k: (_ for _ in ()).throw(sqlite3.DatabaseError("malformed")))
    r = client.get("/api/agent/diagnostics")
    checks = {c["name"]: c["status"] for c in r.json()["checks"]}
    assert r.status_code == 200 and checks["history"] == checks["audit log"] == "error"


def test_a_locked_history_is_not_called_damaged_and_comes_back(client, monkeypatch):
    calls = []

    class Busy(Store):
        def __init__(self, *a):
            calls.append(1)
            if len(calls) == 1:
                raise sqlite3.OperationalError("database is locked")
            super().__init__(*a)
    monkeypatch.setattr(api, "manager", SessionManager(client_factory=Scripted, store=Busy))
    first = client.get("/api/agent/health").json()["history"]
    assert first["ok"] is False and "damaged" not in first["error"] and "locked" in first["error"]
    assert client.get("/api/agent/health").json()["history"]["ok"] is True


def test_a_healthy_history_opens_normally(client):
    assert client.get("/api/agent/health").json()["history"] == {"ok": True, "error": "", "backup": ""}
