"""Runs agent sessions in background threads and exposes their events and approvals to the UI."""
import queue
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.access import access_summary, rules as access_rules
from agent.events import Event
from agent.languages import detect, output_language_guidance
from agent.llm import LLMCancelled
from agent.loop import Agent, AgentResult, ApprovalRequest, tests_ok
from agent import containment
from agent.settings import Settings, validate_workspace
from agent.store import UNFINISHED
from agent.tools import Toolbox, visible

APPROVAL_TIMEOUT_S = 1800
# D-038: while a task waits for the user's approval it does not need the model, so it lends the model lock to
# chat and other tasks, then takes it back. Safe only together with the file pre-image check (agent/loop.py),
# single-use approval ids and the per-folder write lease below. False restores the old behaviour.
RELEASE_MODEL_WHILE_WAITING = True


@dataclass
class Session:
    id: str
    task: str
    model: str
    workspace: str
    conversation_id: str = ""   # the chat this task was promoted from (OMNI-CHAT-004)
    status: str = "running"  # running | waiting | done | needs_review | error | max_steps | stopped
    events: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    created: float = field(default_factory=time.time)
    _cond: threading.Condition = field(default_factory=threading.Condition, repr=False)
    _answers: "queue.Queue[str]" = field(default_factory=queue.Queue, repr=False)
    _stop: bool = False
    toolbox: Toolbox | None = field(default=None, repr=False)
    agent: Agent | None = field(default=None, repr=False)
    on_event: Any = field(default=None, repr=False)   # persists each event as it happens (OMNI-TASK-001)
    stored: bool = False                               # loaded from history (read-only)
    pending_approval: str = ""                         # approval_id the session is waiting on (P-1)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)  # Stop sets it (P-4)
    used_approvals: set[str] = field(default_factory=set, repr=False)  # each approval id is answered once (D-038)
    holds_model: bool = field(default=False, repr=False)               # this task's thread holds the model lock
    access: dict[str, Any] | None = None   # what this task can access, from its own settings at start (CHAT-005)
    workflow: str = ""                     # built-in workflow id (agent/workflows.py); "" = the single default flow
    owner: str = field(default="", repr=False)   # the window that may approve this task's actions (D-051); "" = this process
    title: str = ""                        # user's name for the task in the list; "" = show the request

    def push(self, kind: str, message: str = "", **data: Any) -> None:
        with self._cond:
            event = {"seq": len(self.events), "kind": kind, "message": message, "data": data, "time": time.time()}
            self.events.append(event)
            if kind == "end":   # over and its last event in one step: a stream closes as soon as the task is over
                self.status = data.get("status", self.status)
            self._cond.notify_all()
        if self.on_event:
            try:
                self.on_event(self, event)
            except Exception:
                with self._cond:   # not recorded: not shown either (only op_started records may fail loudly)
                    self.events.remove(event)
                raise

    def wait_events(self, after: int, timeout: float) -> list[dict[str, Any]]:
        with self._cond:
            if len(self.events) <= after and self.status in UNFINISHED:
                self._cond.wait(timeout)
            return self.events[after:]

    def summary(self) -> dict[str, Any]:
        return {"id": self.id, "task": self.task, "model": self.model, "workspace": self.workspace,
                "status": self.status, "result": self.result, "created": self.created,
                "events": len(self.events), "conversation_id": self.conversation_id, "access": self.access,
                "title": self.title}


class SessionManager:
    def __init__(self, client_factory=None, store=None) -> None:
        self._store = store  # a Store, a zero-argument factory for one (opened on first use), or None (FR-11)
        self.sessions: dict[str, Session] = {}
        self.client_factory = client_factory  # None: build from the provider in settings (tests pass a fake)
        from agent.proclock import model_lock
        self._lock = model_lock()  # one model run at a time across all OMNI processes: protects an 8 GB machine
        self._store_lock = threading.Lock()  # first use of history happens from several requests at once
        self._leases: dict[str, str] = {}    # project folder -> id of the task that may change files there (D-038)
        self._folder_files: dict[str, Any] = {}   # session id -> cross-process lock on its folder
        self._lease_cond = threading.Condition()
        self.interrupted: list[str] = []
        self.store_error, self.store_backup, self._store_factory = "", "", None

    def start(self, task: str, settings: Settings, conversation_id: str = "", isolated: bool = False,
              workflow: str = "", owner: str = "") -> Session:
        if not task.strip():
            raise ValueError("task is empty")
        if not settings.model and settings.provider != "anthropic":
            raise ValueError("choose a model first")
        if not settings.workspace:
            raise ValueError("choose a project folder first")
        root = validate_workspace(settings.workspace)
        if workflow:   # refuse a bad or too-powerful definition before anything starts (Phase 6b)
            from agent import workflows
            workflows.get(workflow, settings.mode)
        if conversation_id and (self.store is None or self.store.conversation(conversation_id) is None):
            raise KeyError(conversation_id)
        sid = uuid.uuid4().hex[:12]
        if isolated:   # the task works in its own clone; the user's folder changes only on merge (D-050)
            from agent import worktrees
            root = worktrees.create(root, sid)
        s = Session(sid, task.strip(), settings.model, str(root), conversation_id=conversation_id, workflow=workflow,
                    owner=owner)
        s.access = access_summary(settings, str(root))   # the same settings object _run uses
        s.on_event = self._record
        from agent.proclock import task_lock
        live = s.live_lock = task_lock(sid)
        live.try_acquire()   # a new id: nobody else holds it. Tells other OMNI processes this task is not interrupted
        self.sessions[s.id] = s
        self._save(s, "running", "started")
        if isolated:
            whole = worktrees.repo_of(root)
            s.push("info", "this task works in its own copy of your folder as it is now; your folder changes only when you merge"
                   + ("" if whole == Path(settings.workspace).resolve() else f". The copy holds the whole repository {whole}, "
                      "not only the folder you chose"))

        def run() -> None:
            try:
                self._run(s, settings)
            finally:
                live.release()
                try:
                    live._path().unlink(missing_ok=True)
                except OSError:
                    pass
        threading.Thread(target=run, daemon=True).start()
        return s

    def _approver(self, s: Session):
        def approve(req: ApprovalRequest) -> bool:
            s.pending_approval = req.approval_id  # answers must quote this id (P-1)
            s.status = "waiting"  # the agent loop has already emitted the "approval" event
            with s._cond:
                s._cond.notify_all()
            if RELEASE_MODEL_WHILE_WAITING and s.holds_model:  # lend the model while the user reviews (D-038)
                s.holds_model = False
                self._lock.release()
            answer, deadline = "no", time.monotonic() + APPROVAL_TIMEOUT_S
            while True:
                try:
                    approval_id, given = s._answers.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    break  # timed out: deny
                if approval_id in (req.approval_id, "*"):  # "*" = stop
                    answer = given
                    break
            s.pending_approval = ""
            if not s.holds_model:   # take the model back; Stop still applies while waiting for it
                s.status = "queued"
                if not self._take_model(s):
                    raise _Stopped()
            s.status = "running"
            if answer == "always" and s.agent:
                s.agent.mode = "auto"
                if s.access:   # the panel must say what the task can now do
                    s.access = {**s.access, "mode": "auto", "rules": access_rules("auto")}
            s.push("approval_result", answer, approved=answer in ("yes", "always"))
            return answer in ("yes", "always") and not s._stop
        return approve

    def _sink(self, s: Session):
        def sink(event: Event) -> None:
            if s._stop and event.kind == "info":
                raise _Stopped()
            if event.kind == "approval":
                # both before the UI can see the event: a fast answer must find the id it quotes (race fix)
                s.pending_approval = str(event.data.get("approval_id", ""))
                s.status = "waiting"
            s.push(event.kind, event.message, **event.data)
        return sink

    def _take_model(self, s: Session) -> bool:
        """Wait for the model lock; False if the task was stopped first. Says so only when it really has to wait."""
        if not self._lock.acquire(blocking=False):
            s.push("info", "waiting for the model to be free")   # another task or OMNI process is using it
            while not self._lock.acquire(timeout=0.2):
                if s._stop:
                    return False
        s.holds_model = True
        return True

    def _take_folder(self, s: Session) -> bool:
        """Write lease: one task at a time may change files in a project folder (D-038). False if stopped."""
        with self._lease_cond:
            def busy() -> bool:  # same folder, or one inside the other
                mine = Path(s.workspace)
                return any(sid != s.id and (mine == Path(w) or Path(w) in mine.parents or mine in Path(w).parents)
                           for w, sid in self._leases.items())
            if busy():
                s.push("info", "waiting for another task that is changing files in this folder")
            while busy():
                if s._stop:
                    return False
                self._lease_cond.wait(0.2)
            self._leases[s.workspace] = s.id
        from agent.proclock import folder_lock
        lock, told = folder_lock(s.workspace), False   # another OMNI process (GUI, CLI, TUI) may be writing here
        while not lock.try_acquire():
            if not told:
                s.push("info", "waiting for another OMNI window or terminal that is changing files in this folder")
                told = True
            if s._stop:
                self._free_folder(s)
                return False
            time.sleep(0.2)
        self._folder_files[s.id] = lock
        return True

    def _free_folder(self, s: Session) -> None:
        lock = self._folder_files.pop(s.id, None)
        if lock is not None:
            lock.release()
        with self._lease_cond:
            if self._leases.get(s.workspace) == s.id:
                del self._leases[s.workspace]
            self._lease_cond.notify_all()

    def _run(self, s: Session, settings: Settings) -> None:
        s.status = "queued"  # another task is using the model (one at a time on 8 GB) or changing this folder
        writes = settings.mode != "readonly"
        if writes and not self._take_folder(s):
            self._end_stopped(s, "stopped before it started")
            return
        try:
            if not self._take_model(s):  # Stop on a queued task applies at once
                self._end_stopped(s, "stopped before it started")
                return
            try:
                if s._stop:
                    self._end_stopped(s, "stopped before it started")
                    return
                s.status = "running"
                self._run_locked(s, settings)
            finally:
                if s.holds_model:
                    s.holds_model = False
                    self._lock.release()
        finally:
            if writes:
                self._free_folder(s)

    def _drop_unused_copy(self, s: Session) -> None:
        """A task that changed nothing has nothing to review: its own copy of the whole project is not kept."""
        from agent import worktrees
        if self.store is None or self._edited(s) or not worktrees.owns(s.workspace):
            return
        try:
            with self._audited(s, "worktree_discard", why := {"path": s.workspace, "reason": "the task changed nothing"}):
                worktrees.discard(s.workspace)
            self._audit_result(s, "worktree_discard", "allow", why)
        except (OSError, ValueError):
            pass   # in use, or the log cannot be written: it stays, and Diagnostics lists it

    def _end_stopped(self, s: Session, summary: str) -> None:
        s.result = {"status": "stopped", "summary": summary, "changed_files": []}
        self._drop_unused_copy(s)
        s.push("end", summary, **s.result)
        self._persist(s)

    def _run_locked(self, s: Session, settings: Settings) -> None:
        try:
            client = self._client(settings)
            try:
                client.cancel = s.cancel_event  # lets Stop abort a model request in flight (P-4)
            except AttributeError:
                pass
            if settings.provider == "ollama":
                self._warn_low_memory(s, settings.model)
            if getattr(client, "remote", False) or settings.provider != "ollama":
                s.push("info", f"model: {settings.provider} / {settings.model}")
            if str(Path(s.workspace).resolve()) != s.workspace:   # replaced by a link while the task was queued
                raise ValueError("the project folder was changed after the task was started; start the task again")
            validate_workspace(s.workspace)
            s.toolbox = Toolbox(s.workspace, session_id=s.id)
            s.toolbox.cancel = s.cancel_event
            if containment.ACTIVE:
                s.push("warn", containment.COMMANDS)
            detected = detect(s.workspace)
            guidance = output_language_guidance(settings.output_language, detected)
            stages = [{"id": "", "tools": None, "verify": True}]
            wf: dict[str, Any] = {}
            if s.workflow:
                from agent import workflows
                wf = workflows.get(s.workflow, settings.mode)
                stages = wf["stages"]
            mode, notes, done, total = settings.mode, "", [], {"steps": 0, "tool_calls": 0, "changed_files": []}
            ends = time.monotonic() + settings.max_minutes * 60 if settings.max_minutes else None   # whole task
            for st in stages:
                task = s.task
                if st["id"]:
                    s.push("info", f"stage {st['id']} ({st['role']})", workflow=wf["id"], stage=st["id"])
                    tests = containment.NO_TESTS if containment.ACTIVE else st.get("with_tests", "")
                    task += f"\n\nWorkflow stage '{st['id']}': {st['instruction']}" + (f" {tests}" if st.get("with_tests") else "")
                    task += f"\n\nWhat earlier stages found:\n{notes}" if notes else ""
                s.agent = Agent(client, s.toolbox, mode=mode, approver=self._approver(s),
                                sink=self._sink(s), max_steps=settings.max_steps, system_extra=guidance,
                                verifier=project_verifier(s.toolbox, detected) if st.get("verify") else None,
                                max_seconds=max(1.0, ends - time.monotonic()) if ends else None,
                                allowed=set(st["tools"]) if st["tools"] else None)
                result: AgentResult = s.agent.run(task)
                if containment.ACTIVE and st.get("verify") and mode != "readonly" and result.status == "done" \
                        and detected and detected[0]["toolchain_available"]:
                    result.status = "needs_review"   # the project has tests, and nothing here could run them
                mode = s.agent.mode   # "Always" in one stage carries over to the next
                total["steps"] += result.steps
                total["tool_calls"] += result.tool_calls
                total["changed_files"] += [f for f in result.changed_files if f not in total["changed_files"]]
                notes += f"[{st['id']}] {result.summary[:1500]}\n"
                done.append({"id": st["id"], "status": result.status})
                if st["id"]:
                    s.push("info", f"stage {st['id']} ended: {result.status}", workflow=wf["id"], stage=st["id"],
                           stage_status=result.status)
                if result.status not in ("done", "needs_review"):
                    break   # a failed, stopped or out-of-budget stage ends the workflow there
            s.result = {"status": result.status, "summary": result.summary, **total}
            if wf:
                s.result["workflow"] = {"id": wf["id"], "version": wf["version"], "stages": done}
        except (_Stopped, LLMCancelled):
            s.result = {"status": "stopped", "summary": "stopped by user",
                        "changed_files": list(s.toolbox.changed) if s.toolbox else []}
        except Exception as exc:  # surface any failure to the UI instead of a dead thread
            s.result = {"status": "error", "summary": f"{type(exc).__name__}: {exc}",
                        "changed_files": list(s.toolbox.changed) if s.toolbox else []}
        self._drop_unused_copy(s)
        s.push("end", s.result["summary"], **s.result)
        self._persist(s)

    def _warn_low_memory(self, s: Session, model: str) -> None:
        try:
            from agent import gpu, ollama_admin
            size = next((m["size_bytes"] for m in ollama_admin.list_models(timeout=0.5) if m["name"] == model), 0)
            advice = gpu.memory_advice(size, gpu.detect_memory())
            if advice:
                s.push("warn", advice)
        except Exception:
            pass

    def _client(self, settings: Settings):
        from agent.providers import make_client, refuse_remote
        refuse_remote(settings.provider, settings.base_url, settings.allow_remote)   # whoever builds the client
        if self.client_factory is not None:
            return self.client_factory(model=settings.model, num_ctx=settings.num_ctx,
                                       temperature=settings.temperature, tool_mode=settings.tool_mode,
                                       think=settings.think, num_predict=settings.num_predict)
        return make_client(settings.provider, settings.model, settings.base_url, temperature=settings.temperature,
                           num_ctx=settings.num_ctx, think=settings.think, num_predict=settings.num_predict,
                           tool_mode=settings.tool_mode)

    # ---- persistence: lifecycle, events, audit (OMNI-TASK-001/002, OMNI-SEC-010)
    AUDITED = ("tool_call", "approval", "approval_result")

    def _save(self, s: Session, status: str, reason: str = "") -> None:
        st = self.store
        if st is None:
            return
        try:
            if not s.stored:
                st.save_session({**s.summary(), "status": status})
                s.stored = True
            st.transition(s.id, status, reason)
        except Exception:  # persistence must never break a session
            pass

    def _record(self, s: Session, event: dict[str, Any]) -> None:
        st = self.store
        if st is None:
            return
        try:
            st.add_event(s.id, event)
            kind, data = event["kind"], event.get("data", {})
            if kind in self.AUDITED:
                detail = {"args": data.get("args")} if kind != "approval_result" else {}
                decision = {"tool_call": "requested", "approval": "asked"}.get(kind, event["message"])
                st.audit(s.id, kind, str(data.get("tool", "")), decision, detail)
            elif kind == "warn" and event["message"].startswith("blocked "):
                st.audit(s.id, "denied", str(data.get("tool", "")), "deny", {"reason": event["message"][:300]})
            if kind == "approval":
                st.transition(s.id, "waiting", event["message"][:120])
            elif kind == "approval_result":
                st.transition(s.id, "running", event["message"])
        except Exception:
            if event["kind"] == "op_started":
                raise  # the action must not run unrecorded (P-3); the agent refuses it

    def _history_damaged(self, exc: Exception) -> None:
        from agent.store import default_path
        self._store = None
        self.store_error = (f"the history file is damaged ({exc}). OMNI works without history and has not changed the "
                            f"file: {default_path()}. To start a new history, quit OMNI and move that file away")

    def history_failed(self, exc: sqlite3.DatabaseError) -> str:
        """A history query failed. Damage turns history off for this run; anything else (e.g. locked) may pass."""
        if type(exc) is not sqlite3.DatabaseError:   # its subclasses are not about damage
            return f"history is not available right now: {exc}"
        with self._store_lock:
            self._history_damaged(exc)
        return self.store_error

    def history_status(self) -> dict[str, Any]:
        _ = self.store
        return {"ok": not self.store_error, "error": self.store_error, "backup": self.store_backup}

    def restore_history_backup(self) -> str:
        """Restore the newest pre-migration backup after a failed migration, then reopen history (P-5)."""
        from agent.store import default_path, restore_backup
        if not self.store_error or not self.store_backup or self._store_factory is None:
            raise ValueError("history is working; there is nothing to restore")
        kept = restore_backup(default_path(), self.store_backup)
        # Do not reopen here: this app version would run the failing upgrade on the restored copy again.
        self.store_error = ("the pre-upgrade copy of your history was restored; restart OMNI with the previous "
                            "release (or a fixed version) to use it")
        self.store_backup = ""
        return f"Restored. Restart OMNI to use the restored history. The replaced file was kept as {kept}"

    @property
    def store(self):
        with self._store_lock:
            return self._open_store()

    def _open_store(self):
        # a class or factory is opened on first use; an instance is used as is (passing the Store class
        # itself used to skip this check and call save_session unbound, so history was never saved)
        if isinstance(self._store, type) or (callable(self._store) and not hasattr(self._store, "save_session")):
            from agent.store import MigrationError, default_path, find_backups
            self._store_factory = self._store
            try:
                self._store = self._store()
                self.store_error = ""
            except MigrationError as exc:  # keep working without history; the user can restore (P-5)
                self._store = None
                self.store_error = str(exc)
                backups = find_backups(default_path())
                self.store_backup = str(backups[0]) if backups else ""
                return None
            except sqlite3.OperationalError as exc:   # locked or unreadable right now: the next use tries again
                self.store_error = f"history could not be opened: {exc}"
                return None
            except sqlite3.DatabaseError as exc:
                self._history_damaged(exc)
                return None
            try:
                self.interrupted = self._store.interrupt_unfinished()  # never replayed (OMNI-TASK-002)
            except Exception:
                self.interrupted = []
        return self._store

    def _persist(self, s: Session) -> None:
        if self.store is None:
            return
        try:
            self.store.save_session({**s.summary(), "finished": time.time()}, s.events)
            self.store.transition(s.id, s.status, (s.result or {}).get("summary", "")[:200])
        except Exception as exc:  # persistence must never break a session
            s.push("warn", f"could not save session history: {exc}")

    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.store.sessions(limit) if self.store else []

    def get(self, sid: str) -> Session:
        if sid in self.sessions:
            return self.sessions[sid]
        row = self.store.session(sid) if self.store else None  # a past session, read-only
        if row is None:
            raise KeyError(sid)
        s = Session(row["id"], row["task"], row["model"], row["workspace"], status=row["status"],
                    result=row["result"], created=row["created"] or 0.0, stored=True, title=row.get("title") or "")
        s.events = self.store.events(sid)
        for i, e in enumerate(s.events):
            e["seq"] = i
        return s

    def listing(self, limit: int = 100, archived: bool = False, q: str = "") -> list[dict[str, Any]]:
        """Sessions of this run plus earlier ones from history (newest first). Archived ones are listed apart. Beyond the
        limit: tasks that still have a copy of their own (work to merge), and with `q` older ones with that text."""
        from agent import worktrees
        hidden = set() if self.store is None else {r["id"] for r in self.store.sessions(10_000, archived=True)}
        live = {s.id: s.summary() for s in list(self.sessions.values()) if (s.id in hidden) == archived}
        past = [] if self.store is None else self.store.sessions(limit, archived)
        found = self.store.sessions(limit, archived, q) if q and self.store else []
        kept = [r for r in map(self.store.session, worktrees.kept()) if r and (r["id"] in hidden) == archived] if self.store else []
        for r in past + found + kept:
            live.setdefault(r["id"], {"id": r["id"], "task": r["task"], "model": r["model"], "workspace": r["workspace"],
                                      "status": r["status"], "result": r["result"], "created": r["created"] or 0,
                                      "events": 0, "access": None, "title": r.get("title") or ""})
        for r in live.values():   # a stopped isolated task whose copy was never merged or discarded
            r["kept_copy"] = r["status"] not in UNFINISHED and bool(r.get("workspace")) and worktrees.owns(r["workspace"])
        rows, wanted = sorted(live.values(), key=lambda x: x["created"], reverse=True), {r["id"] for r in found}
        return [r for n, r in enumerate(rows) if n < limit or r["kept_copy"] or r["id"] in wanted]

    def _finished_for_history(self, sid: str) -> Session:
        if self.store is None:
            raise ValueError("history is unavailable")
        from agent.proclock import task_is_live
        s = self.get(sid)
        if s.status in UNFINISHED:
            raise ValueError("stop the task first")
        end = time.monotonic() + 2
        while task_is_live(sid):   # its thread (here or in another OMNI process) is still writing its last events
            if time.monotonic() > end:
                raise ValueError("the task is still finishing; try again in a moment")
            time.sleep(0.02)
        return s

    def rename_task(self, sid: str, title: str) -> str:
        """Give a finished task a name in the list. The request itself is kept ("Run again" and chats use it)."""
        s = self._finished_for_history(sid)
        s.title = title.strip()[:200]
        self.store.rename_session(sid, s.title)
        return s.title

    def archive_task(self, sid: str, archived: bool = True) -> None:
        self._finished_for_history(sid)
        self.store.archive_session(sid, archived)

    def delete_task(self, sid: str) -> None:
        """Delete a finished task's record and transcript. The audit log keeps its entries and records the delete."""
        from agent import worktrees
        s = self._finished_for_history(sid)
        if worktrees.owns(s.workspace) and Path(s.workspace).exists():
            raise ValueError("this task still has its own copy: merge or discard it first")
        self.store.audit(sid, "history_delete", "", "allow", {"task": s.task[:120]})
        self.store.delete_session(sid)
        worktrees.forget(sid)
        self.sessions.pop(sid, None)

    def delete_chat(self, cid: str) -> None:
        """Delete a chat and its messages. The audit entry comes first: no entry, no deletion."""
        self.store.audit("", "history_delete", "chat", "allow", {"conversation": cid})
        self.store.delete_conversation(cid)

    def answer(self, sid: str, answer: str, approval_id: str = "", owner: str = "") -> None:
        """`owner` is the signed-in window that answers; a front end running inside this process has none."""
        if answer not in ("yes", "no", "always"):
            raise ValueError("answer must be yes, no or always")
        s = self.get(sid)
        if s.status != "waiting":
            raise ValueError("this session is not waiting for approval")
        if not approval_id or approval_id != s.pending_approval or approval_id in s.used_approvals:
            raise ApprovalMismatch("this approval is out of date or for a different action; review the current request")
        if owner != s.owner:
            self._audit(sid, "approval_refused", "deny", {"reason": "not the window that started the task"})
            raise NotApprovalOwner("this task was started in another window; only that window can approve its actions")
        s.used_approvals.add(approval_id)   # single use (D-038)
        s._answers.put((approval_id, answer))

    def take_over(self, sid: str, owner: str) -> None:
        """Let a new window approve this task's actions, once the window that started it is gone. Audited first."""
        from agent import session_auth
        s = self.get(sid)
        if s.owner == owner:
            return
        if not s.owner or session_auth.sessions.owner_is_open(s.owner):
            raise ValueError("the window that started this task is still open; approve it there")
        if self.store is None:
            raise ValueError("history (the audit log) is unavailable, so approvals cannot move to another window")
        self._audit(sid, "approval_owner", "allow", {"reason": "the window that started the task is gone"})
        s.owner = owner

    def stop(self, sid: str) -> None:
        s = self.get(sid)
        if s.stored and sid not in self.sessions and s.status in UNFINISHED:
            from agent.proclock import task_is_live
            if task_is_live(sid):
                raise ValueError("this task runs in another OMNI window or terminal; stop it there")
            self.store.interrupt_unfinished()   # the program that ran it is gone
            return
        s._stop = True
        s.cancel_event.set()
        if s.status == "waiting":
            s._answers.put(("*", "no"))

    def review(self, sid: str) -> list[dict[str, str]]:
        """Read-only: each file the task changed, as a unified diff of its original (the task's backup) against the
        file now. Works after a restart from history. Paths outside the project folder are never read."""
        import difflib
        s = self.get(sid)
        root = Path(s.workspace).resolve()
        if not root.is_dir():
            raise ValueError("the task's files are no longer there: its own copy was merged or discarded, or the folder was moved")
        backups = (root / ".omni" / "backups" / s.id).resolve()
        changed = list((s.result or {}).get("changed_files") or (s.toolbox.changed if s.toolbox else []))
        out = []
        for rel in changed:
            now, before = (root / rel).resolve(), (backups / rel).resolve()
            if not (now.is_relative_to(root) and before.is_relative_to(backups)):
                out.append({"path": rel, "diff": "(refused: outside the project folder)"})
                continue
            old = before.read_text(encoding="utf-8", errors="replace") if before.is_file() else ""
            new = now.read_text(encoding="utf-8", errors="replace") if now.is_file() else ""
            diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{rel}", f"b/{rel}"))
            out.append({"path": rel, "diff": visible(diff) or "(same as before the task now)"})
        return out

    def _worktree(self, sid: str, change: bool = True) -> Session:
        from agent import worktrees
        if change and self.store is None:   # merge/discard are never done without an audit entry
            raise ValueError("history (the audit log) is unavailable, so merge and discard are disabled")
        s = self.get(sid)
        if not worktrees.owns(s.workspace):
            raise ValueError("this task has no copy of its own: it ran in your folder, or it was already merged or discarded")
        if s.status in UNFINISHED:
            raise ValueError("stop the task first")
        return s

    def worktree_status(self, sid: str) -> dict[str, Any]:
        from agent import worktrees
        s = self._worktree(sid, change=False)
        return worktrees.status(s.workspace, self._edited(s))

    @staticmethod
    def _edited(s: Session) -> list[str]:
        return sorted(set((s.result or {}).get("changed_files") or []) | set(s.toolbox.changed if s.toolbox else []))

    def worktree_merge(self, sid: str, review: str, chosen: list[int] | None = None) -> list[str]:
        """Write an isolated task's changes into the user's folder. `review` is the id worktree_status gave with the diff the
        user saw: anything else is refused. `chosen`: only these of its `changes`, by position. Callers ask the user first;
        this writes the audit entry."""
        from agent import worktrees
        from agent.proclock import folder_lock
        s = self._worktree(sid)
        repo = worktrees.repo_of(s.workspace)
        lock = folder_lock(str(repo))   # no other OMNI task may be writing in the user's folder meanwhile
        if not lock.try_acquire():
            raise ValueError("another OMNI task is changing files in your folder; try again when it ends")
        try:
            with self._audited(s, "worktree_merge", {"repo": str(repo), "review": review, "chosen": chosen}):
                files = worktrees.merge(s.workspace, self._edited(s), review, chosen)
        finally:
            lock.release()
        self._audit_result(s, "worktree_merge", "allow", {"repo": str(repo), "files": files, "review": review})
        s.push("info", f"merged {len(files)} file(s) into {repo}", merged=files)
        return files

    def worktree_discard(self, sid: str) -> None:
        """Delete an isolated task's own copy. Callers ask the user first; this writes the audit entry."""
        from agent import worktrees
        s = self._worktree(sid)
        with self._audited(s, "worktree_discard", {"path": s.workspace}):
            worktrees.discard(s.workspace)
        self._audit_result(s, "worktree_discard", "allow", {"path": s.workspace})
        s.push("info", "discarded the task's copy")

    def _audit(self, sid: str, kind: str, decision: str, detail: dict[str, Any]) -> None:
        if self.store is not None:
            self.store.audit(sid, kind, "git", decision, detail)

    @contextmanager
    def _audited(self, s: Session, kind: str, detail: dict[str, Any]):
        """Around a change of files. Before it: what cannot be logged is not done. If it fails, the log says so too. The
        caller writes the good result, because only it knows what was done."""
        try:
            self._audit(s.id, kind, "requested", detail)
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"nothing was changed, because the audit log cannot be written: {self.history_failed(exc)}") from exc
        try:
            yield
        except Exception as exc:
            self._audit_result(s, kind, "error", {"error": str(exc)[:300]})
            raise

    def _audit_result(self, s: Session, kind: str, decision: str, detail: dict[str, Any]) -> None:
        """Afterwards the files are what they are: a log that fails now must not make it look otherwise."""
        try:
            self._audit(s.id, kind, decision, detail)
        except sqlite3.DatabaseError as exc:
            s.push("warn", f"the result could not be written to the audit log, only the request: {self.history_failed(exc)}")

    def can_undo(self, s: Session) -> bool:
        from agent import worktrees
        if s.status in UNFINISHED:
            return False
        if worktrees.merged_repo(s.id):
            return True
        return bool(s.toolbox and s.toolbox._originals) and Path(s.workspace).is_dir() and not worktrees.owns(s.workspace)

    def _undo_merge(self, s: Session, repo: Path) -> list[str]:
        from agent import worktrees
        from agent.proclock import folder_lock
        if self.store is None:
            raise ValueError("history (the audit log) is unavailable, so a merge cannot be undone")
        lock = folder_lock(str(repo))
        if not lock.try_acquire():
            raise ValueError("another OMNI task is changing files in your folder; try again when it ends")
        try:
            with self._audited(s, "worktree_undo", {"repo": str(repo)}):
                restored, skipped = worktrees.undo_merge(s.id)
        finally:
            lock.release()
        self._audit_result(s, "worktree_undo", "allow", {"repo": str(repo), "files": restored, "kept": skipped})
        s.push("info", f"undid the merge of {len(restored)} file(s)", restored=restored)
        if skipped:
            s.push("warn", f"kept {len(skipped)} file(s) that changed after the merge or are in use: {', '.join(skipped)}", skipped=skipped)
        return restored

    def undo(self, sid: str) -> list[str]:
        from agent import worktrees
        s = self.get(sid)
        if s.status in UNFINISHED:
            raise ValueError("stop the session before undoing its changes")
        repo = worktrees.merged_repo(sid)
        if repo:
            return self._undo_merge(s, repo)
        if s.toolbox is None and s.stored:
            raise ValueError("one-click undo is only available while OMNI is still open after the task; the original "
                             f"files are kept in {s.workspace}/.omni/backups/{s.id}")
        if s.toolbox and not s.toolbox.root.is_dir():
            raise ValueError("this task's own copy was merged or discarded, so there is nothing to undo in it")
        restored = s.toolbox.undo_all() if s.toolbox else []
        skipped = s.toolbox.undo_skipped if s.toolbox else []
        s.push("info", f"undid changes to {len(restored)} file(s)", restored=restored)
        if skipped:
            s.push("warn", f"kept {len(skipped)} file(s) that changed after the task or are in use: {', '.join(skipped)}",
                   skipped=skipped)
        return restored


def project_verifier(toolbox: Toolbox, detected: list[dict[str, Any]]):
    """Run the project's network-free test command after the model says it is done, if the toolchain exists
    (in Auto mode also when nothing was edited: a claimed fix with no edits must not pass on failing tests). Only commands the policy already allows without approval are used (SR-04)."""
    from agent.commands import is_safe_command, parse_command
    if containment.ACTIVE or not detected or not detected[0]["toolchain_available"]:
        return None
    argv, err = parse_command(detected[0]["test_command"])
    if err or not argv or not is_safe_command(argv):
        return None

    def verify() -> tuple[bool, str]:
        out = toolbox.run("run_command", {"command": detected[0]["test_command"], "timeout": 300}).output
        return tests_ok(out, detected[0]["test_command"]), out
    verify.command = detected[0]["test_command"]  # type: ignore[attr-defined]  # shown when asking for approval
    verify.needs_run = lambda: bool(toolbox.changed)  # type: ignore[attr-defined]
    return verify


class ApprovalMismatch(ValueError):
    """The answer does not quote the approval the session is waiting on (P-1)."""


class NotApprovalOwner(ValueError):
    """The answer came from another window than the one the task belongs to (D-051)."""


class _Stopped(Exception):
    pass
