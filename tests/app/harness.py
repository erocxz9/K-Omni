"""What every test case works with: an installed OMNI with settings, a home folder, a project and a model of its own."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, NamedTuple

from model import Model

if sys.platform == "win32":
    import windows as system
else:
    import linux as system

PRICES = "def total(items):\n    return sum(items)\n"
REQUEST = "Make total() return 0 for an empty list"


class Case(NamedTuple):
    id: str
    group: str
    title: str
    run: Callable[["App"], None]
    needs: str = ""   # "desktop": the visible screen of a person; "clean machine": it changes the real account


class Missing(AssertionError):
    """A control or a result did not come in time: the rest of the case cannot run."""


class App:
    def __init__(self, program: Path, home: Path, driver) -> None:
        self.program, self.home, self.driver = program, home, driver
        self.config, self.project = home / "settings", home / "my shop ü"   # a space and an umlaut on purpose
        self.model = Model()
        self.window: subprocess.Popen | None = None
        self.checks: list[dict[str, Any]] = []
        self._cores: set[int] = set()
        self._started: list[subprocess.Popen] = []
        self.project.mkdir(parents=True)
        self.env = {**system.environment(home), "OMNI_CONFIG_DIR": str(self.config), "OMNI_CORE_IDLE_SECONDS": "600",
                    "OLLAMA_API_BASE": f"http://127.0.0.1:{self.model.port}"}
        self.write("prices.py", PRICES)

    # ---- results
    def check(self, what: str, ok: Any, detail: str = "") -> bool:
        self.checks.append({"check": what, "ok": bool(ok), **({"detail": detail} if detail and not ok else {})})
        return bool(ok)

    def wait(self, ready: Callable[[], Any], seconds: float = 20) -> Any:
        end = time.monotonic() + seconds
        while True:
            if (found := ready()) or time.monotonic() > end:
                return found
            time.sleep(0.15)

    # ---- the project folder
    def write(self, name: str, text: str) -> None:
        (self.project / name).write_bytes(text.encode())

    def read(self, name: str) -> str | None:
        p = self.project / name
        return p.read_bytes().decode() if p.is_file() else None

    def folder(self) -> dict[str, str]:
        out = {}
        for p in sorted(self.project.rglob("*")):
            name = p.relative_to(self.project)
            if ".git" not in name.parts and p.is_file():
                try:
                    out[name.as_posix()] = p.read_bytes().decode("utf-8", "replace")
                except OSError:   # being written or replaced at this moment
                    out[name.as_posix()] = "(in use)"
        return out

    def git(self, *args: str) -> str:
        env = {**self.env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.project, env=env,
                              capture_output=True, text=True, encoding="utf-8", check=True).stdout

    # ---- the program
    def ready(self, **settings: Any) -> None:
        """Settings as after the first start, so that a case can begin with its own subject."""
        self.config.mkdir(parents=True, exist_ok=True)
        (self.config / "settings.json").write_text(json.dumps(
            {"model": "stub:4b", "workspace": str(self.project), "setup_done": True, **settings}), encoding="utf-8")

    def start(self, wait_for: str = "OMNI") -> None:
        self.window = self.start_again()
        if not self.wait(lambda: self.try_("find", name=wait_for, role="window", exact=True), 60):
            raise Missing(f"the window '{wait_for}' did not open")
        if core := self.core():
            self._cores.add(core)

    def start_again(self) -> subprocess.Popen:
        """What a user does who forgot that OMNI is open."""
        with open(self.home / "window.out", "ab") as out:
            self._started.append(subprocess.Popen([str(self.program)], env=self.env, stdout=out, stderr=out, start_new_session=True))
        return self._started[-1]

    def open_again(self) -> None:
        """Start OMNI after its window was closed. Either the hidden window comes back and the new start ends by itself, or
        the new start opens the window: both are right, and it depends on whether the desktop has a tray."""
        old, new = self.window, self.start_again()

        def there() -> bool:
            self.window = new if old.poll() is not None else old
            return bool(self.try_("find", name="OMNI", role="window", exact=True))
        if not self.wait(there, 60):
            raise Missing("the window did not come back")
        if self.window is old:
            new.wait(25)

    def ended(self, seconds: float = 20) -> bool:
        return bool(self.wait(lambda: self.window.poll() is not None, seconds))

    def core(self) -> int:
        try:
            return int(json.loads((self.config / "locks" / "core.json").read_text(encoding="utf-8"))["pid"])
        except (OSError, ValueError, KeyError):
            return 0

    def alive(self, pid: int) -> bool:
        return system.alive(pid)

    def kill(self, pid: int) -> None:
        system.kill(pid)

    def settings(self) -> dict[str, Any]:
        try:
            return json.loads((self.config / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def copies(self) -> list[str]:
        """The tasks whose own copy is still on disk."""
        root = self.config / "tasks"
        return sorted(p.name for p in root.iterdir() if (p / "work").is_dir()) if root.is_dir() else []

    # ---- what OMNI has saved
    def rows(self, sql: str) -> list[dict[str, Any]]:
        db = self.config / "omni.db"
        if not db.is_file():
            return []
        con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(sql)]
        except sqlite3.OperationalError:   # being written, or the first moment of a new file
            return []
        finally:
            con.close()

    def tasks(self) -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM sessions ORDER BY created")

    def status(self) -> str:
        return (self.tasks() or [{"status": ""}])[-1]["status"]

    def finished(self, *status: str, seconds: float = 40) -> bool:
        want = status or ("done", "needs_review")
        return bool(self.wait(lambda: self.status() in want, seconds))

    # ---- the window
    def try_(self, op: str, **what: Any) -> Any:
        try:
            return self.driver.do(op, self.window.pid, **what)
        except LookupError:
            return None

    def _act(self, op: str, name: str, role: str, seconds: float, **what: Any) -> Any:
        problem: list[str] = []

        def once() -> Any:
            try:
                return self.driver.do(op, self.window.pid, name=name, role=role, **what)
            except LookupError as exc:
                problem[:] = [str(exc)]
                return None
        if not (found := self.wait(once, seconds)):
            where = f" in '{what['window']}'" if what.get("window") else ""
            raise Missing(f"{op}: no {role} '{name}'{where} within {seconds:.0f} s" + (f" ({problem[0]})" if problem else ""))
        return found

    def shows(self, name: str, role: str = "", window: str = "", seconds: float = 20) -> bool:
        return bool(self.wait(lambda: self.try_("find", name=name, role=role, window=window), seconds))

    def gone(self, name: str, role: str = "", window: str = "", seconds: float = 20) -> bool:
        """Not there, in a window that can be read: a window that does not answer proves nothing."""
        return bool(self.wait(lambda: not self.try_("find", name=name, role=role, window=window) and self.try_("windows"), seconds))

    def reads(self, text: str, window: str = "", seconds: float = 20) -> bool:
        """The text is somewhere on the screen, in a label or inside a text field."""
        return bool(self.wait(lambda: any(text in line for line in self.try_("texts", window=window) or []), seconds))

    def silent(self, text: str, seconds: float = 20) -> bool:
        """The text has left the screen."""
        return bool(self.wait(lambda: (lines := self.try_("texts")) and not any(text in line for line in lines), seconds))

    def press(self, name: str, window: str = "", role: str = "button", seconds: float = 20) -> None:
        """A mouse click on it."""
        self._act("press", name, role, seconds, window=window, enabled=True)
        time.sleep(0.3)   # a button acts a moment after the click; a second click before that is lost

    def set(self, name: str, text: str, window: str = "", enter: bool = False) -> None:
        """Click the field, type the text key by key, and press Enter if asked."""
        self._act("set", name, "edit", 15, window=window, enabled=True, text=text)
        if enter:
            self._act("enter", name, "edit", 5, window=window)
            time.sleep(0.3)

    def value(self, name: str, window: str = "") -> str:
        return self._act("value", name, "edit", 15, window=window)["value"]

    def select(self, name: str, role: str = "item", window: str = "") -> None:
        self.press(name, window, role)

    def open_task(self, name: str) -> None:
        """Click a finished task and wait until it is on the screen: until then the menu offers nothing for it."""
        self.select(name)
        if not self.shows("Ask about this task", "button"):
            raise Missing(f"'{name}' did not open")

    def choose(self, box: str, entry: str, window: str = "") -> None:
        self._act("pick", box, "choice", 15, window=window, text=entry)

    def tick(self, name: str, role: str = "check", window: str = "") -> None:
        self._act("toggle", name, role, 20, window=window)

    def menu(self, menu: str, entry: str) -> None:
        self.press(menu, role="menu", seconds=15)
        self.press(entry, role="menu", seconds=15)

    def right_click(self, name: str, entry: str) -> None:
        self._act("context", name, "item", 15)
        time.sleep(0.3)
        self.press(entry, role="menu", seconds=5)

    def pick_folder(self, folder: Path) -> None:
        """The folder dialog of the system."""
        window, field, button = system.FOLDER_DIALOG
        self._act("set", *field, 20, window=window, text=str(folder))
        self.press(button[0], window, button[1])
        if not self.gone(window, "window", seconds=2):   # the first click only closed the list of suggestions
            self.press(button[0], window, button[1])

    def close_window(self) -> None:
        """The X in the title bar."""
        self._act("close", "OMNI", "window", 15, exact=True)

    def begin(self, request: str = REQUEST) -> None:
        """Type the request and press Enter."""
        self.set("Task request", request, enter=True)

    def approve(self, times: int = 1) -> None:
        for _ in range(times):
            answered = lambda: len(self.rows("SELECT 1 FROM events WHERE kind='approval_result'"))  # noqa: E731
            before = answered()
            self.press("Approve", seconds=40)
            if not self.wait(lambda: answered() > before, 15):
                raise Missing("the approval was pressed, but no answer was recorded")

    def run_task(self, request: str = REQUEST, approvals: int = 2) -> None:
        """A whole task up to its end: request, approvals, finished."""
        self.begin(request)
        self.approve(approvals)
        if not self.finished():
            raise Missing(f"the task did not finish; it is '{self.status()}'")
        self.settled()

    def settled(self) -> None:
        """The list says that no task is at work. The history knows it a moment earlier than the window, and a person goes by
        the window: closed before that, it stays by the clock for the task it still believes in."""
        if any(not self.gone(state, "item") for state in ("Waiting to start", "Working", "Needs your approval")):
            raise Missing("the window did not notice that the task is over")

    def review(self) -> None:
        self.press("Review and merge")
        if not self.shows("Changed files", window="Review changes"):
            raise Missing("the review did not open")

    def merge(self) -> None:
        self.review()
        self.merge_ticked()

    def merge_ticked(self, button: str = "Merge") -> None:
        """Merge, and wait until the review closes: before that the window behind it takes no click."""
        self.press(button, window="Review changes")
        if not self.gone("Review changes", "window"):
            raise Missing("the review stayed open after Merge")

    # ---- the end
    def picture(self, file: Path) -> bool:
        try:
            return bool(self.window and self.window.poll() is None and self.driver.do("picture", self.window.pid, file=str(file)))
        except (LookupError, OSError):
            return False

    def diagnose(self, folder: Path) -> list[str]:
        """What someone needs to understand a failure: the screen, its texts, the logs, the saved state."""
        folder.mkdir(parents=True, exist_ok=True)
        self.picture(folder / "window.png")
        (folder / "screen.txt").write_text("\n".join(self.try_("texts") or ["(no window)"]) if self.window else "(never started)", encoding="utf-8")
        for log in (self.config / "core.log", self.config / "omni.log", self.home / "window.out", self.config / "settings.json"):
            if log.is_file():
                shutil.copy(log, folder / log.name)
        events = self.rows("SELECT session_id, seq, kind, message FROM events ORDER BY time")
        (folder / "events.txt").write_text("\n".join(f"{e['session_id']} {e['seq']} {e['kind']}: {e['message']}" for e in events), encoding="utf-8")
        asked = [{"tools": [t["function"]["name"] for t in r.get("tools") or []], "messages": r.get("messages")} for r in self.model.requests]
        (folder / "model.json").write_text(json.dumps(asked, indent=1, ensure_ascii=False), encoding="utf-8")
        return sorted(p.name for p in folder.iterdir())

    def stop(self) -> None:
        """End only what this run started."""
        self.model.off()
        for p in self._started:
            system.kill_all(p.pid)
        for pid in self._cores | {self.core()}:
            if pid and self.alive(pid):
                self.kill(pid)
