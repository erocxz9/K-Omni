"""Windows: the actions of the test cases, carried out by windows.ps1 with mouse and keyboard messages."""
from __future__ import annotations

import ctypes
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from ctypes import wintypes as w
from pathlib import Path

SYSTEM = "windows"
FOLDER_DIALOG = "Choose a project folder", ("Edit", "native"), ("Select Folder", "native")   # window, field, button
DESKTOP = "omni-app-tests"


def on_own_desktop(argv: list[str]) -> int:
    """Run this program again on a desktop nobody sees. The windows then take no focus from the person at the computer, no
    key press of theirs lands in a test, and pictures show only OMNI."""
    k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32", use_last_error=True)

    class Startup(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR), ("numbers", w.DWORD * 7),
                    ("flags", w.DWORD), ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                    ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]

    class Process(ctypes.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]
    u.CreateDesktopW.restype = w.HANDLE
    u.CreateDesktopW.argtypes = [w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
    u.CloseDesktop.argtypes = k.CloseHandle.argtypes = [w.HANDLE]
    k.GetStdHandle.restype = w.HANDLE
    k.SetHandleInformation.argtypes = [w.HANDLE, w.DWORD, w.DWORD]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
                                 ctypes.POINTER(Startup), ctypes.POINTER(Process)]
    desktop = u.CreateDesktopW(DESKTOP, None, None, 0, 0x10000000, None)   # GENERIC_ALL
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    out, err = k.GetStdHandle(-11 & 0xFFFFFFFF), k.GetStdHandle(-12 & 0xFFFFFFFF)
    k.CreateFileW.restype, k.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    nothing = k.CreateFileW("NUL", 0x80000000, 3, None, 3, 0, None)
    for h in (out, err, nothing):
        k.SetHandleInformation(h, 1, 1)   # the output goes where ours goes
    start, made, code = Startup(cb=ctypes.sizeof(Startup), desktop=DESKTOP, flags=0x100, stdin=nothing, stdout=out, stderr=err), Process(), w.DWORD(1)
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline([sys.executable, *argv]))
    # 0x08000000: a console nobody sees; without one Windows opens a terminal window for each small helper program
    if not k.CreateProcessW(None, line, None, None, True, 0x08000000, None, None, ctypes.byref(start), ctypes.byref(made)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        while k.WaitForSingleObject(made.process, 500):   # in short steps, so that Ctrl+C is noticed
            pass
        k.GetExitCodeProcess(made.process, ctypes.byref(code))
    except KeyboardInterrupt:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(made.pid)], capture_output=True)
    finally:
        k.CloseHandle(made.process)
        k.CloseHandle(made.thread)
        k.CloseHandle(nothing)
        u.CloseDesktop(desktop)
    return code.value


class Driver:
    def __init__(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self._ps = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                     str(Path(__file__).with_name("windows.ps1"))],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        lines = self._lines = queue.Queue()

        def read(ps=self._ps) -> None:
            for line in ps.stdout:
                lines.put(line)
            lines.put("")
        threading.Thread(target=read, daemon=True).start()

    def do(self, op: str, pid: int, **what):
        """One try. None: there is no such control on the screen now."""
        self._ps.stdin.write(json.dumps({"op": op, "pid": pid, **what}) + "\n")
        self._ps.stdin.flush()
        try:
            line = self._lines.get(timeout=30)
        except queue.Empty:
            line = ""
        if not line:   # the app did not answer it, or it ended: the next question gets a new helper
            self._ps.kill()
            self._begin()
            raise LookupError(f"the window did not answer ({op}) within 30 s")
        answer = json.loads(line)
        if answer.get("error"):
            raise LookupError(answer["error"])
        ok = answer.get("ok")
        return ok["list"] if isinstance(ok, dict) and "list" in ok else ok

    def web_parts(self, pid: int) -> list[str]:
        return [m for m in self.do("modules", pid) or [] if any(w in m.lower() for w in ("webview", "webengine", "chrom", "mshtml"))]

    def close(self) -> None:
        self._ps.stdin.close()
        self._ps.wait(10)


def open_elsewhere(file: Path):
    """The file as an office program holds it: others may read it, nobody may change it. Returns what closes it again."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype, k.CloseHandle.argtypes = w.HANDLE, [w.HANDLE]
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    handle = k.CreateFileW(str(file), 0xC0000000, 1, None, 3, 0, None)   # read and write; share reading; the file exists
    if handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return lambda: k.CloseHandle(handle)


def windows_of(*classes: str, everywhere: bool = False) -> dict[int, tuple[int, str]]:
    """The visible windows of these kinds on this desktop: {window: (process, title)}. `everywhere`: on the user's desktop too;
    Windows opens a terminal there even for a program that runs on another one."""
    u, found = ctypes.WinDLL("user32", use_last_error=True), {}

    def add(window, _) -> bool:
        kind, title, owner = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(200), w.DWORD()
        u.GetClassNameW(w.HWND(window), kind, 100)
        if kind.value in classes and u.IsWindowVisible(w.HWND(window)):
            u.GetWindowTextW(w.HWND(window), title, 200)
            u.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(owner))
            found[window] = (owner.value, title.value)
        return True
    look = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(add)
    u.EnumWindows(look, 0)
    if everywhere:
        u.OpenDesktopW.restype = w.HANDLE
        desktop = u.OpenDesktopW("Default", 0, False, 0x41)   # read objects, enumerate
        if not desktop:   # not looked is not the same as nothing there
            raise ctypes.WinError(ctypes.get_last_error())
        u.EnumDesktopWindows(w.HANDLE(desktop), look, 0)
        u.CloseDesktop(w.HANDLE(desktop))
    return found


def shut_down(pid: int) -> bool:
    """What Windows sends to each window of a program when the user shuts down: may I, then: now. False if a window objects."""
    u, agreed = ctypes.WinDLL("user32"), []
    u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t)]
    each = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    windows = []

    def add(window, _) -> bool:
        owner = w.DWORD()
        u.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(window):
            windows.append(window)
        return True
    u.EnumWindows(each(add), 0)
    for message, value in ((0x11, 0), (0x16, 1)):   # WM_QUERYENDSESSION, WM_ENDSESSION
        for window in windows:
            answer = ctypes.c_size_t()
            sent = u.SendMessageTimeoutW(window, message, value, 0, 2, 5000, ctypes.byref(answer))   # Windows waits 5 s as well
            if message == 0x11:
                agreed.append(bool(sent and answer.value))
        if message == 0x11 and not all(agreed):
            return False
    return bool(windows)


def environment(home: Path) -> dict[str, str]:
    """A user of its own: no folder of the real user is named in it."""
    for name in ("local", "roaming", "temp"):
        (home / name).mkdir(parents=True, exist_ok=True)
    (home / "Desktop").mkdir(exist_ok=True)   # the folder dialog looks for it
    root = os.environ["SystemRoot"]
    git = shutil.which("git")
    return {"SystemRoot": root, "SystemDrive": os.environ["SystemDrive"], "windir": root, "COMSPEC": f"{root}\\System32\\cmd.exe",
            "PATH": ";".join([f"{root}\\System32", root] + ([str(Path(git).parent)] if git else [])),
            "USERPROFILE": str(home), "LOCALAPPDATA": str(home / "local"), "APPDATA": str(home / "roaming"),
            "TEMP": str(home / "temp"), "TMP": str(home / "temp"), "USERNAME": "tester"}


def real_settings() -> Path:
    return Path(os.environ["APPDATA"]) / "OMNI"


def only_omni(pid: int) -> list[str]:
    """Windows gives the number of an ended process to the next one within seconds: never touch another program."""
    return ["/FI", f"PID eq {pid}", "/FI", "IMAGENAME eq omni.exe"]


def alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", *only_omni(pid), "/NH", "/FO", "CSV"], capture_output=True, text=True).stdout
    return f'"{pid}"' in out


def kill_all(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)


def kill(pid: int) -> None:
    subprocess.run(["taskkill", "/F", *only_omni(pid)], capture_output=True)
