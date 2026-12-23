"""Audit findings 4-9 (22 Dec 2026): readable audit log, damaged settings, tool-call limit, stopping Claude requests,
backups kept out of the user's commits, and chat retries. OMNI runs as shipped here (containment on)."""
import http.server
import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agent import api, settings
from agent.chat import ChatBusy, ChatService
from agent.llm import ChatReply, LLMCancelled, LLMError, LLMTimeout, ToolCall
from agent.loop import MAX_CALLS_PER_TURN, Agent
from agent.providers import AnthropicClient, OpenAICompatClient
from agent.service import SessionManager
from agent.settings import Settings, config_dir
from agent.store import Store, default_path
from agent.tools import Toolbox
from tests.conftest import AUTH


class Scripted:
    script: list = []
    sent: list = []

    def __init__(self, *a, **k):
        self.json_mode, self.num_ctx = False, 4096

    def chat(self, messages, tools):
        Scripted.sent.append([dict(m) for m in messages])
        r = Scripted.script.pop(0) if Scripted.script else ChatReply(content="done")
        if isinstance(r, BaseException):
            raise r
        return r() if callable(r) else r

    def assistant_message(self, r):
        return {"role": "assistant", "content": r.content, "calls": [c.name for c in r.tool_calls]}

    def tool_result_message(self, n, o): return {"role": "tool", "content": o}


@pytest.fixture(autouse=True)
def fresh():
    Scripted.script, Scripted.sent = [], []


@pytest.fixture
def client(monkeypatch):
    from agent.app import create_app
    monkeypatch.setattr(api, "manager", SessionManager(client_factory=Scripted, store=Store))
    monkeypatch.setattr("agent.ollama_admin._get", lambda *a: (_ for _ in ()).throw(OSError("off")))   # no 2 s waits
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


# ---------------------------------------------------------------- 4: audit log
@pytest.mark.parametrize("size", [100, 1900, 1990, 2000, 2010, 5000, 500_000])
def test_audit_entries_of_any_size_can_be_read_and_verified(size):
    st = Store()
    text = "é\"\n" * (size // 3)
    st.audit("s", "tool_call", "write_file", "requested", {"args": {"path": "a.txt", "content": text}})
    detail = st.audit_entries("s")[0]["detail"]
    assert detail["args"]["path"] == "a.txt"
    if len(text) <= 2000:
        assert detail["args"]["content"] == text
    else:   # shortened, but its size and hash say exactly what it was
        import hashlib
        kept = detail["args"]["content"]
        assert kept.startswith(text[:500]) and str(len(text)) in kept
        assert hashlib.sha256(text.encode()).hexdigest() in kept
    assert len(st._all("SELECT detail_json FROM audit")[0]["detail_json"]) <= 16_000
    assert st.verify_audit()["ok"]


@pytest.mark.parametrize("detail", [
    {"args": {f"k{i}": "x" * 1500 for i in range(500)}},                 # many values
    {"args": [[[["deep" * 400]] * 50]] * 50},
    {"args": {("a", "b"): 1}}, {"args": {"n": float("nan")}}, {"args": "\ud800 lone surrogate"}])
def test_odd_audit_details_are_recorded_and_readable(detail):
    st = Store()
    st.audit("s", "tool_call", "x", "requested", detail)
    st.audit("s", "tool_call", "x", "requested", {"after": 1})
    first = st.audit_entries("s")[1]["detail"]
    assert first and len(json.dumps(first, ensure_ascii=False, allow_nan=False).encode()) <= 60_000   # as the API sends it
    assert st.verify_audit() | {"head": ""} == {"ok": True, "rows": 2, "first_bad_id": None, "head": ""}


def test_a_detail_that_refers_to_itself_is_still_recorded():
    st = Store()
    loop: dict = {}
    loop["me"] = loop
    st.audit("s", "tool_call", "x", "requested", loop)
    assert st.audit_entries("s")[0]["detail"] and st.verify_audit()["ok"]


def test_entries_cut_by_older_versions_are_shown_not_fatal(client):
    st = api.manager.store
    cut = json.dumps({"args": {"content": "x" * 5000}})[:2000]
    from agent.store import GENESIS, audit_hash
    st._exec("INSERT INTO audit (time, session_id, kind, tool, decision, detail_json, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?)",
             (1.0, "old", "tool_call", "write_file", "requested", cut, GENESIS,
              audit_hash(GENESIS, 1.0, "old", "tool_call", "write_file", "requested", cut)))
    st.audit("new", "tool_call", "read_file", "requested", {"a": 1})
    r = client.get("/api/agent/audit")
    assert r.status_code == 200
    old = next(e for e in r.json()["entries"] if e["session_id"] == "old")
    assert old["detail"]["incomplete"] is True and old["detail"]["text"] == cut
    assert client.get("/api/agent/audit/verify").json()["ok"] is True      # reading changes nothing


def test_the_audit_page_works_after_a_large_file_write(client, proj):
    content = "line\n" * 5000
    Scripted.script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "big.txt", "content": content})])]
    s = finish(api.manager.start("x", Settings(model="m", workspace=str(proj), mode="auto")))
    r = client.get("/api/agent/audit", params={"session_id": s.id})
    assert r.status_code == 200 and any(e["tool"] == "write_file" for e in r.json()["entries"])
    full = next(e for e in api.manager.store.events(s.id) if e["kind"] == "tool_call")
    assert full["data"]["args"]["content"] == content       # the task's own record keeps everything


def test_large_audit_writes_from_two_stores_keep_one_chain():
    a, b = Store(), Store()
    go = threading.Barrier(2)

    def write(st):
        go.wait()
        for i in range(20):
            st.audit("s", "tool_call", "write_file", "requested", {"content": "y" * 9000, "i": i})
    ts = [threading.Thread(target=write, args=(st,)) for st in (a, b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert Store().verify_audit()["ok"] and len(a.audit_entries("s")) == 40


# ---------------------------------------------------------------- 5: settings
def put(text) -> None:
    f = settings._path()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text if isinstance(text, bytes) else text.encode())


GOOD = {"model": "m", "provider": "lmstudio", "mode": "readonly", "num_ctx": 8192, "max_steps": 7}


@pytest.mark.parametrize("field, value", [("num_ctx", None), ("num_ctx", "8192"), ("num_ctx", True), ("num_ctx", 1.5),
                                          ("temperature", "hot"), ("temperature", float("nan")), ("mode", None),
                                          ("workspace", 5), ("max_steps", []), ("setup_done", "yes"), ("base_url", {}),
                                          ("model", 3), ("think", "maybe"), ("max_minutes", -1)])
def test_one_bad_field_costs_only_that_field(client, field, value):
    put(json.dumps({**GOOD, field: value}))
    s = settings.load()
    expected = Settings(**{k: v for k, v in GOOD.items() if k != field})
    assert s == expected
    for page in ("health", "settings", "setup", "diagnostics"):
        assert client.get("/api/agent/" + page).status_code == 200, page
    row = next(c for c in client.get("/api/agent/diagnostics").json()["checks"] if c["name"] == "settings")
    assert row["status"] == "warn" and field in row["detail"]


def test_a_text_false_never_turns_remote_on():
    put(json.dumps({"model": "m", "provider": "openai", "allow_remote": "false"}))
    s = settings.load()
    assert s.allow_remote is False and s.provider == "ollama"


def test_saving_validates_types_too():
    for bad in ({"num_ctx": None}, {"allow_remote": 1}, {"model": None}, {"temperature": True}):
        with pytest.raises(ValueError, match=next(iter(bad))):
            settings.save(Settings(**bad))


def test_missing_and_unknown_fields():
    assert settings.read() == (Settings(), "")                    # no file yet: plain defaults, nothing to report
    put(json.dumps({"model": "m", "from_a_newer_version": {"keep": 1}}))
    s, problem = settings.read()
    assert s == Settings(model="m") and not problem
    settings.save(Settings(model="n"))
    assert json.loads(settings._path().read_text(encoding="utf-8"))["from_a_newer_version"] == {"keep": 1}


@pytest.mark.parametrize("text", ['{"model": "m", "prov', "", "[]", "null", b"\xff\xfe\x00\x01", '"text"'])
def test_a_damaged_file_falls_back_to_the_last_good_copy_and_is_kept(client, text):
    settings.save(Settings(**GOOD))
    settings.save(Settings(**{**GOOD, "max_steps": 9}))          # the copy now holds the save before this one
    put(text)
    before = settings._path().read_bytes()
    s, problem = settings.read()
    assert (s.model, s.provider, s.mode) == ("m", "lmstudio", "readonly") and "damaged" in problem
    assert settings._path().read_bytes() == before                # reading repairs nothing by itself
    assert client.get("/api/agent/health").status_code == 200
    settings.save(s)
    kept = list(config_dir().glob("settings.json.damaged-*"))
    assert len(kept) == 1 and kept[0].read_bytes() == before      # never overwritten without a copy
    assert settings.read() == (s, "")


def test_a_damaged_file_without_a_copy_says_so_and_uses_defaults(client):
    put("{oops")
    s, problem = settings.read()
    assert s == Settings() and "damaged" in problem and str(settings._path()) in problem
    row = next(c for c in client.get("/api/agent/diagnostics").json()["checks"] if c["name"] == "settings")
    assert row["status"] == "warn"


def test_problems_never_show_values():
    put(json.dumps({"model": "m", "base_url": "https://user:hunter2@models.example.com/v1", "num_ctx": "hunter2"}))
    assert "hunter2" not in settings.read()[1]


@pytest.mark.parametrize("step", ["replace", "fsync"])
def test_a_failed_save_keeps_the_old_file(client, monkeypatch, step):
    settings.save(Settings(**GOOD))
    before = settings._path().read_bytes()

    def fail(*a, **k):
        raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(os, step, fail)
        r = client.put("/api/agent/settings", json={"model": "new"})
    assert r.status_code == 400 and "unchanged" in r.json()["detail"]
    assert settings._path().read_bytes() == before and settings.load().model == "m"
    assert not list(config_dir().glob(".omni-tmp-*"))


def test_readers_never_see_half_a_file():
    settings.save(Settings(**GOOD))
    stop, bad = threading.Event(), []

    def reader():
        while not stop.is_set():
            try:
                s, problem = settings.read()
                if problem or s.model != "m":
                    bad.append((s.model, problem))
            except Exception as exc:
                bad.append(exc)
    ts = [threading.Thread(target=reader) for _ in range(3)]
    [t.start() for t in ts]
    for i in range(60):
        settings.save(Settings(**{**GOOD, "max_steps": 1 + i % 50}))
    stop.set()
    [t.join() for t in ts]
    assert not bad and not list(config_dir().glob(".omni-tmp-*"))


def test_settings_from_an_old_version_still_load():
    put(json.dumps({"model": "qwen3:4b", "workspace": "", "mode": "ask", "num_ctx": 4096, "temperature": 0, "tool_mode": "auto"}))
    s, problem = settings.read()
    assert not problem and s.model == "qwen3:4b" and s.temperature == 0 and s.provider == "ollama"


# ---------------------------------------------------------------- 6: tool-call limit
def calls(n, name="read_file"):
    return [ToolCall(name, {"path": f"{i}.txt"}) for i in range(n)]


@pytest.mark.parametrize("asked", [1, MAX_CALLS_PER_TURN, MAX_CALLS_PER_TURN + 1, 9])
def test_every_stored_call_has_one_result(proj, asked):
    for i in range(9):
        (proj / f"{i}.txt").write_text(f"text {i}", encoding="utf-8")
    Scripted.script = [ChatReply(tool_calls=calls(asked)), ChatReply(tool_calls=calls(asked))]
    events = []
    r = Agent(Scripted(), Toolbox(proj), mode="auto", overview=False, sink=events.append).run("x")
    ran = min(asked, MAX_CALLS_PER_TURN)
    last = Scripted.sent[-1]
    assert [len(m["calls"]) for m in last if m["role"] == "assistant"] == [ran, ran]
    results = [m["content"] for m in last if m["role"] == "tool"]
    assert len(results) == 2 * ran == r.tool_calls and r.status == "done"
    assert sum(e.kind == "tool_result" for e in events) == 2 * ran
    told = f"only the first {ran} of your {asked} tool calls ran"
    assert (told in results[ran - 1].lower()) == (asked > ran)
    assert any(e.kind == "warn" and str(asked) in e.message for e in events) == (asked > ran)


def openai_reply(tool_calls, finish="tool_calls"):
    return {"choices": [{"message": {"content": None, "tool_calls": tool_calls}, "finish_reason": finish}]}


def test_openai_requests_answer_every_call_id_exactly_once(proj, monkeypatch):
    """Services with this protocol refuse a request in which a call id has no result, or two."""
    raw = [{"id": f"c{i}", "function": {"name": "list_files", "arguments": "{}"}} for i in range(6)]
    raw[1]["id"] = "c0"            # a duplicate id
    raw[2] = {"function": {"name": "", "arguments": "{broken"}}      # no id, no name, unreadable arguments
    replies, sent = [openai_reply(raw), {"choices": [{"message": {"content": "done"}}]}], []
    c = OpenAICompatClient("m", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(c, "_post", lambda path, payload: sent.append(json.loads(json.dumps(payload))) or replies.pop(0))
    assert Agent(c, Toolbox(proj), mode="auto").run("x").status == "done"
    msgs = sent[1]["messages"]
    ids = [t["id"] for m in msgs for t in m.get("tool_calls") or []]
    assert len(ids) == len(set(ids)) == MAX_CALLS_PER_TURN
    assert [m["tool_call_id"] for m in msgs if m["role"] == "tool"] == ids
    bad = [m["content"] for m in msgs if m["role"] == "tool"][2]
    assert bad.startswith("error")


# ---------------------------------------------------------------- 7: Claude client
def message(content, stop="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop, usage=SimpleNamespace(input_tokens=1, output_tokens=2))


class Sdk:
    """The parts of the official SDK that OMNI uses. Each script item is a message, an exception or a pause (s)."""

    def __init__(self, *script):
        self.script, self.requests, self.closed, self.messages = list(script), [], 0, self

    def stream(self, **kw):
        self.requests.append(kw)
        item, sdk = self.script.pop(0), self

        class Stream:
            def __enter__(self): return self

            def __exit__(self, *a): self.close()

            def close(self): sdk.closed += 1

            def __iter__(self):
                if isinstance(item, Exception):
                    raise item
                if isinstance(item, (int, float)):
                    end = time.time() + item
                    while time.time() < end:
                        yield "ping"
                        time.sleep(0.02)

            def get_final_message(self): return item if not isinstance(item, (int, float)) else message([{"type": "text", "text": "late"}])
        return Stream()

    def close(self): pass


TEXT = [{"type": "text", "text": "half an ans"}]
USE = [{"type": "tool_use", "id": "t1", "name": "write_file", "input": {"path": "x.txt", "content": "half"}}]
ASK = [{"role": "user", "content": "SECRET CODE"}]


def test_claude_normal_answer():
    sdk = Sdk(message([{"type": "text", "text": "hi"}]))
    r = AnthropicClient(sdk_client=sdk).chat(ASK, [])
    assert r.content == "hi" and not r.truncated and r.usage["gen_tokens"] == 2 and sdk.closed == 1


def test_stop_ends_a_claude_request_and_closes_it():
    sdk = Sdk(30)
    c = AnthropicClient(sdk_client=sdk)
    c.cancel = threading.Event()
    threading.Timer(0.3, c.cancel.set).start()
    started = time.perf_counter()
    with pytest.raises(LLMCancelled):
        c.chat(ASK, [])
    assert time.perf_counter() - started < 2
    end = time.time() + 2
    alive = lambda: [t for t in threading.enumerate() if t.name == "omni-claude"]  # noqa: E731
    while alive() and time.time() < end:
        time.sleep(0.02)
    assert sdk.closed and not alive()


def test_stop_on_a_claude_task_marks_it_stopped(proj, monkeypatch):
    monkeypatch.setattr("agent.providers.make_client", lambda *a, **k: AnthropicClient(sdk_client=Sdk(30)))
    m = SessionManager(store=None)
    s = m.start("x", Settings(model="m", provider="anthropic", allow_remote=True, workspace=str(proj), mode="auto"))
    time.sleep(0.5)
    assert s.status == "running"
    m.stop(s.id)
    assert finish(s, 5).status == "stopped"
    assert m._lock.acquire(timeout=1)      # the model is free again
    m._lock.release()


def test_a_slow_claude_request_times_out_and_is_retried_once(proj):
    sdk = Sdk(30, message([{"type": "text", "text": "done"}]))
    c = AnthropicClient(sdk_client=sdk, timeout=0.4)
    with pytest.raises(LLMTimeout):
        c.chat(ASK, [])
    sdk.script.insert(0, 30)
    assert Agent(c, Toolbox(proj), mode="auto").run("x").status == "done"
    assert all(r["timeout"] == 0.4 for r in sdk.requests)


@pytest.mark.parametrize("stop", ["max_tokens", "model_context_window_exceeded"])
def test_a_cut_off_claude_answer_is_not_accepted(proj, stop):
    assert AnthropicClient(sdk_client=Sdk(message(TEXT, stop))).chat(ASK, []).truncated
    sdk = Sdk(message(TEXT, stop), message([{"type": "text", "text": "whole answer"}]))
    r = Agent(AnthropicClient(sdk_client=sdk), Toolbox(proj), mode="auto").run("x")
    assert (r.status, r.summary) == ("done", "whole answer") and len(sdk.requests) == 2
    always = Sdk(*[message(TEXT, stop) for _ in range(9)])
    assert Agent(AnthropicClient(sdk_client=always), Toolbox(proj), mode="auto").run("x").status == "error"


@pytest.mark.parametrize("stop", ["max_tokens", "model_context_window_exceeded", "schema_enforcement_failed"])
def test_a_tool_call_from_a_cut_off_answer_never_runs(proj, stop):
    sdk = Sdk(message(USE, stop), message([{"type": "text", "text": "done"}]))
    Agent(AnthropicClient(sdk_client=sdk), Toolbox(proj), mode="auto").run("x")
    assert not (proj / "x.txt").exists() and len(sdk.requests) == 2


def test_claude_errors_are_told_apart_and_leak_nothing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-000")

    class APIStatusError(Exception):
        status_code, request_id = 429, "req_1"
        body = {"error": {"type": "rate_limit_error", "message": "slow down sk-ant-test-000"}}

    class APITimeoutError(Exception):
        pass

    class Weird(Exception):
        pass
    with pytest.raises(LLMError) as e:
        AnthropicClient(sdk_client=Sdk(APIStatusError("SECRET CODE sk-ant-test-000"))).chat(ASK, [])
    text = str(e.value)
    assert "429" in text and "rate_limit_error" in text and "slow down" in text and not isinstance(e.value, LLMTimeout)
    with pytest.raises(LLMTimeout):
        AnthropicClient(sdk_client=Sdk(APITimeoutError("SECRET CODE"))).chat(ASK, [])
    with pytest.raises(LLMError) as w:
        AnthropicClient(sdk_client=Sdk(Weird("SECRET CODE"))).chat(ASK, [])
    for exc in (e.value, w.value):
        assert "SECRET CODE" not in str(exc) and "sk-ant-test-000" not in str(exc) and exc.__cause__ is None


@pytest.mark.parametrize("answer", [False, True])
def test_the_real_sdk_stops_and_closes_its_connection(answer, monkeypatch):
    """Runs when the optional `anthropic` package is installed: a local server that never finishes its answer."""
    pytest.importorskip("anthropic")
    gone, asked = threading.Event(), threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            asked.set()
            if answer:      # headers and pings, then nothing useful; otherwise not even headers
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
            self.connection.settimeout(0.1)
            for _ in range(200):
                try:
                    if answer:
                        self.wfile.write(b'event: ping\ndata: {"type": "ping"}\n\n')
                    if self.connection.recv(1) == b"":
                        return gone.set()
                except TimeoutError:
                    pass
                except OSError:
                    return gone.set()

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
    c = AnthropicClient()       # OMNI's own way of building the SDK client
    c.cancel = threading.Event()
    threading.Thread(target=lambda: asked.wait(10) and (time.sleep(0.3), c.cancel.set()), daemon=True).start()
    started = time.perf_counter()
    with pytest.raises(LLMCancelled):
        c.chat(ASK, [])
    assert time.perf_counter() - started < 12 and gone.wait(5), "the server still sees an open connection"
    srv.shutdown()


# ---------------------------------------------------------------- 8: backups and the user's git
def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout


@pytest.fixture
def repo(proj):
    (proj / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(proj, "init", "-q")
    git(proj, "add", "-A")
    git(proj, "commit", "-qm", "i")
    return proj


def edit(box, old="x = 1", new="x = 2"):
    out = box.run("edit_file", {"path": "a.py", "old_text": old, "new_text": new})
    assert out.ok, out.output


def test_backups_stay_out_of_the_users_commits(repo):
    box = Toolbox(repo, "s1")
    edit(box)
    assert (repo / ".omni/backups/s1/a.py").read_text(encoding="utf-8") == "x = 1\n"
    assert git(repo, "status", "--porcelain").split() == ["M", "a.py"]
    git(repo, "add", "-A")
    assert git(repo, "diff", "--cached", "--name-only").split() == ["a.py"]
    assert box.undo_all() == ["a.py"] and (repo / "a.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (repo / ".omni/backups/s1/a.py").exists()        # undo keeps the backup, as before


def test_backups_made_by_older_versions_are_covered_and_kept(repo):
    old = repo / ".omni/backups/old/b.py"
    old.parent.mkdir(parents=True)
    old.write_text("old", encoding="utf-8")
    edit(Toolbox(repo, "s2"))
    assert old.read_text(encoding="utf-8") == "old"
    assert ".omni" not in git(repo, "status", "--porcelain", "--untracked-files=all")


def test_the_users_own_files_nearby_stay_visible(repo):
    for f in (".omni/notes.md", "backups/keep.txt", "src/.omni/x.txt", "omni/y.txt"):
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("mine", encoding="utf-8")
    edit(Toolbox(repo, "s3"))
    seen = git(repo, "status", "--porcelain", "--untracked-files=all")
    assert all(f in seen for f in (".omni/notes.md", "backups/keep.txt", "src/.omni/x.txt", "omni/y.txt"))


def test_a_users_own_ignore_file_there_is_not_replaced(repo):
    mine = repo / ".omni/backups/.gitignore"
    mine.parent.mkdir(parents=True)
    mine.write_text("# mine\n", encoding="utf-8")
    edit(Toolbox(repo, "s4"))
    assert mine.read_text(encoding="utf-8") == "# mine\n"


@pytest.mark.usefixtures("uncontained")
def test_merging_a_task_copy_brings_no_backups(repo):
    from agent import worktrees
    wt = worktrees.create(repo, "t1")
    edit(Toolbox(wt, "t1"))
    assert worktrees.status(wt, ["a.py"])["files"] == ["a.py"]
    assert worktrees.merge(wt, ["a.py"], worktrees.status(wt, ["a.py"])["review"]) == ["a.py"]
    assert git(repo, "ls-files").split() == ["a.py"] and not (repo / ".omni").exists()


# ---------------------------------------------------------------- 9: chat retries
@pytest.fixture
def chat():
    m = SessionManager(client_factory=Scripted, store=Store)
    svc = ChatService(m)
    cid = svc.create()["id"]
    return svc, cid, lambda: [(x["role"], x["content"]) for x in m.store.messages(cid)]


ON = Settings(model="m")


@pytest.mark.parametrize("failure", [LLMError("Ollama is not reachable"), LLMTimeout("too slow"), LLMCancelled("stopped"),
                                     RuntimeError("bug")])
def test_retrying_a_failed_message_keeps_one_copy(chat, failure):
    svc, cid, messages = chat
    Scripted.script = [failure, failure, ChatReply(content="hi there")]
    for _ in range(2):
        with pytest.raises(type(failure)):
            svc.send(cid, "hello", ON)
        assert messages() == [("user", "hello")]           # kept: nothing the user wrote is lost
    svc.send(cid, " hello ", ON)
    assert messages() == [("user", "hello"), ("assistant", "hi there")]
    assert [m["content"] for m in Scripted.sent[-1] if m["role"] == "user"] == ["hello"]


def test_asking_the_same_again_after_an_answer_is_a_new_message(chat):
    svc, cid, messages = chat
    for _ in range(2):
        svc.send(cid, "again", ON)
    assert [r for r, _ in messages()] == ["user", "assistant", "user", "assistant"]


def test_a_changed_message_after_a_failure_keeps_both_in_order(chat):
    svc, cid, messages = chat
    Scripted.script = [LLMError("down")]
    with pytest.raises(LLMError):
        svc.send(cid, "first", ON)
    svc.send(cid, "second", ON)
    assert [c for _, c in messages()] == ["first", "second", "done"]


def test_a_message_refused_because_the_model_is_busy_is_not_stored(chat):
    svc, cid, messages = chat
    svc.manager._lock.acquire()
    try:
        with pytest.raises(ChatBusy):
            svc.send(cid, "hello", ON)
    finally:
        svc.manager._lock.release()
    assert messages() == []
    svc.send(cid, "hello", ON)
    assert messages() == [("user", "hello"), ("assistant", "done")]


def test_a_restart_before_the_answer_loses_and_doubles_nothing(chat):
    svc, cid, _ = chat
    Scripted.script = [KeyboardInterrupt()]
    with pytest.raises(BaseException):
        svc.send(cid, "hello", ON)
    again = ChatService(SessionManager(client_factory=Scripted, store=Store))
    assert [x["content"] for x in again.store.messages(cid)] == ["hello"]
    again.send(cid, "hello", ON)
    assert [x["role"] for x in again.store.messages(cid)] == ["user", "assistant"]


def test_the_same_message_sent_twice_at_once_is_answered_once_or_in_turn(chat):
    svc, cid, messages = chat
    gate = threading.Event()
    Scripted.script = [lambda: gate.wait(5) and ChatReply(content="one")]
    out = []

    def send():
        try:
            out.append(svc.send(cid, "hello", ON)["reply"]["content"])
        except ChatBusy:
            out.append("busy")
    ts = [threading.Thread(target=send) for _ in range(2)]
    [t.start() for t in ts]
    time.sleep(1.6)
    gate.set()
    [t.join() for t in ts]
    assert sorted(out) == ["busy", "one"]
    assert messages() == [("user", "hello"), ("assistant", "one")]


def test_chats_with_old_duplicates_still_open_and_continue(chat):
    svc, cid, messages = chat
    for _ in range(3):
        svc.store.add_message(cid, "user", "hello")
    svc.send(cid, "hello", ON)
    assert messages() == [("user", "hello")] * 3 + [("assistant", "done")]     # old records are not rewritten


def test_a_cut_off_chat_answer_says_so(chat):
    svc, cid, messages = chat
    Scripted.script = [ChatReply(content="half", truncated=True)]
    svc.send(cid, "hello", ON)
    assert messages()[-1][1].startswith("half") and "cut off" in messages()[-1][1]
