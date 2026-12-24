"""The main window: tasks and chats, menus and shortcuts, and the calls each action makes to the core."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QInputDialog, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QPushButton, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from agent.qt_app import dialogs
from agent.qt_app.client import Client, CoreError, Stream
from agent.qt_app.dialogs import combo, choose, pick_folder, size
from agent.qt_app.widgets import ACTIVE, MARK, STATUS, Composer, Section, Text, Thread, Transcript, actions_of, heading, label
from agent.qt_app.work import ask, call, later, message, problem

ID = Qt.ItemDataRole.UserRole
TASKS, CHATS = 0, 1


class ListPage(QWidget):
    """One side list: new, search, the items, and the archive switch."""

    def __init__(self, noun: str) -> None:
        super().__init__()
        self.new = QPushButton(f"New {noun}")
        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Search {noun}s (Ctrl+K)")
        self.search.setAccessibleName(f"Search {noun}s")
        self.search.setClearButtonEnabled(True)
        self.items = QListWidget()
        self.items.setAccessibleName(f"{noun.capitalize()}s")
        self.items.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.items.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.archived = QCheckBox("Show archived")
        box = QVBoxLayout(self)
        for w in (self.new, self.search, self.items, self.archived):
            box.addWidget(w)

    def fill(self, rows: list[tuple[str, str, str]], current: str) -> None:
        """rows: (id, text, tooltip). Keeps the list as it is while nothing changed, so the keyboard position stays."""
        have = [(self.items.item(i).data(ID), self.items.item(i).text()) for i in range(self.items.count())]
        self.items.blockSignals(True)
        if have != [(i, t) for i, t, _ in rows]:
            self.items.clear()
            for i, text, tip in rows:
                item = QListWidgetItem(text)
                item.setData(ID, i)
                item.setToolTip(tip)
                self.items.addItem(item)
        for n, (i, _, _) in enumerate(rows):
            if i == current:
                self.items.setCurrentRow(n)
                break
        else:
            self.items.setCurrentItem(None)
        self.items.blockSignals(False)


def tooltip(text: str) -> str:
    """Tooltips read HTML when text looks like it; escaped, they show it."""
    from html import escape
    return f"<qt>{escape(text[:500])}</qt>"


class MainWindow(QMainWindow):
    attention = Signal(str, str, str)   # title, text, task id: something needs the user or has ended
    quit_wanted = Signal()
    signed_out = Signal()   # the core no longer knows this window's session, for example after a night asleep

    def __init__(self, client: Client, version: str, ui: QSettings) -> None:
        super().__init__()
        self.client, self.version, self.ui = client, version, ui
        self.settings: dict[str, Any] = {}
        self.tasks: list[dict[str, Any]] = []
        self.chats: list[dict[str, Any]] = []
        self.task: dict[str, Any] | None = None    # the open task, as the core describes it
        self.chat: dict[str, Any] | None = None
        self.metrics: list[dict[str, Any]] = []
        self.runtime: dict[str, Any] = {}
        self._opening = ""                         # another task or chat, on its way from the core: until then no action fits it
        self._no_ollama = False                    # asked again until it answers, so its start is noticed
        self._wanted = ""                          # the task or chat clicked last: slower answers for others are dropped
        self._seen: dict[str, str] = {}            # task id -> status at the last look, for notifications
        self._stream: Stream | None = None
        self._starting = False
        self._chat_busy: set[str] = set()
        self._list_calls = {"tasks": 0, "chats": 0}
        self.setWindowTitle("OMNI")
        self.setMinimumSize(820, 560)
        self._build()
        self._menus()
        screen = self.screen().availableGeometry()   # the buttons are at the bottom: keep them above the taskbar
        self.resize(min(1280, screen.width() - 40), min(840, screen.height() - 60))
        if ui.value("geometry"):
            self.restoreGeometry(ui.value("geometry"))   # Qt moves it onto a screen that exists
        if ui.value("split"):
            self.split.restoreState(ui.value("split"))
        self._poll = QTimer(self, interval=3000)
        self._poll.timeout.connect(self._tick)
        self._ticks = 0
        self._show_task()
        self._show_chat()

    # ---- layout
    def _build(self) -> None:
        self.side = QTabWidget()
        self.side.setAccessibleName("Tasks and chats")
        self.task_list, self.chat_list = ListPage("task"), ListPage("chat")
        self.side.addTab(self.task_list, "Tasks")
        self.side.addTab(self.chat_list, "Chats")
        self.side.setMinimumWidth(230)

        self.folder = QPushButton("Choose a project folder")
        self.folder.setToolTip("Change the project folder")
        self.transcript = Transcript()
        self.welcome = QWidget()
        box = QVBoxLayout(self.welcome)
        box.addStretch()
        box.addWidget(heading("What should we build?"))
        box.addWidget(label("OMNI reads your project and proposes edits, using a model on this computer unless you choose another. "
                            "Each task works in its own copy; your folder changes only when you review and merge."))
        self.ready = label()
        box.addWidget(self.ready)
        self.ready_button = QPushButton("Open settings")
        box.addWidget(self.ready_button, 0, Qt.AlignmentFlag.AlignLeft)
        box.addStretch()
        self.task_view = QStackedWidget()
        self.task_view.addWidget(self.welcome)
        self.task_view.addWidget(self.transcript)
        self.request = Composer("Task request", "Describe a task, for example: add input checks to parse() in src/parser.py")
        self.model = combo("Model")
        self.model.setMinimumWidth(160)
        self.mode = combo("Approvals", ("Ask first", "ask"), ("Automatic", "auto"), ("Read-only", "readonly"))
        self.workflow = combo("Workflow", ("No workflow", ""))
        self.stop_button, self.send_button = QPushButton("Stop"), QPushButton("Start task")
        tasks = QWidget()
        box = QVBoxLayout(tasks)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(self.task_view, 1)
        box.addWidget(self.request)
        row = QHBoxLayout()
        for w in (self.model, self.mode, self.workflow):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.stop_button)
        row.addWidget(self.send_button)
        box.addLayout(row)

        self.chat_title = QLineEdit()
        self.chat_title.setAccessibleName("Chat title")
        self.chat_title.setPlaceholderText("New chat")
        self.chat_title.setMaxLength(120)
        self.promote_button = QPushButton("Turn into task…")
        self.messages = Thread("Chat messages")
        self.question = Composer("Message", "Ask a question…")
        self.ask_button = QPushButton("Send")
        self.chat_note = label("Chat answers questions and plans work. It cannot see or change your project.")
        chats = QWidget()
        box = QVBoxLayout(chats)
        row = QHBoxLayout()
        row.addWidget(self.chat_title, 1)
        row.addWidget(self.promote_button)
        box.addLayout(row)
        box.addWidget(self.chat_note)
        box.addWidget(self.messages, 1)
        box.addWidget(self.question)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.ask_button)
        box.addLayout(row)

        self.pages = QStackedWidget()
        self.pages.addWidget(tasks)
        self.pages.addWidget(chats)
        self.split = QSplitter()
        self.split.addWidget(self.side)
        self.split.addWidget(self.pages)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([290, 990])
        self.split.setChildrenCollapsible(False)
        self.setCentralWidget(self.split)
        self.speed = label()
        self.speed.setWordWrap(False)
        self.statusBar().addPermanentWidget(self.speed)

        self.side.currentChanged.connect(self._tab)
        self.task_list.new.clicked.connect(self.new_task)
        self.chat_list.new.clicked.connect(self.new_chat)
        self.task_list.search.textChanged.connect(lambda _: (self._fill_tasks(), self.refresh_tasks()))
        self.chat_list.search.textChanged.connect(lambda _: self.refresh_chats())
        self.task_list.archived.toggled.connect(lambda _: self.refresh_tasks())
        self.chat_list.archived.toggled.connect(lambda _: self.refresh_chats())
        self.task_list.items.currentItemChanged.connect(lambda item, _: item and self.open_task(item.data(ID)))
        self.chat_list.items.currentItemChanged.connect(lambda item, _: item and self.open_chat(item.data(ID)))
        for page in (self.task_list, self.chat_list):
            page.items.customContextMenuRequested.connect(lambda pos, p=page: self.item_menu.exec(p.items.mapToGlobal(pos)))
        self.folder.clicked.connect(self.change_folder)
        self.ready_button.clicked.connect(self.open_settings)
        self.request.submitted.connect(self.send_task)
        self.send_button.clicked.connect(self.send_task)
        self.stop_button.clicked.connect(self.stop_task)
        self.model.activated.connect(lambda _: self.quick_set(model=self.model.currentData()))
        self.mode.activated.connect(lambda _: self.quick_set(mode=self.mode.currentData()))
        self.transcript.answered.connect(self.answer)
        self.transcript.action.connect(self.act)
        self.question.submitted.connect(self.send_message)
        self.ask_button.clicked.connect(self.send_message)
        self.promote_button.clicked.connect(self.promote)
        self.chat_title.editingFinished.connect(self._rename_open_chat)

    def _menus(self) -> None:
        def add(menu: QMenu, text: str, run, keys: str = "") -> QAction:
            a = QAction(text, self)
            # An entry chosen through the accessibility interface leaves the menu open, so close it; and run after this call,
            # because a dialog opened inside it would block that interface.
            a.triggered.connect(lambda _=False: (menu.close(), QTimer.singleShot(0, run)))
            if keys:
                a.setShortcut(QKeySequence(keys))
                a.setAutoRepeat(False)
            menu.addAction(a)
            return a
        bar = self.menuBar()
        m = bar.addMenu("&File")
        add(m, "&New task or chat", lambda: self.new_chat() if self.side.currentIndex() == CHATS else self.new_task(), "Ctrl+N")
        add(m, "&Choose project folder…", self.change_folder, "Ctrl+O")
        m.addSeparator()
        add(m, "&Settings…", self.open_settings, "Ctrl+,")
        m.addSeparator()
        add(m, "Close &window", self.close, "Ctrl+W")
        add(m, "&Quit OMNI", self.quit_wanted.emit, "Ctrl+Q")
        m = bar.addMenu("&View")
        add(m, "&Tasks", lambda: self.side.setCurrentIndex(TASKS), "Ctrl+1")
        add(m, "&Chats", lambda: self.side.setCurrentIndex(CHATS), "Ctrl+2")
        add(m, "&Search", self._focus_search, "Ctrl+K")
        add(m, "Write a &message", lambda: (self.question if self.side.currentIndex() == CHATS else self.request).setFocus(), "Ctrl+L")
        add(m, "&Refresh", self.refresh, "F5")
        m = self.item_menu = bar.addMenu("&Task or chat")
        self.acts = {"stop": add(m, "&Stop task", self.stop_task, "Ctrl+."),
                     "review": add(m, "&Review and merge…", lambda: self.act("review"), "Ctrl+R"),
                     "changes": add(m, "&View changes…", lambda: self.act("changes"), "Ctrl+D"),
                     "undo": add(m, "&Undo changes…", lambda: self.act("undo")),
                     "rerun": add(m, "Run a&gain", lambda: self.act("rerun")),
                     "ask": add(m, "As&k about this task", lambda: self.act("ask")),
                     "promote": add(m, "&Turn chat into task…", self.promote)}
        m.addSeparator()
        self.acts |= {"rename": add(m, "Re&name…", self.rename, "F2"), "archive": add(m, "&Archive", lambda: self.archive(True)),
                      "restore": add(m, "R&estore from archive", lambda: self.archive(False)), "delete": add(m, "&Delete…", self.delete)}
        m.aboutToShow.connect(self._enable)
        m.aboutToHide.connect(lambda: QTimer.singleShot(0, self._enable_all))
        m = bar.addMenu("&Help")
        add(m, "&Diagnostics…", self.open_diagnostics)
        add(m, "&About OMNI", lambda: message(self, f"OMNI {self.version}\nLocal AI coding agent.\n\nThe window uses Qt 6 through PySide6 "
                                                    "(LGPL 3)."))

    def _possible(self) -> set[str]:
        if self._opening:
            return set()
        if self.side.currentIndex() == CHATS:
            if not self.chat:
                return set()
            return {"rename", "promote"} | ({"restore", "delete"} if self.chat.get("archived") else {"archive"})
        if not self.task:
            return set()
        if self.task["status"] in ACTIVE:
            return {"stop"}
        hidden = self.task_list.archived.isChecked()
        return {name for name, _ in actions_of(self.task)} | {"rename"} | ({"restore", "delete"} if hidden else {"archive"})

    def _enable(self) -> None:
        possible = self._possible()
        for name, action in self.acts.items():
            action.setEnabled(name in possible)

    def _enable_all(self) -> None:   # shortcuts work with the menu closed; each action checks for itself
        for action in self.acts.values():
            action.setEnabled(True)

    def _focus_search(self) -> None:
        page = self.chat_list if self.side.currentIndex() == CHATS else self.task_list
        page.search.setFocus()
        page.search.selectAll()

    def flash(self, text: str) -> None:
        self.statusBar().showMessage(" ".join(text.split()), 8000)

    def _failed(self, exc: CoreError) -> None:
        if exc.status == 0:   # the core is gone: the app's own watch says so once, not every failed call
            self.flash(str(exc))
        else:
            problem(self, str(exc))

    # ---- loading
    def begin(self, core: Client | None = None) -> None:
        """Load everything; `core` replaces the connection after the core was restarted."""
        if core is not None:
            self.client = core
            self._close_stream()
        self._poll.start()
        self.refresh()
        call(self, lambda: self.client.get("settings"), self.use_settings, self._failed)
        call(self, lambda: self.client.get("workflows")["workflows"], self._have_workflows, self._failed)
        call(self, lambda: self.client.get("setup"), self._have_setup, lambda exc: None)
        if self.task:
            self.open_task(self.task["id"])

    def refresh(self) -> None:
        self.refresh_tasks()
        self.refresh_chats()

    def _have_workflows(self, found: list[dict[str, Any]]) -> None:
        kept = self.workflow.currentData()
        self.workflow.clear()
        self.workflow.addItem("No workflow", "")
        for w in found:
            self.workflow.addItem(w["name"], w["id"])
            self.workflow.setItemData(self.workflow.count() - 1, tooltip(w["use_when"]), Qt.ItemDataRole.ToolTipRole)
        choose(self.workflow, kept)

    def _have_setup(self, info: dict[str, Any]) -> None:
        if info["needed"]:
            dialogs.SetupWizard(self, self.client, info, self.use_settings).open()

    def use_settings(self, s: dict[str, Any]) -> None:
        self.settings, self._no_ollama = s, False
        folder = Path(s["workspace"]).name if s["workspace"] else ""
        self.folder.setText(f"Project: {folder}".replace("&", "&&") if folder else "Choose a project folder")
        self.folder.setToolTip(tooltip(s["workspace"] or "No project folder chosen"))
        choose(self.mode, s["mode"])
        local = s["provider"] == "ollama"
        self._models([])
        self.model.setEnabled(local)
        missing = [text for ok, text in ((s["model"] or s["provider"] == "anthropic", "Choose a model."),
                                         (s["workspace"], "Choose a project folder.")) if not ok]
        self.ready.setText("Before the first task: " + " ".join(missing) if missing else "")
        self.ready_button.setVisible(bool(missing))
        if local:
            call(self, lambda: self.client.get("models")["models"], self._models, self._no_models)

    def _no_models(self, exc: CoreError) -> None:
        self._no_ollama = True
        self.ready.setText("Ollama is not running, so no model on this computer can answer. Start Ollama, or choose another source in Settings.")
        self.ready_button.setVisible(True)

    def _models(self, found: list[dict[str, Any]]) -> None:
        chosen, names = self.settings["model"], [m["name"] for m in found]
        self.model.clear()
        for name in ([] if chosen in names else [chosen]) + names:
            self.model.addItem(name or "Choose a model", name)
        choose(self.model, chosen)

    def refresh_tasks(self) -> None:
        self._list_calls["tasks"] += 1
        mine, archived = self._list_calls["tasks"], self.task_list.archived.isChecked()
        q = self.task_list.search.text().strip()   # adds older tasks to the list; _fill_tasks shows what matches

        def have(found: list[dict[str, Any]]) -> None:
            if mine != self._list_calls["tasks"]:
                return
            if not archived:
                self._notify(found)
            self.tasks = found
            self._fill_tasks()
        call(self, lambda: self.client.get("sessions", archived=archived, q=q)["sessions"], have, self._poll_failed)

    def _fill_tasks(self) -> None:
        want = self.task_list.search.text().strip().lower()
        rows = []
        for s in self.tasks:
            title = " ".join((s.get("title") or s["task"]).split())
            if want in f"{title} {s['task']}".lower():
                state = STATUS.get(s["status"], s["status"]) + (" · review and merge" if s.get("kept_copy") else "")
                rows.append((s["id"], f"{MARK.get(s['status'], '■')} {title[:200]}\n{state}", tooltip(s["task"])))
        self.task_list.fill(rows, self.task["id"] if self.task else "")

    def refresh_chats(self) -> None:
        self._list_calls["chats"] += 1
        mine = self._list_calls["chats"]
        q, archived = self.chat_list.search.text().strip(), self.chat_list.archived.isChecked()

        def have(found: list[dict[str, Any]]) -> None:
            if mine != self._list_calls["chats"]:
                return
            self.chats = found
            self.chat_list.fill([(c["id"], c["title"] or "New chat", tooltip(c["title"])) for c in found], self.chat["id"] if self.chat else "")
        call(self, lambda: self.client.get("conversations", q=q, archived=archived)["conversations"], have, lambda exc: self.flash(str(exc)))

    def _poll_failed(self, exc: CoreError) -> None:
        if exc.status != 401:
            self.flash(str(exc))
        elif self._poll.isActive():
            self._poll.stop()   # begin() starts it again
            self.signed_out.emit()

    def _tick(self) -> None:
        """Every 3 s; the core also learns from it that this window is still open (its approvals stay here, D-051)."""
        self._ticks += 1
        busy = any(s["status"] in ACTIVE for s in self.tasks) or bool(self.task and self.task["status"] in ACTIVE)
        if self.task_list.archived.isChecked() and busy:   # the archive list does not hold the running tasks
            call(self, lambda: self.client.get("sessions")["sessions"], self._notify, self._poll_failed)
        elif busy or self._ticks % 5 == 0:
            self.refresh_tasks()
        else:
            call(self, lambda: self.client.get("session"), None, self._poll_failed)
        if self._no_ollama and self.isVisible():
            call(self, lambda: self.client.get("models"), lambda _: self._no_ollama and self.use_settings(self.settings), lambda exc: None)
        if busy and self.isVisible():
            call(self, lambda: self.client.get("runtime"), lambda r: (setattr(self, "runtime", r), self._show_speed()), lambda exc: None)

    def _notify(self, found: list[dict[str, Any]]) -> None:
        for s in found:
            before, now = self._seen.get(s["id"]), s["status"]
            self._seen[s["id"]] = now
            if before is None or before == now:
                continue
            title = " ".join((s.get("title") or s["task"]).split())[:120]
            if now == "waiting":
                self.attention.emit("OMNI needs your approval", title, s["id"])
            elif now not in ACTIVE and before in ACTIVE:
                self.attention.emit(f"Task: {STATUS.get(now, now).lower()}", title, s["id"])

    def unfinished(self) -> bool:
        return any(s in ACTIVE for s in self._seen.values()) or bool(self.task and self.task["status"] in ACTIVE)

    # ---- tasks
    def _tab(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.speed.setVisible(index == TASKS)

    def new_task(self) -> None:
        self.side.setCurrentIndex(TASKS)
        self._wanted = self._opening = ""
        self._close_stream()
        self.task = None
        self._show_task()
        self._fill_tasks()
        self.request.setFocus()

    def _show_task(self) -> None:
        running = bool(self.task and self.task["status"] in ACTIVE)
        self.task_view.setCurrentWidget(self.transcript if self.task else self.welcome)
        self.stop_button.setVisible(running)
        self.send_button.setEnabled(not running and not self._starting)
        self.request.setReadOnly(running)
        self.request.setPlaceholderText("OMNI is working on this task…" if running else
                                        "Describe a task, for example: add input checks to parse() in src/parser.py")
        self.request.viewport().update()   # Qt does not redraw a changed placeholder by itself
        self._show_speed()

    def open_task(self, sid: str) -> None:
        self.side.setCurrentIndex(TASKS)
        self._wanted, self._opening = sid, "" if self.task and self.task["id"] == sid else sid

        def have(s: dict[str, Any]) -> None:
            if self._wanted != sid:
                return
            self._use_task(s, s["events"])
            self._opened(sid)
        call(self, lambda: self.client.get(f"sessions/{sid}"), have,
             lambda exc: (self._opened(sid, self.task_list), self._failed(exc), self.refresh_tasks()))

    def _opened(self, which: str, failed_in: ListPage | None = None) -> None:
        """The task or chat clicked last is on the screen, or cannot be shown: then `failed_in` is the list it was clicked in.
        A menu opened by a right click on it is waiting."""
        if self._opening == which:
            self._opening = ""
            if failed_in:   # the one open before is still there: nothing may look like a choice for the one clicked
                self.item_menu.close()
                failed_in.items.setCurrentItem(None)
            elif self.item_menu.isVisible():
                self._enable()

    def _use_task(self, s: dict[str, Any], events: list[dict[str, Any]]) -> None:
        self._close_stream()
        self.task = s
        self.metrics = [e["data"] for e in events if e["kind"] == "metrics"]
        self.transcript.show_task(s, events)
        self._show_task()
        self._fill_tasks()
        if s["status"] in ACTIVE:
            self._follow(s["id"], len(events))

    def _close_stream(self) -> None:
        if self._stream:
            self._stream.close()
            self._stream = None

    def _follow(self, sid: str, after: int) -> None:
        stream = self._stream = Stream()
        client = self.client

        def read() -> None:
            seen, tries = after, 0
            while not stream.closed and tries < 30:
                try:
                    for e in client.events(sid, seen, stream):
                        seen, tries = seen + 1, 0
                        later(self, lambda e=e: self._stream is stream and self._event(e))
                        if e["kind"] == "end":
                            return
                except CoreError as exc:
                    if exc.status:
                        return
                tries += 1
                time.sleep(1)   # the connection ended early: go on from the next event
        threading.Thread(target=read, daemon=True).start()

    def _event(self, e: dict[str, Any]) -> None:
        kind, task = e["kind"], self.task
        if kind == "metrics":
            self.metrics.append(e["data"])
            self._show_speed()
        task["status"] = {"approval": "waiting", "approval_result": "running", "end": e["data"].get("status")}.get(
            kind, "queued" if kind == "info" and e["message"].startswith("waiting for")
            else "running" if task["status"] == "queued" else task["status"])
        self.transcript.add_event(e)
        if kind == "end":
            self._close_stream()
            self._show_task()
        if kind in ("approval", "end"):
            self.refresh_tasks()   # also raises the notification
        if kind in ("approval_result", "end"):   # "Approve all" changes what the task can do; the end, what can be done with it
            sid = task["id"]

            def have(s: dict[str, Any]) -> None:
                if self.task and self.task["id"] == sid:
                    self.task.update({k: v for k, v in s.items() if k not in ("status", "events")})
                    self.transcript.set_access(s)
                    self.transcript.set_actions(self.task)
            call(self, lambda: self.client.get(f"sessions/{sid}"), have, lambda exc: None)

    def send_task(self) -> None:
        text = self.request.toPlainText().strip()
        if not text or self._starting or (self.task and self.task["status"] in ACTIVE):
            return
        self._starting = True   # a second Enter must not start a second task
        self.send_button.setEnabled(False)
        self.flash("Making the task's own copy of your project…")
        body = {"task": text, "workflow": self.workflow.currentData()}

        def failed(exc: CoreError) -> None:
            self._starting = False
            self._show_task()
            self._failed(exc)

        def started(s: dict[str, Any]) -> None:
            self._starting = False
            self.request.clear()
            self._started(s)
        call(self, lambda: self.client.post("sessions", body, timeout=900), started, failed)

    def _started(self, s: dict[str, Any]) -> None:
        self.side.setCurrentIndex(TASKS)
        self._wanted, self._opening = s["id"], ""
        self._seen[s["id"]] = s["status"]
        self.task_list.archived.setChecked(False)
        self.statusBar().clearMessage()
        self._use_task(s, [])
        self.refresh_tasks()

    def stop_task(self) -> None:
        if self.task and self.task["status"] in ACTIVE:
            sid = self.task["id"]
            call(self, lambda: self.client.post(f"sessions/{sid}/stop"), None, self._failed)

    def answer(self, answer: str, approval_id: str) -> None:
        if not self.task:
            return
        sid = self.task["id"]

        def send() -> Any:
            return self.client.post(f"sessions/{sid}/approval", {"answer": answer, "approval_id": approval_id})

        def failed(exc: CoreError) -> None:
            if exc.status == 403 and ask(self, "This task was started in another OMNI window. If that window is closed, approve its "
                                               "actions from this one?"):
                call(self, lambda: (self.client.post(f"sessions/{sid}/take-over"), send()), None, again)
            else:
                again(exc if exc.status != 403 else None)

        def again(exc: CoreError | None) -> None:
            if exc:
                self._failed(exc)
            if self.task and self.task["id"] == sid:   # show what the core is waiting for now
                self.open_task(sid)
        call(self, send, None, failed)

    def act(self, name: str) -> None:
        if name not in self._possible() or not self.task or self.side.currentIndex() != TASKS:
            return
        sid = self.task["id"]

        def finished(text: str) -> None:
            self.flash(text)
            self.open_task(sid)
            self.refresh_tasks()
        if name == "review":
            dialogs.ReviewDialog(self, self.client, sid, finished).open()
        elif name == "changes":
            dialogs.ChangesDialog(self, self.client, sid).open()
        elif name == "undo":
            if ask(self, "Put back every file this task changed? Files changed again since then are kept as they are."):
                call(self, lambda: self.client.post(f"sessions/{sid}/undo")["restored"],
                     lambda files: finished(f"Restored {len(files)} file(s)"), self._failed)
        elif name == "rerun":
            text = self.task["task"]
            self.new_task()
            self.request.setPlainText(text)
            self.flash("Look at the request, then press Enter to run it again")
        elif name == "ask":
            call(self, lambda: self.client.post(f"sessions/{sid}/ask"), lambda c: (self.refresh_chats(), self.open_chat(c["id"])), self._failed)

    def _show_speed(self) -> None:
        parts = []
        if self.task and self.metrics:
            last = self.metrics[-1]
            used = last.get("context_tokens_est") or last["prompt_tokens"]
            parts = [f"{last['tokens_per_s']:.1f} tokens/s", f"step {last['step']}: {last['seconds']:.1f} s",
                     f"context about {used} of {last['num_ctx']}", f"{sum(m['gen_tokens'] for m in self.metrics)} tokens in all"]
            if last.get("truncated"):
                parts.append("step hit the token cap")
        if self.task and self.task["status"] in ACTIVE and self.runtime:
            ram = self.runtime.get("ram")
            if ram:
                parts.append(f"memory {size(ram['available_bytes'])} free of {size(ram['total_bytes'])}")
            loaded = next((m for m in self.runtime["loaded"] if m["name"] == self.task["model"]), None)
            if loaded:
                parts.append(f"{loaded['gpu_percent']}% on the GPU")
        self.speed.setText("  ·  ".join(parts))

    # ---- chats
    def new_chat(self) -> None:
        call(self, lambda: self.client.post("conversations", {}), lambda c: (self.chat_list.archived.setChecked(False), self.refresh_chats(),
                                                                         self.open_chat(c["id"]), self.question.setFocus()), self._failed)

    def open_chat(self, cid: str) -> None:
        self.side.setCurrentIndex(CHATS)
        self._wanted, self._opening = cid, "" if self.chat and self.chat["id"] == cid else cid

        def have(c: dict[str, Any]) -> None:
            if self._wanted == cid:
                self.chat = c
                self._show_chat()
                self._opened(cid)
        call(self, lambda: self.client.get(f"conversations/{cid}"), have,
             lambda exc: (self._opened(cid, self.chat_list), self._failed(exc), self.refresh_chats()))

    def _show_chat(self) -> None:
        c = self.chat
        busy = bool(c and c["id"] in self._chat_busy)
        self.messages.clear()
        self.chat_title.setText(c["title"] if c else "")
        for w in (self.chat_title, self.question):
            w.setEnabled(bool(c) and not busy)
        self.ask_button.setEnabled(bool(c) and not busy)
        self.promote_button.setEnabled(bool(c and any(m["role"] == "user" for m in c["messages"])))
        if not c:
            self.messages.add(heading("Chat with OMNI"))
            self.messages.add(label("Ask questions and plan work, then turn the chat into a task when you want OMNI to work on files."))
            return
        for m in c["messages"]:
            if m["role"] == "task_context":
                self.messages.add(Section("Task record this chat is about (read-only)", lambda t=m["content"]: Text(t, "Task record", fixed=True)))
            else:
                self.messages.say("You" if m["role"] == "user" else "OMNI", m["content"])
        if busy:
            self.messages.add(label("Thinking…", "note"))
        if c.get("tasks"):
            self.messages.add(label("Tasks from this chat: " + "; ".join(f"{t['task'][:40]} ({STATUS.get(t['status'], t['status'])})" for t in c["tasks"])))

    def send_message(self) -> None:
        text = self.question.toPlainText().strip()
        if not text or not self.chat or self.chat["id"] in self._chat_busy:
            return
        cid = self.chat["id"]
        self._chat_busy.add(cid)
        self.question.clear()
        self.chat["messages"].append({"role": "user", "content": text})
        self._show_chat()

        def ended(failed: CoreError | None) -> None:
            self._chat_busy.discard(cid)
            self.refresh_chats()
            if self.chat and self.chat["id"] == cid:
                if failed:   # give the words back; sending the same ones again continues where the core stopped
                    self.chat["messages"].pop()
                    self.question.setPlainText(text)
                    self._show_chat()
                elif self.side.currentIndex() == CHATS:
                    self.open_chat(cid)
                else:
                    self.chat = None
                    self._show_chat()
            if failed:
                self._failed(failed)
        call(self, lambda: self.client.send_message(cid, text), lambda _: ended(None), ended)

    def _rename_open_chat(self) -> None:
        title = self.chat_title.text().strip()
        if self.chat and title and title != self.chat["title"]:
            cid, self.chat["title"] = self.chat["id"], title
            call(self, lambda: self.client.post(f"conversations/{cid}/rename", {"title": title}), lambda _: self.refresh_chats(), self._failed)

    def promote(self) -> None:
        if self.side.currentIndex() == CHATS and self.chat and self.promote_button.isEnabled():
            cid = self.chat["id"]
            call(self, lambda: self.client.post(f"conversations/{cid}/promote"),
                 lambda draft: dialogs.PromoteDialog(self, self.client, draft, self._started).open(), self._failed)

    # ---- both lists
    def _item(self) -> tuple[str, str, str]:
        """(API path, name, kind) of what is open on this side."""
        if self.side.currentIndex() == CHATS:
            return f"conversations/{self.chat['id']}", self.chat["title"] or "New chat", "chat"
        return f"sessions/{self.task['id']}", self.task.get("title") or self.task["task"], "task"

    def rename(self) -> None:
        if "rename" not in self._possible():
            return
        path, name, kind = self._item()
        title, ok = QInputDialog.getText(self, "Rename", f"Name for this {kind}" + (" (empty: show the request again)" if kind == "task" else ""),
                                         text=name[:120])
        if ok and (title.strip() or kind == "task"):
            self._change(lambda: self.client.post(f"{path}/rename", {"title": title.strip()[:120]}), keep=True)

    def archive(self, archived: bool) -> None:
        if ("archive" if archived else "restore") in self._possible():
            path = self._item()[0]
            self._change(lambda: self.client.post(f"{path}/archive", archived=archived))

    def delete(self) -> None:
        if "delete" not in self._possible():
            return
        path, name, kind = self._item()
        kept = ("Your files are not touched, and the audit log keeps a record of the task." if kind == "task"
                else "Tasks started from it are kept.")
        if ask(self, f"Delete the {kind} \"{' '.join(name.split())[:80]}\"? This cannot be undone. {kept}"):
            self._change(lambda: self.client.post(f"{path}/delete"))

    def _change(self, run, keep: bool = False) -> None:
        chats = self.side.currentIndex() == CHATS
        item = self.chat if chats else self.task

        def changed(_: Any) -> None:
            if keep:
                (self.open_chat if chats else self.open_task)(item["id"])
            elif chats and self.chat and self.chat["id"] == item["id"]:
                self.chat = None
                self._show_chat()
            elif not chats and self.task and self.task["id"] == item["id"]:
                self.task = None
                self._show_task()
            self.refresh()
        call(self, run, changed, self._failed)

    # ---- settings and dialogs
    def quick_set(self, **patch: Any) -> None:
        # from what is stored now: this window's copy may be older than a change made in another window
        call(self, lambda: self.client.call("PUT", "settings", {**self.client.get("settings"), **patch}), self.use_settings,
             lambda exc: (self._failed(exc), self.use_settings(self.settings)))

    def change_folder(self) -> None:
        if not self.settings:
            return
        folder = pick_folder(self, self.settings["workspace"])
        if folder:
            self.quick_set(workspace=folder)

    def open_settings(self) -> None:
        call(self, lambda: self.client.get("settings"),
             lambda s: dialogs.SettingsDialog(self, self.client, s, self.use_settings).open(), self._failed)

    def open_diagnostics(self) -> None:
        dialogs.DiagnosticsDialog(self, self.client, self.version).open()

    def remember(self) -> None:
        self.ui.setValue("geometry", self.saveGeometry())
        self.ui.setValue("split", self.split.saveState())
        self.ui.sync()


