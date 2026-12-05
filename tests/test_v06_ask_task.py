"""OMNI-CHAT-006: ask about a finished task in chat, with no execution rights."""
from pathlib import Path

import pytest

from agent import settings as settings_store
from agent.chat import ChatService, TASK_CONTEXT_ROLE
from agent.llm import ChatReply
from agent.service import SessionManager
from agent.store import Store
from tests.conftest import AUTH


class Recorder:
    seen: list = []

    def __init__(self, **_):
        self.json_mode, self.num_ctx = False, 4096

    def chat(self, messages, tools):
        Recorder.seen.append((messages, tools))
        return ChatReply(content="It fixed calc.py.")


def _manager(tmp_path: Path) -> SessionManager:
    m = SessionManager(client_factory=Recorder, store=Store(tmp_path / "h.db"))
    s = m.get  # noqa: F841
    return m


def _finished(m: SessionManager, tmp_path: Path) -> str:
    m.store.save_session({"id": "t1", "task": "fix the add bug", "model": "m", "workspace": str(tmp_path),
                          "status": "done", "created": 1.0, "conversation_id": "",
                          "result": {"status": "done", "summary": "Fixed add() in calc.py",
                                     "changed_files": ["calc.py"]}}, [])
    return "t1"


def test_ask_about_task_opens_a_chat_with_the_task_as_context(tmp_path: Path) -> None:
    m = _manager(tmp_path)
    chat = ChatService(m)
    conv = chat.ask_about_task(_finished(m, tmp_path))
    msgs = m.store.messages(conv["id"])
    assert msgs[0]["role"] == TASK_CONTEXT_ROLE
    assert "Fixed add() in calc.py" in msgs[0]["content"] and "calc.py" in msgs[0]["content"]
    assert conv["title"].startswith("About: fix the add bug")

    Recorder.seen.clear()
    out = chat.send(conv["id"], "what changed?", settings_store.Settings(model="m", workspace=str(tmp_path)))
    messages, tools = Recorder.seen[-1]
    assert tools == []                                   # still no tools
    assert messages[0]["role"] == "system" and "Fixed add() in calc.py" in messages[0]["content"]
    assert all(msg["role"] in ("system", "user", "assistant") for msg in messages)
    assert out["reply"]["content"] == "It fixed calc.py."


def test_ask_about_running_or_unknown_task_is_refused(tmp_path: Path) -> None:
    m = _manager(tmp_path)
    chat = ChatService(m)
    with pytest.raises(KeyError):
        chat.ask_about_task("nope")
    m.store.save_session({"id": "r1", "task": "x", "model": "m", "workspace": "", "status": "running",
                          "created": 1.0, "conversation_id": "", "result": None}, [])
    with pytest.raises(ValueError):
        chat.ask_about_task("r1")


def test_task_context_is_not_used_as_a_task_draft(tmp_path: Path) -> None:
    m = _manager(tmp_path)
    chat = ChatService(m)
    conv = chat.ask_about_task(_finished(m, tmp_path))
    with pytest.raises(ValueError):           # no user request yet: the context alone is not a task
        chat.draft_task(conv["id"], settings_store.Settings(model="m", workspace=str(tmp_path)))


# ------------------------------------------------------------------ diagnostics screen (v0.6)
def test_diagnostics_reports_checks_without_secrets(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from agent import api as api_mod
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret-value")
    monkeypatch.setattr(api_mod, "manager", SessionManager(client_factory=Recorder, store=Store))
    app = FastAPI()
    app.include_router(api_mod.router)
    c = TestClient(app, base_url="http://127.0.0.1", headers=AUTH)
    r = c.get("/api/agent/diagnostics")
    assert r.status_code == 200
    d = r.json()
    names = {chk["name"] for chk in d["checks"]}
    assert {"history", "audit log", "model source", "project folder"} <= names
    assert all(chk["status"] in ("ok", "warn", "error") for chk in d["checks"])
    assert d["system"]["os"] and d["system"]["python"]
    assert "sk-test-secret-value" not in r.text


# ------------------------------------------------------------------ first-run wizard (OMNI-DESK-010)
def _api_client(tmp_path: Path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from agent import api as api_mod
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(api_mod, "manager", SessionManager(client_factory=Recorder, store=Store))
    app = FastAPI()
    app.include_router(api_mod.router)
    return TestClient(app, base_url="http://127.0.0.1", headers=AUTH)


def test_setup_is_needed_on_a_fresh_install_and_reports_hardware(tmp_path: Path, monkeypatch) -> None:
    c = _api_client(tmp_path, monkeypatch)
    d = c.get("/api/agent/setup").json()
    assert d["needed"] is True
    assert d["hardware"]["os"] and "ram" in d["hardware"] and "gpu" in d["hardware"]
    assert d["recommendation"]                       # plain advice, not a hard-coded model name
    assert d["settings"]["allow_remote"] is False    # remote stays off by default


def test_finishing_or_skipping_setup_is_remembered(tmp_path: Path, monkeypatch) -> None:
    c = _api_client(tmp_path, monkeypatch)
    s = c.get("/api/agent/settings").json()
    assert c.put("/api/agent/settings", json={**s, "setup_done": True}).status_code == 200
    assert c.get("/api/agent/setup").json()["needed"] is False


def test_existing_configured_users_do_not_see_the_wizard(tmp_path: Path, monkeypatch) -> None:
    c = _api_client(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    c.put("/api/agent/settings", json={"model": "m:1", "workspace": str(proj)})   # an older client: no setup_done
    assert c.get("/api/agent/setup").json()["needed"] is False
