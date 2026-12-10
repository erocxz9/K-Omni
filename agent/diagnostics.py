"""Health checks shared by the GUI (/api/agent/diagnostics) and the terminal app (/diag)."""
from __future__ import annotations

from typing import Any

from agent import ollama_admin, settings


def report(manager) -> dict[str, Any]:
    """One screen of health checks for the user (v0.6). Contains no keys, tokens or file contents."""
    import platform
    import sys
    from pathlib import Path
    s = settings.load()
    checks: list[dict[str, Any]] = []
    hist = manager.history_status()
    checks.append({"name": "history", "status": "ok" if hist["ok"] else "error",
                   "detail": "saved history is working" if hist["ok"] else hist["error"],
                   "can_restore": bool(hist.get("backup"))})
    st = manager.store
    if st is None:
        checks.append({"name": "audit log", "status": "error", "detail": "history is not available"})
    else:
        v = st.verify_audit()
        checks.append({"name": "audit log", "status": "ok" if v.get("ok") else "error",
                       "detail": f"chain intact ({v.get('rows', 0)} entries)" if v.get("ok")
                       else f"chain broken at entry {v.get('first_bad_id')}"})
    if s.provider == "ollama":
        h = ollama_admin.health()
        checks.append({"name": "model source", "status": "ok" if h.get("ok") else "error",
                       "detail": "Ollama running" if h.get("ok") else "Ollama is not reachable"})
    else:
        checks.append({"name": "model source", "status": "ok" if s.base_url or s.provider else "warn",
                       "detail": f"{s.provider}" + (" (remote allowed)" if s.allow_remote else "")})
    checks.append({"name": "model", "status": "ok" if s.model else "warn", "detail": s.model or "no model chosen"})
    ws = Path(s.workspace) if s.workspace else None
    checks.append({"name": "project folder", "status": "ok" if ws and ws.is_dir() else "warn",
                   "detail": "set and found" if ws and ws.is_dir() else ("not found" if ws else "not set")})
    return {"checks": checks,
            "system": {"os": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
                       "packaged": bool(getattr(sys, "frozen", False))}}
