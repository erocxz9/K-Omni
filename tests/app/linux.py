"""Linux: finds the controls through AT-SPI, the accessibility interface of the desktop, and uses them with mouse and keys. Needs the system's
python3 with its `gi` package, and xdotool (Debian, Kali: python3-gi gir1.2-atspi-2.0 at-spi2-core xdotool)."""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

SYSTEM = "linux"
FOLDER_DIALOG = "Choose a project folder", ("Directory:", "edit"), ("Choose", "button")   # window, field, button
ROLES = {"button": ("push button", "button"), "edit": ("text", "entry", "paragraph"), "choice": ("combo box",),
         "item": ("list item", "table cell"), "check": ("check box",), "menu": ("menu item", "menu", "check menu item"),
         "tab": ("page tab",), "window": ("frame", "dialog", "alert", "window", "filler")}
Atspi = STATE = GError = None   # loaded by Driver: the list itself can be read without a desktop


class Driver:
    def __init__(self) -> None:
        global Atspi, STATE, GError
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi as found, GLib
        Atspi, STATE, GError = found, found.StateType, GLib.GError

    def _walk(self, node, depth: int = 0):
        try:
            if depth and not node.get_state_set().contains(STATE.SHOWING):
                return
            yield node
            for i in range(node.get_child_count()):
                child = node.get_child_at_index(i)
                if child and depth < 25:
                    yield from self._walk(child, depth + 1)
        except Exception:   # it left the screen while we looked  # noqa: BLE001
            return

    def _tops(self, pid: int) -> list:
        """The app's windows, newest first: a dialog covers what is under it."""
        desk, found = Atspi.get_desktop(0), []
        for i in range(desk.get_child_count()):
            app = desk.get_child_at_index(i)
            try:
                if app and self._ours(app.get_process_id(), pid):
                    found += [app.get_child_at_index(n) for n in range(app.get_child_count())]
            except Exception:  # noqa: BLE001
                continue
        return [w for w in reversed(found) if w and w.get_state_set().contains(STATE.SHOWING)]

    def _ours(self, candidate: int, pid: int) -> bool:
        """An AppImage starts the app as a child of the program we started."""
        while candidate > 1:
            if candidate == pid:
                return True
            try:
                candidate = int(Path(f"/proc/{candidate}/stat").read_text().rsplit(")", 1)[1].split()[1])
            except OSError:
                return False
        return False

    def _elements(self, pid: int, window: str = ""):
        for top in self._tops(pid):
            if not window or (top.get_name() or "") == window:
                yield from self._walk(top)

    def _value(self, node) -> str:
        text = node.get_text_iface()
        return Atspi.Text.get_text(text, 0, Atspi.Text.get_character_count(text)) if text else ""

    def do(self, op: str, pid: int, **what):
        try:
            return self._do(op, pid, **what)
        except GError as exc:   # the window, or the accessibility service, did not answer this time
            raise LookupError(str(exc)) from None

    def _do(self, op: str, pid: int, name: str = "", role: str = "", window: str = "", enabled: bool = False, text: str = "", file: str = "",
           exact: bool = False):
        """One try. None: there is no such control on the screen now."""
        if op == "texts":
            out = []
            for e in self._elements(pid, window):
                out.append(f"{e.get_role_name()}: {e.get_name() or ''}" + (f" ({self._name(e)})" if e.get_role_name() in ROLES["choice"] else ""))
                if e.get_role_name() in ROLES["edit"]:
                    out.append(f"  = {self._value(e)}")
            return out
        if op == "windows":
            return [w.get_name() or "" for w in self._tops(pid) if w.get_component_iface().get_extents(Atspi.CoordType.SCREEN).width > 200]
        if op == "picture":
            for tool in (["import", "-window", "root", file], ["scrot", "-o", file], ["xfce4-screenshooter", "-f", "-s", file]):
                if shutil.which(tool[0]) and subprocess.run(tool, capture_output=True, timeout=20).returncode == 0:
                    return True
            return False
        self._pid, same, partly = pid, None, None
        for e in self._elements(pid, window):
            try:
                if role and e.get_role_name() not in ROLES[role] or enabled and not e.get_state_set().contains(STATE.SENSITIVE):
                    continue
                if not name or self._name(e) == name:   # the exact name wins
                    same = e
                    break
                if partly is None and not exact and name in self._name(e):
                    partly = e
            except Exception:  # noqa: BLE001
                continue
        found = same or partly
        return self._act(op, found, text) if found else None

    # Mouse and keys, as a person uses them. The real pointer moves; keys go to this window only, wherever the focus is.
    def _run(self, *args: str) -> str:
        done = subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=30)
        if done.returncode and args[0] not in ("search", "getwindowpid", "getactivewindow"):   # those: nothing found
            raise LookupError(f"xdotool {args[0]}: {done.stderr.strip()}")
        return done.stdout

    def _ids(self, e) -> list[str]:
        """The window of a control, by its title: more than one if a message lies over the main window. Never another program's,
        nor one of the user's own OMNI."""
        while e.get_role_name() not in ("frame", "dialog", "alert", "window"):
            e = e.get_parent()
        found = self._run("search", "--onlyvisible", "--name", f"^{re.escape(e.get_name())}$").split()
        return [w for w in found if (owner := self._run("getwindowpid", w).strip()).isdigit() and self._ours(int(owner), self._pid)]

    def _id(self, e) -> str:
        ids, active = self._ids(e), self._run("getactivewindow").strip()
        if not ids:
            raise LookupError(f"no window for '{self._name(e)}'")
        return active if active in ids else ids[-1]

    def _settled(self, e) -> None:
        """A window that has just opened, or was under a dialog, gets the focus a moment later, and that closes a menu opened
        too soon. A person waits for it without noticing; if it never comes, their click brings it."""
        self._soon(lambda: self._run("getactivewindow").strip() in self._ids(e), 3)

    def _click(self, e, box: bool = False, button: str = "1") -> None:
        """`box`: on the tick box at the start of a row, not on its text."""
        self._settled(e)
        r = e.get_component_iface().get_extents(Atspi.CoordType.SCREEN)
        self._run("mousemove", str(r.x + (r.height if box else r.width) // 2), str(r.y + r.height // 2))
        under = re.search(r"WINDOW=(\d+)", self._run("getmouselocation", "--shell"))
        owner = self._run("getwindowpid", under[1]).strip() if under else ""
        if owner.isdigit() and not self._ours(int(owner), self._pid):
            raise LookupError(f"'{self._name(e)}' is covered by another program's window")
        self._run("click", button)

    def _has(self, e, state) -> bool:
        e.clear_cache()
        return e.get_state_set().contains(state)

    def _soon(self, ready, seconds: float = 2) -> bool:
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def _name(self, e) -> str:
        """A drop-down list gives its chosen entry as its name here; what it is for is in its description."""
        return (e.get_description() if e.get_role_name() in ROLES["choice"] else e.get_name()) or ""

    def _act(self, op: str, e, text: str):
        found = {"name": e.get_name() or ""}
        if op == "value":
            return {"value": self._value(e)}
        if op == "press":
            self._click(e)
        elif op == "context":
            self._click(e, button="3")
        elif op == "enter":
            try:
                self._run("key", "--window", self._id(e), "Return")
            except LookupError as exc:   # it closed the window between press and release: that is what Enter is for in a dialog
                if "BadWindow" not in str(exc):
                    raise
            finally:
                self._run("keyup", "Return")   # or the key stays down for the whole desktop
        elif op == "close":   # what the X in the title bar sends
            ask_to_close(int(self._id(e)))
        elif op == "set":   # click the field, empty it, type
            self._click(e)
            self._soon(lambda: self._has(e, STATE.FOCUSED))
            window, old = self._id(e), len(self._value(e))
            self._run("key", "--window", window, "End", *["BackSpace"] * old)
            self._run("type", "--window", window, "--delay", "12", "--", text)
            if not self._soon(lambda: self._value(e) == text):
                raise LookupError(f"the field shows '{self._value(e)}' after typing '{text}'")
        elif op == "toggle":
            ticked = self._has(e, STATE.CHECKED)
            self._click(e, box=True)
            if not self._soon(lambda: self._has(e, STATE.CHECKED) != ticked):
                raise LookupError(f"the tick of '{e.get_name()}' did not change")
        elif op == "pick":   # open the drop-down list, click the entry
            self._click(e)
            time.sleep(0.7)
            row = next((r for r in self._elements(self._pid) if r.get_role_name() in ROLES["item"] and r.get_name() == text), None)
            if not row:
                raise LookupError(f"'{self._name(e)}' has no entry '{text}'")
            self._click(row)
            if not self._soon(lambda: (e.clear_cache(), e.get_name())[1] == text):
                raise LookupError(f"'{self._name(e)}' shows '{e.get_name()}', not '{text}'")
        return found

    def pids(self, pid: int) -> list[int]:
        """The program and what it started: an AppImage starts the app as a child."""
        return [int(p.name) for p in Path("/proc").iterdir() if p.name.isdigit() and self._ours(int(p.name), pid)]

    def web_parts(self, pid: int) -> list[str]:
        found = set()
        for p in Path("/proc").iterdir():
            if p.name.isdigit() and self._ours(int(p.name), pid):
                try:
                    found |= {line.rsplit("/", 1)[-1] for line in (p / "maps").read_text().splitlines()
                              if any(w in line.lower() for w in ("webkit", "webengine", "libgtk-3"))}
                except OSError:
                    pass
        return sorted(found)

    def close(self) -> None:
        pass


def ask_to_close(window: int) -> None:
    """WM_DELETE_WINDOW, as a window manager sends it (xdotool can do this only in versions that Debian does not have)."""
    x = ctypes.CDLL("libX11.so.6")

    class Message(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("sent", ctypes.c_int), ("display", ctypes.c_void_p),
                    ("window", ctypes.c_ulong), ("kind", ctypes.c_ulong), ("format", ctypes.c_int), ("data", ctypes.c_long * 5),
                    ("rest", ctypes.c_long * 24)]   # Xlib reads a whole XEvent
    x.XOpenDisplay.restype, x.XInternAtom.restype = ctypes.c_void_p, ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    screen = x.XOpenDisplay(None)
    message = Message(type=33, window=window, kind=x.XInternAtom(screen, b"WM_PROTOCOLS", 0), format=32)   # 33: ClientMessage
    message.data[0] = x.XInternAtom(screen, b"WM_DELETE_WINDOW", 0)
    x.XSendEvent(screen, window, 0, 0, ctypes.byref(message))
    x.XCloseDisplay(screen)   # also sends what is waiting


def on_own_desktop(argv: list[str]) -> int:
    raise SystemExit("--hidden is for Windows; on Linux run it under xvfb-run and dbus-run-session (docs/TEST_STRATEGY.md)")


def environment(home: Path) -> dict[str, str]:
    """A user of its own; only the way to the screen and its accessibility service is the real one."""
    keep = ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "AT_SPI_BUS_ADDRESS",
            "APPIMAGE_EXTRACT_AND_RUN")   # the last one: machines without FUSE, such as CI
    return {**{k: os.environ[k] for k in keep if k in os.environ}, "HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
            "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1"}


def real_settings() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omni"


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def kill_all(pid: int) -> None:
    """The program and what it started: each start has a process group of its own."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
        time.sleep(0.2)
    except ProcessLookupError:
        pass
