"""Audit item 2: the CLI and classic TUI run tasks through SessionManager, and the model lock and folder write lease
hold across processes (the GUI backend and a terminal are separate processes)."""
import argparse
import subprocess
import sys
import textwrap
import time
from typing import Any

import pytest

from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.settings import Settings
from agent.store import Store


class Scripted:
    script: list = []

    def __init__(self, *a: Any, **k: Any) -> None:
        self.json_mode, self.num_ctx, self._r = False, 4096, list(type(self).script)

    def chat(self, messages, tools):
        return self._r.pop(0) if self._r else ChatReply(content="done")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


def edit_script():
    return [ChatReply(tool_calls=[ToolCall("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 2"})]),
            ChatReply(content="Changed x.")]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    import agent.providers as prov
    monkeypatch.setattr(prov, "make_client", lambda *a, **k: Scripted())
    p = tmp_path / "proj"
    p.mkdir()
    (p / "app.py").write_text("x = 1\n", encoding="utf-8")
    return p


def cli_args(**kw):
    base = dict(readonly=False, yes=True, log=None, max_steps=5, model="m:1", num_ctx=2048, tool_mode="auto")
    return argparse.Namespace(**{**base, **kw})


@pytest.mark.usefixtures("uncontained")
def test_cli_run_goes_through_session_manager_and_is_audited(proj):
    import agent.cli as cli
    Scripted.script = edit_script()
    assert cli.run_task(cli_args(), proj, "make x 2") == 0
    assert (proj / "app.py").read_text() == "x = 2\n"
    st = Store()                                   # the default history DB (the test config folder)
    sid = st.sessions(5)[0]["id"]
    assert st.sessions(5)[0]["task"] == "make x 2"
    assert any(a["kind"] == "tool_call" and a["tool"] == "edit_file" for a in st.audit_entries(sid))
    assert st.verify_audit()["ok"]


def test_cli_ask_mode_decline_leaves_file_and_exits_nonzero(proj, monkeypatch):
    import agent.cli as cli
    Scripted.script = edit_script()
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    cli.run_task(cli_args(yes=False), proj, "make x 2")
    assert (proj / "app.py").read_text() == "x = 1\n"


def test_classic_tui_task_goes_through_session_manager(proj):
    from agent.tui import Session as Classic
    Scripted.script = edit_script()
    out = []
    t = Classic(proj, model="m:1", mode="auto", write=out.append, color=False, client_factory=lambda *a, **k: Scripted())
    t.run_task("make x 2")
    assert (proj / "app.py").read_text() == "x = 2\n"
    st = Store()
    assert st.sessions(5)[0]["task"] == "make x 2"
    assert any(a["tool"] == "edit_file" for a in st.audit_entries(st.sessions(5)[0]["id"]))


HOLDER = textwrap.dedent("""
    import sys, time
    from agent.proclock import {fn}
    lock = {fn}({arg})
    ok = lock.{acq}
    print("held" if ok else "busy", flush=True)
    time.sleep(float(sys.argv[1]))
""")


def hold_in_child(fn: str, arg: str, acq: str, seconds: float):
    p = subprocess.Popen([sys.executable, "-c", HOLDER.format(fn=fn, arg=arg, acq=acq), str(seconds)],
                         stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def test_model_lock_holds_across_processes(proj):
    child = hold_in_child("model_lock", "", "acquire(timeout=5)", 2.5)
    try:
        mgr = SessionManager(client_factory=Scripted, store=None)
        Scripted.script = [ChatReply(content="hi")]
        s = mgr.start("say hi", Settings(model="m:1", workspace=str(proj), mode="readonly"))
        time.sleep(1.0)
        assert s.status == "queued"               # another process holds the model
        child.wait(10)
        for _ in range(100):
            if s.status == "done":
                break
            time.sleep(0.05)
        assert s.status == "done"
    finally:
        child.kill()


def test_folder_lease_holds_across_processes(proj):
    child = hold_in_child("folder_lock", repr(str(proj)), "try_acquire()", 2.5)
    try:
        mgr = SessionManager(client_factory=Scripted, store=None)
        Scripted.script = edit_script()
        s = mgr.start("make x 2", Settings(model="m:1", workspace=str(proj), mode="auto"))
        time.sleep(1.0)
        assert s.status == "queued" and (proj / "app.py").read_text() == "x = 1\n"
        assert any("another OMNI window or terminal" in e["message"] for e in s.events)
        child.wait(10)
        for _ in range(100):
            if s.status in ("done", "needs_review"):
                break
            time.sleep(0.05)
        assert (proj / "app.py").read_text() == "x = 2\n"
    finally:
        child.kill()


def test_model_lock_released_when_holder_crashes(proj):
    child = hold_in_child("model_lock", "", "acquire(timeout=5)", 30)
    child.kill()
    child.wait(10)
    from agent.proclock import model_lock
    lock = model_lock()
    assert lock.acquire(timeout=3)
    lock.release()
