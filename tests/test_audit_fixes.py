"""Audit 2026-12-05 findings 1 and 2: the operation journal cannot be skipped in the real app, and Undo never
overwrites changes made after the task."""
import time
from pathlib import Path

from agent import settings as settings_store
from agent.llm import ChatReply, ToolCall
from agent.service import SessionManager
from agent.store import UNFINISHED, Store
from agent.tools import Toolbox


class Edit:
    def __init__(self, **_):
        self.json_mode, self.num_ctx, self.n = False, 4096, 0

    def chat(self, messages, tools):
        self.n += 1
        if self.n == 1:
            return ChatReply(tool_calls=[ToolCall("edit_file", {"path": "a.txt", "old_text": "x = 1", "new_text": "x = 2"})])
        return ChatReply(content="done")

    def assistant_message(self, r):
        return {"role": "assistant", "content": r.content}

    def tool_result_message(self, n, o):
        return {"role": "tool", "content": o}


def _run(m: SessionManager, folder: Path):
    s = m.start("edit a.txt", settings_store.Settings(model="m", workspace=str(folder), mode="auto"))
    deadline = time.monotonic() + 30  # the slow Windows CI runner needed more than the old 4 s
    while m.get(s.id).status in UNFINISHED and time.monotonic() < deadline:
        time.sleep(0.02)
    return m.get(s.id)


# ------------------------------------------------------------------ finding 1
def test_action_is_not_run_when_its_journal_record_cannot_be_saved(tmp_path: Path) -> None:
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "a.txt").write_text("x = 1\n", encoding="utf-8")
    store = Store(tmp_path / "h.db")
    real = store.add_event

    def add_event(sid, e):
        if e["kind"] == "op_started":
            raise OSError("database is locked")
        real(sid, e)
    store.add_event = add_event
    _run(SessionManager(client_factory=Edit, store=store), folder)
    assert (folder / "a.txt").read_text(encoding="utf-8") == "x = 1\n"


# ------------------------------------------------------------------ finding 2
def test_undo_keeps_changes_made_after_the_task(tmp_path: Path) -> None:
    box = Toolbox(tmp_path)
    (tmp_path / "a.txt").write_text("orig\n", encoding="utf-8")
    box.run("write_file", {"path": "a.txt", "content": "task\n"})
    box.run("write_file", {"path": "b.txt", "content": "task\n"})
    (tmp_path / "a.txt").write_text("user edit\n", encoding="utf-8")   # someone edits a.txt afterwards
    restored = box.undo_all()
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "user edit\n"   # kept
    assert not (tmp_path / "b.txt").exists()                                    # untouched by others: undone
    assert restored == ["b.txt"] and box.undo_skipped == ["a.txt"]


def test_undo_through_the_service_reports_skipped_files(tmp_path: Path) -> None:
    folder = tmp_path / "p"
    folder.mkdir()
    (folder / "a.txt").write_text("x = 1\n", encoding="utf-8")
    m = SessionManager(client_factory=Edit, store=Store(tmp_path / "h.db"))
    s = _run(m, folder)
    (folder / "a.txt").write_text("x = 3  # later\n", encoding="utf-8")
    assert m.undo(s.id) == []
    assert (folder / "a.txt").read_text(encoding="utf-8") == "x = 3  # later\n"
    assert any("changed after the task" in e["message"] for e in m.get(s.id).events)
