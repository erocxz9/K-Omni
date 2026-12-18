"""Terminal app: archive, restore and delete for chats and tasks, the same as the GUI (owner request 2026-12-18)."""
import time

import pytest

from agent.llm import ChatReply
from tests.test_tui_core import Scripted, core, edit_script, run_answering  # noqa: F401  (core is a fixture)


def _settled(backend):
    from agent.proclock import task_is_live
    end = time.time() + 10
    while task_is_live(backend.sid) and time.time() < end:   # the task's thread writes its last events after "done"
        time.sleep(0.02)


def _task(backend):
    Scripted.script = edit_script()
    run_answering(backend, "yes")
    _settled(backend)
    return backend.sid


def _chat(backend):
    backend.chat = True
    Scripted.script = [ChatReply(content="hi")]
    backend.run("hello", lambda e: None)
    return backend.conversation


def _ids(items):
    return {(i["kind"], i["id"]) for i in items}


def test_archive_restore_and_delete_a_task(core):
    backend, _, store = core
    sid = _task(backend)
    backend.archive()
    assert ("task", sid) not in _ids(backend.sessions()) and ("task", sid) in _ids(backend.archived())
    backend.restore(sid[:6])   # an id prefix is enough
    assert ("task", sid) in _ids(backend.sessions()) and not backend.archived()
    backend.open({"kind": "task", "id": sid})
    backend.delete()
    assert ("task", sid) not in _ids(backend.sessions()) and store.session(sid) is None
    assert store.verify_audit()["ok"]


def test_archive_restore_and_delete_a_chat(core):
    backend, _, store = core
    cid = _chat(backend)
    backend.archive()
    assert ("chat", cid) in _ids(backend.archived())
    backend.restore(cid)
    backend.open({"kind": "chat", "id": cid})
    backend.delete()
    assert store.conversation(cid) is None and ("chat", cid) not in _ids(backend.sessions())


def test_nothing_open_or_unknown_id_is_refused(core):
    backend, _, _ = core
    with pytest.raises(ValueError):
        backend.delete()
    with pytest.raises(ValueError):
        backend.restore("nope")


def test_app_delete_asks_first(core):
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import OmniApp
    from agent.tui_app.review import ConfirmScreen
    backend, _, store = core
    cid = _chat(backend)

    async def go():
        app = OmniApp(backend, demo=False)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.1)
            app.open_session({"kind": "chat", "id": cid})   # as when chosen from the sessions list
            await pilot.pause(0.1)
            app.slash("/delete")
            await pilot.pause(0.1)
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("escape")          # cancelled: nothing deleted
            await pilot.pause(0.1)
            assert store.conversation(cid) is not None
            app.slash("/delete")
            await pilot.pause(0.1)
            await pilot.click("#yes")
            await pilot.pause(0.2)
    asyncio.run(go())
    assert store.conversation(cid) is None
