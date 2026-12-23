"""Health checks shared by the GUI (/api/agent/diagnostics) and the terminal app (/diag)."""
from __future__ import annotations

import sqlite3
from typing import Any

from agent import ollama_admin, settings


def report(manager, active_model: str | None = None) -> dict[str, Any]:
    """One screen of health checks for the user (v0.6). Contains no keys, tokens or file contents. `active_model`: the
    model a running client actually uses (the terminal app may differ from the saved settings)."""
    import platform
    import sys
    from pathlib import Path
    s, problem = settings.read()
    checks: list[dict[str, Any]] = [{"name": "settings", "status": "warn" if problem else "ok",
                                     "detail": problem or "settings file is fine"}]
    st = manager.store
    try:
        chain = st.verify_audit() if st else {}
    except sqlite3.DatabaseError as exc:
        manager.history_failed(exc)
        st = None
    hist = manager.history_status()
    checks.append({"name": "history", "status": "ok" if hist["ok"] else "error",
                   "detail": "saved history is working" if hist["ok"] else hist["error"],
                   "can_restore": bool(hist.get("backup"))})
    if st is None:
        checks.append({"name": "audit log", "status": "error", "detail": "history is not available"})
    else:
        checks.append({"name": "audit log", "status": "ok" if chain.get("ok") else "error",
                       "detail": f"chain intact ({chain.get('rows', 0)} entries)" if chain.get("ok")
                       else f"chain broken at entry {chain.get('first_bad_id')}"})
    if s.provider == "ollama":
        h = ollama_admin.health()
        checks.append({"name": "model source", "status": "ok" if h.get("ok") else "error",
                       "detail": "Ollama running" if h.get("ok") else "Ollama is not reachable"})
    else:
        checks.append({"name": "model source", "status": "ok" if s.base_url or s.provider else "warn",
                       "detail": f"{s.provider}" + (" (remote allowed)" if s.allow_remote else "")})
    model = active_model or s.model
    note = f" (saved: {s.model})" if active_model and s.model and active_model != s.model else ""
    checks.append({"name": "model", "status": "ok" if model else "warn", "detail": (model or "no model chosen") + note})
    ws = Path(s.workspace) if s.workspace else None
    checks.append({"name": "project folder", "status": "ok" if ws and ws.is_dir() else "warn",
                   "detail": "set and found" if ws and ws.is_dir() else ("not found" if ws else "not set")})
    from agent import containment, sandbox, worktrees
    checks.append({"name": "safety limits", "status": "warn" if containment.ACTIVE else "ok",
                   "detail": containment.COMMANDS if containment.ACTIVE else "none"})
    why = sandbox.problem()
    checks.append({"name": "sandbox", "status": "warn" if why else "ok",
                   "detail": f"{why}. Tasks could not run programs here" if why else "available; not needed while commands are off"
                   if containment.ACTIVE else "available"})
    from agent.store import UNFINISHED
    running = {sid for sid, x in list(manager.sessions.items()) if x.status in UNFINISHED}
    kept = [sid for sid in worktrees.kept() if sid not in running]
    checks.append({"name": "task copies", "status": "warn" if kept else "ok",
                   "detail": f"{len(kept)} kept, never merged or discarded: {', '.join(kept[:5])}"
                   if kept else "none kept"})
    return {"checks": checks,
            "system": {"os": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
                       "packaged": bool(getattr(sys, "frozen", False))}}
