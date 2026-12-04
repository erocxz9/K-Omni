"""Runs agent sessions in background threads and exposes their events and approvals to the UI."""
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from agent.events import Event
from agent.languages import detect, output_language_guidance
from agent.loop import Agent, AgentResult, ApprovalRequest
from agent.settings import Settings, validate_workspace
from agent.tools import Toolbox

APPROVAL_TIMEOUT_S = 1800


@dataclass
class Session:
    id: str
    task: str
    model: str
    workspace: str
    status: str = "running"  # running | waiting | done | error | max_steps | stopped
    events: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    created: float = field(default_factory=time.time)
    _cond: threading.Condition = field(default_factory=threading.Condition, repr=False)
    _answers: "queue.Queue[str]" = field(default_factory=queue.Queue, repr=False)
    _stop: bool = False
    toolbox: Toolbox | None = field(default=None, repr=False)
    agent: Agent | None = field(default=None, repr=False)

    def push(self, kind: str, message: str = "", **data: Any) -> None:
        with self._cond:
            self.events.append({"seq": len(self.events), "kind": kind, "message": message,
                                "data": data, "time": time.time()})
            self._cond.notify_all()

    def wait_events(self, after: int, timeout: float) -> list[dict[str, Any]]:
        with self._cond:
            if len(self.events) <= after and self.status in ("running", "waiting"):
                self._cond.wait(timeout)
            return self.events[after:]

    def summary(self) -> dict[str, Any]:
        return {"id": self.id, "task": self.task, "model": self.model, "workspace": self.workspace,
                "status": self.status, "result": self.result, "created": self.created,
                "events": len(self.events)}


class SessionManager:
    def __init__(self, client_factory=None, store=None) -> None:
        self._store = store  # a Store, a zero-argument factory for one (opened on first use), or None (FR-11)
        self.sessions: dict[str, Session] = {}
        self.client_factory = client_factory  # None: build from the provider in settings (tests pass a fake)
        self._lock = threading.Lock()  # one model run at a time: protects an 8 GB machine

    def start(self, task: str, settings: Settings) -> Session:
        if not task.strip():
            raise ValueError("task is empty")
        if not settings.model and settings.provider != "anthropic":
            raise ValueError("choose a model first")
        if not settings.workspace:
            raise ValueError("choose a project folder first")
        root = validate_workspace(settings.workspace)
        s = Session(uuid.uuid4().hex[:12], task.strip(), settings.model, str(root))
        self.sessions[s.id] = s
        threading.Thread(target=self._run, args=(s, settings), daemon=True).start()
        return s

    def _approver(self, s: Session):
        def approve(req: ApprovalRequest) -> bool:
            s.status = "waiting"  # the agent loop has already emitted the "approval" event
            with s._cond:
                s._cond.notify_all()
            try:
                answer = s._answers.get(timeout=APPROVAL_TIMEOUT_S)
            except queue.Empty:
                answer = "no"
            s.status = "running"
            if answer == "always" and s.agent:
                s.agent.mode = "auto"
            s.push("approval_result", answer, approved=answer in ("yes", "always"))
            return answer in ("yes", "always") and not s._stop
        return approve

    def _sink(self, s: Session):
        def sink(event: Event) -> None:
            if s._stop and event.kind == "info":
                raise _Stopped()
            if event.kind == "approval":
                s.status = "waiting"  # before the UI can see the event and answer it
            s.push(event.kind, event.message, **event.data)
        return sink

    def _run(self, s: Session, settings: Settings) -> None:
        s.push("info", "waiting for the model to be free")
        with self._lock:
            try:
                client = self._client(settings)
                if getattr(client, "remote", False) or settings.provider != "ollama":
                    s.push("info", f"model: {settings.provider} / {settings.model}")
                s.toolbox = Toolbox(s.workspace, session_id=s.id)
                detected = detect(s.workspace)
                guidance = output_language_guidance(settings.output_language, detected)
                s.agent = Agent(client, s.toolbox, mode=settings.mode, approver=self._approver(s),
                                sink=self._sink(s), max_steps=settings.max_steps, system_extra=guidance,
                                verifier=project_verifier(s.toolbox, detected))
                result: AgentResult = s.agent.run(s.task)
                s.status = result.status
                s.result = {"status": result.status, "summary": result.summary, "steps": result.steps,
                            "tool_calls": result.tool_calls, "changed_files": result.changed_files}
            except _Stopped:
                s.status = "stopped"
                s.result = {"status": "stopped", "summary": "stopped by user",
                            "changed_files": list(s.toolbox.changed) if s.toolbox else []}
            except Exception as exc:  # surface any failure to the UI instead of a dead thread
                s.status = "error"
                s.result = {"status": "error", "summary": f"{type(exc).__name__}: {exc}", "changed_files": []}
            s.push("end", s.result["summary"], **s.result)
            self._persist(s)

    def _client(self, settings: Settings):
        if self.client_factory is not None:
            return self.client_factory(model=settings.model, num_ctx=settings.num_ctx,
                                       temperature=settings.temperature, tool_mode=settings.tool_mode,
                                       think=settings.think, num_predict=settings.num_predict)
        from agent.providers import PRESETS, make_client
        if PRESETS[settings.provider].remote and not settings.allow_remote:
            raise ValueError("remote models are turned off in Settings")
        return make_client(settings.provider, settings.model, settings.base_url, temperature=settings.temperature,
                           num_ctx=settings.num_ctx, think=settings.think, num_predict=settings.num_predict,
                           tool_mode=settings.tool_mode)

    @property
    def store(self):
        # a class or factory is opened on first use; an instance is used as is (passing the Store class
        # itself used to skip this check and call save_session unbound, so history was never saved)
        if isinstance(self._store, type) or (callable(self._store) and not hasattr(self._store, "save_session")):
            self._store = self._store()
        return self._store

    def _persist(self, s: Session) -> None:
        if self.store is None:
            return
        try:
            self.store.save_session({**s.summary(), "finished": time.time()}, s.events)
        except Exception as exc:  # persistence must never break a session
            s.push("warn", f"could not save session history: {exc}")

    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.store.sessions(limit) if self.store else []

    def get(self, sid: str) -> Session:
        if sid not in self.sessions:
            raise KeyError(sid)
        return self.sessions[sid]

    def answer(self, sid: str, answer: str) -> None:
        if answer not in ("yes", "no", "always"):
            raise ValueError("answer must be yes, no or always")
        s = self.get(sid)
        if s.status != "waiting":
            raise ValueError("this session is not waiting for approval")
        s._answers.put(answer)

    def stop(self, sid: str) -> None:
        s = self.get(sid)
        s._stop = True
        if s.status == "waiting":
            s._answers.put("no")

    def undo(self, sid: str) -> list[str]:
        s = self.get(sid)
        if s.status in ("running", "waiting"):
            raise ValueError("stop the session before undoing its changes")
        restored = s.toolbox.undo_all() if s.toolbox else []
        s.push("info", f"undid changes to {len(restored)} file(s)", restored=restored)
        return restored


def project_verifier(toolbox: Toolbox, detected: list[dict[str, Any]]):
    """Run the project's network-free test command after the model says it is done, if the toolchain exists
    and the project changed. Only commands the policy already allows without approval are used (SR-04)."""
    from agent.commands import is_safe_command, parse_command
    if not detected or not detected[0]["toolchain_available"]:
        return None
    argv, err = parse_command(detected[0]["test_command"])
    if err or not argv or not is_safe_command(argv):
        return None

    def verify() -> tuple[bool, str]:
        if not toolbox.changed:
            return True, ""  # nothing edited (e.g. a question): nothing to verify
        out = toolbox.run("run_command", {"command": detected[0]["test_command"], "timeout": 300}).output
        return out.startswith("exit code 0"), out
    return verify


class _Stopped(Exception):
    pass
