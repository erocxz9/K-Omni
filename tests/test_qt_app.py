"""The native window (D-055): real widgets without a display, talking to a real core over its real API. Only the model is
scripted, and message boxes are answered by the test."""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

import omni_desktop
from agent import api, session_auth
from agent.llm import ChatReply, LLMError
from agent.qt_app import app as qt_app, dialogs, window as window_module, work
from agent.qt_app.client import Client, CoreError
from agent.qt_app.widgets import ApprovalCard, Diff, Text, Transcript, label
from agent.service import SessionManager
from agent.settings import Settings, config_dir, load, save
from agent.store import Store
from tests.test_task_copies import EDIT, model

ICON = Path(omni_desktop.__file__).parent / "ui" / "app" / "favicon.ico"
NEW = ("write_file", {"path": "notes.md", "content": "- <b>note</b>\n"})


def until(check, seconds=20):
    def done() -> bool:
        try:
            return check()
        except PermissionError:   # Windows: the file is being replaced at this moment
            return False
    end = time.time() + seconds
    while not done():
        assert time.time() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.005)


def settle(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "shop"
    p.mkdir()
    (p / "a.py").write_bytes(b"x = 1\n")
    save(Settings(model="m", workspace=str(p), mode="ask", setup_done=True))
    return p


@pytest.fixture
def core(tmp_path, project, monkeypatch):
    """A core with its API, as the background process runs it."""
    m = SessionManager(client_factory=model(EDIT, NEW), store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api, "manager", m)
    port = omni_desktop.free_port()
    server, thread = omni_desktop.serve(port, "t" * 40)
    m.url = lambda: omni_desktop.launch_url(port)
    yield m
    for s in m.sessions.values():
        m.stop(s.id) if s.status in ("queued", "running", "waiting") else None
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def said(monkeypatch):
    """Every question and message, answered with `answer`; nothing is ever shown that would wait for a person."""
    class Said(list):
        answer = True
    out = Said()
    monkeypatch.setattr(window_module, "ask", lambda _, text: out.append(text) or out.answer)
    monkeypatch.setattr(dialogs, "ask", lambda _, text: out.append(text) or out.answer)
    for module in (window_module, dialogs, work):
        monkeypatch.setattr(module, "problem", lambda _, text: out.append(text))
    return out


@pytest.fixture
def win(core, said, tmp_path):
    qt_app.make_qt(ICON)
    w = window_module.MainWindow(Client(core.url()), "0", QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    w.show()
    w.begin()
    until(lambda: w.settings and w.workflow.count() > 1)
    yield w
    w._poll.stop()
    w._close_stream()
    w.deleteLater()
    settle(0.05)


def start(w, text="change x"):
    w.request.setPlainText(text)
    QTest.keyClick(w.request, Qt.Key.Key_Return)
    until(lambda: w.task and w.task["status"] == "waiting" and w.transcript._approval)


def press(card, text):
    button = next(b for b in card.findChildren(QPushButton) if text in b.text().replace("&", ""))
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def finish(w, text="Approve"):
    while True:
        card = w.transcript._approval
        press(card, text)
        until(lambda: w.task["status"] not in ("queued", "running", "waiting") or w.transcript._approval is not card)
        if w.task["status"] not in ("queued", "running", "waiting"):
            until(lambda: "can_undo" in w.task)
            return settle()


def dialog(w, kind):
    until(lambda: any(d.isVisible() for d in w.findChildren(kind)))
    return next(d for d in w.findChildren(kind) if d.isVisible())


# ---------------------------------------------------------------- a task from request to merge and back
def test_a_task_is_approved_reviewed_partly_merged_and_undone_in_the_window(win, project, core):
    start(win)
    assert (project / "a.py").read_bytes() == b"x = 1\n" and "+x = 2" in win.transcript._approval.findChild(Diff).toPlainText()
    finish(win)
    assert (project / "a.py").read_bytes() == b"x = 1\n" and not (project / "notes.md").exists()
    win.act("review")
    d = dialog(win, dialogs.ReviewDialog)
    until(lambda: d.review)
    assert [d.files.item(i).text() for i in range(2)] == ["a.py", "notes.md"] and "+x = 2" in d.diff.toPlainText()
    d.files.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert "1 of 2" in d.merge_button.text()
    QTest.mouseClick(d.merge_button, Qt.MouseButton.LeftButton)
    until(lambda: (project / "a.py").read_bytes() == b"x = 2\n")
    assert not (project / "notes.md").exists()
    until(lambda: win.task.get("can_undo") and win.task["kept_copy"])
    win.act("undo")
    until(lambda: (project / "a.py").read_bytes() == b"x = 1\n")
    until(lambda: not win.task["can_undo"])
    win.act("review")
    d = dialog(win, dialogs.ReviewDialog)
    until(lambda: d.review)
    d.discard()
    until(lambda: not win.task["kept_copy"])
    assert (project / "a.py").read_bytes() == b"x = 1\n" and core.get(win.task["id"]).status == "needs_review"   # tests cannot run


def test_nothing_is_approved_merged_or_deleted_by_enter_alone(win, project, core, said):
    start(win)
    card = win.transcript._approval
    assert not any(b.isDefault() or b.autoDefault() for b in card.findChildren(QPushButton))
    for target in (card, win.transcript, win, win.request):
        QTest.keyClick(target, Qt.Key.Key_Return)
    settle()
    assert core.get(win.task["id"]).status == "waiting" and len(core.sessions) == 1
    finish(win)
    win.act("review")
    d = dialog(win, dialogs.ReviewDialog)
    until(lambda: d.review)
    QTest.keyClick(d, Qt.Key.Key_Return)
    settle()
    assert (project / "a.py").read_bytes() == b"x = 1\n" and win.task["kept_copy"] and said == []


def test_denying_and_stopping(win, project, core):
    start(win)
    first = win.transcript._approval
    press(first, "Deny")
    until(lambda: win.transcript._approval is not first)
    assert not first.buttons.isVisible()
    win.stop_task()
    until(lambda: win.task["status"] == "stopped")
    assert not Path(core.get(win.task["id"]).workspace).exists()      # nothing was changed, so no copy is kept
    assert (project / "a.py").read_bytes() == b"x = 1\n" and win.send_button.isEnabled()


def test_a_second_enter_starts_no_second_task(win, core):
    win.request.setPlainText("x")
    win.send_task()
    win.send_task()
    until(lambda: win.task)
    settle()
    assert len(core.sessions) == 1


def test_a_task_that_cannot_start_gives_the_request_back(win, core, said, project):
    import shutil
    shutil.rmtree(project)
    win.request.setPlainText("keep these words")
    win.send_task()
    until(lambda: said)
    assert win.request.toPlainText() == "keep these words" and win.send_button.isEnabled() and not core.sessions


# ---------------------------------------------------------------- approvals belong to one window
def test_another_windows_approval_is_refused_and_taking_over_needs_a_yes(win, core, said, monkeypatch, tmp_path):
    start(win)
    sid = win.task["id"]
    other = window_module.MainWindow(Client(core.url()), "0", QSettings(str(tmp_path / "o.ini"), QSettings.Format.IniFormat))
    other.begin()
    other.open_task(sid)
    until(lambda: other.task and other.transcript._approval)
    said.answer = False
    press(other.transcript._approval, "Approve")
    until(lambda: said)
    settle()
    assert "another OMNI window" in said[0] and core.get(sid).status == "waiting"
    said.answer = True
    press(other.transcript._approval, "Approve")            # says yes, but the first window is still open: the core refuses
    until(lambda: any("still open" in t for t in said))
    assert core.get(sid).status == "waiting"
    monkeypatch.setattr(session_auth, "WINDOW_GONE_SECONDS", -1)   # the first window is gone
    until(lambda: other.transcript._approval.buttons.isEnabled())
    first = core.get(sid).pending_approval
    press(other.transcript._approval, "Approve")
    until(lambda: core.get(sid).pending_approval != first)
    other._poll.stop()
    other._close_stream()


def test_the_window_connects_only_to_this_computer_and_needs_the_launch_code(core):
    for url in ("http://example.com:80/?launch=x", "http://127.0.0.1/?launch=x"):
        with pytest.raises(CoreError, match="only to the core"):
            Client(url)
    url = core.url()
    Client(url)
    with pytest.raises(CoreError) as used:                  # a code works once
        Client(url)
    assert used.value.status == 401


# ---------------------------------------------------------------- nothing from a model is formatting
def test_text_from_models_and_files_is_shown_as_it_is(win):
    trap = "<img src='file:///c:/x'><b>bold</b> \u202egnp.exe & more"
    t = Transcript()
    t.show_task({"task": trap, "status": "done", "access": None, "result": None},
                [{"kind": k, "message": trap, "data": {"tool": trap, "args": {"path": trap}}} for k in
                 ("assistant", "warn", "error", "tool_call", "tool_result", "final")])
    shown = [x.text() for x in t.findChildren(QLabel)] + [x.toPlainText() for x in t.findChildren(Text)] + \
        [x.text() for x in t.findChildren(QPushButton)]
    assert all(x.textFormat() == Qt.TextFormat.PlainText for x in t.findChildren(QLabel))
    assert sum("<b>bold</b>" in x for x in shown) >= 6 and not any("\u202e" in x for x in shown)
    assert "&lt;b&gt;" in window_module.tooltip(trap)
    assert label("<b>x</b>").textFormat() == Qt.TextFormat.PlainText


def test_a_new_file_is_not_coloured_as_a_diff_and_a_long_one_is_whole():
    event = {"data": {"tool": "write_file", "args": {"path": "n"}, "preview": "new file n\n" + "- x\n" * 3000, "approval_id": "1"}}
    assert ApprovalCard(event, True).findChild(Diff)._colours is None
    assert ApprovalCard(event, True).findChild(Diff).toPlainText().count("- x") == 3000


# ---------------------------------------------------------------- chats
def test_chat_keeps_its_words_when_the_model_fails_and_becomes_a_task_only_after_a_look(win, core, project, said):
    replies = [ChatReply(content="use a set")]

    class Answers(model()):
        def chat(self, messages, tools):
            if not replies:
                raise LLMError("model is gone")
            return replies.pop()
    core.client_factory = Answers
    win.new_chat()
    until(lambda: win.chat)
    win.question.setPlainText("How to dedupe?")
    QTest.keyClick(win.question, Qt.Key.Key_Return)
    until(lambda: len(win.chat["messages"]) == 2 and not win._chat_busy)
    assert win.chat["messages"][1]["content"] == "use a set"
    win.question.setPlainText("And then?")
    win.send_message()
    until(lambda: said)
    assert win.question.toPlainText() == "And then?" and len(win.chat["messages"]) == 2
    win.promote()
    d = dialog(win, dialogs.PromoteDialog)
    assert not core.sessions and d.task.toPlainText().startswith("And then?")
    core.client_factory = model(EDIT)
    d.task.setPlainText("change x")
    d.start()
    until(lambda: win.task and win.task["conversation_id"])
    assert win.side.currentIndex() == window_module.TASKS and core.get(win.task["id"]).task == "change x"


# ---------------------------------------------------------------- lists
def test_rename_archive_restore_and_delete(win, core, said, monkeypatch):
    start(win)
    finish(win)
    sid = win.task["id"]
    core.worktree_discard(sid)
    monkeypatch.setattr(window_module.QInputDialog, "getText", lambda *a, **k: ("My name", True))
    win.rename()
    until(lambda: "My name" in (win.task_list.items.item(0).text() if win.task_list.items.count() else ""))
    win.archive(True)
    until(lambda: win.task is None and win.task_list.items.count() == 0)
    win.task_list.archived.setChecked(True)
    until(lambda: win.task_list.items.count() == 1)
    win.task_list.items.setCurrentRow(0)
    until(lambda: win.task)
    assert win._possible() >= {"restore", "delete"}
    said.answer = False
    win.delete()
    settle()
    assert core.get(sid)
    said.answer = True
    win.delete()
    until(lambda: win.task_list.items.count() == 0)
    assert "cannot be undone" in said[-1]
    with pytest.raises(KeyError):
        core.get(sid)


def test_a_menu_entry_opens_its_dialog_after_the_call_that_chose_it(win, core, said, monkeypatch):
    """Found by the app scenarios (S15): chosen through the accessibility interface, "Rename…" blocked that interface until
    its dialog was closed, so voice control or a screen reader could not use the dialog."""
    start(win)
    finish(win)
    asked = []
    monkeypatch.setattr(window_module.QInputDialog, "getText", lambda *a, **k: asked.append(1) or ("", False))
    win.item_menu.popup(win.mapToGlobal(win.rect().center()))
    until(win.item_menu.isVisible)
    win.acts["rename"].trigger()
    assert not asked   # the caller is free again before the dialog opens
    until(lambda: asked)
    assert not win.item_menu.isVisible()   # and the menu does not stay open over the window, with entries that no longer fit


def test_the_window_follows_a_task_again_after_the_connection_broke(win):
    start(win)
    win._stream._sock.shutdown(2)                            # as when the computer slept
    finish(win)
    assert win.task["status"] == "needs_review" and len(win.transcript.findChildren(ApprovalCard)) == 2


# ---------------------------------------------------------------- settings, first run, diagnostics
def test_settings_are_saved_and_a_refusal_is_shown_in_the_dialog(win, project):
    win.open_settings()
    d = dialog(win, dialogs.SettingsDialog)
    until(lambda: d.providers)
    before = load()
    d.minutes.setValue(7)
    d.folder.edit.setText(str(project / "missing"))
    d.save()
    until(lambda: d.error.text())
    assert d.isVisible() and load() == before
    d.folder.edit.setText(str(project))
    d.save()
    until(lambda: load().max_minutes == 7)
    assert load() == Settings(**{**before.__dict__, "max_minutes": 7})   # every other setting is as it was


def test_an_online_model_needs_the_box_ticked(win):
    win.open_settings()
    d = dialog(win, dialogs.SettingsDialog)
    until(lambda: d.providers)
    dialogs.choose(d.source, "openai")
    ok = d.buttons.button(d.buttons.StandardButton.Save)
    assert not ok.isEnabled() and not d.remote.isChecked() and "OpenAI" in d.remote.text()
    d.remote.setChecked(True)
    assert ok.isEnabled()
    d.reject()


def test_first_run_is_offered_once_and_can_be_skipped(core, said, tmp_path):
    save(Settings())
    qt_app.make_qt(ICON)
    w = window_module.MainWindow(Client(core.url()), "0", QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    w.show()
    w.begin()
    z = dialog(w, dialogs.SetupWizard)
    for _ in range(4):
        z.next()
    z.folder.edit.setText(str(tmp_path / "nowhere"))
    z.accept()
    until(lambda: z.error.text())
    assert not load().setup_done
    z.customButtonClicked.emit(0)
    until(lambda: load().setup_done)
    assert w.client.get("setup")["needed"] is False
    w._poll.stop()


def test_the_exported_report_names_no_home_folder_and_no_key(win, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    (config_dir() / "core.log").write_text(f"error in {Path.home() / 'x.py'}\n", encoding="utf-8")
    win.open_diagnostics()
    d = dialog(win, dialogs.DiagnosticsDialog)
    until(lambda: d.diag)
    d.write(tmp_path / "report.txt")
    text = (tmp_path / "report.txt").read_text(encoding="utf-8")
    assert "sandbox" in text and "error in ~" in text and str(Path.home()) not in text and "sk-secret" not in text
    d.write(tmp_path / "no" / "such" / "report.txt")
    assert "Not saved" in d.note.text()


# ---------------------------------------------------------------- life cycle
@pytest.fixture
def application(core, said, monkeypatch):
    qt = qt_app.make_qt(ICON)
    monkeypatch.setattr(qt_app.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    ended = []
    monkeypatch.setattr(qt_app.App, "end", lambda self, code=0: (setattr(self, "_ending", True), ended.append(code)))
    a = qt_app.App(qt, "0", lambda: (core.url(), None), lambda *x: None)
    a.ended = ended
    a.connect_core()
    until(lambda: a.window and a.window.settings)
    yield a
    a.window._poll.stop()
    a.window._close_stream()
    a.server.close()
    a.tray.hide()


def test_closing_the_starting_window_cancels_the_start(application):
    application.starting.show()
    application.starting.hide()                              # what OMNI does itself once it is connected
    assert application.ended == []
    application.starting.show()
    application.starting.close()
    assert application.ended == [0]


def test_a_second_start_brings_the_first_window_forward_and_opens_none(application):
    application.window.hide()
    found = []
    t = threading.Thread(target=lambda: found.append(qt_app.show_running_window()))
    t.start()
    until(lambda: found and application.window.isVisible())
    assert found == [True]
    application.server.close()
    assert qt_app.show_running_window() is False


def test_closing_ends_the_window_but_not_while_a_task_needs_it(application, core, monkeypatch):
    told = []
    monkeypatch.setattr(qt_app.QSystemTrayIcon, "showMessage", lambda self, *a: told.append(a[:2]))
    w = application.window
    start(w)
    w.close()
    assert not w.isVisible() and application.ended == [] and told[0][0] == "OMNI keeps working"
    sid = w.task["id"]
    s = core.get(sid)
    core.answer(sid, "yes", s.pending_approval, owner=s.owner)
    until(lambda: s.status == "waiting" and w._seen.get(sid) == "waiting", 15)
    core.stop(sid)
    until(lambda: any(t[0] == "Task: stopped" for t in told), 15)
    application._open_notified()
    until(lambda: w.isVisible() and w.task["status"] == "stopped")
    w.close()
    assert application.ended == [0] and Path(config_dir() / "window.ini").exists()


def test_without_a_tray_a_closed_window_releases_its_task_at_once(application, core):
    """Found by the app scenarios (S25): the closed window stayed signed in, so for two minutes the next one could not approve."""
    start(application.window)
    sid = application.window.task["id"]
    with pytest.raises(ValueError, match="still open"):
        core.take_over(sid, "the next window")
    tray, application.tray = application.tray, None
    application.window.close()
    application.tray = tray
    assert application.ended == [0]
    core.take_over(sid, "the next window")
    assert core.get(sid).owner == "the next window" and core.get(sid).status == "waiting"


def test_quit_is_refused_while_a_task_runs(application, core, said, monkeypatch):
    from agent import desktop_bridge
    quits = []
    monkeypatch.setattr(desktop_bridge, "_quit", lambda: quits.append(1))
    start(application.window)
    application.quit()
    until(lambda: said)
    assert "still running" in said[0] and application.ended == [] and not quits
    core.stop(application.window.task["id"])
    until(lambda: application.window.task["status"] == "stopped")
    application.quit()
    until(lambda: application.ended == [0])
    assert quits == [1]


def test_a_window_whose_session_ran_out_signs_in_again_unseen(application, core, said):
    w = application.window
    start(w)
    w.hide()
    old = w.client
    session_auth.sessions._sessions.clear()                  # as after 12 hours without a call
    until(lambda: w.client is not old and w.task["status"] == "waiting" and w._poll.isActive(), 15)
    assert not w.isVisible() and not application.starting.isVisible() and said == []
    until(lambda: w.transcript._approval)
    first = core.get(w.task["id"]).pending_approval
    press(w.transcript._approval, "Approve")                 # a new sign-in is a new window to the core: it asks before taking over
    until(lambda: core.get(w.task["id"]).pending_approval != first)
    assert "another OMNI window" in said[0]


@pytest.mark.parametrize("again", [True, False])
def test_a_core_that_stopped_unexpectedly_can_be_started_again(application, monkeypatch, again):
    b = work.QMessageBox.StandardButton
    texts = []
    monkeypatch.setattr(work, "message", lambda _, text, *a: texts.append(text) or (b.Yes if again else b.Close))
    old = application.window.client
    application._core_ended("crashed")
    assert "marked as interrupted" in texts[0]
    if again:
        until(lambda: application.window.client is not old and application.window.isEnabled())
        assert application.window.client.get("session") == {"ok": True}
    else:
        assert application.ended == [1]


def test_an_unexpected_error_is_logged_and_told_once(application, said, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    qt_app.report_errors(application)
    for _ in range(3):
        sys.excepthook(ValueError, ValueError("odd"), None)
    settle()
    assert (config_dir() / "omni.log").read_text(encoding="utf-8").count("ValueError: odd") == 3 and len(said) == 1


def test_every_control_has_a_name_for_screen_readers_and_a_place_in_the_tab_order(win):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QListWidget, QPlainTextEdit
    for kind in (QAbstractButton, QComboBox, QLineEdit, QListWidget, QPlainTextEdit):
        for w in win.findChildren(kind):
            if w.isVisible() and not isinstance(w.parent(), QComboBox) and w.focusPolicy() != Qt.FocusPolicy.NoFocus:
                assert w.accessibleName() or getattr(w, "text", lambda: "")(), w
                assert w.focusPolicy() & Qt.FocusPolicy.TabFocus, w
                if isinstance(w, QComboBox) and sys.platform != "win32":   # found by the app scenarios (S27)
                    assert w.accessibleDescription() == w.accessibleName(), w
    assert {a.shortcut().toString() for a in win.findChildren(window_module.QAction)} >= {"Ctrl+N", "Ctrl+O", "Ctrl+K", "Ctrl+,", "Ctrl+Q", "F2"}


# ---------------------------------------------------------------- it is the app, and there is no browser behind it
def test_the_app_opens_the_native_window_and_never_a_browser(monkeypatch, capsys):
    monkeypatch.setattr(omni_desktop.webbrowser, "open", lambda *a: pytest.fail("opened a browser"))
    ran = []
    monkeypatch.setattr(qt_app, "run", lambda *a: ran.append(a) or 0)
    monkeypatch.setenv("DISPLAY", ":0")
    assert omni_desktop.main([]) == 0 and len(ran) == 1
    monkeypatch.setitem(sys.modules, "agent.qt_app", None)       # Qt is missing or broken
    monkeypatch.delitem(sys.modules, "agent.qt_app.app")
    assert omni_desktop.main([]) == 1 and "cannot start" in capsys.readouterr().err
    for f in (Path(qt_app.__file__).parent).glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "webbrowser" not in text and "QtWeb" not in text and "webview" not in text




def test_after_a_merge_the_window_is_ready_for_the_next_task_and_shows_the_end(win, project):
    win.resize(900, 600)
    start(win)
    finish(win)
    win.act("review")
    d = dialog(win, dialogs.ReviewDialog)
    until(lambda: d.review)
    d.merge()
    until(lambda: win.task.get("can_undo"))
    settle()
    bar = win.transcript.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() >= bar.maximum() - 40
    assert "Describe a task" in win.request.placeholderText() and not win.request.isReadOnly()
    assert win.send_button.isEnabled() and not win.stop_button.isVisible()


def test_two_starts_at_the_same_moment_open_one_window(tmp_path):
    """A double-click that Windows takes as two. Real processes, each with the real start code."""
    import subprocess
    code = ("import sys, time\nfrom pathlib import Path\nfrom agent.qt_app import app\n"
            "app.App.connect_core = lambda self: (print('WINDOW', flush=True), app.QTimer.singleShot(4000, lambda: self.end()))\n"
            f"sys.exit(app.run('0', Path({str(ICON)!r}), None, None))")
    both = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, cwd=ICON.parents[2]) for _ in range(2)]
    assert sorted(p.communicate(timeout=60)[0].strip() for p in both) == ["", "WINDOW"] and [p.returncode for p in both] == [0, 0]


# ---------------------------------------------------------------- found by using the installed app as a person does
def test_a_right_click_offers_what_fits_the_task_under_the_pointer(win, core, monkeypatch):
    start(win)
    finish(win)
    win.new_task()
    assert win.task is None
    monkeypatch.setattr(win.item_menu, "exec", win.item_menu.popup, raising=False)   # exec would wait for a person
    items = win.task_list.items
    items.setCurrentRow(0)   # what the press of either mouse button does
    items.customContextMenuRequested.emit(items.visualItemRect(items.item(0)).center())
    until(lambda: win.acts["rename"].isEnabled() and win.acts["review"].isEnabled(), 5)
    assert win.item_menu.isVisible() and not win.acts["stop"].isEnabled()
    win.item_menu.close()


def test_a_right_click_on_a_task_that_does_not_load_never_acts_on_the_one_open_before(win, core, said, monkeypatch):
    start(win)
    finish(win)
    clicked = win.task["id"]
    win.new_task()
    start(win)
    finish(win)
    until(lambda: win.task_list.items.count() == 2)
    get = win.client.get

    def broken(path, **query):
        if path.startswith("sessions"):   # the task, and the list too
            raise window_module.CoreError("OMNI's core does not answer (timed out)")
        return get(path, **query)
    monkeypatch.setattr(win.client, "get", broken)
    monkeypatch.setattr(win.item_menu, "exec", win.item_menu.popup, raising=False)
    items = win.task_list.items
    row = next(i for i in range(2) if items.item(i).data(window_module.ID) == clicked)
    for _ in range(2):   # and a second try is a try again, not a menu for the other task
        items.setCurrentRow(row)
        items.customContextMenuRequested.emit(items.visualItemRect(items.item(row)).center())
        assert win._opening == clicked and not win._possible()
        until(lambda: not win._opening)
        assert not win.item_menu.isVisible()


def test_a_task_that_does_not_load_is_no_choice_even_after_a_change_of_the_tab(win, core, said, monkeypatch):
    start(win)
    finish(win)
    clicked = win.task["id"]
    win.new_task()
    start(win)
    finish(win)
    until(lambda: win.task_list.items.count() == 2)
    get, go = win.client.get, threading.Event()

    def broken(path, **query):
        if path == f"sessions/{clicked}":
            go.wait(10)
            raise window_module.CoreError("OMNI's core does not answer (timed out)")
        if path == "sessions":   # the list is not drawn again meanwhile
            raise window_module.CoreError("OMNI's core does not answer (timed out)")
        return get(path, **query)
    monkeypatch.setattr(win.client, "get", broken)
    items = win.task_list.items
    items.setCurrentRow(next(i for i in range(2) if items.item(i).data(window_module.ID) == clicked))
    win.side.setCurrentIndex(window_module.CHATS)   # before the answer is there
    go.set()
    until(lambda: not win._opening)
    assert items.currentItem() is None


def test_the_task_search_asks_the_core_for_older_tasks(win, core):
    start(win)
    finish(win)
    core.store.save_session({"id": "old", "task": "tidy the attic", "model": "m", "workspace": "", "status": "done", "created": 1.0})
    for i in range(101):
        core.store.save_session({"id": f"n{i}", "task": f"newer {i}", "model": "m", "workspace": "", "status": "done", "created": 2.0 + i})
    win.refresh_tasks()
    until(lambda: win.task_list.items.count() >= 100)
    win.task_list.search.setText("attic")
    until(lambda: win.task_list.items.count() == 1 and win.task_list.items.item(0).data(window_module.ID) == "old")
    win.task_list.search.setText("")
    until(lambda: win.task_list.items.count() >= 100)


def test_the_window_notices_that_ollama_was_started_after_it(win, monkeypatch):
    from agent import ollama_admin

    def off(timeout=5):
        raise OSError("connection refused")
    monkeypatch.setattr(ollama_admin, "list_models", off)
    win.use_settings(win.settings)
    until(lambda: "Ollama is not running" in win.ready.text())
    monkeypatch.setattr(ollama_admin, "list_models", lambda timeout=5: [{"name": "m"}])
    until(lambda: win.ready.text() == "" and win.ready_button.isHidden(), 8)
    assert win.model.currentData() == "m"
