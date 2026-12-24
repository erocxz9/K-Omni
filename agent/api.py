"""HTTP API for the desktop UI (mounted at /api/agent).

Protection for a localhost service: every request must carry the per-launch token in
X-OMNI-Token (set via OMNI_API_TOKEN by scripts/start.py) and a loopback Host header,
so web pages in the user's browser cannot drive the agent (CSRF / DNS rebinding).
"""
import asyncio
import hmac
import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent import companion, ollama_admin, registry, session_auth, settings as settings_store
from agent.service import ApprovalMismatch, NotApprovalOwner, SessionManager

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
from agent.store import UNFINISHED, Store

manager = SessionManager(store=Store)


def check_local_request(host_header: str | None, token_header: str | None) -> tuple[int, str] | None:
    """Fail-closed check shared by every OMNI HTTP surface (SEC-01). Returns (status, reason) to refuse, else None.

    Order: a non-loopback Host is refused (403); a server started without OMNI_API_TOKEN refuses everything (503)
    instead of serving unauthenticated; a missing or wrong X-OMNI-Token is refused (401)."""
    host = (host_header or "").rsplit(":", 1)[0].lower()
    if host not in LOOPBACK_HOSTS:
        return 403, "requests must target a loopback host"
    expected = os.environ.get("OMNI_API_TOKEN", "")
    if not expected:
        return 503, "OMNI_API_TOKEN is not set, so this server refuses all requests; start OMNI with its launcher"
    if not hmac.compare_digest((token_header or "").encode("utf-8"), expected.encode("utf-8")):
        return 401, "missing or wrong X-OMNI-Token"
    return None


SESSION_START_PATH = "/api/agent/session/start"
NO_SESSION_PATHS = (SESSION_START_PATH, "/api/agent/session/attach")


def require_local_client(request: Request) -> None:
    """Every request: loopback Host and backend token (SEC-01), then a browser session (SEC-02, R-1), then the
    X-OMNI-Request header on state-changing methods. Only /session/start works without a session: it turns the
    launcher's single-use code into one."""
    refused = check_local_request(request.headers.get("host"), request.headers.get("x-omni-token"))
    if refused:
        raise HTTPException(*refused)
    if request.url.path.rstrip("/") not in NO_SESSION_PATHS:
        if not session_auth.sessions.check(request.cookies.get(session_auth.COOKIE)):
            raise HTTPException(401, "no OMNI session: open OMNI from its launcher")
    if request.method not in ("GET", "HEAD") and request.headers.get(session_auth.REQUEST_HEADER) != "1":
        raise HTTPException(403, "missing X-OMNI-Request header")


class AsciiJSON(JSONResponse):
    """File names and model replies can hold half characters, which UTF-8 cannot carry but JSON escapes can."""
    def render(self, content: Any) -> bytes:
        return json.dumps(content, allow_nan=False, separators=(",", ":")).encode("ascii")


router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[Depends(require_local_client)],
                   default_response_class=AsciiJSON)


class SettingsIn(BaseModel):
    model: str = ""
    workspace: str = ""
    mode: str = "ask"
    num_ctx: int = settings_store.Settings.num_ctx
    temperature: float = 0.2
    tool_mode: str = "auto"
    max_steps: int = 25
    output_language: str = Field("", max_length=80)
    think: str = "default"
    num_predict: int = 4096
    provider: str = "ollama"
    base_url: str = Field("", max_length=300)
    allow_remote: bool = False
    max_minutes: int = 30
    setup_done: bool = False
    companion_enabled: bool | None = None   # omitted (older UI forms) = keep the stored value


class TaskIn(BaseModel):
    task: str = Field(..., min_length=1, max_length=20000)
    conversation_id: str = Field("", max_length=40)
    workflow: str = Field("", max_length=80)     # built-in workflow id; "" = the default flow


class MergeIn(BaseModel):
    review: str = Field(..., min_length=1, max_length=64)   # what GET .../worktree returned with the diff the user saw
    files: list[int] | None = Field(None, max_length=100_000)   # positions in its `changes`; None = all of them


class ConversationIn(BaseModel):
    title: str = Field("", max_length=120)


class MessageIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)


class AnswerIn(BaseModel):
    answer: str
    approval_id: str = Field("", max_length=64)  # must match the pending approval (P-1)


class PullIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))


class SessionStartIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=200)


@router.post("/session/start")
def session_start(body: SessionStartIn) -> JSONResponse:
    """Redeem the launcher's single-use code for an HttpOnly, SameSite=Strict session cookie (SEC-02)."""
    sid = session_auth.sessions.redeem(body.code)
    if sid is None:
        raise HTTPException(401, "launch code is invalid, used or expired: open OMNI from its launcher")
    return JSONResponse({"ok": True}, headers={"set-cookie": session_auth.cookie_header(sid)})


class SessionAttachIn(BaseModel):
    key: str = Field("", max_length=200)


@router.post("/session/attach")
def session_attach(body: SessionAttachIn) -> dict[str, str]:
    """A new app window attaches to the running core (R3): the per-user attach key buys one launch code."""
    code = session_auth.sessions.attach(body.key)
    store = manager.store   # None only when history could not open: the window must still open to restore it
    if store is not None:
        try:
            store.audit("", "desktop_attach", "desktop", "allow" if code else "deny", {})
        except Exception:
            raise HTTPException(503, "the audit log could not record this attach, so it was refused") from None
    if code is None:
        raise HTTPException(401, "attach key is wrong: start OMNI from its launcher")
    return {"code": code}


@router.post("/session/end")
def session_end(request: Request) -> JSONResponse:
    session_auth.sessions.end(request.cookies.get(session_auth.COOKIE))
    return JSONResponse({"ok": True}, headers={"set-cookie": session_auth.clear_cookie_header()})


@router.get("/session")
def session_status() -> dict[str, Any]:
    return {"ok": True}


@router.get("/health")
def health() -> dict[str, Any]:
    return {"ollama": ollama_admin.health(), "settings": asdict(settings_store.load()),
            "history": manager.history_status()}


def recommend_model_size(ram: dict | None, card: dict | None, avx2: bool | None = None) -> str:
    """Plain advice on model size for this PC. No model names: those change and depend on the user's sources."""
    GB = 1024 ** 3
    ram_gb = (ram or {}).get("total_bytes", 0) / GB
    vram_gb = (card or {}).get("total_bytes", 0) / GB
    if ram_gb and ram_gb <= 9:
        size = "a 3-4B parameter model at 4-bit (about 2.5 GB download)"
    elif ram_gb and ram_gb <= 17:
        size = "a 7-8B parameter model at 4-bit (about 5 GB download)"
    else:
        size = "a 7-14B parameter model at 4-bit (5-9 GB download)"
    gpu = (f" Your GPU has {vram_gb:.0f} GB, so a model up to about {max(vram_gb - 1, 0):.0f} GB runs fastest."
           if vram_gb else " No NVIDIA GPU was found, so models run on the CPU: smaller is faster.")
    if avx2 is False and not vram_gb:
        gpu += " This CPU has no AVX2, so local models run several times slower: prefer a 1-3B model."
    return f"For {ram_gb:.0f} GB of RAM, start with {size}.{gpu}" if ram_gb else f"Start with {size}.{gpu}"


@router.get("/setup")
def setup() -> dict[str, Any]:
    """What the first-run wizard needs (OMNI-DESK-010). Users who already chose a model and folder skip it."""
    import platform
    from agent.gpu import detect_avx2, detect_disk, detect_gpu, detect_memory
    from agent.settings import config_dir
    s = settings_store.load()
    configured = bool(s.workspace) and (bool(s.model) or s.provider == "anthropic")
    ram, card, avx2 = detect_memory(), detect_gpu(), detect_avx2()
    return {"needed": not s.setup_done and not configured, "settings": asdict(s),
            "hardware": {"os": f"{platform.system()} {platform.release()}", "ram": ram, "gpu": card,
                         "disk": detect_disk(config_dir().parent), "avx2": avx2},
            "ollama": ollama_admin.health(), "recommendation": recommend_model_size(ram, card, avx2)}


@router.get("/diagnostics")
def diagnostics() -> dict[str, Any]:
    """One screen of health checks for the user (v0.6). Contains no keys, tokens or file contents."""
    from agent.diagnostics import report
    return report(manager)


@router.post("/recovery/restore-backup")
def restore_backup() -> dict[str, Any]:
    """After a failed history migration, restore the backup written before it (no client-supplied paths)."""
    try:
        return {"restored": True, "previous_file_kept_as": manager.restore_history_backup()}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/models")
def models() -> dict[str, Any]:
    try:
        return {"models": ollama_admin.list_models()}
    except (OSError, ValueError) as exc:
        raise HTTPException(503, f"Ollama is not reachable: {exc}") from exc


@router.get("/models/{name:path}/details")
def model_details(name: str) -> dict[str, Any]:
    try:
        return ollama_admin.model_details(name)
    except (OSError, ValueError) as exc:
        raise HTTPException(404, f"cannot read model details: {exc}") from exc


@router.post("/models/pull")
def pull_model(body: PullIn) -> StreamingResponse:
    if not ollama_admin.MODEL_NAME.match(body.name):
        raise HTTPException(400, "invalid model name")

    def stream():
        try:
            for item in ollama_admin.pull(body.name):
                yield f"data: {json.dumps(item)}\n\n"
            yield 'data: {"status": "done"}\n\n'
        except (OSError, ValueError) as exc:
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return asdict(settings_store.load())


@router.put("/settings")
def put_settings(body: SettingsIn) -> dict[str, Any]:
    try:
        data = body.model_dump()
        if data["companion_enabled"] is None:
            data["companion_enabled"] = settings_store.load().companion_enabled
        return asdict(settings_store.save(settings_store.Settings(**data)))
    except ValueError as exc:
        raise _bad(exc) from exc


@router.get("/companion")
def companion_status() -> dict[str, Any]:
    """Read-only companion status (OMNI-V06-COMP-02): derived from task statuses only; off unless enabled."""
    if not settings_store.load().companion_enabled:
        return {"enabled": False}
    tasks = [(s.id, s.status) for s in list(manager.sessions.values())]
    return companion.public_view(companion.from_sessions(tasks, companion.CompanionState()))


@router.get("/registry")
def provider_registry() -> dict[str, Any]:
    """Read-only provider/agent registry (OMNI-DIR-02). key_env is a variable name; no key value is ever read."""
    return {"entries": [asdict(e) for e in registry.load().values()]}


@router.get("/providers")
def providers() -> dict[str, Any]:
    from agent.providers import provider_list
    return {"providers": provider_list()}


@router.get("/providers/{name}/models")
def provider_models(name: str, base_url: str = "") -> dict[str, Any]:
    from agent.llm import LLMError
    from agent.providers import PRESETS, list_provider_models, refuse_remote
    if name not in PRESETS:
        raise HTTPException(404, "unknown provider")
    try:
        refuse_remote(name, base_url)
    except LLMError as exc:
        raise HTTPException(403, str(exc)) from exc
    try:
        return {"models": list_provider_models(name, base_url)}
    except (LLMError, OSError, ValueError) as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/runtime")
def runtime() -> dict[str, Any]:
    """GPU and loaded-model placement for the metrics panel (E2)."""
    from agent.gpu import detect_disk, detect_gpu, detect_memory
    from agent.settings import config_dir
    try:
        loaded = ollama_admin.running()
    except (OSError, ValueError):
        loaded = []
    ws = settings_store.load().workspace
    return {"gpu": detect_gpu(), "loaded": loaded, "ram": detect_memory(), "disk": detect_disk(ws or config_dir().parent)}


@router.get("/runtime/plan")
def gpu_plan(model: str, num_ctx: int = 0) -> dict[str, Any]:
    """Recommended context size that keeps an Ollama model on the GPU (E7)."""
    from agent import gpu
    try:
        shape = ollama_admin.model_shape(model)
    except (OSError, ValueError) as exc:
        raise HTTPException(404, f"cannot read model details: {exc}") from exc
    card = gpu.detect_gpu()
    try:
        loaded = ollama_admin.running()
    except (OSError, ValueError):
        loaded = []
    usable, ram = gpu.usable_vram(card, loaded), gpu.detect_memory()
    out = gpu.plan(shape["size_bytes"], gpu.kv_bytes_per_token(shape["model_info"]),
                   usable, shape["context_length"], num_ctx or None,
                   ram=ram["available_bytes"] + sum(m["size_bytes"] for m in loaded) if ram else None)   # Ollama frees those
    out["vram_usable_bytes"] = usable
    return {"model": model, "gpu": card, "ram": ram, "ram_advice": gpu.memory_advice(shape["size_bytes"], ram), **out}


@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    from agent import desktop_bridge
    return desktop_bridge.capabilities()


@router.post("/quit")
def quit_core() -> dict[str, bool]:
    """Stop the background core (R3). Refused while a task is unfinished: stop it first, so no work is lost silently."""
    from agent import desktop_bridge
    if any(s.status in UNFINISHED for s in list(manager.sessions.values())):
        raise HTTPException(409, "a task is still running; stop it before quitting OMNI")
    try:
        desktop_bridge.request_quit()
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True}


@router.post("/pick-folder")
async def pick_folder() -> dict[str, Any]:
    from agent import desktop_bridge
    start = settings_store.load().workspace
    try:
        folder = await asyncio.to_thread(desktop_bridge.pick_folder, start)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"folder": folder}


@router.get("/audit")
def audit(session_id: str = "", limit: int = 200) -> dict[str, Any]:
    """Append-only record of tool calls, approvals and denials (OMNI-SEC-010)."""
    st = manager.store
    return {"entries": st.audit_entries(session_id or None, min(max(limit, 1), 1000)) if st else []}


@router.get("/audit/verify")
def audit_verify() -> dict[str, Any]:
    """Check the audit log's hash chain (P-2)."""
    st = manager.store
    if st is None:
        raise HTTPException(409, "history is not available")
    return st.verify_audit()


@router.get("/sessions/{sid}/transitions")
def transitions(sid: str) -> dict[str, Any]:
    st = manager.store
    return {"transitions": st.transitions(sid) if st else []}


# ---- chat (OMNI-CHAT-001..007): no tools, no side effects
def _chat():
    from agent.chat import ChatService
    return ChatService(manager)


def _conversation_or_404(cid: str) -> dict[str, Any]:
    st = manager.store
    if st is None:
        raise HTTPException(503, manager.store_error or "history is not available")
    conv = st.conversation(cid)
    if conv is None:
        raise HTTPException(404, "no such conversation")
    return conv


@router.get("/conversations")
def list_conversations(q: str = "", archived: bool = False) -> dict[str, Any]:
    st = manager.store
    return {"conversations": st.conversations(q.strip()[:200], archived) if st else []}


@router.post("/conversations")
def create_conversation(body: ConversationIn) -> dict[str, Any]:
    try:
        return _chat().create(body.title)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/conversations/{cid}")
def get_conversation(cid: str) -> dict[str, Any]:
    conv = _conversation_or_404(cid)
    return {**conv, "messages": manager.store.messages(cid), "tasks": manager.store.tasks_for_conversation(cid)}


@router.post("/conversations/{cid}/messages")
def send_message(cid: str, body: MessageIn) -> dict[str, Any]:
    from agent.chat import ChatBusy
    from agent.llm import LLMError
    _conversation_or_404(cid)
    try:
        return _chat().send(cid, body.text, settings_store.load())
    except ChatBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, "this chat was deleted") from exc
    except (LLMError, ValueError) as exc:
        raise _bad(exc) from exc


@router.post("/conversations/{cid}/rename")
def rename_conversation(cid: str, body: ConversationIn) -> dict[str, Any]:
    _conversation_or_404(cid)
    manager.store.rename_conversation(cid, body.title.strip())
    return manager.store.conversation(cid)


@router.post("/conversations/{cid}/archive")
def archive_conversation(cid: str, archived: bool = True) -> dict[str, Any]:
    _conversation_or_404(cid)
    manager.store.archive_conversation(cid, archived)
    return manager.store.conversation(cid)


@router.post("/conversations/{cid}/delete")
def delete_conversation(cid: str) -> dict[str, bool]:
    """Delete a chat and its messages; tasks started from it stay. The UI asks first."""
    _conversation_or_404(cid)
    manager.store.delete_conversation(cid)
    manager.store.audit("", "history_delete", "chat", "allow", {"conversation": cid})
    return {"deleted": True}


@router.post("/conversations/{cid}/promote")
def promote_conversation(cid: str) -> dict[str, Any]:
    """A reviewable task brief built from the chat. Starts nothing (OMNI-CHAT-004)."""
    _conversation_or_404(cid)
    try:
        return _chat().draft_task(cid, settings_store.load())
    except ValueError as exc:
        raise _bad(exc) from exc


@router.post("/sessions/{sid}/ask")
def ask_about_task(sid: str) -> dict[str, Any]:
    """Open a chat about a finished task; the chat has no tools (OMNI-CHAT-006)."""
    try:
        return _chat().ask_about_task(sid)
    except KeyError as exc:
        raise HTTPException(404, "task not found") from exc
    except ValueError as exc:
        raise _bad(exc) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/history")
def history(limit: int = 100) -> dict[str, Any]:
    return {"sessions": manager.history(min(max(limit, 1), 500))}


@router.get("/projects/languages")
def project_languages() -> dict[str, Any]:
    from agent import settings as settings_mod
    from agent.languages import detect
    ws = settings_mod.load().workspace
    return {"workspace": ws, "languages": detect(ws) if ws else []}


@router.get("/sessions")
def list_sessions(archived: bool = False, q: str = "") -> dict[str, Any]:
    return {"sessions": manager.listing(archived=archived, q=q.strip())}


@router.post("/sessions/{sid}/archive")
def archive_session(sid: str, archived: bool = True) -> dict[str, bool]:
    _session(sid)
    try:
        manager.archive_task(sid, archived)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"archived": archived}


@router.post("/sessions/{sid}/rename")
def rename_session(sid: str, body: ConversationIn) -> dict[str, Any]:
    """Name a finished task in the list; an empty title shows its request again."""
    _session(sid)
    try:
        manager.rename_task(sid, body.title)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return manager.get(sid).summary()


@router.post("/sessions/{sid}/delete")
def delete_session(sid: str) -> dict[str, bool]:
    """Delete a finished task's record and transcript (the audit log keeps its entries). The UI asks first."""
    _session(sid)
    try:
        manager.delete_task(sid)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"deleted": True}


@router.post("/sessions")
def start_session(body: TaskIn, request: Request) -> dict[str, Any]:
    settings = settings_store.load()
    # a task that may write always gets its own copy, and no client can ask otherwise; a read-only one sees the folder (D-056)
    isolated = settings.mode != "readonly"
    try:
        return manager.start(body.task, settings, body.conversation_id, isolated=isolated,
                             workflow=body.workflow, owner=_window(request)).summary()
    except KeyError as exc:
        raise HTTPException(404, "no such conversation") from exc
    except (ValueError, RuntimeError, OSError) as exc:   # git or the disk could not make the task's own copy
        raise _bad(exc) from exc


@router.get("/workflows")
def list_workflows() -> dict[str, Any]:
    from agent.workflows import BUILTIN
    return {"workflows": [{"id": w["id"], "name": w["name"], "use_when": w["use_when"],
                           "stages": [{"id": st["id"], "role": st["role"]} for st in w["stages"]]} for w in BUILTIN.values()]}


def _window(request: Request) -> str:
    """The signed-in window this request comes from: a task's approvals belong to the one that started it (D-051)."""
    return session_auth.sessions.owner(request.cookies.get(session_auth.COOKIE))


def _worktree_action(sid: str, action):
    _session(sid)
    try:
        return action()
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/sessions/{sid}/changes")
def task_changes(sid: str) -> dict[str, Any]:
    """Each file the task changed, as a diff against how it was before the task. Read-only."""
    _session(sid)
    try:
        return {"files": manager.review(sid)}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(409, f"the files could not be read: {exc}") from exc


@router.get("/sessions/{sid}/worktree")
def worktree_review(sid: str) -> dict[str, Any]:
    """What an isolated task changed: files, diff and the review id that merge needs."""
    return _worktree_action(sid, lambda: manager.worktree_status(sid))


@router.post("/sessions/{sid}/worktree/merge")
def worktree_merge(sid: str, body: MergeIn) -> dict[str, Any]:
    return {"merged": _worktree_action(sid, lambda: manager.worktree_merge(sid, body.review, body.files))}


@router.post("/sessions/{sid}/worktree/discard")
def worktree_discard(sid: str) -> dict[str, bool]:
    """Delete an isolated task's own copy. The UI asks first."""
    _worktree_action(sid, lambda: manager.worktree_discard(sid))
    return {"discarded": True}


def _session(sid: str):
    try:
        return manager.get(sid)
    except KeyError as exc:
        raise HTTPException(404, "no such session") from exc


@router.get("/sessions/{sid}")
def get_session(sid: str) -> dict[str, Any]:
    s = _session(sid)
    from agent import worktrees
    return {**s.summary(), "events": s.events, "kept_copy": bool(s.workspace) and worktrees.owns(s.workspace),
            "folder_gone": not Path(s.workspace).is_dir(), "can_undo": manager.can_undo(s)}


@router.get("/sessions/{sid}/events")
async def session_events(sid: str, after: int = 0, format: str = "raw") -> StreamingResponse:
    """Server-sent events. `format=envelope` sends the versioned client contract (agent.events.Envelope, R1);
    the default stays the raw core event that the web UI reads."""
    from agent.events import Adapter
    if format not in ("raw", "envelope"):
        raise HTTPException(400, "format must be raw or envelope")
    s = _session(sid)
    adapter = Adapter(sid, last=max(after, 0) - 1)

    async def stream():
        seq, nudges = max(after, 0), 0
        while True:
            batch = await asyncio.to_thread(s.wait_events, seq, 0.2 if nudges else 15.0)
            # WebKit on Linux keeps the end of a burst until more data arrives, sometimes more than once: a few quick
            # keep-alives push it through (measured: without them an approval could show 15 s late)
            nudges = 5 if batch else max(nudges - 1, 0)
            out = [e.to_dict() for e in adapter.feed(batch)] if format == "envelope" else batch
            for ev in out:
                yield f"data: {json.dumps(ev, default=str)}\n\n"
            seq += len(batch)
            if not batch:
                yield ": keep-alive\n\n"
            if s.status not in UNFINISHED and seq >= len(s.events):
                return
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/sessions/{sid}/approval")
def answer(sid: str, body: AnswerIn, request: Request) -> dict[str, Any]:
    _session(sid)
    try:
        manager.answer(sid, body.answer, body.approval_id, owner=_window(request))
    except NotApprovalOwner as exc:
        raise HTTPException(403, str(exc)) from exc
    except ApprovalMismatch as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise _bad(exc) from exc
    return {"ok": True}


@router.post("/sessions/{sid}/take-over")
def take_over(sid: str, request: Request) -> dict[str, Any]:
    """Approve this task's actions from this window, once the window that started it is gone. The UI asks first."""
    _session(sid)
    try:
        manager.take_over(sid, _window(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/sessions/{sid}/stop")
def stop(sid: str) -> dict[str, Any]:
    _session(sid)
    try:
        manager.stop(sid)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/sessions/{sid}/undo")
def undo(sid: str) -> dict[str, Any]:
    _session(sid)
    try:
        return {"restored": manager.undo(sid)}
    except ValueError as exc:
        raise _bad(exc) from exc
