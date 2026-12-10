"""Phase 5: rename/archive saved chats, shared diagnostics, and an honest context-use readout in the TUI."""
import asyncio

import pytest

from agent.service import SessionManager
from agent.store import Store
from agent.tui_app.service import CoreBackend


def backend(tmp_path):
    mgr = SessionManager(store=Store(tmp_path / "h.db"))
    return CoreBackend("m:1", str(tmp_path), manager=mgr), mgr.store


def test_rename_and_archive_a_saved_chat(tmp_path):
    b, st = backend(tmp_path)
    cid = st.create_conversation("old")
    b.open({"kind": "chat", "id": cid})
    b.rename("new title")
    assert st.conversation(cid)["title"] == "new title"
    b.archive()
    assert cid not in [i["id"] for i in b.sessions()]
    assert st.conversations(archived=True)[0]["id"] == cid


def test_tasks_cannot_be_renamed_or_archived(tmp_path):
    b, _ = backend(tmp_path)
    with pytest.raises(ValueError):
        b.rename("x")
    with pytest.raises(ValueError):
        b.archive()


def test_diagnostics_is_shared_and_has_no_secrets(tmp_path):
    b, _ = backend(tmp_path)
    d = b.diagnostics()
    names = {c["name"] for c in d["checks"]}
    assert {"history", "audit log", "model"} <= names
    assert "api_key" not in str(d).lower()


def test_context_readout_is_an_estimate_and_warns_before_trimming():
    pytest.importorskip("textual")
    from agent.tui_app.app import OmniApp
    from agent.tui_app.service import note

    async def go():
        app = OmniApp()
        async with app.run_test(size=(160, 24)):
            assert "n/a" in app._context_line()
            app.show_event(note("metrics", "", num_ctx=1000, context_tokens_est=300, tokens_per_s=20.0))
            assert "~300/1000 tok (est.)" in app._context_line() and "trimmed" not in app._context_line()
            app.show_event(note("metrics", "", num_ctx=1000, context_tokens_est=800, tokens_per_s=20.0))
            assert "trimmed" in app._context_line()
            app.slash("/rename")
            app.slash("/rename Plan")
            app.slash("/diag")
            app.slash("/registry")
            assert app.backend.renamed == "Plan"
            texts = [m.plain for m in app.query(".msg")]
            assert any("usage: /rename" in t for t in texts) and any("✓ model" in t for t in texts) and any("ollama (local): no route" in t for t in texts)
    asyncio.run(go())
