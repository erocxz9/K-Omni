"""The audit of 2026-12-24, findings 1, 3, 4 and 6 (2: test_context_size.py, 5: test_qt_app.py)."""
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agent.llm import LLMTimeout
from agent.providers import PRESETS, OpenAICompatClient
from agent.tui_app.service import CoreBackend
from tests.test_task_copies import merge, repo, run  # noqa: F401  (repo is a fixture)


# ---------------------------------------------------------------- 1: old tasks
def _newer_tasks(m, n, **also):
    for i in range(n):
        m.store.save_session({"id": f"new{i}", "task": f"newer {i}", "model": "m", "workspace": "", "status": "done",
                              "created": time.time() + 10 + i, **also})


def _ids(rows):
    return [r["id"] for r in rows]


def test_unmerged_work_stays_in_the_list_however_old_it_is(tmp_path, repo):  # noqa: F811
    m, s = run(tmp_path, repo)
    m.sessions.clear()   # as after a restart
    _newer_tasks(m, 120)
    rows = m.listing()
    assert rows[-1]["id"] == s.id and rows[-1]["kept_copy"] and len(rows) == 101
    assert s.id not in _ids(m.listing(archived=True))
    shown = CoreBackend("m", str(repo), manager=m).sessions()   # the terminal app shows 50
    assert shown[-1]["id"] == s.id and shown[-1]["title"].startswith("[copy kept]") and len(shown) == 51
    m.archive_task(s.id)
    assert s.id not in _ids(m.listing()) and _ids(m.listing(archived=True)) == [s.id]
    m.archive_task(s.id, archived=False)
    merge(m, s)
    assert s.id not in _ids(m.listing())   # nothing left to merge: an old task like any other


def test_a_search_finds_a_task_that_is_too_old_for_the_list(tmp_path, repo):  # noqa: F811
    m, _ = run(tmp_path, repo)
    m.store.save_session({"id": "old", "task": "write 100% of parse_x", "model": "m", "workspace": "", "status": "done", "created": 1.0})
    m.store.save_session({"id": "named", "task": "something", "title": "The Parser", "model": "m", "workspace": "", "status": "done", "created": 2.0})
    _newer_tasks(m, 120)
    assert not {"old", "named"} & set(_ids(m.listing()))
    assert "old" in _ids(m.listing(q="100% OF parse_x")) and "named" in _ids(m.listing(q="parser"))
    assert "old" not in _ids(m.listing(q="parse%x"))   # the characters themselves, not wildcards
    assert "new119" in _ids(m.listing(q="parser"))     # added to the usual list: the window watches the running tasks in it
    assert "old" not in _ids(m.listing(q="parse_x", archived=True))


# ---------------------------------------------------------------- 3 and 6: OpenAI-compatible servers
@pytest.fixture
def server():
    seen, slow = [], threading.Event()

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if slow.is_set():
                time.sleep(1.5)
            out = json.dumps({"choices": [{"message": {"content": "hi"}}]}).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            except OSError:
                pass   # the client has given up

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1", seen, slow
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("stoppable", [True, False])
def test_a_slow_answer_is_a_timeout_the_task_may_try_again(server, stoppable):
    url, _, slow = server
    slow.set()
    c = OpenAICompatClient("m", url, timeout=0.4)
    if stoppable:
        c.cancel = threading.Event()
    with pytest.raises(LLMTimeout, match="did not answer within"):
        c.chat([{"role": "user", "content": "hi"}], [])


def test_an_empty_tool_list_is_left_out(server):
    url, seen, _ = server
    c = OpenAICompatClient("m", url)
    tool = {"type": "function", "function": {"name": "f", "parameters": {}}}
    c.chat([{"role": "user", "content": "hi"}], [])
    c.chat([{"role": "user", "content": "hi"}], [tool])
    assert "tools" not in seen[0] and seen[1]["tools"] == [tool]


OPENAI = PRESETS["openai"].base_url


@pytest.mark.parametrize("url, name", [(OPENAI, "max_completion_tokens"), (OPENAI.replace("api.", "API.") + "/", "max_completion_tokens"),
                                       (PRESETS["mistral"].base_url, "max_tokens"), (PRESETS["lmstudio"].base_url, "max_tokens"),
                                       (OPENAI.replace(".com", ".com.example.org"), "max_tokens")])
def test_openai_itself_gets_the_new_name_of_the_answer_limit(monkeypatch, url, name):
    sent = {}
    c = OpenAICompatClient("m", url, max_tokens=77)
    monkeypatch.setattr(c, "_post", lambda path, payload: sent.update(payload) or {"choices": [{"message": {"content": "hi"}}]})
    c.chat([{"role": "user", "content": "hi"}], [])
    assert {k: v for k, v in sent.items() if k.startswith("max_")} == {name: 77}


# ---------------------------------------------------------------- 4: the audit log and the change
def _log_fails(m, monkeypatch, *decisions):
    real = m.store.audit

    def audit(sid, kind, tool="", decision="", detail=None):
        if kind.startswith("worktree_") and decision in decisions:
            raise sqlite3.OperationalError("database is locked")
        return real(sid, kind, tool, decision, detail)
    monkeypatch.setattr(m.store, "audit", audit)


def _entries(m, s, kind):
    return [e["decision"] for e in reversed(m.store.audit_entries(s.id)) if e["kind"] == kind]


def test_nothing_changes_if_the_request_cannot_be_logged(tmp_path, repo, monkeypatch):  # noqa: F811
    m, s = run(tmp_path, repo)
    with monkeypatch.context() as mp:
        _log_fails(m, mp, "requested")
        for act in (lambda: merge(m, s), lambda: m.worktree_discard(s.id)):
            with pytest.raises(ValueError, match="nothing was changed"):
                act()
        assert (repo / "a.py").read_bytes() == b"x = 1\n" and Path(s.workspace).exists()
    merge(m, s)
    with monkeypatch.context() as mp:
        _log_fails(m, mp, "requested")
        with pytest.raises(ValueError, match="nothing was changed"):
            m.undo(s.id)
        assert (repo / "a.py").read_bytes() == b"x = 2\n"
    assert m.undo(s.id) == ["a.py"]


def test_a_change_that_was_made_is_never_reported_as_failed(tmp_path, repo, monkeypatch):  # noqa: F811
    m, s = run(tmp_path, repo)
    _log_fails(m, monkeypatch, "allow")
    assert merge(m, s) == ["a.py"] and (repo / "a.py").read_bytes() == b"x = 2\n"
    assert m.undo(s.id) == ["a.py"] and (repo / "a.py").read_bytes() == b"x = 1\n"
    assert _entries(m, s, "worktree_merge") == _entries(m, s, "worktree_undo") == ["requested"]
    assert sum("audit log" in e["message"] for e in s.events if e["kind"] == "warn") == 2


def test_the_log_names_the_request_and_its_result(tmp_path, repo):  # noqa: F811
    m, s = run(tmp_path, repo)
    with pytest.raises(ValueError, match="reviewed"):
        m.worktree_merge(s.id, "not what was shown")
    merge(m, s)
    m.undo(s.id)
    assert _entries(m, s, "worktree_merge") == ["requested", "error", "requested", "allow"]
    assert _entries(m, s, "worktree_undo") == ["requested", "allow"] and m.store.verify_audit()["ok"]


def test_a_refusal_keeps_its_reason_when_the_log_fails_too(tmp_path, repo, monkeypatch):  # noqa: F811
    m, s = run(tmp_path, repo)
    _log_fails(m, monkeypatch, "error")
    with pytest.raises(ValueError, match="reviewed"):
        m.worktree_merge(s.id, "not what was shown")
