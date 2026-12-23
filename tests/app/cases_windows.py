"""The test cases of OMNI on Windows. This list alone decides whether the Windows app is good; Linux has its own."""
from __future__ import annotations

import subprocess
import threading
import time

import steps
from harness import PRICES, App, Case, Missing, system


def review_offered(app: App) -> None:
    steps.review_offered(app)
    app.check("the task ends as Finished (this user has no Python, so there are no tests to run)", app.status() == "done" and app.reads("Finished"))


def line_endings(app: App) -> None:
    """A project written with Windows editors: every line ends with CR and LF."""
    mine = PRICES.replace("\n", "\r\n")
    app.write("prices.py", mine)
    app.ready()
    app.start()
    app.run_task()
    app.review()
    app.press("prices.py", window="Review changes", role="item")
    app.check("the review shows the change", app.reads("+        return 0", window="Review changes"))
    app.check("and no line that only looks changed", not app.reads("-def total", window="Review changes", seconds=1)
              and not app.reads("-    return sum", window="Review changes", seconds=1))
    app.press("Merge", window="Review changes")
    app.check("the merged file keeps Windows line endings",
              app.wait(lambda: app.read("prices.py") == mine.replace("    return sum", "    if not items:\r\n        return 0\r\n    return sum")),
              repr(app.read("prices.py")))
    app.press("Undo changes")
    app.press("Yes")
    app.check("after undo the file is as before, to the last character", app.wait(lambda: app.read("prices.py") == mine), repr(app.read("prices.py")))


def file_in_use(app: App) -> None:
    """The user forgot that the file is still open in another program."""
    app.ready()
    app.start()
    app.run_task()
    close = system.open_elsewhere(app.project / "prices.py")
    try:
        app.review()
        app.press("Merge", window="Review changes")
        app.check("the message names the file and says what to do", app.reads("prices.py is open in another program", window="Review changes"))
        app.check("nothing was merged by half", app.read("notes.md") is None and app.read("prices.py") == PRICES)
    finally:
        close()
    app.press("Merge", window="Review changes")
    app.check("it works once the file is closed there", app.wait(lambda: "return 0" in (app.read("prices.py") or "") and app.read("notes.md") is not None))


def shutting_down(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    core = app.core()
    app.check("OMNI does not hold up the shutdown", system.shut_down(app.window.pid))
    for pid in (app.window.pid, core):   # then Windows ends every program that is left
        app.kill(pid)
    app.wait(lambda: not app.alive(core))
    app.start()   # the next morning
    app.select("Make total()")
    app.check("the task is shown as interrupted", app.finished("interrupted") and app.reads("Interrupted"))
    app.check("nothing was run again by itself", len(app.tasks()) == 1)
    app.check("the folder is unchanged", app.folder() == before)
    app.press("Run again")
    app.check("Run again gives the request back", app.wait(lambda: "Make total()" in app.value("Task request")))


def tray(app: App) -> None:
    app.ready()
    app.start()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    app.close_window()
    app.check("the window is gone, OMNI stays by the clock", app.wait(lambda: not app.try_("windows")) and app.window.poll() is None)
    app.check("a click on the icon brings the window back", app.wait(lambda: app.driver.do("tray", app.window.pid, name="OMNI"), 10)
              and app.wait(lambda: app.try_("windows")))
    app.approve(2)
    app.check("the task can be approved and ends", app.finished())


def quiet_work(app: App) -> None:
    """The user writes in another program meanwhile: nothing may pop up. A git project, because OMNI then calls git."""
    app.git("init", "-q", "-b", "main")
    app.git("add", "-A")
    app.git("commit", "-q", "-m", "first")
    terminals = lambda: system.windows_of("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", everywhere=True)  # noqa: E731
    seen, over, before = {}, threading.Event(), terminals()

    def watch() -> None:
        while not over.is_set():
            seen.update(terminals())
            time.sleep(0.02)
    threading.Thread(target=watch, daemon=True).start()
    try:
        app.ready()
        app.start()
        app.run_task()
        app.merge()
        time.sleep(4)   # OMNI looks at the graphics card every 3 seconds
    finally:
        over.set()
    ours = [title for window, (_, title) in seen.items() if window not in before   # and not a terminal the user opens meanwhile
            and any(name in title.lower() for name in ("git.exe", "nvidia-smi"))]
    app.check("no terminal window appeared", not ours, str(ours))


UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OMNI"


def installed() -> str:
    import winreg   # here: the list itself can be read on any system
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as k:
            return winreg.QueryValueEx(k, "UninstallString")[0]
    except FileNotFoundError:
        return ""


def install_and_remove(app: App) -> None:
    """The setup file from the download page, up to removing OMNI in Windows' list of apps."""
    setup = next(iter(app.program.parent.parent.glob("omni-*-setup.exe")), None)
    if not setup or installed():
        raise Missing("no setup file beside the app" if not setup else "OMNI is installed for this user: this case would change that")

    def answer(text: str, button: str) -> bool:
        """Wait for a message of the setup, read it, click."""
        box = lambda: next((pid for pid, title in system.windows_of("#32770").values() if title == "OMNI"), 0)  # noqa: E731
        if not (pid := app.wait(box, 120)):
            return False
        right = any(text in line for line in app.driver.do("texts", pid))
        app.driver.do("press", pid, name=button)
        return right and bool(app.wait(lambda: box() != pid))
    run = lambda command: subprocess.Popen(command, env=app.env)  # noqa: E731
    menu = app.home / "roaming/Microsoft/Windows/Start Menu/Programs/OMNI.lnk"
    run([str(setup)])
    app.check("it installs and offers to open OMNI", answer("OMNI is installed", "No"))
    app.check("OMNI is in the Start menu and in the list of apps", menu.is_file() and bool(installed()))
    app.program = app.home / "local/Programs/OMNI/omni.exe"
    app.ready()
    app.start()
    app.run_task()
    run([str(setup)])
    app.check("no update while OMNI runs, and it says why", answer("OMNI is running", "OK"))
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.ended()
    app.wait(lambda: not app.alive(core))
    run([str(setup)])
    app.check("the update works after Quit", answer("OMNI is installed", "No"))
    app.start()
    app.select("Make total()")
    app.check("the task is still there after the update", app.shows("Review and merge", "button"))
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.ended()
    app.wait(lambda: not app.alive(core))
    run(installed())
    app.check("removing asks first and says what stays", answer("Your settings, chats and task history are kept", "Yes") and answer("OMNI was removed", "OK"))
    app.check("nothing of the program is left", app.wait(lambda: not app.program.exists() and not menu.exists() and not installed(), 40))
    app.check("settings and history are kept", app.settings().get("model") == "stub:4b" and len(app.tasks()) == 1)


CASES = [
    Case("W01", "start", "First start: the setup leads to a first finished task", steps.first_start),
    Case("W02", "start", "Settings: a chosen model is saved and there after a restart", steps.settings_last),
    Case("W03", "task", "Start a task: an approval is shown and the folder waits", steps.approval_first),
    Case("W04", "task", "Approve: the task ends and offers a review, the folder still waits", review_offered),
    Case("W05", "task", "Merge: exactly the reviewed files arrive", steps.merge_all),
    Case("W06", "task", "Merge one of two files: the other stays in the copy", steps.merge_one),
    Case("W07", "task", "Undo a merge: the folder is as before", steps.undo),
    Case("W08", "task", "Undo after your own later edit: your edit is kept", steps.undo_keeps_edits),
    Case("W09", "task", "Deny and Stop: nothing changes and the state is honest", steps.deny_and_stop),
    Case("W10", "life", "A second start brings no second window", steps.second_start),
    Case("W11", "life", "Close and open again: the core goes on and the task is there", steps.reopen),
    Case("W12", "life", "The core is killed: the app says so and starts it again", steps.core_killed),
    Case("W13", "life", "The model service is off: a clear message, nothing lost, works when it is back", steps.model_off),
    Case("W14", "history", "A chat never touches files and becomes a task only after you look", steps.chat_to_task),
    Case("W15", "history", "Rename, archive, restore, delete: the list and the history agree after a restart", steps.keep_house),
    Case("W16", "safety", "A task that wants to run a program is refused and told why", steps.commands_off),
    Case("W17", "safety", "The window is native: no browser and no web part", steps.native),
    Case("W18", "life", "Quit ends everything", steps.quit_all),
    Case("W19", "task", "A git project: your branch, staged files and settings are never touched", steps.git_project),
    Case("W20", "task", "Read-only: the task can read and cannot change anything", steps.read_only),
    Case("W21", "task", "Automatic: no questions, but still only in the copy", steps.automatic),
    Case("W22", "task", "You edit the same file meanwhile: the merge is refused and names it", steps.merge_conflict),
    Case("W23", "task", "Discard: the copy goes, the folder stays", steps.discard),
    Case("W24", "life", "The core is killed during a task: it is marked, not repeated, and can be run again", steps.task_interrupted),
    Case("W25", "life", "Close while a task waits: the approval is there later", steps.approve_later),
    Case("W26", "life", "Quit is refused while a task needs you", steps.quit_refused),
    Case("W27", "task", "A workflow runs its stages in order, each with its own tools", steps.workflow),
    Case("W28", "whole day", "A working day: chat, task, partial merge, undo, restart, second task, quit", steps.working_day),
    Case("W29", "start", "Settings: a wrong value is refused, explained, and changes nothing", steps.settings_refused),
    Case("W30", "safety", "Diagnostics tell the truth about this OMNI", steps.diagnostics),
    Case("W31", "task", "Approve all: one answer for the whole task, and only for this task", steps.approve_all),
    Case("W32", "task", "Change to another project: tasks work there, the first project is left alone", steps.other_project),
    Case("W33", "history", "Find an old task again: search, rename by right click, look at it, ask about it", steps.look_back),
    Case("W34", "task", "Two tasks at once: each waits for its own answer and keeps its own work", steps.two_tasks),
    # only on Windows
    Case("W35", "windows", "A project with Windows line endings: only real changes are shown, and every ending stays", line_endings),
    Case("W36", "windows", "A file is open in another program: the merge says so, does nothing by half, and works later", file_in_use),
    Case("W37", "windows", "Close while a task waits: OMNI stays by the clock, and its icon brings the window back", tray, "desktop"),
    Case("W38", "windows", "Windows shuts down while a task waits: no delay, nothing lost, nothing repeated", shutting_down),
    Case("W39", "windows", "Work in another program while a task runs: no terminal window appears", quiet_work),
    Case("W40", "windows", "The setup file: install, use, update, remove", install_and_remove, "clean machine"),
]
