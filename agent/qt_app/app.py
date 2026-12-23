"""Starting and ending the native window: one per user, a tray icon and notifications while it is open, and what happens
when the core it is connected to stops."""
from __future__ import annotations

import hashlib
import sys
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QDeadlineTimer, QEvent, QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QMessageBox, QSystemTrayIcon

from agent.qt_app import work
from agent.qt_app.client import Client, CoreError
from agent.qt_app.window import MainWindow
from agent.proclock import FileLock, lock_dir
from agent.settings import config_dir


def instance_name() -> str:
    """One name per user and per config folder; it reveals neither."""
    return "omni-" + hashlib.sha256(str(config_dir().resolve()).encode()).hexdigest()[:20]


def show_running_window() -> bool:
    """Ask the window that is already open to come to the front. False if there is none."""
    if sys.platform == "win32":   # only the program the user just started may hand the foreground on
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    s = QLocalSocket()
    s.connectToServer(instance_name())
    if not s.waitForConnected(1000):
        return False
    s.waitForReadyRead(3000)   # it answers once it has come forward
    return True


class App(QObject):
    core_ended = Signal(str)   # quit | crashed

    def __init__(self, qt: QApplication, version: str, attach, follow) -> None:
        """attach() -> (launch URL, process id of the core), starting a core if none runs; follow(pid, on_quit, on_crash)
        returns when that core has stopped. Both come from omni_desktop, which owns the core's life cycle."""
        super().__init__()
        self.qt, self.version, self._attach, self._follow = qt, version, attach, follow
        self.ui = QSettings(str(config_dir() / "window.ini"), QSettings.Format.IniFormat)
        self.window: MainWindow | None = None
        self.tray: QSystemTrayIcon | None = None
        self._ending = False
        self._core = 0
        self._told = False
        self._notified = ""   # the task the last notification was about
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)   # other users cannot reach it
        QLocalServer.removeServer(instance_name())   # Linux: a crashed window leaves its socket file behind
        self.server.listen(instance_name())
        self.server.newConnection.connect(self._asked_to_show)
        self.starting = QLabel("Starting OMNI…")
        self.starting.setWindowTitle("Starting OMNI")
        self.starting.installEventFilter(self)
        self.starting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.starting.resize(360, 120)
        self.core_ended.connect(self._core_ended)

    # ---- the core
    def connect_core(self) -> None:
        """Attach to the running core, or start one, without blocking the window."""
        def attach() -> tuple[Client, int | None]:
            url, pid = self._attach()
            return Client(url), pid
        if self.window is None or not self.window.isEnabled():
            self.starting.show()
        work.call(self, attach, self._connected, self._not_connected)

    def _connected(self, found: tuple[Client, int | None]) -> None:
        client, pid = found
        self.starting.hide()
        if pid and pid != self._core:   # a new sign-in to the same core is already being followed
            self._core = pid
            threading.Thread(target=self._follow, daemon=True,
                             args=(pid, lambda: self.core_ended.emit("quit"), lambda: self.core_ended.emit("crashed"))).start()
        if self.window is None:
            self.window = MainWindow(client, self.version, self.ui)
            self.window.installEventFilter(self)
            self.window.attention.connect(self.notify)
            self.window.quit_wanted.connect(self.quit)
            self.window.signed_out.connect(self.connect_core)
            self._make_tray()
            self.window.show()
            self.window.begin()
        else:
            self.window.begin(client)
            if not self.window.isEnabled():   # after a crash; a new sign-in happens unseen
                self.window.setEnabled(True)
                self.front()

    def _not_connected(self, exc: CoreError) -> None:
        self.starting.hide()
        b = QMessageBox.StandardButton
        if work.message(self.window, f"OMNI could not start.\n\n{exc}", QMessageBox.Icon.Critical, b.Retry | b.Close, b.Retry) == b.Retry:
            self.connect_core()
        else:
            self.end(1)

    def _core_ended(self, how: str) -> None:
        if self._ending:
            return
        if how == "quit":   # Quit was chosen, here or in another program
            self.end()
            return
        self.window.setEnabled(False)
        self.front()
        b = QMessageBox.StandardButton
        if work.message(None, "OMNI's core stopped unexpectedly.\n\nTasks that were running are marked as interrupted; nothing is run again on "
                              "its own. Details are in core.log in OMNI's config folder.\n\nStart it again?",
                        QMessageBox.Icon.Critical, b.Yes | b.Close, b.Yes) == b.Yes:
            self.connect_core()
        else:
            self.end(1)

    # ---- window, tray, notifications
    def _asked_to_show(self) -> None:
        while (s := self.server.nextPendingConnection()) is not None:
            self.front()
            s.write(b"1")   # nothing the other side sends is ever read
            s.flush()
            s.disconnectFromServer()

    def front(self) -> None:
        w = self.window or self.starting
        if w.isMinimized():
            w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
        w.show()
        w.raise_()
        w.activateWindow()

    def _make_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        menu = self.tray_menu = QMenu()
        for text, run in (("Open OMNI", self.front), ("New task", lambda: (self.front(), self.window.new_task())), ("Quit OMNI", self.quit)):
            a = QAction(text, menu)
            a.triggered.connect(lambda _=False, r=run: r())
            menu.addAction(a)
        self.tray = QSystemTrayIcon(self.qt.windowIcon(), self)
        self.tray.setToolTip("OMNI")
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why != QSystemTrayIcon.ActivationReason.Context and self.front())
        self.tray.messageClicked.connect(self._open_notified)
        self.tray.show()

    def notify(self, title: str, text: str, sid: str) -> None:
        """Only while the user is looking elsewhere. It can open the task, never answer it."""
        if self.window.isActiveWindow():
            return
        self._notified = sid
        self.qt.alert(self.window)   # taskbar flash, or the attention flag on Linux
        if self.tray:
            self.tray.showMessage(title, text, self.qt.windowIcon())
        if not self.window.isVisible() and not self.window.unfinished():
            self.window.flash("")   # the tray icon stays until the user opens or quits OMNI

    def _open_notified(self) -> None:
        self.front()
        if self._notified and self._notified != "tray":
            self.window.open_task(self._notified)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.window and event.type() == QEvent.Type.Close and not self._ending:
            self.window.remember()
            if self.tray and self.window.unfinished():   # stay reachable: the task may need an approval
                event.ignore()
                self.window.hide()
                if not self._told:
                    self._told, self._notified = True, "tray"
                    self.tray.showMessage("OMNI keeps working", "A task is still running. Open OMNI from this icon.", self.qt.windowIcon())
                return True
            self.window._poll.stop()
            try:   # signed out, it holds no approvals: the next window may take over its task at once (D-051)
                self.window.client.post("session/end", timeout=2)
            except CoreError:
                pass
            self.end()
        if obj is self.starting and event.type() == QEvent.Type.Close and not self._ending:
            self.end()   # closed while starting: do not open the main window after all
        return False

    def quit(self) -> None:
        """Stop the core too. It refuses while a task is unfinished, so no work is lost silently."""
        def refused(exc: CoreError) -> None:
            self.front()
            work.problem(self.window, str(exc))
        self.window.remember()
        work.call(self, lambda: self.window.client.post("quit"), lambda _: self.end(), refused)

    def end(self, code: int = 0) -> None:
        self._ending = True
        if self.tray:
            self.tray.hide()
        self.qt.exit(code)


def report_errors(owner: App) -> None:
    """An unexpected error in the window: into omni.log, and told to the user once instead of vanishing."""
    shown = []

    def hook(kind, exc, trace) -> None:
        text = "".join(traceback.format_exception(kind, exc, trace))
        try:
            with open(config_dir() / "omni.log", "a", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass
        if sys.stderr:
            sys.stderr.write(text)
        if not shown and QApplication.instance():
            shown.append(1)
            work.later(owner, lambda: work.problem(owner.window, f"Something went wrong in OMNI's window: {kind.__name__}: {exc}\n\n"
                                                                 "Your tasks are not affected. Details are in omni.log; Help > Diagnostics can export them."))
    sys.excepthook = hook


def make_qt(icon: Path) -> QApplication:
    qt = QApplication.instance() or QApplication(["omni"])
    qt.setApplicationName("OMNI")
    qt.setDesktopFileName("omni")   # Linux: ties the window to its menu entry and icon
    qt.setWindowIcon(QIcon(str(icon)))
    qt.setQuitOnLastWindowClosed(False)
    if sys.platform == "win32":     # taskbar: OMNI's own button and icon, not Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OMNI.Desktop")
    work.start()
    return qt


def run(version: str, icon: Path, attach, follow) -> int:
    qt = make_qt(icon)
    only = FileLock(lambda: lock_dir() / "ui.lock")   # the system frees it if a window crashes
    while not only.try_acquire():   # the other one may still be starting, or just ending
        if show_running_window():
            return 0
        time.sleep(0.1)
    try:
        app = App(qt, version, attach, follow)
        report_errors(app)
        app.connect_core()
        code = qt.exec()
        app.server.close()
        return code
    finally:
        only.release()


def check(launch_url: str, icon: Path) -> bool:
    """For the package's self-check: the real window, without a display, connected to a real core."""
    qt = make_qt(icon)
    w = MainWindow(Client(launch_url), "check", QSettings(str(config_dir() / "check.ini"), QSettings.Format.IniFormat))
    w.begin()
    end = QDeadlineTimer(20000)
    while not w.settings and not end.hasExpired():
        qt.processEvents()
    return bool(w.settings) and w.model.count() > 0
