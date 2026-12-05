"""OMNI desktop launcher: one process serves the static UI and the agent API on loopback, then opens the app window.

This is the entry point for packaged builds (Windows .exe, Linux bundle). It needs no Node.js at runtime:
the UI is the static export in ui/out (`OMNI_EXPORT=1 npm run build`).

Security matches the development setup (scripts/start.py + the Next proxy):
* a fresh random token is created for each launch and kept inside this process;
* the browser calls /api/<path>; this server checks the request is loopback and same-origin, then forwards it
  to /api/agent/<path> with the token added. The token itself never reaches the page.

Usage: omni [--port 0] [--no-window] [--check]
"""
import argparse
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}


def bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def ui_dir() -> Path:
    return bundle_root() / "ui" / "out"


def _hostname(host: str) -> str:
    if host.startswith("["):
        return host[: host.find("]") + 1]
    return host.split(":")[0]


def refusal(headers: dict[str, str], port: int | None = None) -> str | None:
    """Same rules as ui/app/api/[...path]/route.ts. With the server's port known, the Host must name exactly that
    port (SEC-02). These checks stop web pages; the session cookie (agent/session_auth.py) stops local programs."""
    host = headers.get("host", "")
    if _hostname(host).lower() not in LOOPBACK:
        return "requests must target a loopback host"
    if port is not None and host[len(_hostname(host)):] != f":{port}":
        return "requests must target this OMNI port"
    site = headers.get("sec-fetch-site")
    if site and site not in ("same-origin", "none"):
        return "cross-site requests are not allowed"
    origin = headers.get("origin")
    if origin:
        from urllib.parse import urlsplit
        if urlsplit(origin).netloc != host:
            return "cross-origin requests are not allowed"
    return None


class DesktopApp:
    """ASGI wrapper: /api/* -> token-protected /api/agent/*, everything else -> static UI."""

    def __init__(self, api_app, static_dir: Path, token: str, port: int | None = None) -> None:
        self.api, self.static_dir, self.token, self.port = api_app, static_dir, token.encode(), port

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.api(scope, receive, send)
        if scope["type"] != "http":
            return await self.api(scope, receive, send)
        path: str = scope["path"]
        if path.startswith("/api/agent/") or path == "/api/agent":
            return await self.api(scope, receive, send)  # direct calls still need the token, which the page lacks
        if path.startswith("/api/"):
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
            why = refusal(headers, self.port)
            rest = path[len("/api/"):]
            if why or any(p in ("..", ".") or "\\" in p for p in rest.split("/")):
                return await _json(send, 403 if why else 400, why or "bad path")
            new_headers = [(k, v) for k, v in scope["headers"] if k.lower() != b"x-omni-token"]
            new_headers.append((b"x-omni-token", self.token))
            new_scope = dict(scope, path="/api/agent/" + rest, raw_path=("/api/agent/" + rest).encode(),
                             headers=new_headers)
            return await self.api(new_scope, receive, send)
        if path.startswith("/docs") or path.startswith("/openapi"):
            return await _json(send, 404, "not found")
        return await self._static(path, send)

    async def _static(self, path: str, send) -> None:
        rel = path.lstrip("/") or "index.html"
        target = (self.static_dir / rel).resolve()
        root = self.static_dir.resolve()
        if root not in target.parents and target != root:
            return await _json(send, 404, "not found")
        if target.is_dir():
            target = target / "index.html"
        if not target.exists() and (target.with_suffix(".html")).exists():
            target = target.with_suffix(".html")
        if not target.is_file():
            target = root / "404.html" if (root / "404.html").exists() else root / "index.html"
        import mimetypes
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        body = target.read_bytes()
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", ctype.encode()), (b"content-length", str(len(body)).encode()),
                                (b"x-content-type-options", b"nosniff"), (b"cache-control", b"no-cache")]})
        await send({"type": "http.response.body", "body": body})


async def _json(send, status: int, detail: str) -> None:
    import json
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def build_app(token: str, port: int | None = None):
    os.environ["OMNI_API_TOKEN"] = token
    return DesktopApp(agent_api(), ui_dir(), token, port)


def launch_url(port: int) -> str:
    """The URL for the app window: carries a fresh single-use launch code that the page trades for its session
    cookie (SEC-02). Only this process creates codes; it is never printed or logged."""
    from agent import session_auth
    return f"http://127.0.0.1:{port}/?launch={session_auth.sessions.issue_launch_code()}"


def agent_api():
    """Only the agent API (/api/agent/*). The legacy control plane (dashboard.app, litellm) is not part of the app."""
    from agent.app import create_app  # imported after the token is set; same app as the source run (SEC-01)
    return create_app()


def serve(port: int, token: str):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(build_app(token, port), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return server, thread
        if not thread.is_alive():
            break
        time.sleep(0.05)
    raise RuntimeError("OMNI server did not start")


WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
WEBVIEW2_KEYS = (  # Evergreen runtime registration (machine-wide 64/32-bit, per-user)
    (r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}", "HKLM"),
    (r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}", "HKLM"),
    (r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}", "HKCU"),
)


def webview2_version() -> str | None:
    """Installed Microsoft Edge WebView2 runtime version on Windows; None if missing (or not Windows)."""
    if sys.platform != "win32":
        return None
    import winreg
    for key, hive in WEBVIEW2_KEYS:
        root = winreg.HKEY_LOCAL_MACHINE if hive == "HKLM" else winreg.HKEY_CURRENT_USER
        try:
            with winreg.OpenKey(root, key) as k:
                version = str(winreg.QueryValueEx(k, "pv")[0])
                if version and version != "0.0.0.0":
                    return version
        except OSError:
            continue
    return None


def explain_missing_window(reason: str) -> None:
    """Tell the user why OMNI opens in the browser instead of its own window (review E10)."""
    if sys.platform == "win32":
        import ctypes
        text = ("OMNI's window needs the Microsoft Edge WebView2 Runtime, which is not installed on this PC.\n\n"
                "OMNI will open in your web browser for now. Open the Microsoft download page to install WebView2?")
        if reason != "webview2":
            text = (f"OMNI's app window could not start ({reason[:200]}).\n\n"
                    "OMNI will open in your web browser instead. Open the WebView2 download page?")
        yes = ctypes.windll.user32.MessageBoxW(None, text, "OMNI", 0x04 | 0x30) == 6  # MB_YESNO | MB_ICONWARNING
        if yes:
            webbrowser.open(WEBVIEW2_URL)
    else:
        print(f"[WARN] app window unavailable ({reason}). Install the GTK WebKit2 package for your distribution "
              "(e.g. gir1.2-webkit2-4.1 on Debian/Ubuntu/Kali); opening the browser for now.", file=sys.stderr, flush=True)


def window_folder_picker(window):
    """Folder chooser shown by the app window, for the API's /pick-folder (review E3)."""
    import webview  # type: ignore[import-not-found]

    def pick(start: str) -> str | None:
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        chosen = window.create_file_dialog(kind, directory=start or "")
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]
    return pick


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="omni", description="OMNI local coding agent")
    ap.add_argument("--port", type=int, default=int(os.environ.get("OMNI_PORT", "0")), help="0 = pick a free port")
    ap.add_argument("--no-window", action="store_true", help="open in the default browser instead of an app window")
    ap.add_argument("--check", action="store_true", help="start, verify the UI and API answer, then exit")
    if sys.stdout is None or sys.stderr is None:  # windowed build (no console): log to the config folder
        from agent.settings import config_dir
        config_dir().mkdir(parents=True, exist_ok=True)
        log = open(config_dir() / "omni.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    args = ap.parse_args(argv)
    if not (ui_dir() / "index.html").exists():
        print(f"[ERR] UI files missing at {ui_dir()}; build them with: OMNI_EXPORT=1 npm run build", file=sys.stderr)
        return 1
    port = args.port or free_port()
    server, _ = serve(port, secrets.token_urlsafe(32))
    url = f"http://127.0.0.1:{port}"
    if args.check:
        import json
        import urllib.request
        page = urllib.request.urlopen(url + "/", timeout=10).read()
        code = launch_url(port).rsplit("=", 1)[1]
        start = urllib.request.Request(url + "/api/session/start", data=json.dumps({"code": code}).encode(),
                                       headers={"content-type": "application/json", "x-omni-request": "1"})
        cookie = urllib.request.urlopen(start, timeout=10).headers["set-cookie"].split(";", 1)[0]
        req = urllib.request.Request(url + "/api/health", headers={"cookie": cookie})
        health = json.loads(urllib.request.urlopen(req, timeout=30).read())
        print(json.dumps({"ok": b"<html" in page.lower(), "ollama": health.get("ollama")}, default=str))
        server.should_exit = True
        return 0
    print(f"[OK] OMNI is running at {url}", flush=True)
    try:
        if args.no_window:
            raise ImportError("window disabled")
        if sys.platform == "win32" and webview2_version() is None:
            raise RuntimeError("webview2")
        import webview  # type: ignore[import-not-found]

        from agent import desktop_bridge
        window = webview.create_window("OMNI", launch_url(port), width=1280, height=840, min_size=(820, 560))
        desktop_bridge.set_folder_picker(window_folder_picker(window))
        webview.start()
        desktop_bridge.set_folder_picker(None)
    except Exception as exc:  # no pywebview / no GUI backend: use the browser
        if not args.no_window:
            print(f"[WARN] app window unavailable ({exc}); opening the browser", flush=True)
            explain_missing_window(str(exc))
        webbrowser.open(launch_url(port))
        print("[INFO] press Ctrl+C to stop OMNI", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    server.should_exit = True
    return 0


if __name__ == "__main__":
    sys.exit(main())
