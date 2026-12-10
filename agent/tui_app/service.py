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
from .events import Adapter, Envelope

MODES = ("ask", "auto", "readonly")  # same names as agent/tui.py
FINISHED = ("done", "needs_review", "error", "max_steps", "stopped", "time_limit", "interrupted")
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

    def answer(self, approval_id: str, answer: str) -> None:
        self.answers.append((approval_id, answer))

    def stop(self) -> None:
        self.stopped = True

    def status_line(self) -> str:
        return f"{self.model} · {self.mode.upper()} · {'chat' if self.chat else 'task'} · {self.workspace}"


class CoreBackend:
    def __init__(self, model: str, workspace: str, mode: str = "ask", provider: str = "ollama", base_url: str = "",
                 num_ctx: int = 8192, max_steps: int = 25, manager=None) -> None:
        from agent.service import SessionManager
        from agent.store import Store
        self.model, self.workspace, self.mode = model, workspace, mode
        self.provider, self.base_url, self.num_ctx, self.max_steps = provider, base_url, num_ctx, max_steps
        self.manager = manager or SessionManager(store=Store)   # same history/audit database as the GUI
        self.chat, self.last_status, self.sid, self.conversation = False, "none yet", "", ""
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
        from agent.settings import Settings
        return Settings(model=self.model, workspace=self.workspace, mode=self.mode, num_ctx=self.num_ctx,
                        max_steps=self.max_steps, provider=self.provider, base_url=self.base_url)

    def run(self, text: str, emit: Emit) -> None:
        if self.chat:
            return self._chat(text, emit)
        try:
            s = self.manager.start(text, self.settings())
        except (ValueError, KeyError) as exc:
            emit(note("error", str(exc)))
            return
        self.sid, adapter = s.id, Adapter(s.id)
        while True:
            for env in adapter.feed(s.wait_events(adapter.last + 1, 0.5)):
                emit(env)
                if env.type == "task.state_changed":
                    self.last_status = s.status
                    return
            if s.status in FINISHED and len(s.events) <= adapter.last + 1:
                self.last_status = s.status   # finished without an end event (should not happen)
                return

    def _chat(self, text: str, emit: Emit) -> None:
        from agent.chat import ChatBusy, ChatService
        svc = ChatService(self.manager)
        try:
            if not self.conversation:
                self.conversation = svc.create("terminal chat")["id"]
            reply = svc.send(self.conversation, text, self.settings())["reply"]["content"]
        except (ChatBusy, RuntimeError, ValueError) as exc:
            emit(note("error", str(exc)))
            return
        except Exception as exc:  # provider down etc.
            emit(note("error", f"{type(exc).__name__}: {exc}"))
            return
        emit(note("assistant.final", reply))

    def answer(self, approval_id: str, answer: str) -> None:
        self.manager.answer(self.sid, answer, approval_id)   # core validates id, single use, exact action

    def stop(self) -> None:
        if self.sid:
            self.manager.stop(self.sid)

    def status_line(self) -> str:
        return (f"{self.provider}/{self.model} · {self.mode.upper()} · {'chat' if self.chat else 'task'} · "
                f"{self.workspace} · last: {self.last_status}")
