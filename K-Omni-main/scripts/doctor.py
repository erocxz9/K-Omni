"""Diagnose the OMNI environment. Read-only: it never installs or changes anything.

Usage: python scripts/doctor.py   (exit code 1 if a required component is missing)
"""
import json
import os
import platform
import subprocess
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import ROOT, UI_DIR, is_wsl, say, which  # noqa: E402


def version_of(exe: str, *args: str) -> str:
    try:
        out = subprocess.run([exe, *args], capture_output=True, text=True, timeout=15, shell=False)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


def total_ram_gb() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MemStatus()
            m.dwLength = ctypes.sizeof(MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return None


def check_ollama() -> bool:
    base = os.environ.get("OLLAMA_API_BASE", "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(base + "/api/version", timeout=5) as r:
            ver = json.loads(r.read()).get("version", "?")
        with urllib.request.urlopen(base + "/api/tags", timeout=5) as r:
            models = [m["name"] for m in json.loads(r.read()).get("models", [])]
    except (OSError, ValueError) as exc:
        say("ERR", f"Ollama not reachable at {base} ({exc}). Start the Ollama app or 'ollama serve'.")
        return False
    say("OK", f"Ollama {ver} at {base}")
    if models:
        say("OK", "installed models: " + ", ".join(models))
    else:
        say("WARN", "no models installed. Pull one from OMNI's settings, or run: ollama pull qwen3.5:4b")
    return True


def main() -> int:
    ok = True
    osname = f"{platform.system()} {platform.release()}" + (" (WSL)" if is_wsl() else "")
    say("INFO", f"OS: {osname}, Python {platform.python_version()}, project: {ROOT}")
    ram = total_ram_gb()
    if ram is not None:
        say("OK" if ram >= 7.5 else "WARN", f"RAM: {ram:.1f} GB" + ("" if ram >= 7.5 else " (below the 8 GB baseline; use 2B-4B models)"))
    if sys.version_info < (3, 11):
        say("ERR", "Python 3.11+ is required")
        ok = False
    for tool, required, hint in (("uv", True, "https://docs.astral.sh/uv/ (installs Python 3.12 and dependencies)"),
                                 ("node", True, "Node.js 20+ from https://nodejs.org (needed for the UI)"),
                                 ("npm", True, "comes with Node.js"),
                                 ("git", False, "Git for Windows / your distro's git (needed for git tools and undo history)"),
                                 ("ollama", False, "https://ollama.com/download (the API check below is what matters)"),
                                 ("docker", False, "optional: only for OMNI_ENABLE_DOCKER container checks")):
        exe = which(tool)
        if exe:
            say("OK", f"{tool}: {version_of(exe, '--version') or exe}")
        else:
            say("ERR" if required else "WARN", f"{tool} not found. {hint}")
            ok = ok and not required
    ok = check_ollama() and ok
    venv = ROOT / ".venv"
    say("OK" if venv.exists() else "WARN", "Python environment " + ("present" if venv.exists() else "missing: run scripts/bootstrap"))
    built = (UI_DIR / ".next" / "BUILD_ID").exists()
    deps = (UI_DIR / "node_modules").exists()
    say("OK" if built else "WARN", "UI " + ("built" if built else ("not built: run scripts/bootstrap" if deps else "dependencies missing: run scripts/bootstrap")))
    say("OK" if ok else "ERR", "ready" if ok else "fix the [ERR] items above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
