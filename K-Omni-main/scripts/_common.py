"""Shared helpers for bootstrap/doctor/start (standard library only)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "ui"
PYTHON_VERSION = "3.12"


def say(tag: str, text: str) -> None:
    print(f"[{tag}] {text}", flush=True)


def which(name: str) -> str | None:
    """Find an executable; on Windows also tries .cmd/.exe shims (npm, npx)."""
    return shutil.which(name) or (shutil.which(name + ".cmd") if os.name == "nt" else None)


def run(argv: list[str], cwd: Path = ROOT, env: dict[str, str] | None = None) -> int:
    say("INFO", "running: " + " ".join(argv))
    return subprocess.run(argv, cwd=str(cwd), env=env, shell=False).returncode


def child_env(**extra: str) -> dict[str, str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "NEXT_TELEMETRY_DISABLED": "1"}
    env.update(extra)
    return env


def is_windows() -> bool:
    return sys.platform == "win32"


def is_wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False
