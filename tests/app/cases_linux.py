"""The test cases of OMNI on Linux. This list alone decides whether the Linux app is good; Windows has its own."""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tarfile
from pathlib import Path

import steps
from harness import App, Case, Missing
from model import call


def review_offered(app: App) -> None:
    steps.review_offered(app)
    app.check("the task asks for a review (Linux has Python, and OMNI may not run the tests)",
              app.status() == "needs_review" and app.reads("Finished, needs review"))


def runnable(app: App, name: str) -> bool:
    return bool((app.project / name).stat().st_mode & 0o111)


def scripts_stay_runnable(app: App) -> None:
    script = "#!/bin/sh\necho open\n"
    app.write("open.sh", script)
    (app.project / "open.sh").chmod(0o755)
    app.model.play([call("edit_file", path="open.sh", old_text="echo open", new_text="echo The shop is open"),
                    call("write_file", path="notes.md", content="- sign\n")])
    app.ready()
    app.start()
    app.run_task("Let open.sh say that the shop is open")
    app.merge()
    app.check("the script is changed and can still be started", app.wait(lambda: "The shop" in (app.read("open.sh") or "")) and runnable(app, "open.sh"))
    app.check("a new text file is not a program", app.wait(lambda: app.read("notes.md")) and not runnable(app, "notes.md"))
    app.press("Undo changes")
    app.press("Yes")
    app.check("after undo the script is as before and can be started", app.wait(lambda: app.read("open.sh") == script) and runnable(app, "open.sh"))


def names_that_differ_in_case(app: App) -> None:
    app.write("Readme.md", "Shop\n")
    app.write("readme.md", "old notes\n")
    app.model.play([call("edit_file", path="Readme.md", old_text="Shop", new_text="My shop"),
                    call("edit_file", path="readme.md", old_text="old notes", new_text="new notes")])
    app.ready()
    app.start()
    before = app.folder()
    app.run_task("Update both readme files")
    app.review()
    app.check("both files are listed", app.shows("Readme.md", "item", window="Review changes") and app.shows("readme.md", "item", window="Review changes"))
    app.press("Merge", window="Review changes")
    app.check("each file got its own change", app.wait(lambda: (app.read("Readme.md"), app.read("readme.md")) == ("My shop\n", "new notes\n")))
    app.press("Undo changes")
    app.press("Yes")
    app.check("both are as before", app.wait(lambda: app.folder() == before))


def links_out_of_the_project(app: App) -> None:
    """A link in the project points to a private folder. The task has no business there."""
    private = app.home / "private"
    private.mkdir()
    (private / "keys.txt").write_text("a secret line")
    (app.project / "shared").symlink_to(private)
    app.model.play([call("read_file", path="shared/keys.txt"), call("write_file", path="shared/left.txt", content="x"),
                    call("write_file", path="notes.md", content="- done\n")])
    app.ready(mode="auto")
    app.start()
    app.run_task("Tidy up", approvals=0)
    app.check("the model never saw what is behind the link", "a secret line" not in str(app.model.requests))
    app.review()
    app.press("Merge", window="Review changes")
    app.check("the merge says which file, why, and what to do", app.reads("shared/left.txt is behind a link that leads out of the project", window="Review changes")
              and app.read("notes.md") is None)
    app.tick("shared/left.txt", role="item", window="Review changes")
    app.press("Merge 1 of 2 files", window="Review changes")
    app.check("the rest of the task arrives", app.wait(lambda: app.read("notes.md") == "- done\n"))
    app.check("nothing was written behind the link", sorted(p.name for p in private.iterdir()) == ["keys.txt"], str(list(private.iterdir())))
    app.check("the link is still the user's link", (app.project / "shared").is_symlink())


def private_files(app: App) -> None:
    """Another account on this computer looks around in the user's home folder."""
    app.ready()
    app.home.chmod(0o755)   # as many systems create it
    app.start()
    app.run_task()
    app.press("New task")
    app.begin()
    app.shows("Approve", "button", seconds=40)

    def open_to_others(folder: Path) -> list[str]:
        if not folder.stat().st_mode & 0o001:   # they cannot enter it
            return []
        found = [str(f.relative_to(app.config)) for f in folder.iterdir() if f.is_file() and not f.is_symlink() and f.stat().st_mode & 0o004]
        return found + [x for d in folder.iterdir() if d.is_dir() and not d.is_symlink() for x in open_to_others(d)]
    seen = open_to_others(app.config)
    app.check("other accounts can read neither the history, nor the settings, nor the copies of your files", not seen, ", ".join(seen[:12]))


def tray(app: App) -> None:
    """Close with the X while a task waits. With a tray OMNI stays there; without one it must not hide where nobody finds it."""
    has_tray = "true" in subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.DBus", "/org/freedesktop/DBus",
                                         "org.freedesktop.DBus.NameHasOwner", "string:org.kde.StatusNotifierWatcher"],
                                        capture_output=True, text=True).stdout
    app.ready()
    app.start()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    first = app.window
    app.close_window()
    app.check("the window is gone from the screen", app.wait(lambda: first.poll() is not None or not app.try_("windows")))
    app.check("OMNI goes on exactly if a tray shows it", (not app.ended(3)) == has_tray, f"tray: {has_tray}, ended: {first.poll()}")
    app.open_again()
    app.check("starting OMNI brings back the same window, or opens a new one if it had ended", (app.window is first) == has_tray)
    if not app.shows("Approve", "button", seconds=3):
        app.select("Make total()")
    app.check("the approval is still there", app.shows("Approve", "button"))


def logging_out(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    core = app.core()
    for pid in (core, *app.driver.pids(app.window.pid)):   # what the system sends to every program of the session
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    app.check("OMNI ends in time, without being killed", app.ended(10) and app.wait(lambda: not app.alive(core), 10))
    app.start()   # the next morning
    app.select("Make total()")
    app.check("the task is shown as interrupted", app.finished("interrupted") and app.reads("Interrupted"))
    app.check("nothing was run again by itself", len(app.tasks()) == 1)
    app.check("the folder is unchanged", app.folder() == before)


def downloaded_appimage(app: App) -> None:
    """Saved by the browser, made executable, moved and renamed."""
    place = app.home / "My Programs"
    place.mkdir()
    app.program = Path(shutil.copy(app.program, place / "OMNI new.AppImage"))
    app.program.chmod(0o755)
    app.ready()
    app.start()
    core, second = app.core(), app.start_again()
    app.check("a second start ends by itself and the window stays", app.wait(lambda: second.poll() is not None, 25) and app.shows("Task request", "edit"))
    app.run_task()
    app.merge()
    app.check("a task works", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))
    app.menu("File", "Quit OMNI")
    app.check("Quit ends window and core", app.ended() and app.wait(lambda: not app.alive(core)))
    mounted = lambda: [m for m in Path("/proc/mounts").read_text().splitlines() if "OMNI" in m.split()[0]]  # noqa: E731
    app.check("the AppImage is no longer in use", app.wait(lambda: not mounted()), str(mounted()))


def install_and_remove(app: App) -> None:
    """The tar.gz: unpack, run install.sh, use it, update it, remove it as the installer says."""
    package = next(iter(sorted(app.program.parent.glob("omni-*-linux-x64.tar.gz"))), None)
    if not package:
        raise Missing("the tar.gz is not beside the AppImage")
    with tarfile.open(package) as t:
        t.extractall(app.home / "Downloads", filter="data")

    def install() -> subprocess.CompletedProcess:
        return subprocess.run(["sh", str(app.home / "Downloads" / "omni-dist" / "install.sh")], env=app.env, capture_output=True, text=True, timeout=120)
    done = install()
    app.check("it installs without administrator rights", done.returncode == 0, done.stderr)
    entry = (app.home / ".local/share/applications/omni.desktop").read_text()
    start = Path(re.search(r'^Exec="(.+)"$', entry, re.M)[1])
    app.check("the menu entry leads to the program and its icon", os.access(start, os.X_OK) and Path(re.search(r"^Icon=(.+)$", entry, re.M)[1]).is_file())
    app.program = app.home / ".local/bin/omni"   # what "omni" in a terminal starts
    app.ready()
    app.start()
    app.run_task()
    again = install()
    app.check("no update while OMNI runs, and it says why", again.returncode != 0 and "Close it" in again.stderr, again.stderr)
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.ended()
    app.wait(lambda: not app.alive(core))
    app.check("the update works after Quit", install().returncode == 0)
    app.start()
    app.select("Make total()")
    app.check("the task is still there after the update", app.shows("Review and merge", "button"))
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.ended()
    app.wait(lambda: not app.alive(core))
    remove = re.search(r"^Uninstall: (.+)$", done.stdout, re.M)[1]
    subprocess.run(["sh", "-c", remove], env=app.env, check=True)
    app.check("nothing of the program is left", not start.exists() and not app.program.is_symlink() and "omni.desktop" not in
              [p.name for p in (app.home / ".local/share/applications").iterdir()])
    app.check("settings and history are kept", app.settings().get("model") == "stub:4b" and len(app.tasks()) == 1)


CASES = [
    Case("L01", "start", "First start: the setup leads to a first finished task", steps.first_start),
    Case("L02", "start", "Settings: a chosen model is saved and there after a restart", steps.settings_last),
    Case("L03", "task", "Start a task: an approval is shown and the folder waits", steps.approval_first),
    Case("L04", "task", "Approve: the task ends and offers a review, the folder still waits", review_offered),
    Case("L05", "task", "Merge: exactly the reviewed files arrive", steps.merge_all),
    Case("L06", "task", "Merge one of two files: the other stays in the copy", steps.merge_one),
    Case("L07", "task", "Undo a merge: the folder is as before", steps.undo),
    Case("L08", "task", "Undo after your own later edit: your edit is kept", steps.undo_keeps_edits),
    Case("L09", "task", "Deny and Stop: nothing changes and the state is honest", steps.deny_and_stop),
    Case("L10", "life", "A second start brings no second window", steps.second_start),
    Case("L11", "life", "Close and open again: the core goes on and the task is there", steps.reopen),
    Case("L12", "life", "The core is killed: the app says so and starts it again", steps.core_killed),
    Case("L13", "life", "The model service is off: a clear message, nothing lost, works when it is back", steps.model_off),
    Case("L14", "history", "A chat never touches files and becomes a task only after you look", steps.chat_to_task),
    Case("L15", "history", "Rename, archive, restore, delete: the list and the history agree after a restart", steps.keep_house),
    Case("L16", "safety", "A task that wants to run a program is refused and told why", steps.commands_off),
    Case("L17", "safety", "The window is native: no browser and no web part", steps.native),
    Case("L18", "life", "Quit ends everything", steps.quit_all),
    Case("L19", "task", "A git project: your branch, staged files and settings are never touched", steps.git_project),
    Case("L20", "task", "Read-only: the task can read and cannot change anything", steps.read_only),
    Case("L21", "task", "Automatic: no questions, but still only in the copy", steps.automatic),
    Case("L22", "task", "You edit the same file meanwhile: the merge is refused and names it", steps.merge_conflict),
    Case("L23", "task", "Discard: the copy goes, the folder stays", steps.discard),
    Case("L24", "life", "The core is killed during a task: it is marked, not repeated, and can be run again", steps.task_interrupted),
    Case("L25", "life", "Close while a task waits: the approval is there later", steps.approve_later),
    Case("L26", "life", "Quit is refused while a task needs you", steps.quit_refused),
    Case("L27", "task", "A workflow runs its stages in order, each with its own tools", steps.workflow),
    Case("L28", "whole day", "A working day: chat, task, partial merge, undo, restart, second task, quit", steps.working_day),
    Case("L29", "start", "Settings: a wrong value is refused, explained, and changes nothing", steps.settings_refused),
    Case("L30", "safety", "Diagnostics tell the truth about this OMNI", steps.diagnostics),
    Case("L31", "task", "Approve all: one answer for the whole task, and only for this task", steps.approve_all),
    Case("L32", "task", "Change to another project: tasks work there, the first project is left alone", steps.other_project),
    Case("L33", "history", "Find an old task again: search, rename by right click, look at it, ask about it", steps.look_back),
    Case("L34", "task", "Two tasks at once: each waits for its own answer and keeps its own work", steps.two_tasks),
    # only on Linux
    Case("L35", "linux", "Scripts stay runnable after a merge and after undo", scripts_stay_runnable),
    Case("L36", "linux", "Two files whose names differ only in case are two files", names_that_differ_in_case),
    Case("L37", "linux", "A link out of the project leads the task nowhere", links_out_of_the_project),
    Case("L38", "linux", "Other accounts on the computer can read nothing of OMNI's", private_files),
    Case("L39", "linux", "Close while a task waits: in the tray if there is one, never hidden without one", tray),
    Case("L40", "linux", "Logging out while a task waits: a clean end, nothing repeated", logging_out),
    Case("L41", "linux", "The AppImage as downloaded: made executable, moved, renamed", downloaded_appimage),
    Case("L42", "linux", "The tar.gz: install, use, update, remove", install_and_remove),
]
