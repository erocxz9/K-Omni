"""The Windows half of agent/sandbox.py: one AppContainer per task copy, in a job object. Only ctypes and the Windows API.

Two locks, both must open for any access:
  * the container is a separate identity (SID): only what is granted to it, or to all application packages (Windows,
    Program Files), opens.
  * the token no longer counts the user's own account (nor Administrators), so nothing opens merely because it belongs to
    the user. The container alone is not enough: Windows lets every package read the user's registry, with the
    environment variables where people keep API keys.
The task's folder is granted to both: to the container and to this logon session. It has no capabilities, so no network, and Windows blocks its access to this
computer's own ports as well."""
from __future__ import annotations

import ctypes
import hashlib
import msvcrt
import os
import subprocess
import time
from ctypes import wintypes as w
from pathlib import Path

ALL_PACKAGES, USERS, ADMINISTRATORS = "*S-1-15-2-1", "*S-1-5-32-545", "S-1-5-32-544"
HANDLE_LIST, SECURITY_CAPABILITIES = 0x20002, 0x20009
SUSPENDED, UNICODE_ENV, EXTENDED, NO_WINDOW = 0x4, 0x400, 0x80000, 0x08000000
KILL_ON_CLOSE, PROCESS_LIMIT, MEMORY_LIMIT, DIE_ON_ERROR = 0x2000, 0x8, 0x200, 0x400

_k = ctypes.WinDLL("kernel32", use_last_error=True)
_env = ctypes.WinDLL("userenv", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
P = ctypes.c_void_p


def _api(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


_InitList = _api(_k, "InitializeProcThreadAttributeList", w.BOOL, P, w.DWORD, w.DWORD, P)
_SetAttr = _api(_k, "UpdateProcThreadAttribute", w.BOOL, P, w.DWORD, ctypes.c_size_t, P, ctypes.c_size_t, P, P)
_FreeList = _api(_k, "DeleteProcThreadAttributeList", None, P)
_Create = _api(_adv, "CreateProcessAsUserW", w.BOOL, w.HANDLE, w.LPCWSTR, w.LPWSTR, P, P, w.BOOL, w.DWORD, P, w.LPCWSTR, P, P)
_Resume = _api(_k, "ResumeThread", w.DWORD, w.HANDLE)
_Kill = _api(_k, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
_Wait = _api(_k, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
_ExitCode = _api(_k, "GetExitCodeProcess", w.BOOL, w.HANDLE, P)
_Close = _api(_k, "CloseHandle", w.BOOL, w.HANDLE)
_NewJob = _api(_k, "CreateJobObjectW", w.HANDLE, P, w.LPCWSTR)
_SetJob = _api(_k, "SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, P, w.DWORD)
_Assign = _api(_k, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
_Inherit = _api(_k, "SetHandleInformation", w.BOOL, w.HANDLE, w.DWORD, w.DWORD)
_LocalFree = _api(_k, "LocalFree", P, P)
_NewProfile = _api(_env, "CreateAppContainerProfile", ctypes.c_long, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, P, w.DWORD, P)
_FindSid = _api(_env, "DeriveAppContainerSidFromAppContainerName", ctypes.c_long, w.LPCWSTR, P)
_DropProfile = _api(_env, "DeleteAppContainerProfile", ctypes.c_long, w.LPCWSTR)
_SidText = _api(_adv, "ConvertSidToStringSidW", w.BOOL, P, P)
_FreeSid = _api(_adv, "FreeSid", P, P)
_SidFrom = _api(_adv, "ConvertStringSidToSidW", w.BOOL, w.LPCWSTR, P)
_Self = _api(_k, "GetCurrentProcess", w.HANDLE)
_OpenToken = _api(_adv, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, P)
_TokenInfo = _api(_adv, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, P, w.DWORD, P)
_SetToken = _api(_adv, "SetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, P, w.DWORD)
_Restrict = _api(_adv, "CreateRestrictedToken", w.BOOL, w.HANDLE, w.DWORD, w.DWORD, P, w.DWORD, P, w.DWORD, P, P)
_FromSddl = _api(_adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD, P, P)
_Dacl = _api(_adv, "GetSecurityDescriptorDacl", w.BOOL, P, P, P, P)


class _Startup(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("r1", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR), ("sizes", w.DWORD * 7),
                ("flags", w.DWORD), ("show", w.WORD), ("cb2", w.WORD), ("r2", P), ("stdin", w.HANDLE), ("stdout", w.HANDLE),
                ("stderr", w.HANDLE), ("attributes", P)]


class _Process(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class _Capabilities(ctypes.Structure):
    _fields_ = [("sid", P), ("capabilities", P), ("count", w.DWORD), ("reserved", w.DWORD)]


class _SidAttr(ctypes.Structure):
    _fields_ = [("sid", P), ("attributes", w.DWORD)]


class _Limits(ctypes.Structure):   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("flags", w.DWORD), ("minws", ctypes.c_size_t), ("maxws", ctypes.c_size_t),
                ("processes", w.DWORD), ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
                ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak1", ctypes.c_size_t), ("peak2", ctypes.c_size_t)]


def _check(ok, what: str) -> None:
    if not ok:
        from agent.sandbox import SandboxUnavailable
        raise SandboxUnavailable(f"the Windows sandbox could not be set up ({what}, error {ctypes.get_last_error()})")


def _icacls(path: Path, *args: str) -> None:
    tool = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "icacls.exe"
    p = subprocess.run([str(tool), str(path), *args, "/Q"], capture_output=True, creationflags=NO_WINDOW)
    _check(p.returncode == 0, f"permissions of {path.name}")


def let_sandboxes_read(folder: Path) -> None:
    _icacls(folder, "/grant", f"{ALL_PACKAGES}:(OI)(CI)RX", "/grant", f"{USERS}:(OI)(CI)RX")


def _text(sid) -> str:
    out = w.LPWSTR()
    _check(_SidText(sid, ctypes.byref(out)), "identity")
    value = out.value
    _LocalFree(out)
    return value


def _token_info(token, kind: int):
    size = w.DWORD()
    _TokenInfo(token, kind, None, 0, ctypes.byref(size))
    buf = ctypes.create_string_buffer(size.value)
    _check(_TokenInfo(token, kind, buf, size, ctypes.byref(size)), "token")
    return buf


def _restricted_token() -> tuple[w.HANDLE, str]:
    """This process's token without the user's account, Administrators and privileges; and the logon session's SID."""
    mine, new = w.HANDLE(), w.HANDLE()
    _check(_OpenToken(_Self(), 0x008B, ctypes.byref(mine)), "own token")   # assign primary, duplicate, query, adjust default
    try:
        user = _token_info(mine, 1)
        logon = _text(ctypes.cast(ctypes.byref(_token_info(mine, 28), 8), ctypes.POINTER(P))[0])
        admins = P()
        _check(_SidFrom(ADMINISTRATORS, ctypes.byref(admins)), "administrators")
        drop = (_SidAttr * 2)(_SidAttr(ctypes.cast(user, ctypes.POINTER(P))[0], 0), _SidAttr(admins, 0))
        _check(_Restrict(mine, 1, 2, drop, 0, None, 0, None, ctypes.byref(new)), "restricted token")
        _LocalFree(admins)
        # what the program creates in memory must be open to itself, now that its user account does not count
        descriptor, dacl, there, default = P(), P(), w.BOOL(), w.BOOL()
        _check(_FromSddl(f"D:(A;;GA;;;{logon})(A;;GA;;;SY)", 1, ctypes.byref(descriptor), None), "default access")
        _check(_Dacl(descriptor, ctypes.byref(there), ctypes.byref(dacl), ctypes.byref(default)), "default access")
        ok = _SetToken(new, 6, ctypes.byref(dacl), 1024)
        _LocalFree(descriptor)
        _check(ok, "default access")
        return new, logon
    finally:
        _Close(mine)


def launch(argv: list[str], work: Path, env: dict[str, str], out, why_stop, max_processes: int, max_memory: int) -> tuple[int | None, str]:
    # one identity per task copy: a task can never open another task's files
    name = "omni.task." + hashlib.sha256(os.path.normcase(str(work)).encode()).hexdigest()[:24]
    sid, job, token, attributes, info = P(), None, None, None, _Process()
    _DropProfile(name)   # left over from a crash
    hr = _NewProfile(name, name, "OMNI task", None, 0, ctypes.byref(sid))
    _check(hr == 0, f"profile {hr & 0xffffffff:#x}")
    try:
        # Windows points a container's TEMP here, whatever TEMP says, and does not always make the folder
        temp = Path(env["LOCALAPPDATA"]) / "Packages" / name / "AC" / "Temp"
        if not temp.resolve().is_relative_to(work):   # an earlier program may have left a link on the way
            raise ValueError("the task's .omni folder leads outside its copy")
        temp.mkdir(parents=True, exist_ok=True)
        token, logon = _restricted_token()
        for who in (_text(sid), logon):
            _icacls(work, "/grant", f"*{who}:(OI)(CI)M")
            _icacls(work.parent, "/grant", f"*{who}:(RA,S,RC)")   # that it exists, not what is in it; pytest asks
        job = _NewJob(None, None)
        _check(job, "job")
        limits = _Limits(flags=KILL_ON_CLOSE | PROCESS_LIMIT | MEMORY_LIMIT | DIE_ON_ERROR, processes=max_processes, job_memory=max_memory)
        _check(_SetJob(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)), "limits")
        ui = w.DWORD(0xFF)   # no clipboard, other windows, desktops, display or system settings, shutdown
        _check(_SetJob(job, 4, ctypes.byref(ui), 4), "screen limits")

        size = ctypes.c_size_t()
        _InitList(None, 2, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        _check(_InitList(attributes, 2, 0, ctypes.byref(size)), "attributes")
        caps = _Capabilities(sid, None, 0, 0)
        _check(_SetAttr(attributes, 0, SECURITY_CAPABILITIES, ctypes.byref(caps), ctypes.sizeof(caps), None, None), "container")
        with open(os.devnull, "rb") as nul:
            handles = (w.HANDLE * 2)(msvcrt.get_osfhandle(nul.fileno()), msvcrt.get_osfhandle(out.fileno()))
            for h in handles:
                _check(_Inherit(h, 1, 1), "output")
            _check(_SetAttr(attributes, 0, HANDLE_LIST, handles, ctypes.sizeof(handles), None, None), "handles")   # these two, no others
            start = _Startup(cb=ctypes.sizeof(_Startup), flags=0x100, stdin=handles[0], stdout=handles[1], stderr=handles[1],
                             attributes=ctypes.cast(attributes, P))
            block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
            line = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
            _check(_Create(token, argv[0], line, None, None, True, SUSPENDED | UNICODE_ENV | EXTENDED | NO_WINDOW, block, str(work),
                           ctypes.byref(start), ctypes.byref(info)), "start")
        if not _Assign(job, info.process):   # still suspended: it has not run yet
            _Kill(info.process, 1)
            _check(False, "job assignment")
        _Resume(info.thread)
        while _Wait(info.process, 20) == 0x102:   # still running
            reason = why_stop()
            if reason:
                return None, reason
        code = w.DWORD()
        _ExitCode(info.process, ctypes.byref(code))
        return ctypes.c_int32(code.value).value, ""
    finally:
        if job:
            _Close(job)   # ends every process in it
            if info.process:
                _Wait(info.process, 5000)
        for h in (info.thread, info.process, token):
            if h:
                _Close(h)
        if attributes is not None:
            _FreeList(attributes)
        _FreeSid(sid)
        for _ in range(20):   # the profile is in use until the last process is gone
            if _DropProfile(name) == 0:
                break
            time.sleep(0.05)
