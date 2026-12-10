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


def model_lock() -> ModelLock:
    return ModelLock(lambda: lock_dir() / "model.lock")


def folder_lock(workspace: str) -> FileLock:
    key = hashlib.sha256(str(Path(workspace).resolve()).lower().encode()).hexdigest()[:16]
    return FileLock(lambda: lock_dir() / f"folder-{key}.lock")
