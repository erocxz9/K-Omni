"""Blocking work off the window's thread: call(owner, fn, ok, fail) runs fn on a worker and ok/fail back in the window."""
from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QMessageBox, QWidget
from shiboken6 import isValid

from agent.qt_app.client import CoreError


class _Relay(QObject):
    done = Signal(object, object)   # (owner, what to run in the window's thread)

    @Slot(object, object)
    def _run(self, owner: QObject, then: Callable[[], None]) -> None:
        if isValid(owner):   # its dialog may have been closed meanwhile
            then()


_relay: _Relay | None = None


def start() -> None:
    """Call once on the window's thread, after QApplication exists."""
    global _relay
    _relay = _Relay()
    _relay.done.connect(_relay._run, Qt.ConnectionType.QueuedConnection)


def later(owner: QObject, then: Callable[[], None]) -> None:
    """Run `then` in the window's thread, unless `owner` is gone by then. For use on worker threads."""
    try:
        _relay.done.emit(owner, then)
    except RuntimeError:   # the program is ending
        pass


def call(owner: QWidget, fn: Callable[[], Any], ok: Callable[[Any], None] | None = None,
         fail: Callable[[CoreError], None] | None = None) -> None:
    fail = fail or (lambda exc: problem(owner, str(exc)))

    def work() -> None:
        try:
            result = fn()
        except Exception as exc:
            error = exc if isinstance(exc, CoreError) else CoreError(f"{type(exc).__name__}: {exc}")
            later(owner, lambda: fail(error))
        else:
            if ok:
                later(owner, lambda: ok(result))
    threading.Thread(target=work, daemon=True).start()   # daemon: a chat reply can take minutes; closing does not wait


def message(owner: QWidget | None, text: str, icon=QMessageBox.Icon.Information, buttons=QMessageBox.StandardButton.Ok,
            default=QMessageBox.StandardButton.NoButton) -> QMessageBox.StandardButton:
    """A native message box. Plain text always: Qt would read anything that looks like HTML as formatting."""
    box = QMessageBox(icon, "OMNI", "", buttons, owner)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setDefaultButton(default)
    return QMessageBox.StandardButton(box.exec())


def problem(owner: QWidget | None, text: str) -> None:
    message(owner, text, QMessageBox.Icon.Warning)


def ask(owner: QWidget, text: str) -> bool:
    """A question whose answer is No unless the user picks Yes."""
    b = QMessageBox.StandardButton
    return message(owner, text, QMessageBox.Icon.Question, b.Yes | b.No, b.No) == b.Yes
