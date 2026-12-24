"""Backends for the Textual app. The app only calls these methods, so policy and execution never live in widgets.

- FakeBackend: deterministic, runs nothing (tests and the --fake preview).
- CoreBackend: tasks go through SessionManager (policy, approvals, audit journal, history, one-model lock, stop);
  chat goes through ChatService (no tools, ever).

`run(text, emit)` blocks and is called from a worker thread; it calls `emit(Envelope)` for every event.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from . import fake
from .events import TYPES, Adapter, Envelope  # noqa: F401

MODES = ("ask", "auto", "readonly")  # same names as agent/tui.py
from agent.store import TERMINAL as FINISHED, UNFINISHED   # the core's one state list (R1)
Emit = Callable[[Envelope], None]


def note(kind: str, message: str, **payload) -> Envelope:
    return Envelope("local", "local", -1, kind, time.time(), message, payload)


@dataclass
class FakeBackend:
    model: str = fake.MODELS[0]
    mode: str = "ask"
    chat: bool = False
    workspace: str = "~/project"
    last_status: str = "none yet"
    models: list[str] = field(default_factory=lambda: list(fake.MODELS))
    answers: list[tuple[str, str]] = field(default_factory=list)
    stopped: bool = False

    def run(self, text: str, emit: Emit) -> None:
        kind = "chat" if self.chat else "task"
        emit(note("assistant.final", f"(preview, fake {kind} backend: no model was called)"))
        self.last_status = "done (fake)"
        emit(note("task.state_changed", "done (fake)", status="done"))

    def sessions(self) -> list[dict]:
        return [{"kind": "task", "id": f"t{i}", "title": n, "status": st} for i, (_, n, st) in enumerate(fake.SESSIONS)]

    def open(self, item: dict) -> list[Envelope]:
        return [note("user.message", item["title"]), note("assistant.final", f"(fake history for {item['title']})")]

    def new(self) -> None:
        pass

    def answer(self, approval_id: str, answer: str) -> None:
        self.answers.append((approval_id, answer))

    def access(self) -> dict:
        from agent.access import rules
        return {"mode": self.mode, "rules": rules(self.mode)}

    def review(self) -> list[dict]:
        return [{"path": "src/parser.py", "diff": "--- a/src/parser.py\n+++ b/src/parser.py\n@@ -1 +1 @@\n-    return None\n+    return default\n"}]

    def undo(self) -> list[str]:
        return ["src/parser.py"]

    def rename(self, title: str) -> None:
        self.renamed = title

    isolated: bool = False
    workflow: str = ""

    def worktree(self, action: str = "status", review: str = ""):
        self.worktree_calls = getattr(self, "worktree_calls", []) + [action if not review else (action, review)]
        return {"commit": "0" * 40, "files": ["src/parser.py"], "diff": self.review()[0]["diff"], "repo": "~/project",
                "flagged": [], "review": "seen"} \
            if action == "status" else (["src/parser.py"] if action == "merge" else None)

    def archive(self) -> None:
        self.archived = True

    def diagnostics(self) -> dict:
        return {"checks": [{"name": "model", "status": "ok", "detail": self.model}], "system": {"os": "preview"}}

    def registry(self) -> list[dict]:
        return [{"name": "ollama", "kind": "local"}]

    def stop(self) -> None:
        self.stopped = True

    def status_line(self) -> str:
        return f"{self.model} · {self.mode.upper()} · {'chat' if self.chat else 'task'} · {self.workspace}"


class CoreBackend:
    def __init__(self, model: str, workspace: str, mode: str = "ask", provider: str = "ollama", base_url: str = "",
                 num_ctx: int = 8192, max_steps: int = 25, manager=None, tool_mode: str = "auto") -> None:
        from agent.service import SessionManager
        from agent.store import Store
        self.model, self.workspace, self.mode = model, workspace, mode
        self.provider, self.base_url, self.num_ctx, self.max_steps = provider, base_url, num_ctx, max_steps
        self.tool_mode, self.result = tool_mode, None
        self.manager = manager or SessionManager(store=Store)   # same history/audit database as the GUI
        self.chat, self.last_status, self.sid, self.conversation = False, "none yet", "", ""
        self.isolated = False   # the next task works in its own copy of the project (D-050)
        self.workflow = ""      # built-in workflow id for the next task (Phase 6b); "" = default flow
        self._models: list[str] | None = None

    @property
    def models(self) -> list[str]:
        if self._models is None:
            from agent.providers import list_provider_models
            try:
                self._models = list_provider_models(self.provider, self.base_url)
            except Exception:
                self._models = []
        return self._models or [self.model]

    def settings(self):
        from agent.settings import Settings, load
        return Settings(allow_remote=load().allow_remote, model=self.model, workspace=self.workspace, mode=self.mode, num_ctx=self.num_ctx,
                        max_steps=self.max_steps, provider=self.provider, base_url=self.base_url,
                        tool_mode=self.tool_mode)

    def run(self, text: str, emit: Emit) -> None:
        if self.chat:
            return self._chat(text, emit)
        try:
            s = self.manager.start(text, self.settings(), isolated=self.isolated and self.mode != "readonly",
                                   workflow=self.workflow)
        except (ValueError, KeyError, RuntimeError, OSError) as exc:
            emit(note("error", str(exc)))
            return
        self.sid, adapter = s.id, Adapter(s.id)
        while True:
            for env in adapter.feed(s.wait_events(adapter.last + 1, 0.5)):
                emit(env)
                if env.type == "task.state_changed":
                    self.last_status, self.result = s.status, s.result
                    return
            if s.status in FINISHED and len(s.events) <= adapter.last + 1:
                self.last_status, self.result = s.status, s.result   # finished without an end event (should not happen)
                return

    def _chat(self, text: str, emit: Emit) -> None:
        from agent.chat import ChatBusy, ChatService
        svc = ChatService(self.manager)
        try:
            if not self.conversation:
                self.conversation = svc.create("")["id"]
            reply = svc.send(self.conversation, text, self.settings())["reply"]["content"]
        except (ChatBusy, RuntimeError, ValueError) as exc:
            emit(note("error", str(exc)))
            return
        except Exception as exc:  # provider down etc.
            emit(note("error", f"{type(exc).__name__}: {exc}"))
            return
        emit(note("assistant.final", reply))

    def sessions(self, limit: int = 50) -> list[dict]:
        """Past and current tasks and saved chats, newest first (same history database as the GUI)."""
        items = [{"kind": "task", "id": r["id"], "status": r["status"], "created": r["created"], "kept_copy": r.get("kept_copy", False),
                  "title": ("[copy kept] " if r.get("kept_copy") else "") + (r.get("title") or r["task"])}   # first: lists cut titles at 40
                 for r in self.manager.listing(limit)]
        st = self.manager.store
        if st is not None:
            items += [{"kind": "chat", "id": c["id"], "title": c["title"] or "untitled chat", "status": "chat",
                       "created": c["updated"] or c["created"] or 0} for c in st.conversations(limit=limit)]
        items.sort(key=lambda x: x["created"] or 0, reverse=True)
        return [i for n, i in enumerate(items) if n < limit or i.get("kept_copy")]   # work to merge is never left out

    def open(self, item: dict) -> list[Envelope]:
        """Switch to a past session and return its transcript. Chats continue; tasks are shown read-only."""
        if item["kind"] == "chat":
            self.chat, self.conversation = True, item["id"]
            return [note("user.message" if m["role"] == "user" else "assistant.final", m["content"])
                    for m in self.manager.store.messages(item["id"]) if m["role"] in ("user", "assistant")]
        s = self.manager.get(item["id"])
        self.chat, self.sid = False, item["id"]
        return [note("user.message", s.task)] + Adapter(s.id).feed(s.events)

    def new(self) -> None:
        self.conversation, self.sid = "", ""

    def answer(self, approval_id: str, answer: str) -> None:
        self.manager.answer(self.sid, answer, approval_id)   # core validates id, single use, exact action

    def access(self) -> dict:
        """What a task can do: the running task's own access (updated by Always); otherwise the next task's."""
        if self.sid and self.manager.get(self.sid).status in UNFINISHED:
            a = self.manager.get(self.sid).access
            if a:
                return a
        from agent.access import access_summary
        return access_summary(self.settings(), self.workspace)

    def review(self) -> list[dict]:
        return self.manager.review(self.sid) if self.sid else []

    def undo(self) -> list[str]:
        return self.manager.undo(self.sid)

    def worktree(self, action: str = "status", review: str = ""):
        if not self.sid:
            raise ValueError("no task yet")
        if action == "merge":
            return self.manager.worktree_merge(self.sid, review)
        return (self.manager.worktree_status if action == "status" else self.manager.worktree_discard)(self.sid)

    def rename(self, title: str) -> None:
        kind, item = self._open_item()
        if kind == "chat":
            self.manager.store.rename_conversation(item, title[:200])
        else:
            self.manager.rename_task(item, title)

    def _open_item(self) -> tuple[str, str]:
        """The chat or task that is open now, for archive and delete."""
        if self.chat and self.conversation:
            return "chat", self.conversation
        if not self.chat and self.sid:
            return "task", self.sid
        raise ValueError("open a chat or a task first (Ctrl+S)")

    def archive(self) -> None:
        """Hide the open chat or finished task from the list (same as the GUI's ×)."""
        kind, item = self._open_item()
        if kind == "chat":
            self.manager.store.archive_conversation(item)
        else:
            self.manager.archive_task(item)
        self.new()

    def archived(self, limit: int = 100) -> list[dict]:
        st = self.manager.store
        if st is None:
            return []
        items = [{"kind": "task", "id": r["id"], "title": r.get("title") or r["task"], "status": r["status"], "created": r["created"]}
                 for r in self.manager.listing(limit, archived=True)]
        items += [{"kind": "chat", "id": c["id"], "title": c["title"] or "untitled chat", "status": "chat",
                   "created": c["updated"] or c["created"] or 0} for c in st.conversations(archived=True, limit=limit)]
        return sorted(items, key=lambda x: x["created"] or 0, reverse=True)

    def restore(self, prefix: str) -> dict:
        """Bring an archived chat or task back to the list, by id or a unique start of it."""
        found = [i for i in self.archived() if prefix and i["id"].startswith(prefix.strip())]
        if len(found) != 1:
            raise ValueError("no archived item has that id" if not found else "that id matches several; type more of it")
        item = found[0]
        if item["kind"] == "chat":
            self.manager.store.archive_conversation(item["id"], False)
        else:
            self.manager.archive_task(item["id"], False)
        return item

    def delete(self) -> None:
        """Delete the open chat or finished task from history. Project files and the audit log are untouched."""
        kind, item = self._open_item()
        if kind == "chat":
            self.manager.store.delete_conversation(item)
            self.manager.store.audit("", "history_delete", "chat", "allow", {"conversation": item})
        else:
            self.manager.delete_task(item)
        self.new()

    def diagnostics(self) -> dict:
        from agent.diagnostics import report
        return report(self.manager, active_model=self.model)

    def registry(self) -> list[dict]:
        from dataclasses import asdict
        from agent import registry
        return [asdict(e) for e in registry.load().values()]

    def stop(self) -> None:
        if self.sid:
            self.manager.stop(self.sid)

    def status_line(self) -> str:
        return (f"{self.provider}/{self.model} · {self.mode.upper()} · {'chat' if self.chat else 'task'} · "
                f"{self.workspace} · last: {self.last_status}")
