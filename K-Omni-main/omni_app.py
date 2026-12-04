import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
import uvicorn
from dashboard.app import app

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8090


def get_bundle_root() -> Path:
    """Return read-only bundled asset root (PyInstaller _MEIPASS or repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent


def get_runtime_dir() -> Path:
    """Return writable runtime directory for SQLite DBs and workspace artifacts."""
    override = os.environ.get("OMNI_RUNTIME_DIR", "").strip()
    if override:
        base = Path(override).expanduser().resolve()
    elif getattr(sys, "_MEIPASS", None):
        base = Path.home() / ".omni"
    else:
        base = Path(__file__).resolve().parent
    (base / "memory" / "sqlite").mkdir(parents=True, exist_ok=True)
    (base / "workspace").mkdir(parents=True, exist_ok=True)
    return base


def is_port_open(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def start_server_background(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> threading.Thread | None:
    if is_port_open(host, port):
        return None
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(40):
        if is_port_open(host, port):
            break
        time.sleep(0.1)
    return thread


def launch_ui(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, headless: bool = False) -> str:
    get_bundle_root()
    get_runtime_dir()
    start_server_background(host=host, port=port)
    url = f"http://{host}:{port}"
    if headless or os.environ.get("OMNI_HEADLESS") == "1":
        return url
    try:
        import webview  # type: ignore[import-not-found]
        webview.create_window("OMNI Control Plane", url, width=1280, height=820)
        webview.start()
    except Exception:
        webbrowser.open(url)
    return url


if __name__ == "__main__":
    target = launch_ui()
    print(f"OMNI Control Plane running at {target}")
