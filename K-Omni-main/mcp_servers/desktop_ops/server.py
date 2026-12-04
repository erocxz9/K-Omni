import ctypes
import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any
from mcp.server.mcpserver import MCPServer
from core.orchestrator.planner_api import DEFAULT_TASKS_DB, TaskPlanStore

mcp = MCPServer("omni-desktop-ops")
ALLOWED_ACTIONS = {"open_dashboard_url", "check_ollama_status"}


def _get_memory_mb() -> dict[str, int]:
    if sys.platform.startswith("linux") and Path("/proc/meminfo").exists():
        info: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                info[parts[0].rstrip(":")] = int(parts[1]) // 1024
        return {"total_mb": info.get("MemTotal", 0), "available_mb": info.get("MemAvailable", 0)}
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        stat = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
        return {"total_mb": int(stat.ullTotalPhys // (1024 * 1024)), "available_mb": int(stat.ullAvailPhys // (1024 * 1024))}
    return {"total_mb": 0, "available_mb": 0}


@mcp.tool()
def inspect_system_resources(workspace_path: str = ".") -> dict[str, Any]:
    disk = shutil.disk_usage(Path(workspace_path).resolve())
    mem = _get_memory_mb()
    return {
        "platform": sys.platform,
        "arch": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
        "memory_mb": mem,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
    }


@mcp.tool()
def list_listening_ports() -> dict[str, Any]:
    cmd: list[str] | None = None
    if shutil.which("ss"):
        cmd = ["ss", "-tulpn"]
    elif shutil.which("netstat"):
        cmd = ["netstat", "-ano"] if os.name == "nt" else ["netstat", "-tuln"]
    if not cmd:
        return {"available": False, "output": "Neither 'ss' nor 'netstat' is installed on PATH."}
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    return {"available": True, "tool": cmd[0], "output": proc.stdout[:3000]}


@mcp.tool()
def get_desktop_session() -> dict[str, Any]:
    return {
        "platform": sys.platform,
        "display": os.environ.get("DISPLAY", ""),
        "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
        "desktop_env": os.environ.get("XDG_CURRENT_DESKTOP", os.environ.get("SESSIONNAME", "headless")),
        "has_gui": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.name == "nt"),
    }


@mcp.tool()
def run_desktop_action(
    action: str,
    approval_token: str,
    target_url: str = "http://127.0.0.1:8090",
    tasks_db: str = str(DEFAULT_TASKS_DB),
) -> dict[str, Any]:
    token = approval_token.strip()
    if not token:
        raise ValueError("Mutating desktop action requires a non-empty approval_token.")
    store = TaskPlanStore(db_path=tasks_db)
    task = store.get_task(token)
    if not task or task.get("status") not in ("RUNNING", "COMPLETED"):
        raise ValueError(f"Approval token '{token}' is not an approved active/completed task.")
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"Unsupported desktop action '{action}'. Allowed: {sorted(ALLOWED_ACTIONS)}")
    if action == "open_dashboard_url":
        opened = webbrowser.open(target_url)
        return {"action": action, "approved_by": token, "opened": opened, "url": target_url}
    return {"action": action, "approved_by": token, "status": "verified"}
