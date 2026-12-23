"""What people do with OMNI, step by step, for the test cases of either system. Nothing here is a test case by itself: Windows
has its own list in cases_windows.py, Linux in cases_linux.py, and each decides what it runs and what it expects.

Each function starts with a fresh OMNI and a fresh project and does what a person would do for a reason of their own: it clicks
what is on the screen, types, presses Enter, and closes with the X. It checks what that person would see, and the result where it
counts: in the project folder, the saved settings, the saved history and the running programs."""
from __future__ import annotations

from harness import PRICES, App
from model import EDITS, call


# ------------------------------------------------------------------ first start and settings
def first_start(app: App) -> None:
    app.start("Set up OMNI")
    app.check("the setup wizard opens", app.shows("Set up OMNI", "window"))
    for page in ("Your PC", "Model", "Privacy", "Project folder"):
        app.press("Next", window="Set up OMNI")
        app.check(f"Next leads to the page {page}", app.reads(f": {page}", window="Set up OMNI"))
        if page == "Model":
            app.choose("Model", "stub:4b (2.3 GB)", window="Set up OMNI")
    app.set("Project folder", str(app.project), window="Set up OMNI")
    app.press("Finish", window="Set up OMNI")
    app.check("the folder is saved", app.wait(lambda: app.settings().get("workspace") == str(app.project)))
    app.check("the model is saved", app.settings().get("model") == "stub:4b")
    app.check("the setup will not come again", app.settings().get("setup_done") is True and app.gone("Set up OMNI", "window"))
    app.run_task()
    app.check("the first task works at once", app.shows("Review and merge", "button"))


def settings_last(app: App) -> None:
    app.ready(model="")
    app.start()
    app.menu("File", "Settings")
    app.set("Model", "stub:4b", window="Settings")
    app.press("Save", window="Settings")
    app.check("the model is saved", app.wait(lambda: app.settings().get("model") == "stub:4b"))
    app.close_window()
    app.check("the window closes", app.ended())
    app.start()
    app.menu("File", "Settings")
    app.check("the model is still chosen after a restart", app.wait(lambda: app.value("Model", window="Settings") == "stub:4b", 10))


def settings_refused(app: App) -> None:
    app.ready()
    app.start()
    app.menu("File", "Settings")
    app.select("Project and approvals", role="tab", window="Settings")
    app.set("Project folder", str(app.home / "no such folder"), window="Settings")
    app.press("Save", window="Settings")
    app.check("the reason is shown", app.reads("folder does not exist", window="Settings"))
    app.check("the dialog stays open", app.shows("Settings", "window"))
    app.check("the saved folder is unchanged", app.settings().get("workspace") == str(app.project))


# ------------------------------------------------------------------ a task, from the request to the project folder
def approval_first(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.check("an approval is shown", app.shows("Approve", "button", seconds=40))
    app.check("the change is shown before the answer", app.reads("return 0"))
    app.check("the saved state is waiting", app.finished("waiting"))
    app.check("the folder is unchanged while it waits", app.folder() == before)


def review_offered(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.run_task()
    app.check("a review is offered", app.shows("Review and merge", "button"))
    app.check("the folder is unchanged before the merge", app.folder() == before)


def merge_all(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    app.review()
    app.press("prices.py", window="Review changes", role="item")
    app.check("the change can be read before the merge", app.reads("+        return 0", window="Review changes"))
    app.press("notes.md", window="Review changes", role="item")
    app.check("the new file can be read too", app.reads("- check discounts", window="Review changes"))
    app.check("both files are listed", app.shows("prices.py", "item", window="Review changes") and app.shows("notes.md", "item", window="Review changes"))
    app.press("Merge", window="Review changes")
    app.check("the change is in the folder", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))
    app.check("the new file is in the folder", app.wait(lambda: app.read("notes.md") == "- check discounts\n"))
    app.check("nothing else is in the folder", sorted(app.folder()) == ["notes.md", "prices.py"], str(sorted(app.folder())))
    app.check("undo is offered", app.shows("Undo changes", "button"))


def merge_one(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    app.review()
    app.tick("notes.md", role="item", window="Review changes")
    app.press("Merge 1 of 2 files", window="Review changes")
    app.check("the ticked file is merged", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))
    app.check("the other file is not in the folder", app.read("notes.md") is None)
    app.check("the copy is kept", len(app.copies()) == 1)
    app.review()
    app.check("only the other file is left to review", app.shows("notes.md", "item", window="Review changes")
              and app.gone("prices.py", "item", window="Review changes", seconds=1))
    app.press("Merge", window="Review changes")
    app.check("the other file can be merged later", app.wait(lambda: app.read("notes.md") is not None))


def undo(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.run_task()
    app.merge()
    app.check("the merge changed the folder", app.wait(lambda: app.folder() != before))
    app.press("Undo changes")
    app.press("Yes")
    app.check("every file is as before", app.wait(lambda: app.folder() == before), str(sorted(app.folder())))


def undo_keeps_edits(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    app.merge()
    app.wait(lambda: app.read("notes.md") is not None)
    mine = (app.read("prices.py") or "") + "\n# my own line\n"
    app.write("prices.py", mine)
    app.press("Undo changes")
    app.press("Yes")
    app.check("the untouched file is undone", app.wait(lambda: app.read("notes.md") is None))
    app.check("my later edit is kept", app.read("prices.py") == mine)
    app.check("the app says how many files it restored", app.reads("Restored 1 file", seconds=8))


def deny_and_stop(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.press("Deny", seconds=40)
    app.press("Deny", seconds=40)
    app.check("a task with every change denied ends", app.finished())
    app.check("no copy is left of a task that changed nothing", app.wait(lambda: not app.copies()))
    app.model.free.clear()   # the model thinks for a long time
    app.press("New task")
    app.begin("Think about this for a long time")
    app.check("the second task is running", app.wait(lambda: len(app.tasks()) == 2 and app.status() == "running"))
    app.press("Stop")
    app.check("a task stops while the model is thinking", app.finished("stopped", seconds=10))
    app.check("the window says so", app.reads("Stopped"))
    app.model.free.set()
    app.press("New task")
    app.begin()
    app.check("the third task asks", app.shows("Approve", "button", seconds=40))
    app.press("Stop")
    app.check("a task stops at its question", app.finished("stopped", seconds=10) and app.gone("Approve", "button"))
    app.check("no copy is left of the stopped tasks", app.wait(lambda: not app.copies()))
    app.check("the folder is unchanged", app.folder() == before)


def read_only(app: App) -> None:
    app.ready()
    app.start()
    app.choose("Approvals", "Read-only")
    app.wait(lambda: app.settings().get("mode") == "readonly")
    before = app.folder()
    app.begin()
    app.check("the task ends without an approval", app.finished())
    app.check("no approval was asked", not app.rows("SELECT 1 FROM events WHERE kind='approval'"))
    app.check("the change was refused", app.rows("SELECT 1 FROM audit WHERE tool='edit_file' AND decision='deny'"))
    app.check("the folder is unchanged", app.folder() == before)
    app.check("no copy is left", not app.copies())


def automatic(app: App) -> None:
    app.ready()
    app.start()
    app.choose("Approvals", "Automatic")
    app.wait(lambda: app.settings().get("mode") == "auto")
    before = app.folder()
    app.begin()
    app.check("the task ends without an approval", app.finished() and not app.rows("SELECT 1 FROM events WHERE kind='approval'"))
    app.check("the folder is unchanged before the merge", app.folder() == before)
    app.merge()
    app.check("the change arrives with the merge", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))


def merge_conflict(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    mine = PRICES + "\n# edited while the task ran\n"
    app.write("prices.py", mine)
    app.review()
    app.press("Merge", window="Review changes")
    app.check("the reason names the file", app.reads("not as they were when the task started", window="Review changes")
              and app.reads("prices.py", window="Review changes"))
    app.check("my edit is untouched", app.read("prices.py") == mine)
    app.check("nothing was merged by half", app.read("notes.md") is None)
    app.check("the task's work is not lost", len(app.copies()) == 1)
    app.tick("prices.py", role="item", window="Review changes")
    app.press("Merge 1 of 2 files", window="Review changes")
    app.check("the other file can still be merged", app.wait(lambda: app.read("notes.md") is not None) and app.read("prices.py") == mine)


def discard(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.run_task()
    app.review()
    app.press("Discard", window="Review changes")
    app.press("Yes")
    app.check("the copy is deleted", app.wait(lambda: not app.copies()))
    app.check("the folder is unchanged", app.folder() == before)
    app.check("no review is offered any more", app.gone("Review and merge", "button"))


def git_project(app: App) -> None:
    app.git("init", "-q", "-b", "main")
    app.git("add", "-A")
    app.git("commit", "-q", "-m", "first")
    app.write("prices.py", "# not committed yet\n" + PRICES)
    app.write("todo.txt", "untracked\n")
    app.write("staged.txt", "staged\n")
    app.git("add", "staged.txt")

    def state() -> list[str]:
        return [app.git("rev-parse", "HEAD"), app.git("branch", "-a"), app.git("diff", "--cached"), app.git("stash", "list"),
                (app.project / ".git" / "config").read_text(encoding="utf-8")]
    before = state()
    app.ready()
    app.start()
    app.run_task()
    app.check("the task saw the change that is not committed", "# not committed yet" in str(app.model.requests))
    app.merge()
    app.check("the merge keeps the change that was not committed",
              app.wait(lambda: "return 0" in (app.read("prices.py") or "")) and "# not committed yet" in (app.read("prices.py") or ""))
    app.check("commits, branches, staged files and git settings are as before", state() == before)
    app.check("the other files are as before", app.read("todo.txt") == "untracked\n" and app.read("staged.txt") == "staged\n")


def workflow(app: App) -> None:
    app.model.play([], stages={"understand": [call("read_file", path="prices.py")], "implement": EDITS})
    app.ready()
    app.start()
    app.choose("Workflow", "Test-driven verify & retry")
    app.run_task()
    stages = [r["message"] for r in app.rows("SELECT message FROM events WHERE kind='info' AND message LIKE 'stage %' ORDER BY seq")]
    app.check("both stages ran in order", [s.split()[1] for s in stages if "ended" not in s] == ["understand", "implement"], str(stages))
    first = next((r for r in app.model.requests if "'understand'" in str(r["messages"])), {"tools": []})
    app.check("the reading stage has no tool that changes files",
              first["tools"] and not {"edit_file", "write_file"} & {t["function"]["name"] for t in first["tools"]})
    app.merge()
    app.check("the result can be merged", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))


def approve_all(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.press("Approve all for this task", seconds=40)
    app.check("the task goes on without another question", app.finished() and len(app.rows("SELECT 1 FROM events WHERE kind='approval'")) == 1)
    app.check("the folder still waits for the merge", app.folder() == before)
    app.press("New task")
    app.begin()
    app.check("the next task asks again", app.shows("Approve", "button", seconds=40))


def other_project(app: App) -> None:
    first, second = app.project, app.home / "second shop"
    second.mkdir()
    (second / "prices.py").write_bytes(PRICES.encode())
    app.ready()
    app.start()
    before = app.folder()
    app.press("Project: my shop ü")
    app.pick_folder(second)
    app.check("the window names the new project", app.shows("Project: second shop", "button"))
    app.check("the choice is saved", app.wait(lambda: app.settings().get("workspace") == str(second)))
    app.run_task()
    app.merge()
    app.project = second
    app.check("the change is in the new project", app.wait(lambda: "return 0" in (app.read("prices.py") or "")))
    app.project = first
    app.check("the first project is as before", app.folder() == before)


def two_tasks(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.check("the first task asks", app.shows("Approve", "button", seconds=40))
    app.press("New task")
    app.begin("Do the same for the second shop")
    app.check("the second task asks while the first one waits",
              app.wait(lambda: [t["status"] for t in app.tasks()] == ["waiting", "waiting"], 40))
    app.approve(2)
    app.check("the second task ends, the first one still waits", app.finished() and app.tasks()[0]["status"] == "waiting")
    app.select("Make total()")
    app.approve(2)
    app.check("the first task ends too", app.wait(lambda: app.tasks()[0]["status"] in ("done", "needs_review"), 40))
    app.check("each task has a copy of its own", len(app.copies()) == 2)
    app.check("the folder is unchanged", app.folder() == before)


# ------------------------------------------------------------------ safety
def commands_off(app: App) -> None:
    app.model.play([call("run_command", command="python -c \"open('ran.txt','w')\""), call("git_commit", message="x"), *EDITS])
    app.ready()
    app.start()
    app.choose("Approvals", "Automatic")
    app.wait(lambda: app.settings().get("mode") == "auto")
    app.run_task(approvals=0)
    app.check("the user sees that it was refused, and why", app.reads("blocked run_command: running commands, tests and git is turned off"))
    offered = {t["function"]["name"] for r in app.model.requests for t in r.get("tools") or []}
    app.check("the model is not offered commands or git", offered and not {"run_command", "git_commit"} & offered, str(sorted(offered)))
    results = "\n".join(str(m.get("content")) for m in app.model.requests[-1]["messages"] if m.get("role") == "tool")
    app.check("the refusal says why", "turned off" in results)
    app.check("the program did not run", not list(app.home.rglob("ran.txt")))
    app.check("the rest of the task went on", "return 0" in results or len(app.copies()) == 1)


def native(app: App) -> None:
    app.ready()
    app.start()
    app.check("no web component is loaded", not app.driver.web_parts(app.window.pid), str(app.driver.web_parts(app.window.pid)))


def diagnostics(app: App) -> None:
    app.ready()
    app.start()
    app.menu("Help", "Diagnostics")
    app.check("it says that commands are off", app.reads("commands, tests and git is turned off", window="Diagnostics"))
    app.check("it finds the model", app.reads("stub:4b", window="Diagnostics"))
    app.check("the history is in order", app.reads("✓ OK   history", window="Diagnostics"))
    app.model.off()
    app.press("Check again", window="Diagnostics")
    app.check("it notices that the model service is off", app.reads("✕ Problem   model source", window="Diagnostics", seconds=30))


# ------------------------------------------------------------------ life of the window and the core
def second_start(app: App) -> None:
    app.ready()
    app.start()
    core, second = app.core(), app.start_again()
    app.check("the second start ends by itself", app.wait(lambda: second.poll() is not None, 25))
    app.check("the first window is still there", app.window.poll() is None and app.shows("Task request", "edit"))
    app.check("there is still one core", app.core() == core and app.alive(core))


def reopen(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    core = app.core()
    app.close_window()
    app.check("closing ends the window", app.ended())
    app.check("the core goes on without it", app.alive(core))
    app.start()
    app.check("it is the same core", app.core() == core)
    app.select("Make total()")
    app.check("the review is still offered", app.shows("Review and merge", "button"))


def approve_later(app: App) -> None:
    app.ready()
    app.start()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    app.close_window()
    app.check("the window is gone from the screen", app.wait(lambda: app.window.poll() is not None or not app.try_("windows"), 15))
    app.check("the task still waits", app.status() == "waiting")
    app.open_again()
    if not app.shows("Approve", "button", seconds=3):   # a new window: the task is in its list
        app.select("Make total()")
    app.press("Approve")
    if app.shows("Yes", "button", seconds=3):   # a new window: OMNI asks before it may approve another window's task
        app.press("Yes")
    app.wait(lambda: len(app.rows("SELECT 1 FROM events WHERE kind='approval_result'")) == 1, 15)
    app.approve(1)
    app.check("the task can be approved and ends", app.finished())


def quit_refused(app: App) -> None:
    app.ready()
    app.start()
    app.begin()
    app.check("the task waits for an approval", app.finished("waiting", seconds=40))
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.check("the app says why it stays", app.reads("a task is still running; stop it before quitting OMNI"))
    app.press("OK")
    app.check("the core and the task are still there", app.alive(core) and app.status() == "waiting")


def core_killed(app: App) -> None:
    app.ready()
    app.start()
    core = app.core()
    app.kill(core)
    app.check("the app says that the core stopped", app.reads("core stopped unexpectedly", seconds=30))
    app.press("Yes")
    app.check("a new core runs", app.wait(lambda: app.core() not in (0, core) and app.alive(app.core()), 30))
    app.run_task()
    app.check("the next task works", app.shows("Review and merge", "button"))


def task_interrupted(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.begin()
    app.check("the task waits for an approval", app.shows("Approve", "button", seconds=40) and app.finished("waiting"))
    app.kill(app.core())
    app.reads("core stopped unexpectedly", seconds=30)
    app.press("Yes")
    app.check("the task is marked as interrupted", app.finished("interrupted", seconds=30))
    app.check("nothing was run again by itself", len(app.tasks()) == 1)
    app.check("the folder is unchanged", app.folder() == before)
    app.press("Run again")
    app.check("Run again gives the request back", app.wait(lambda: "Make total()" in app.value("Task request")))
    app.press("Start task")
    app.approve(2)
    app.check("the second run ends", app.wait(lambda: len(app.tasks()) == 2) and app.finished())


def model_off(app: App) -> None:
    app.model.off()
    app.ready()
    app.start()
    app.check("the window says that Ollama is not running", app.reads("Ollama is not running"))
    before = app.folder()
    app.begin()
    app.check("the task ends as failed", app.finished("error", seconds=60), app.status())
    app.check("the window gives the reason", app.reads("cannot reach Ollama"))
    app.check("the request is kept in the list", app.shows("Make total()", "item"))
    app.check("the folder is unchanged", app.folder() == before)
    app.model.on()
    app.press("New task")
    app.check("the window no longer says that Ollama is off", app.reads("What should we build?") and app.silent("Ollama is not running", 10))
    app.run_task()
    app.check("the next task works without a restart", app.shows("Review and merge", "button"))


def quit_all(app: App) -> None:
    app.ready()
    app.start()
    core = app.core()
    app.check("a core is running", app.alive(core))
    app.menu("File", "Quit OMNI")
    app.check("the window ends", app.ended())
    app.check("the core ends", app.wait(lambda: not app.alive(core)))


# ------------------------------------------------------------------ chats, lists and history
def chat_to_task(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.select("Chats", role="tab")
    app.press("New chat")
    app.set("Message", "How should total() treat an empty list?")
    app.press("Send")
    app.check("the answer is shown", app.reads("A chat answer."))
    app.check("the model got no tools in a chat", app.model.requests and not any(r.get("tools") for r in app.model.requests))
    app.check("no task was started", not app.tasks())
    app.press("Turn into task")
    app.check("the request can be read first", app.shows("Review task", "window") and not app.tasks())
    app.press("Start task", window="Review task")
    app.approve(2)
    app.check("the task from the chat ends", app.finished())
    app.check("the task is linked to its chat", app.tasks() and app.tasks()[-1]["conversation_id"] == app.rows("SELECT id FROM conversations")[0]["id"])
    app.check("the folder waits for the merge", app.folder() == before)


def keep_house(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    app.menu("Task or chat", "Rename")
    app.set("", "Empty price lists", window="Rename", enter=True)
    app.check("the new name is in the list", app.shows("Empty price lists", "item"))
    app.menu("Task or chat", "Archive")
    app.check("an archived task leaves the list", app.gone("Empty price lists", "item"))
    app.close_window()
    app.ended()
    app.start()
    app.tick("Show archived")
    app.open_task("Empty price lists")
    app.menu("Task or chat", "Restore from archive")
    app.check("the archive state is saved", app.wait(lambda: not app.tasks()[-1]["archived"]))
    app.check("a restored task leaves the archive", app.gone("Empty price lists", "item"))
    app.tick("Show archived")
    app.check("a restored task is back in the list", app.shows("Empty price lists", "item"))
    app.open_task("Empty price lists")
    app.menu("Task or chat", "Archive")
    app.check("it can be archived again", app.wait(lambda: app.tasks()[-1]["archived"]) and app.gone("Empty price lists", "item"))
    app.tick("Show archived")
    app.open_task("Empty price lists")
    app.menu("Task or chat", "Delete")
    app.press("Yes")
    app.check("a task with work that is not merged cannot be deleted", app.reads("still has its own copy") and len(app.tasks()) == 1)
    app.press("OK")
    app.review()
    app.press("Discard", window="Review changes")
    app.press("Yes")
    app.wait(lambda: not app.copies())
    app.check("after a discard the task is still in the list", app.gone("Review and merge", "button") and app.shows("Empty price lists", "item"))
    app.menu("Task or chat", "Delete")
    app.press("Yes")
    app.check("a deleted task is gone from the history", app.wait(lambda: not app.tasks()))
    app.check("the audit log keeps a record of it", app.rows("SELECT 1 FROM audit WHERE kind='history_delete'"))


def look_back(app: App) -> None:
    app.ready()
    app.start()
    app.run_task()
    app.merge()
    app.model.play([call("write_file", path="discounts.md", content="none yet\n")])
    app.press("New task")
    app.run_task("Write down the discounts", approvals=1)
    app.set("Search tasks", "total")
    app.check("the search finds the old task only", app.shows("Make total()", "item") and app.gone("Write down the discounts", "item"))
    app.set("Search tasks", "")
    app.shows("Write down the discounts", "item")
    app.press("New task")   # no task is open now
    app.right_click("Make total()", "Rename")
    app.set("", "Empty price lists", window="Rename", enter=True)
    app.check("the right click acts on the task under the pointer",
              app.wait(lambda: [t["title"] for t in app.tasks()][:1] == ["Empty price lists"]) and app.shows("Write down the discounts", "item"))
    app.open_task("Empty price lists")
    app.check("it still shows what the task changed", app.reads("+        return 0"))
    after = app.folder()
    app.press("Ask about this task")
    app.set("Message", "Why did you change it?", enter=True)
    app.check("the question is answered", app.reads("A chat answer."))
    app.check("the model was given the record of this task", "Make total()" in str(app.model.requests[-1]["messages"]))
    app.check("asking changes nothing", app.folder() == after)


# ------------------------------------------------------------------ everything together
def working_day(app: App) -> None:
    app.ready()
    app.start()
    before = app.folder()
    app.select("Chats", role="tab")
    app.press("New chat")
    app.set("Message", "Plan the empty list case", enter=True)
    app.reads("A chat answer.")
    app.press("Turn into task")
    app.press("Start task", window="Review task")
    app.approve(2)
    app.finished()
    app.review()
    app.tick("notes.md", role="item", window="Review changes")
    app.press("Merge 1 of 2 files", window="Review changes")
    app.check("one file is merged", app.wait(lambda: "return 0" in (app.read("prices.py") or "")) and app.read("notes.md") is None)
    app.close_window()
    app.ended()
    app.start()
    app.select("Plan the empty list case")
    app.press("Undo changes")
    app.press("Yes")
    app.check("the merge can be undone after a restart", app.wait(lambda: app.folder() == before))
    app.review()
    app.check("the undone file can be reviewed again", app.shows("prices.py", "item", window="Review changes"))
    app.press("Merge", window="Review changes")
    app.check("both files are merged in the end", app.wait(lambda: sorted(app.folder()) == ["notes.md", "prices.py"]))
    after = app.folder()
    app.model.play([call("write_file", path="readme.txt", content="Shop\n")])
    app.press("New task")
    app.run_task("Add a short readme", approvals=1)
    app.merge()
    app.check("a second task builds on the first", app.wait(lambda: app.folder() == {**after, "readme.txt": "Shop\n"}))
    app.check("the history holds both tasks", len(app.tasks()) == 2)
    core = app.core()
    app.menu("File", "Quit OMNI")
    app.check("nothing is left running", app.ended() and app.wait(lambda: not app.alive(core)))
