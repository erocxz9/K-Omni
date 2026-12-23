"""Windows: if a test run dies of a memory fault, write down where. Python's own report names only Python threads; the crashes
seen on 23 Dec 2026 (RK-12) were in a thread Python did not know, so it could not say which program part was at fault."""
import ctypes
import os
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path

CODES = {0xC0000005: "access violation", 0x80000001: "guard page violation", 0xC0000374: "damaged heap", 0xC0000409: "fast fail",
         0xC00000FD: "stack overflow"}
FOLDER = Path(tempfile.gettempdir()) / "omni-test-crashes"


class Record(ctypes.Structure):
    _fields_ = [("code", w.DWORD), ("flags", w.DWORD), ("next", ctypes.c_void_p), ("address", ctypes.c_void_p), ("count", w.DWORD),
                ("info", ctypes.c_size_t * 15)]


class Pointers(ctypes.Structure):
    _fields_ = [("record", ctypes.POINTER(Record)), ("context", ctypes.c_void_p)]


def install(folder: Path = FOLDER):
    """Returns what must stay referenced while the process lives."""
    k, nt = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.GetModuleHandleExW.argtypes = [w.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    k.GetModuleFileNameW.argtypes = [ctypes.c_void_p, w.LPWSTR, w.DWORD]
    k.GetCurrentThread.restype = ctypes.c_void_p
    k.AddVectoredExceptionHandler.argtypes, k.AddVectoredExceptionHandler.restype = [w.ULONG, ctypes.c_void_p], ctypes.c_void_p
    nt.NtQueryInformationThread.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
    nt.RtlCaptureStackBackTrace.argtypes = [w.ULONG, w.ULONG, ctypes.c_void_p, ctypes.c_void_p]
    nt.RtlCaptureStackBackTrace.restype = w.USHORT

    def place(address: int | None) -> str:
        module, name = ctypes.c_void_p(), ctypes.create_unicode_buffer(520)
        if address and k.GetModuleHandleExW(6, address, ctypes.byref(module)) and module.value:   # 6: by address, no reference kept
            k.GetModuleFileNameW(module, name, 520)
            return f"{name.value}+0x{address - module.value:x}"
        return f"0x{address or 0:x} (in no module)"
    left = [3]   # faults that a program catches itself pass through here too: keep the first few

    def fault(pointers) -> int:
        r = pointers.contents.record.contents
        if r.code in CODES and left[0]:
            left[0] -= 1
            start, stack = ctypes.c_void_p(), (ctypes.c_void_p * 62)()
            nt.NtQueryInformationThread(k.GetCurrentThread(), 9, ctypes.byref(start), 8, None)   # 9: where the thread began
            n = nt.RtlCaptureStackBackTrace(0, 62, stack, None)
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder / f"{time.strftime('%Y%m%d')}-{os.getpid()}.txt", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {CODES[r.code]} at {place(r.address)}, {[hex(i) for i in r.info[:r.count]]}\n"
                        f"test: {os.environ.get('PYTEST_CURRENT_TEST')}\nthread began at: {place(start.value)}\n"
                        + "".join(f"  {place(a)}\n" for a in stack[:n]))
        return 0   # go on as without us
    handler = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.POINTER(Pointers))(fault)
    k.AddVectoredExceptionHandler(1, ctypes.cast(handler, ctypes.c_void_p))
    return handler
