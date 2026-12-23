"""v0.5c execution reliability: migration recovery (P-5), audit hash chain (P-2), approval binding (P-1),
operation journal (P-3), cancelling a model call in flight (P-4)."""
import sqlite3
import time
from pathlib import Path

import pytest

from agent import store as store_mod
from agent.store import MigrationError, Store, find_backups, restore_backup

V2_ROWS = ("INSERT INTO sessions (id, task, model, workspace, status, result_json, created, finished) "
           "VALUES ('k1','keep me','m','w','done','{}',1.0,2.0)")


def make_db(path: Path) -> Path:
    s = Store(path)
    s._exec(V2_ROWS)
    s.audit("k1", "tool_call", "read_file", "requested", {"path": "a.py"})
    s.close()
    return path


def rows(path: Path) -> list:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT id, task, status FROM sessions ORDER BY id").fetchall()
    finally:
        db.close()


# ------------------------------------------------------------------ Task 1: migration recovery (P-5)
def test_callable_migration_runs_in_order(tmp_path: Path, monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, lambda db: seen.append(
        db.execute("PRAGMA user_version").fetchone()[0]))])
    s = Store(tmp_path / "o.db")
    assert seen == [store_mod.LATEST] and s.schema_version() == store_mod.LATEST + 1


def test_failed_migration_can_be_restored_from_backup(tmp_path: Path, monkeypatch) -> None:
    path = make_db(tmp_path / "o.db")
    before = rows(path)
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, "CREATE TABLE sessions (x);")])
    with pytest.raises(MigrationError):
        Store(path)
    backups = find_backups(path)
    assert backups, "a backup is written before migrating"
    restore_backup(path, backups[0])
    assert rows(path) == before
    assert list(tmp_path.glob("o.db.before-restore-*")), "the replaced file is kept"


def test_restore_rejects_corrupt_backup(tmp_path: Path) -> None:
    path = make_db(tmp_path / "o.db")
    bad = tmp_path / "o.db.bak-v1-1"
    bad.write_bytes(b"not a database")
    with pytest.raises(ValueError, match="not a valid"):
        restore_backup(path, bad)
    assert rows(path)[0][0] == "k1"


def test_api_reports_history_error_and_restores(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    path = make_db(store_mod.default_path())
    good = rows(path)
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, "CREATE TABLE sessions (x);")])
    monkeypatch.setattr(api, "manager", SessionManager(store=Store))
    app = FastAPI()
    app.include_router(api.router)
    c = TestClient(app, base_url="http://127.0.0.1", headers=AUTH)
    h = c.get("/api/agent/health").json()["history"]
    assert h["ok"] is False and "migration" in h["error"] and h["backup"]
    r = c.post("/api/agent/recovery/restore-backup")
    assert r.status_code == 200 and "Restart" in r.json()["previous_file_kept_as"]
    assert "restart" in c.get("/api/agent/health").json()["history"]["error"]
    assert rows(path) == good
    assert c.post("/api/agent/recovery/restore-backup").status_code == 409   # nothing left to restore


def test_restore_endpoint_refuses_without_error(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(api, "manager", SessionManager(store=Store))
    app = FastAPI()
    app.include_router(api.router)
    c = TestClient(app, base_url="http://127.0.0.1", headers=AUTH)
    assert c.post("/api/agent/recovery/restore-backup").status_code == 409


# ------------------------------------------------------------------ Task 2: audit hash chain (P-2)
def _audit_store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "a.db")
    for i in range(4):
        s.audit("s1", "tool_call", "edit_file", "requested", {"path": f"f{i}.py"})
    return s


def _raw_edit(s: Store, sql: str) -> None:
    s._db.execute("DROP TRIGGER audit_no_update")
    s._db.execute("DROP TRIGGER audit_no_delete")
    s._db.execute(sql)
    s._db.commit()


def test_clean_audit_chain_verifies(tmp_path: Path) -> None:
    v = _audit_store(tmp_path).verify_audit()
    assert v["ok"] is True and v["rows"] == 4 and v["first_bad_id"] is None and len(v["head"]) == 64


def test_edited_audit_row_is_detected(tmp_path: Path) -> None:
    s = _audit_store(tmp_path)
    _raw_edit(s, "UPDATE audit SET decision='allow' WHERE id=2")
    v = s.verify_audit()
    assert v["ok"] is False and v["first_bad_id"] == 2


def test_deleted_audit_row_is_detected(tmp_path: Path) -> None:
    s = _audit_store(tmp_path)
    _raw_edit(s, "DELETE FROM audit WHERE id=3")
    v = s.verify_audit()
    assert v["ok"] is False and v["first_bad_id"] == 4


def test_v2_audit_rows_migrate_as_legacy_with_valid_chain(tmp_path: Path) -> None:
    path = tmp_path / "v2.db"
    old = Store(path)
    old._db.execute("PRAGMA user_version = 2")
    old._db.execute("DROP TRIGGER IF EXISTS audit_no_update")
    old._db.execute("DROP TRIGGER IF EXISTS audit_no_delete")
    old._db.commit()
    old.close()
    # rebuild a genuine v2 audit table (no hash columns) with rows
    db = sqlite3.connect(path)
    db.execute("DROP TABLE audit")
    db.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, time REAL, session_id TEXT, kind TEXT, "
               "tool TEXT, decision TEXT, detail_json TEXT)")
    db.executemany("INSERT INTO audit (time, session_id, kind, tool, decision, detail_json) VALUES (?,?,?,?,?,?)",
                   [(1.0, "s", "tool_call", "read_file", "requested", "{}"), (2.0, "s", "denied", "run_command", "deny", "{}")])
    db.execute("PRAGMA user_version = 2")
    db.commit()
    db.close()
    s = Store(path)
    assert s.schema_version() >= 3
    legacy = [r["legacy"] for r in s._all("SELECT legacy FROM audit ORDER BY id")]
    assert legacy == [1, 1]
    s.audit("s", "tool_call", "edit_file", "requested", {})
    assert s.verify_audit()["ok"] is True
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        s._exec("UPDATE audit SET decision='x'")


def test_audit_verify_endpoint(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setattr(api, "manager", SessionManager(store=_audit_store(tmp_path)))
    app = FastAPI()
    app.include_router(api.router)
    r = TestClient(app, base_url="http://127.0.0.1", headers=AUTH).get("/api/agent/audit/verify").json()
    assert r["ok"] is True and r["rows"] == 4


# ------------------------------------------------------------------ Task 3: approval binding (P-1)
from agent.llm import ChatReply, ToolCall  # noqa: E402
from agent.loop import Agent  # noqa: E402
from agent.tools import Toolbox  # noqa: E402
from tests.test_agent_api import ScriptedLLM, env, wait_status  # noqa: E402,F401


def _pending(manager, sid):
    return [e for e in manager.get(sid).events if e["kind"] == "approval"][-1]


def test_approval_event_carries_id_and_action_hash(env) -> None:
    client, project, manager = env
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1",
                                                                       "new_text": "x = 2"})])]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "t"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    data = _pending(manager, sid)["data"]
    assert len(data["approval_id"]) == 32 and len(data["action_hash"]) == 64
    client.post(f"/api/agent/sessions/{sid}/stop")


@pytest.mark.usefixtures("uncontained")
def test_stale_or_missing_approval_id_is_rejected_and_action_not_run(env) -> None:
    client, project, manager = env
    ScriptedLLM.script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1",
                                                                       "new_text": "x = 2"})])]
    client.put("/api/agent/settings", json={"model": "m:1", "workspace": str(project), "mode": "ask"})
    sid = client.post("/api/agent/sessions", json={"task": "t"}).json()["id"]
    wait_status(manager, sid, {"waiting"})
    url = f"/api/agent/sessions/{sid}/approval"
    assert client.post(url, json={"answer": "yes"}).status_code == 409                       # no id
    assert client.post(url, json={"answer": "yes", "approval_id": "0" * 32}).status_code == 409  # stale id
    time.sleep(0.2)
    assert (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    good = _pending(manager, sid)["data"]["approval_id"]
    assert client.post(url, json={"answer": "yes", "approval_id": good}).status_code == 200
    wait_status(manager, sid, {"done", "waiting"})
    end = time.time() + 5
    edited = Path(manager.get(sid).workspace) / "app.py"   # its own copy (D-056)
    while time.time() < end and edited.read_text(encoding="utf-8") != "x = 2\n":
        time.sleep(0.05)
    assert edited.read_text(encoding="utf-8") == "x = 2\n" and (project / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    client.post(f"/api/agent/sessions/{sid}/stop")


def test_action_hash_depends_on_exact_args(tmp_path: Path) -> None:
    seen = []
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")

    class Two(ScriptedLLM):
        script = [ChatReply(tool_calls=[ToolCall("write_file", {"path": "a.py", "content": "one"})]),
                  ChatReply(tool_calls=[ToolCall("write_file", {"path": "a.py", "content": "two"})])]
    Agent(Two(), Toolbox(tmp_path), mode="ask", approver=lambda req: seen.append(req) or False).run("t")
    assert seen[0].action_hash != seen[1].action_hash and seen[0].approval_id != seen[1].approval_id


@pytest.mark.usefixtures("uncontained")
def test_changed_test_command_asks_again(tmp_path: Path) -> None:
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    a = ToolCall("run_command", {"command": "python -m pytest -q"})
    b = ToolCall("run_command", {"command": "python -m pytest -q test_ok.py"})

    class Runs(ScriptedLLM):
        script = [ChatReply(tool_calls=[a]), ChatReply(tool_calls=[a]), ChatReply(tool_calls=[b]),
                  ChatReply(content="done")]
    asked = []
    Agent(Runs(), Toolbox(tmp_path), mode="ask",
          approver=lambda req: asked.append(req.args["command"]) or True).run("t")
    assert asked == ["python -m pytest -q", "python -m pytest -q test_ok.py"]


# ------------------------------------------------------------------ Task 4: operation journal (P-3)
def test_side_effecting_tools_are_journaled(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")

    class Edit(ScriptedLLM):
        script = [ChatReply(tool_calls=[ToolCall("read_file", {"path": "a.py"})]),
                  ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})]),
                  ChatReply(tool_calls=[ToolCall("run_command", {"command": "curl http://x"})]),   # denied: never starts
                  ChatReply(content="done")]
    events = []
    Agent(Edit(), Toolbox(tmp_path), mode="auto", sink=events.append).run("t")
    ops = [(e.kind, e.data.get("tool"), e.data.get("op_id")) for e in events if e.kind.startswith("op_")]
    assert [k for k, _, _ in ops] == ["op_started", "op_finished"] and ops[0][1] == "edit_file"
    assert ops[0][2] == ops[1][2] and len(ops[0][2]) == 32


def test_crash_mid_operation_reports_outcome_unknown_and_never_reruns(tmp_path: Path) -> None:
    s = Store(tmp_path / "o.db")
    s.save_session({"id": "c1", "task": "t", "model": "m", "workspace": str(tmp_path), "status": "running"})
    s.add_event("c1", {"seq": 0, "kind": "op_started", "message": "edit_file a.py", "time": 1.0,
                       "data": {"op_id": "a" * 32, "tool": "edit_file", "target": "a.py"}})
    s.add_event("c1", {"seq": 1, "kind": "op_started", "message": "run_command pytest", "time": 2.0,
                       "data": {"op_id": "b" * 32, "tool": "run_command", "target": "pytest"}})
    s.add_event("c1", {"seq": 2, "kind": "op_finished", "message": "", "time": 3.0,
                       "data": {"op_id": "b" * 32, "ok": True}})
    assert s.interrupt_unfinished() == ["c1"]
    ev = s.events("c1")
    warns = [e["message"] for e in ev if e["kind"] == "warn"]
    assert len(warns) == 1 and "outcome unknown" in warns[0] and "a.py" in warns[0]
    end = [e for e in ev if e["kind"] == "end"][-1]
    assert end["data"]["uncertain_ops"] == [{"tool": "edit_file", "target": "a.py"}]
    assert s.session("c1")["result"]["uncertain_ops"] == [{"tool": "edit_file", "target": "a.py"}]


# ------------------------------------------------------------------ Task 5: cancel a model call in flight (P-4)
import http.server  # noqa: E402
import threading  # noqa: E402

from agent.llm import LLMCancelled, OllamaClient, post_json  # noqa: E402
from tests.conftest import AUTH


class _Slow(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        time.sleep(10)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


@pytest.fixture
def slow_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _cancel_after(event: threading.Event, seconds: float) -> None:
    threading.Timer(seconds, event.set).start()


def test_post_json_is_cancelled_quickly(slow_server) -> None:
    cancel = threading.Event()
    _cancel_after(cancel, 0.3)
    start = time.monotonic()
    with pytest.raises(LLMCancelled):
        post_json(slow_server + "/api/chat", {"x": 1}, timeout=30, cancel=cancel)
    assert time.monotonic() - start < 2


def test_ollama_chat_is_cancelled_quickly(slow_server) -> None:
    client = OllamaClient(model="m", base_url=slow_server)
    client.cancel = threading.Event()
    _cancel_after(client.cancel, 0.3)
    start = time.monotonic()
    with pytest.raises(LLMCancelled):
        client.chat([{"role": "user", "content": "x"}], [])
    assert time.monotonic() - start < 2


def test_post_json_without_cancel_returns_json(slow_server) -> None:
    class _Fast(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Fast)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert post_json(f"http://127.0.0.1:{srv.server_address[1]}/x", {"a": 1}, timeout=5,
                         cancel=threading.Event()) == {"a": 1}
    finally:
        srv.shutdown()


def test_stop_during_model_call_stops_session(tmp_path: Path) -> None:
    from agent import settings as settings_store
    from agent.service import SessionManager

    class Blocking(ScriptedLLM):
        def chat(self, messages, tools):
            if getattr(self, "cancel", None) and self.cancel.wait(10):
                raise LLMCancelled("cancelled")
            return ChatReply(content="too late")
    m = SessionManager(client_factory=Blocking)
    (tmp_path / "proj").mkdir()   # not tmp_path itself: the test config folder lives inside it (finding 4)
    s = m.start("t", settings_store.Settings(model="m", workspace=str(tmp_path / "proj"), mode="auto"))
    time.sleep(0.3)
    start = time.monotonic()
    m.stop(s.id)
    while time.monotonic() - start < 3 and m.get(s.id).status == "running":
        time.sleep(0.02)
    assert m.get(s.id).status == "stopped" and time.monotonic() - start < 2


# ------------------------------------------------------------------ final-review fixes
def test_restore_does_not_remigrate_the_restored_copy(tmp_path: Path, monkeypatch) -> None:
    """Restoring with the same (still failing) app version must leave the pre-upgrade copy untouched."""
    from agent.service import SessionManager
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    path = make_db(store_mod.default_path())
    probe = sqlite3.connect(path)
    version_before = probe.execute("PRAGMA user_version").fetchone()[0]
    probe.close()
    rows_before = rows(path)
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, "CREATE TABLE sessions (x);")])
    m = SessionManager(store=Store)
    assert m.history_status()["ok"] is False
    note = m.restore_history_backup()
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == version_before   # not re-migrated
    db.close()
    assert rows(path) == rows_before and "restart" in note.lower()


def test_unrecorded_operation_is_not_run(tmp_path: Path) -> None:
    """If the op_started record cannot be saved, the side effect must not happen (P-3)."""
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")

    class Edit(ScriptedLLM):
        script = [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})]),
                  ChatReply(content="done")]

    def sink(event):
        if event.kind == "op_started":
            raise OSError("disk full")
    Agent(Edit(), Toolbox(tmp_path), mode="auto", sink=sink).run("t")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 1\n"


def test_proxied_urls_keep_the_urllib_path(monkeypatch) -> None:
    """Requests that need a proxy go through urllib (which honours it), not the cancellable direct connection."""
    import urllib.request

    from agent import llm
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://proxy.corp:3128"})
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
    assert llm.direct_connection_ok("https://remote-provider.example/v1/chat/completions") is False
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    assert llm.direct_connection_ok("http://127.0.0.1:11434/api/chat") is True
