"""Start OMNI from source: the native window (omni_desktop.py).

`--web`, `--dev` and `--no-window` start the earlier web page instead: Python backend + Next.js UI on loopback only. A fresh random token is generated each launch and shared only with the two child processes,
so other programs and web pages cannot drive the agent API.

Usage: python scripts/start.py [--web] [--dev] [--no-window] [--port 3210] [--backend-port 8090]
Environment: OMNI_UI_PORT, OMNI_BACKEND_PORT, OLLAMA_API_BASE.
"""
import argparse
import os
import secrets
import socket
import subprocess
import sys
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import PYTHON_VERSION, ROOT, UI_DIR, child_env, say, which  # noqa: E402


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait_port(port: int, proc: subprocess.Popen, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return False
        if not port_free(port):
            return True
        time.sleep(0.3)
    return False


def backend_cmd(port: int) -> list[str]:
    # agent.app serves only the token-protected agent API (SEC-01)
    uv = which("uv")
    if (ROOT / ".venv").exists() and uv:
        return [uv, "run", "--frozen", "--python", PYTHON_VERSION, "python", "-m", "uvicorn", "agent.app:app",
                "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    return [sys.executable, "-m", "uvicorn", "agent.app:app", "--host", "127.0.0.1", "--port", str(port),
            "--log-level", "warning"]


def ui_cmd(port: int, dev: bool) -> list[str] | None:
    npm = which("npm")
    if not npm:
        return None
    if dev or not (UI_DIR / ".next" / "BUILD_ID").exists():
        return [npm, "run", "dev", "--", "-H", "127.0.0.1", "-p", str(port)]
    return [npm, "run", "start", "--", "-H", "127.0.0.1", "-p", str(port)]


def open_window(url: str, use_window: bool) -> None:
    if use_window:
        try:
            import webview  # type: ignore[import-not-found]
            webview.create_window("OMNI", url, width=1280, height=840, min_size=(820, 560))
            webview.start()
            return
        except Exception as exc:  # pywebview missing or no GUI backend: fall back to the browser
            say("WARN", f"native window unavailable ({exc}); opening the browser instead")
    webbrowser.open(url)
    say("INFO", "press Ctrl+C to stop OMNI")
    while True:
        time.sleep(3600)


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            if os.name == "nt":  # npm spawns node children; end the whole tree
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, shell=False)
            else:
                p.terminate()
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description="Start OMNI")
    ap.add_argument("--web", action="store_true", help="the earlier window, which shows a web page (needs Node.js and the web extra)")
    ap.add_argument("--dev", action="store_true", help="run the UI in development mode (hot reload)")
    ap.add_argument("--no-window", action="store_true", help="open in the default browser instead of a window")
    ap.add_argument("--port", type=int, default=int(os.environ.get("OMNI_UI_PORT", "3210")))
    ap.add_argument("--backend-port", type=int, default=int(os.environ.get("OMNI_BACKEND_PORT", "8090")))
    args = ap.parse_args()
    if not (args.web or args.dev or args.no_window):
        return subprocess.call([sys.executable, str(ROOT / "omni_desktop.py")])

    for port in (args.port, args.backend_port):
        if not port_free(port):
            say("ERR", f"port {port} is already in use (is OMNI already running?)")
            return 1
    ui = ui_cmd(args.port, args.dev)
    if ui is None:
        say("ERR", "npm not found; install Node.js 20+ and run scripts/bootstrap")
        return 1

    env = child_env(OMNI_API_TOKEN=secrets.token_urlsafe(32), OMNI_BACKEND_PORT=str(args.backend_port),
                    OMNI_UI_PORT=str(args.port))
    # SEC-02: a single-use launch code for the window's session cookie. Only the backend gets it (to accept it)
    # and only the window URL carries it; the UI server never sees it. It is not printed.
    launch_code = secrets.token_urlsafe(32)
    env.pop("OMNI_LAUNCH_CODE", None)  # never inherited by the UI server
    backend_env = {**env, "OMNI_LAUNCH_CODE": launch_code}
    procs: list[subprocess.Popen] = []
    try:
        say("INFO", f"starting backend on 127.0.0.1:{args.backend_port}")
        procs.append(subprocess.Popen(backend_cmd(args.backend_port), cwd=str(ROOT), env=backend_env, shell=False))
        if not wait_port(args.backend_port, procs[0], 60):
            say("ERR", "backend did not start; run scripts/doctor.py")
            return 1
        say("INFO", f"starting UI on 127.0.0.1:{args.port}")
        procs.append(subprocess.Popen(ui, cwd=str(UI_DIR), env=env, shell=False))
        if not wait_port(args.port, procs[1], 120):
            say("ERR", "UI did not start; run scripts/bootstrap")
            return 1
        url = f"http://127.0.0.1:{args.port}"
        say("OK", f"OMNI is running at {url}")
        open_window(f"{url}/?launch={launch_code}", not args.no_window)
    except KeyboardInterrupt:
        pass
    finally:
        stop(procs)
        say("INFO", "OMNI stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
