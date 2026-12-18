"""Locks shared by every OMNI process on this machine (desktop backend, CLI, both terminal apps).

SessionManager's in-memory lock only covers one process; the GUI backend and `omni-agent run` are separate processes.
These add an OS file lock (fcntl/msvcrt) under the config folder. The OS releases it if a process dies, so a crash
never leaves a stale lock.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Callable


class FileLock:
    def __init__(self, path: Callable[[], Path]) -> None:
        self._path, self._fh = path, None   # path resolved at first use (tests set the config folder per test)

    def try_acquire(self) -> bool:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


class ModelLock:
    """One model run at a time across all OMNI processes. Same acquire(timeout)/release() shape as threading.Lock."""

    def __init__(self, path: Callable[[], Path]) -> None:
        self._thread, self._file = threading.Lock(), FileLock(path)

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        end = time.monotonic() + timeout if timeout >= 0 else None
        if not (self._thread.acquire(timeout=timeout) if blocking else self._thread.acquire(False)):
            return False
        while not self._file.try_acquire():
            if not blocking or (end is not None and time.monotonic() >= end):
                self._thread.release()
                return False
            time.sleep(0.05)
        return True

    def release(self) -> None:
        self._file.release()
        self._thread.release()


def lock_dir() -> Path:
    from agent.settings import config_dir
    return config_dir() / "locks"


def task_lock(sid: str) -> FileLock:
    """Held by the process running task `sid` for the task's life, so other OMNI processes can tell it is live."""
    return FileLock(lambda: lock_dir() / f"task-{sid}.lock")


def task_is_live(sid: str) -> bool:
    probe = task_lock(sid)
    try:
        if not probe.try_acquire():
            return True
    except PermissionError:   # Windows: the file is being deleted right now, so the task is just ending
        return True
    probe.release()
    try:
        probe._path().unlink(missing_ok=True)
    except OSError:   # Windows: the owner is opening it right now
        return True
    return False


def model_lock() -> ModelLock:
    return ModelLock(lambda: lock_dir() / "model.lock")


def _overlap(a: str, b: str) -> bool:
    pa, pb = Path(a), Path(b)
    return pa == pb or pa in pb.parents or pb in pa.parents


class FolderLease:
    """Write lease on a project folder across OMNI processes. Refused while another process holds the same folder, a
    folder inside it, or a folder containing it; sibling and unrelated folders stay concurrent. Each held folder has its
    own OS file lock (freed by the OS if the process dies) and a note naming the folder, so a new lease can find the
    overlapping ones. A short-held registry lock makes "check for overlaps, then take mine" one step."""

    def __init__(self, workspace: str) -> None:
        self.path = os.path.normcase(str(Path(workspace).resolve()))
        key = hashlib.sha256(self.path.encode()).hexdigest()[:16]
        self._lock = FileLock(lambda: lock_dir() / f"folder-{key}.lock")
        self._note = lambda: lock_dir() / f"folder-{key}.path"

    def try_acquire(self) -> bool:
        registry, end = FileLock(lambda: lock_dir() / "folders.lock"), time.monotonic() + 2.0
        while not registry.try_acquire():   # held only for the check below; callers retry on False
            if time.monotonic() > end:
                return False
            time.sleep(0.01)
        try:
            for note in lock_dir().glob("folder-*.path"):
                try:
                    other = note.read_text(encoding="utf-8")
                except OSError:
                    continue
                if other != self.path and _overlap(other, self.path):
                    probe = FileLock(lambda n=note: n.with_suffix(".lock"))
                    if not probe.try_acquire():   # still held: an overlapping folder is being written
                        return False
                    probe.release()               # a stale note from a finished or dead process
            if not self._lock.try_acquire():
                return False
            self._note().write_text(self.path, encoding="utf-8")
            return True
        finally:
            registry.release()

    def release(self) -> None:
        self._lock.release()


def folder_lock(workspace: str) -> FolderLease:
    return FolderLease(workspace)
