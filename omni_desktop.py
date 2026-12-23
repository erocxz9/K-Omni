"""OMNI desktop launcher: starts or finds the background core, then opens the native window (agent/qt_app, D-055).

This is the entry point for source runs and packaged builds. The core is a separate process, one per user, so tasks outlive
the window. The window talks to it over loopback:
* a fresh random token is created for each core and kept inside its process;
* a client calls /api/<path>; the core checks the request is loopback and same-origin, then forwards it to /api/agent/<path>
  with the token added. The token itself never reaches the client.

Usage: omni [--port 0] [--check] [--core] [--install | --uninstall]

`--web` opens the earlier window, a web page in WebView2 or WebKitGTK, and `--no-window` that page in a browser. Both are for
source runs only (they need `ui/out` and the `web` extra) and go once the native window has been accepted. OMNI never falls
back to them on its own.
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
        if not target.is_file():   # the packaged app has no web page
            return await _json(send, 404, "not found")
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
    """Only the agent API (/api/agent/*)."""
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


def core_lock():
    from agent.proclock import FileLock, lock_dir
    return FileLock(lambda: lock_dir() / "core.lock")


def core_info_path() -> Path:
    from agent.proclock import lock_dir
    return lock_dir() / "core.json"


def window_lock():
    """Held by each open app window for its lifetime (the OS frees it if the window crashes); the core stays up while
    any is held."""
    from agent.proclock import FileLock, lock_dir
    return FileLock(lambda: lock_dir() / f"window-{os.getpid()}.lock")


def windows_open() -> int:
    from agent.proclock import FileLock, lock_dir
    count = 0
    for path in lock_dir().glob("window-*.lock"):
        probe = FileLock(lambda p=path: p)
        if probe.try_acquire():   # nobody holds it: that window is gone
            probe.release()
            try:
                path.unlink(missing_ok=True)
            except OSError:   # Windows: a window is opening this file right now
                count += 1
        else:
            count += 1
    return count


def hold_window_lock(timeout: float = 5.0):
    """Take this window's lock and make sure the core can see it: windows_open() may probe or delete the file between
    our open and our lock, which would leave us holding a lock on a deleted file."""
    lock, end = window_lock(), time.time() + timeout
    while time.time() < end:
        if lock.try_acquire():
            try:
                if os.path.samestat(os.fstat(lock._fh.fileno()), os.stat(lock._path())):
                    return lock
            except OSError:
                pass
            lock.release()
        time.sleep(0.02)
    return lock


def core_busy() -> bool:
    """A window is open or a task is unfinished: the core must keep running."""
    from agent import api
    from agent.store import UNFINISHED
    return windows_open() > 0 or any(s.status in UNFINISHED for s in list(api.manager.sessions.values()))


def core_key_path() -> Path:
    """The per-user attach key (R3, owner decision): readable only by this user. A window that can read it may attach."""
    from agent.proclock import lock_dir
    return lock_dir() / "core.key"


def _write_private(path: Path, text: str) -> None:
    path.unlink(missing_ok=True)   # O_EXCL after unlink: never write through a planted file or link
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # Windows: the per-user config folder's ACL
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def running_core() -> dict | None:
    """The running core's port and pid, or None. The OS lock decides, not the file, so a crashed core never counts.
    {} means a core holds the lock but has not written its port yet."""
    import json
    lock = core_lock()
    if lock.try_acquire():
        lock.release()
        return None
    try:
        return json.loads(core_info_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run_core(port: int) -> int:
    """Serve the UI and agent API with no window until stopped. Only the port and pid are written to disk."""
    import json
    lock, end = core_lock(), time.time() + 1
    while not (held := lock.try_acquire()) and time.time() < end:   # a window's running_core() probe holds it briefly
        time.sleep(0.02)
    if not held:
        info = running_core() or {}
        print(f"[ERR] an OMNI core is already running (port {info.get('port', '?')})", file=sys.stderr, flush=True)
        return 2
    try:
        core_info_path().unlink(missing_ok=True)   # a crashed core leaves its file: never point readers at it
        port = port or free_port()
        server, thread = serve(port, secrets.token_urlsafe(32))
        from agent import session_auth
        key = secrets.token_urlsafe(32)
        session_auth.sessions.set_attach_key(key)
        _write_private(core_key_path(), key)       # before core.json: a reader that sees the port finds the key
        core_info_path().write_text(json.dumps({"port": port, "pid": os.getpid(), "started": time.time()}),
                                    encoding="utf-8")
        print(f"[OK] OMNI core running at http://127.0.0.1:{port}", flush=True)
        from agent import desktop_bridge
        quit_now = threading.Event()

        def stop_accepting() -> None:   # before the server stops: a new window must wait for the next core
            session_auth.sessions.set_attach_key("")
            try:
                core_info_path().unlink(missing_ok=True)
            except OSError:   # Windows: a window is reading it right now; its attach is refused anyway
                pass

        def on_quit() -> None:
            stop_accepting()
            quit_now.set()
        desktop_bridge.set_quit(on_quit)
        idle_limit, last_busy = float(os.environ.get("OMNI_CORE_IDLE_SECONDS", "600")), time.time()
        try:
            while thread.is_alive() and not quit_now.wait(1):
                if core_busy():
                    last_busy = time.time()
                elif idle_limit > 0 and time.time() - last_busy > idle_limit:
                    session_auth.sessions.set_attach_key("")   # no new window from here on...
                    if core_busy():                            # ...unless one arrived just before that
                        session_auth.sessions.set_attach_key(key)
                        continue
                    print("[INFO] no window and no running task: the core stops", flush=True)
                    break
        except KeyboardInterrupt:
            pass
        desktop_bridge.set_quit(None)
        stop_accepting()
        server.should_exit = True
        thread.join(10)
    finally:
        core_info_path().unlink(missing_ok=True)
        core_key_path().unlink(missing_ok=True)
        lock.release()
    return 0


def core_state(pid: int) -> str:
    """What happened to the core this window attached to: "running", "quit" (it stopped cleanly and removed its
    files, or a newer core replaced it) or "crashed" (the OS freed its lock but its core.json is left behind)."""
    info = running_core()
    if info is None:
        return "crashed" if core_info_path().exists() else "quit"
    return "running" if not info or info.get("pid") == pid else "quit"


def follow_core(pid: int, on_quit, on_crash, every: float = 2.0) -> None:
    """Wait until the core stops, then tell the window (runs on its own thread for the window's life)."""
    while (state := core_state(pid)) == "running":
        time.sleep(every)
    (on_quit if state == "quit" else on_crash)()


CRASHED_HTML = ("<body style='font-family:sans-serif;padding:2em'><h3>OMNI stopped unexpectedly</h3>"
                "<p>Close this window and open OMNI again. Tasks that were running are marked interrupted in the task "
                "list; nothing is re-run on its own. Details are in core.log in the OMNI config folder.</p></body>")


def attach_url(info: dict) -> str:
    """Trade the per-user key for a one-time launch code; the window opens this URL like a fresh launch."""
    import json
    import urllib.request
    port = info["port"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/session/attach",
                                 data=json.dumps({"key": core_key_path().read_text(encoding="utf-8")}).encode(),
                                 headers={"content-type": "application/json", "x-omni-request": "1"})
    code = json.loads(urllib.request.urlopen(req, timeout=10).read())["code"]
    return f"http://127.0.0.1:{port}/?launch={code}"


CORE_COMMAND: list[str] | None = None   # Linux: set in the window's process, which runs in the system's Python


def in_appimage() -> bool:
    here = os.environ.get("APPDIR", "")
    return bool(getattr(sys, "frozen", False) and here and os.environ.get("APPIMAGE")
                and Path(sys.executable).resolve().is_relative_to(Path(here).resolve()))


def own_command() -> list[str]:
    """How to start this program again."""
    if CORE_COMMAND:
        return CORE_COMMAND
    if in_appimage():   # the core gets a mount of its own: this window's goes away when the window closes
        return [os.environ["APPIMAGE"]]
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]


SYSTEM_PYTHON = "/usr/bin/python3"
WINDOW_CHECK = """import sys, gi
gi.require_version('Gtk', '3.0')
try:
    gi.require_version('WebKit2', '4.1')
except ValueError:
    gi.require_version('WebKit2', '4.0')
from gi.repository import Gdk, Gtk, WebKit2
sys.exit('Python 3.11 or newer is needed' if sys.version_info < (3, 11) else None if Gdk.Display.get_default() else 'no display')
"""
WINDOW_START = """import json, sys
paths, core, args = map(json.loads, sys.argv[1:4])
sys.path[:0] = paths
from gi.repository import GLib
GLib.set_prgname('omni')
import omni_desktop
omni_desktop.CORE_COMMAND = core
sys.exit(omni_desktop.main(args))
"""


def outside_env() -> dict[str, str]:
    """The environment for the system's own programs: without what PyInstaller sets for the packaged app, or they would
    load its libraries instead of theirs."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k != "LD_LIBRARY_PATH_ORIG"}
    if getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH_ORIG"]
    return env


def window_in_system_python(args: list[str]) -> str:
    """Linux: continue as the app window in the system's Python, which has the GTK and WebKit bindings that belong to the
    distribution (ours cannot load them). The core keeps running in our own Python. Returns, with the reason, only if
    there can be no window; -I keeps the user's own Python packages and settings out."""
    import json
    import subprocess
    env = outside_env()
    try:
        check = subprocess.run([SYSTEM_PYTHON, "-I", "-c", WINDOW_CHECK], env=env, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    if check.returncode:
        return (check.stderr.strip().splitlines() or ["GTK is not usable"])[-1]
    paths = [str(bundle_root())]
    if not getattr(sys, "frozen", False):
        import webview  # type: ignore[import-not-found]
        paths.append(str(Path(webview.__file__).resolve().parents[1]))
    sys.stdout.flush()
    os.execve(SYSTEM_PYTHON, [SYSTEM_PYTHON, "-I", "-c", WINDOW_START, *map(json.dumps, (paths, own_command(), args))], env)


def start_core_process(env: dict | None = None):
    """Start a core in the background, detached from this window, so it outlives the window."""
    import subprocess
    from agent.settings import config_dir
    cmd = [*own_command(), "--core"]
    detach = ({"creationflags": 0x00000008 | 0x00000200} if os.name == "nt"   # DETACHED_PROCESS | NEW_PROCESS_GROUP
              else {"start_new_session": True})
    config_dir().mkdir(parents=True, exist_ok=True)
    with open(config_dir() / "core.log", "ab") as log:
        return subprocess.Popen(cmd, env=env or (outside_env() if in_appimage() else None), stdin=subprocess.DEVNULL, stdout=log,
                                stderr=log, close_fds=True, cwd=str(config_dir()), **detach)   # never keeps the app's folder in use


def core_url(env: dict | None = None, timeout: float = 60.0) -> str:
    """The URL for a new app window: attach to the running core, starting one first if none runs. A core that is
    just stopping refuses the attach; then wait for it to go and start the next one."""
    import urllib.error
    started, end = None, time.time() + timeout
    while time.time() < end:
        info = running_core()
        if info is None and (started is None or started.poll() is not None):
            started = start_core_process(env)
        elif info and info.get("port") and core_key_path().is_file():
            try:
                return attach_url(info)
            except urllib.error.HTTPError as exc:
                if exc.code != 401:   # e.g. 503: the audit log could not record the attach
                    raise
            except OSError:
                pass
        time.sleep(0.1)
    raise RuntimeError("the OMNI core did not start; see core.log in the OMNI config folder")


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
              "(python3-gi and gir1.2-webkit2-4.1 on Debian/Ubuntu/Kali); opening the browser for now.", file=sys.stderr, flush=True)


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


STARTING_HTML = ("<style>:root{color-scheme:light dark}</style><body style='font-family:sans-serif;display:flex;align-items:center;justify-content:center;"
                 "height:90vh;color:gray'><p>Starting OMNI…</p></body>")


def window_state_path() -> Path:
    from agent.settings import config_dir
    return config_dir() / "window.json"


def saved_window(screens) -> dict:
    """Size and place of the last window, as create_window arguments. Anything missing, damaged or off every screen (a
    monitor was unplugged) falls back to the defaults. Never larger than the screen: the buttons are at the bottom."""
    import json
    out = {"width": 1280, "height": 840}

    def fit(screen) -> None:
        out["width"] = max(820, min(out["width"], int(screen.width / scale)))
        out["height"] = max(560, min(out["height"], int(screen.height / scale) - 90))   # title bar and taskbar
    scale = 1.0
    if sys.platform == "win32":   # sizes are in units of the display scale there, screens in pixels
        import ctypes
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
    if screens:
        fit(screens[0])
    try:
        s = json.loads(window_state_path().read_text(encoding="utf-8"))
        width, height, x, y = (int(s[k]) for k in ("width", "height", "x", "y"))
        out["maximized"] = s.get("maximized") is True
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return out
    if 820 <= width <= 10000 and 560 <= height <= 10000:
        out.update(width=width, height=height)
        # the title bar must be reachable: its middle has to be on some screen
        on = next((m for m in screens if m.x <= x + width // 2 < m.x + m.width and m.y <= y < m.y + m.height - 40), None)
        if on:
            out.update(x=x, y=y)
        if on or screens:
            fit(on or screens[0])
    return out


def remember_window(window, maximized: bool) -> None:
    import json
    gtk = getattr(window, "native", None)
    if hasattr(gtk, "get_size"):   # Linux: pywebview's own properties wait for the event loop, which is in this call now
        (width, height), (x, y) = gtk.get_size(), gtk.get_position()
    else:
        width, height, x, y = window.width, window.height, window.x, window.y
    if not maximized and width < 400:   # closed while minimised: Windows reports a tiny window far off screen
        return
    if maximized:   # keep the size to go back to
        kept = saved_window([])
        state = {"width": kept["width"], "height": kept["height"], "x": 0, "y": 0}
    else:
        state = {"width": width, "height": height, "x": x, "y": y}
    try:
        window_state_path().write_text(json.dumps({**state, "maximized": maximized}), encoding="utf-8")
    except OSError:
        pass   # a convenience only


def flash_taskbar(window) -> None:
    """Flash OMNI's taskbar button until the user looks. Does nothing if the window is in front."""
    if sys.platform.startswith("linux"):
        from gi.repository import GLib  # type: ignore[import-not-found]

        def ask() -> None:   # on GTK's own thread
            gtk = window.native
            if not gtk.is_active():
                gtk.set_urgency_hint(True)
                seen = gtk.connect("focus-in-event", lambda *_: (gtk.set_urgency_hint(False), gtk.disconnect(seen)) and None)
        GLib.idle_add(ask)
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("size", w.UINT), ("window", w.HWND), ("flags", w.DWORD), ("count", w.UINT), ("timeout", w.DWORD)]
    handle = int(window.native.Handle.ToInt64())
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = w.HWND
    if user32.GetForegroundWindow() != handle:
        info = Info(ctypes.sizeof(Info), handle, 0x3 | 0xC, 0, 0)   # window and taskbar, until it comes to the front
        user32.FlashWindowEx(ctypes.byref(info))


class NativeApi:
    """What the page may call in the app window (window.pywebview.api): the folder dialog, and asking for attention.
    pywebview does not expose names starting with "_", so the window object itself stays out of the page's reach."""

    def __init__(self, attention=None) -> None:
        self._attention = attention

    def attention(self) -> None:
        if self._attention:
            self._attention()

    def pick_folder(self, start: str = "") -> str | None:
        from agent import desktop_bridge
        return desktop_bridge.pick_folder(str(start or ""))


def run_setup(remove: bool, quiet: bool) -> int:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        print("[ERR] --install and --uninstall are for the packaged Windows app", file=sys.stderr, flush=True)
        return 2
    import ctypes
    from agent import windows_install

    def box(text: str, kind: int) -> int:
        print(text, flush=True)
        return 1 if quiet else ctypes.windll.user32.MessageBoxW(None, text, "OMNI", kind)
    if remove and not quiet and box("Remove OMNI from this computer?\n\nYour settings, chats and task history are kept.", 0x4 | 0x20) != 6:
        return 1
    try:
        if running_core() is not None or windows_open():
            raise RuntimeError("OMNI is running. Close it with File > Quit OMNI, then try again.")
        if remove:
            windows_install.uninstall()
            box("OMNI was removed. Your settings and history are kept.", 0x40)
        else:
            exe = windows_install.install(Path(sys.executable).parent, (bundle_root() / "VERSION").read_text(encoding="utf-8"))
            if not quiet and box(f"OMNI is installed, with an entry in the Start menu.\n\n{exe}\n\nOpen it now?", 0x4 | 0x40) == 6:
                import subprocess
                subprocess.Popen([str(exe)], cwd=str(exe.parent), env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, close_fds=True)
        return 0
    except Exception as exc:   # a full disk, a file in use, OMNI still running: say so and leave things as they are
        box(f"Not {'removed' if remove else 'installed'}: {exc}", 0x30)
        return 1


def version() -> str:
    try:
        return (bundle_root() / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        import tomllib
        return tomllib.loads((bundle_root() / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def app_icon() -> Path:
    return next(p for p in (bundle_root() / "favicon.ico", bundle_root() / "ui/app/favicon.ico") if p.exists())


def native_window() -> int:
    """The app. If it cannot open, it says why; it never opens a web page instead."""
    try:
        from agent.qt_app import app
    except ImportError as exc:
        print(f"[ERR] OMNI's window cannot start: {exc}", file=sys.stderr, flush=True)
        return 1
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("[ERR] OMNI's window needs a graphical desktop; in a terminal use: omni-agent tui --textual", file=sys.stderr, flush=True)
        return 1

    def attach() -> tuple[str, int | None]:
        return core_url(), (running_core() or {}).get("pid")
    presence = hold_window_lock()   # tells the core a window is open
    try:
        return app.run(version(), app_icon(), attach, follow_core)
    finally:
        presence.release()


def self_check(port: int) -> int:
    """The core answers and the real window, drawn without a display, loads from it."""
    import json
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from agent.qt_app import app
    server, _ = serve(port, secrets.token_urlsafe(32))
    from agent import ollama_admin
    ok = app.check(launch_url(port), app_icon())
    print(json.dumps({"ok": ok, "ollama": ollama_admin.health()}, default=str), flush=True)
    server.should_exit = True
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="omni", description="OMNI local coding agent")
    ap.add_argument("--port", type=int, default=int(os.environ.get("OMNI_PORT", "0")), help="0 = pick a free port")
    ap.add_argument("--no-window", action="store_true", help="source runs: the earlier web page, in the default browser")
    ap.add_argument("--web", action="store_true", help="source runs: the earlier window, which shows a web page")
    ap.add_argument("--check", action="store_true", help="start, verify that the core and the window work, then exit")
    ap.add_argument("--core", action="store_true", help="run only the core (no window), one per user")
    ap.add_argument("--install", action="store_true", help="Windows app: install for this user, with a Start menu entry")
    ap.add_argument("--uninstall", action="store_true", help="Windows app: remove the installed app; settings and history stay")
    ap.add_argument("--quiet", action="store_true", help="with --install or --uninstall: no message boxes")
    if sys.stdout is None or sys.stderr is None:  # windowed build (no console): log to the config folder
        from agent.settings import config_dir
        config_dir().mkdir(parents=True, exist_ok=True)
        log = open(config_dir() / "omni.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    args = ap.parse_args(argv)
    if args.install or args.uninstall:
        return run_setup(args.uninstall, args.quiet)
    if args.core:
        return run_core(args.port)
    if args.check:
        return self_check(args.port or free_port())
    if not (args.web or args.no_window):
        return native_window()
    return web_window(args, argv)


def web_window(args: argparse.Namespace, argv: list[str] | None) -> int:
    """The earlier desktop window (D-054), kept until the native one has been accepted."""
    if not (ui_dir() / "index.html").exists():
        print(f"[ERR] UI files missing at {ui_dir()}; build them with: OMNI_EXPORT=1 npm run build", file=sys.stderr)
        return 1
    no_window = ""
    if sys.platform.startswith("linux") and not args.no_window and CORE_COMMAND is None:
        no_window = window_in_system_python(sys.argv[1:] if argv is None else argv)   # does not return if it works
    presence = hold_window_lock()   # tells the core a window is open
    try:
        if args.no_window:
            raise ImportError("window disabled")
        if sys.platform == "win32" and webview2_version() is None:
            raise RuntimeError("webview2")
        if no_window:
            raise RuntimeError(no_window)
        import webview  # type: ignore[import-not-found]

        from agent import desktop_bridge
        window = webview.create_window("OMNI", html=STARTING_HTML, min_size=(820, 560),
                                       js_api=NativeApi(lambda: flash_taskbar(window)), **saved_window(webview.screens))
        maximized = threading.Event()
        window.events.maximized += maximized.set
        window.events.restored += maximized.clear
        window.events.closing += lambda: remember_window(window, maximized.is_set())
        desktop_bridge.set_folder_picker(window_folder_picker(window))

        def load() -> None:   # the window shows "Starting OMNI" until the core answers (R3 readiness screen)
            import html
            try:
                window.load_url(core_url())   # attach to the running core, or start one; it outlives this window
            except Exception as exc:
                window.load_html(f"<body style='font-family:sans-serif;padding:2em'><h3>OMNI could not start</h3>"
                                 f"<p>{html.escape(str(exc))}</p></body>")
                return
            pid = (running_core() or {}).get("pid")
            if pid:   # Quit (from any window) closes this window too; a crash says so instead of a dead page
                threading.Thread(target=follow_core, args=(pid, window.destroy,
                                                           lambda: window.load_html(CRASHED_HTML)), daemon=True).start()
        webview.start(load, icon=str(app_icon()))
        desktop_bridge.set_folder_picker(None)
    except Exception as exc:  # no pywebview / no GUI backend: use the browser
        if not args.no_window:
            print(f"[WARN] app window unavailable ({exc}); opening the browser", flush=True)
            explain_missing_window(str(exc))
        try:
            url = core_url()
        except Exception as err:
            print(f"[ERR] {err}", file=sys.stderr, flush=True)
            return 1
        print(f"[OK] OMNI is running at {url.split('/?')[0]}", flush=True)
        webbrowser.open(url)
        print("[INFO] press Ctrl+C when you are done; running tasks continue in the background", flush=True)
        pid = (running_core() or {}).get("pid")
        try:   # holds the window lock, so the core stays up while the browser tab is in use; ends with the core
            follow_core(pid, lambda: print("[INFO] OMNI was quit", flush=True),
                        lambda: print("[ERR] the OMNI core stopped unexpectedly; see core.log", flush=True))
        except KeyboardInterrupt:
            pass
    finally:
        presence.release()
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()   # packaged app: a search process starts omni again (agent/search.py)
    sys.exit(main())
