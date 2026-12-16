"""Native features the desktop window offers to the API (review E3). Empty when OMNI runs in a browser."""
import threading
from typing import Callable

_folder_picker: Callable[[str], str | None] | None = None
_quit: Callable[[], None] | None = None   # set by the core process (R3): stops it after the current request
_lock = threading.Lock()  # one dialog at a time


def set_folder_picker(fn: Callable[[str], str | None] | None) -> None:
    global _folder_picker
    _folder_picker = fn


def set_quit(fn: Callable[[], None] | None) -> None:
    global _quit
    _quit = fn


def request_quit() -> None:
    if _quit is None:
        raise RuntimeError("Quit is only available when OMNI runs as a core")
    _quit()


def capabilities() -> dict[str, bool]:
    return {"folder_picker": _folder_picker is not None}


def pick_folder(start: str = "") -> str | None:
    """Show the system folder dialog; returns the chosen folder or None if cancelled."""
    if _folder_picker is None:
        raise RuntimeError("the folder dialog is only available in the OMNI app window")
    if not _lock.acquire(blocking=False):
        raise RuntimeError("a folder dialog is already open")
    try:
        return _folder_picker(start)
    finally:
        _lock.release()
