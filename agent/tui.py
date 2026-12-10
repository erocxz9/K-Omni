"""Interactive terminal app: `omni-agent` with no subcommand. A prompt, streamed agent steps, inline approvals and
slash commands. Standard library only; chat mode sends no tools, so chat never gets task permissions (B.3)."""
import collections
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from agent.demo import DEMO_TASK, create_demo_project
from agent.events import Event
from agent.llm import LLMError, resolve_model
from agent.loop import clean_answer  # noqa: F401  (also re-exported for older imports)
from agent.providers import PRESETS, list_provider_models, make_client

ROOT = Path(__file__).resolve().parent.parent
MODES = ("ask", "auto", "readonly")
ANSI = re.compile(r"\033\[[0-9;]*m")
DOING = {"read_file": "Reading", "write_file": "Writing", "edit_file": "Editing", "list_files": "Looking",
         "grep": "Searching", "run_command": "Running"}


def version() -> str:
    try:
        for line in (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines():
            if line.startswith("version"):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "dev"


class Style:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def __call__(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def diff(self, text: str) -> str:
        colour = {"+": "32", "-": "31", "@": "36"}
        return "\n".join(self(colour[l[0]], l) if l[:1] in colour and not l.startswith(("+++", "---")) else l
                         for l in text.splitlines())


ATTEMPT = {"edit_file": "Edit {path}", "write_file": "Write {path}", "read_file": "Read {path}",
           "run_command": "Run {command}"}


def attempt(tool: str, args: dict[str, Any]) -> str:
    """The action as something about to happen or that did not happen ("Edit calc.py")."""
    template = ATTEMPT.get(tool)
    return template.format_map(collections.defaultdict(str, args)) if template else describe(tool, args)


class Spinner:
    """One status line ("✻ Thinking… 12s") redrawn in place while the model works. TTY only."""
    FRAMES = "✻✽✶✳✢·"

    def __init__(self, enabled: bool) -> None:
        self.enabled, self.label, self.started = enabled, "", 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, label: str) -> None:
        self.label = label
        if not self.enabled or self._thread:
            return
        self.started, self._stop = time.monotonic(), threading.Event()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _spin(self) -> None:
        i = 0
        while not self._stop.wait(0.12):
            secs = int(time.monotonic() - self.started)
            sys.stdout.write(f"\r\033[K\033[35m{self.FRAMES[i % len(self.FRAMES)]} {self.label}…\033[0m "
                             f"\033[2m({secs}s · ctrl+c to stop)\033[0m")
            sys.stdout.flush()
            i += 1

    def stop(self) -> None:
        if self._thread:
            self._stop.set()
            self._thread.join()
            self._thread = None
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()


def describe(tool: str, args: dict[str, Any]) -> str:
    """A tool call as a short human action, never the raw arguments."""
    path = str(args.get("path") or "")
    return {"read_file": f"Read {path}", "write_file": f"Wrote {path}", "edit_file": f"Edited {path}",
            "list_files": "Listed files", "grep": f"Searched for {str(args.get('pattern', ''))[:40]!r}",
            "run_command": f"Ran {str(args.get('command', ''))[:60]}",
            }.get(tool, tool.replace("_", " ").capitalize())




class Session:
    """State of one interactive session. `read` and `write` are swappable so tests can script a whole session."""

    def __init__(self, workspace: Path, provider: str = "ollama", model: str = "", base_url: str = "",
                 mode: str = "ask", max_steps: int = 25, num_ctx: int = 8192,
                 read: Callable[[str], str] = input, write: Callable[[str], None] = print,
                 color: bool | None = None, client_factory: Callable[..., Any] = make_client) -> None:
        self.workspace, self.provider, self.base_url = workspace.resolve(), provider, base_url
        self.model = model if provider != "ollama" else resolve_model(model)
        self.mode, self.max_steps, self.num_ctx = mode, max_steps, num_ctx
        self.read, self.write, self.client_factory = read, write, client_factory
        if color is None:
            color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        self.s = Style(color)
        self.chat_mode = False
        self.chat_history: list[dict[str, Any]] = []
        self.last: Any = None
        self.log_path = ""
        self.running = True
        self.verbose = False
        self.spinner = Spinner(color)
        self._pending: tuple[str, dict[str, Any]] | None = None

    # --- output -------------------------------------------------------------------------------------------------
    def say(self, text: str = "") -> None:
        self.spinner.stop()
        self.write(text)

    def banner(self) -> None:
        s = self.s
        home = str(Path.home())
        where = str(self.workspace)
        where = "~" + where[len(home):] if where.startswith(home) else where
        lines = [s("1;35", "✻ ") + s("1", "Welcome to OMNI") + s("2", f"  v{version()}"), "",
                 s("2", "  /help for commands · ctrl+c stops a task · ctrl+d quits"), "",
                 s("2", "  cwd:   ") + where,
                 s("2", "  model: ") + f"{self.provider}/{self.model or '(none)'}" + s("2", f"  ·  {self.mode} mode")]
        visible = [len(ANSI.sub("", line)) for line in lines]
        width = max(visible)
        self.say(s("35", "╭" + "─" * (width + 2) + "╮"))
        for line, n in zip(lines, visible):
            self.say(s("35", "│ ") + line + " " * (width - n) + s("35", " │"))
        self.say(s("35", "╰" + "─" * (width + 2) + "╯"))

    def client(self) -> Any:
        return self.client_factory(self.provider, self.model, self.base_url, num_ctx=self.num_ctx)

    def sink(self, event: Event) -> None:
        s, msg = self.s, event.message.strip()
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as log:
                log.write(json.dumps({"kind": event.kind, "message": event.message, "data": event.data},
                                     default=str) + "\n")
        if self.verbose:
            self._verbose(event)
            return
        if event.kind == "info" and event.data.get("step"):
            self.spinner.start("Thinking")
        elif event.kind == "tool_call":
            self._pending = (event.data.get("tool", ""), event.data.get("args") or {})
            self.spinner.start(DOING.get(self._pending[0], "Working"))
        elif event.kind == "tool_result" and self._pending:
            tool, args = self._pending
            self._pending = None
            if event.data.get("ok"):
                self.say(s("32", "⏺ ") + describe(tool, args))
            elif msg.startswith("The user declined"):
                self.say(s("33", "⏺ ") + attempt(tool, args) + s("2", " — declined"))
            else:
                self.say(s("31", "⏺ ") + attempt(tool, args) + s("31", " — failed"))
                self.say(s("2", "  ⎿  ") + s("31", msg.replace("\n", " ")[:110]))
        elif event.kind == "warn" and not msg.startswith("tests still fail"):
            self.say(s("33", "⚠ ") + msg)
        elif event.kind == "warn":
            self.say(s("33", "⚠ ") + "Tests still fail; trying again")
        elif event.kind == "error":
            self.say(s("31", "✗ ") + msg)
        elif event.kind == "final":
            self.say("\n" + clean_answer(msg) + "\n")

    def _verbose(self, event: Event) -> None:
        s, msg = self.s, event.message.strip()
        if event.kind == "tool_call":
            self.say(s("33", "● ") + msg[:200])
        elif event.kind == "tool_result":
            mark = s("32", "  ✓ ") if event.data.get("ok") else s("31", "  ✗ ")
            self.say(mark + s("2", msg.replace("\n", " ")[:160]))
        elif event.kind == "metrics" and event.data.get("seconds"):
            rate = event.data.get("tokens_per_s") or 0
            self.say(s("2", f"  ({event.data['seconds']}s" + (f", {rate} tok/s)" if rate else ")")))
        elif event.kind == "info" and event.data.get("step"):
            self.say(s("2", f"… {msg}"))
        elif event.kind in ("assistant", "warn", "error", "final"):
            self.say({"warn": s("33", "! "), "error": s("31", "✗ ")}.get(event.kind, "") + msg)

    # --- prompts ------------------------------------------------------------------------------------------------
    def backend(self):
        """The protected path (SessionManager via CoreBackend): policy, approvals, audit, history, model lock and
        folder lease are the core's, shared with the desktop app and the Textual app. Built once per session."""
        if getattr(self, "_backend", None) is None:
            from agent.service import SessionManager
            from agent.store import Store
            from agent.tui_app.service import CoreBackend
            factory = lambda **kw: self.client_factory(self.provider, kw["model"], self.base_url,  # noqa: E731
                                                       num_ctx=kw["num_ctx"])
            self._backend = CoreBackend(self.model, str(self.workspace), self.mode, self.provider, self.base_url,
                                        self.num_ctx, self.max_steps,
                                        manager=SessionManager(client_factory=factory, store=Store))
        b = self._backend
        b.model, b.workspace, b.mode, b.provider, b.base_url = (self.model, str(self.workspace), self.mode,
                                                                self.provider, self.base_url)
        b.num_ctx, b.max_steps, b.chat = self.num_ctx, self.max_steps, False
        return b

    def ask_core(self, b, data: dict[str, Any]) -> None:
        s = self.s
        self.say(s("1;33", "\n? ") + s("1", attempt(str(data.get("tool", "")), data.get("args") or {})))
        body = str(data.get("preview") or json.dumps(data.get("args"), indent=2))
        for line in s.diff(body).splitlines()[:40]:
            self.say(s("2", "  │ ") + line)
        try:
            answer = self.read(s("1", "  Allow? ") + s("2", "[y]es · [n]o · [a]lways ") + "› ").strip().lower()
        except EOFError:
            answer = "n"
        if answer.startswith("a"):
            self.mode = "auto"
        b.answer(str(data.get("approval_id", "")), {"a": "always", "y": "yes"}.get(answer[:1], "no"))

    def run_task(self, task: str) -> None:
        from agent.tui_app.events import to_event
        b = self.backend()
        started = time.monotonic()

        def emit(env) -> None:
            if env.type == "approval.requested":
                self.ask_core(b, env.payload)
            else:
                self.sink(to_event(env))
        previous = signal.signal(signal.SIGINT, lambda *_: b.stop())  # Ctrl+C: the core stops and records it
        try:
            b.run(task, emit)
        finally:
            signal.signal(signal.SIGINT, previous)
        result = b.result or {"status": b.last_status, "changed_files": []}
        from types import SimpleNamespace
        self.last = SimpleNamespace(status=b.last_status, steps=result.get("steps", 0),
                                    tool_calls=result.get("tool_calls", 0), changed_files=result.get("changed_files") or [])
        status = b.last_status
        if status == "stopped":
            self.say(self.s("33", "\n! stopped"))
            return
        ok = status == "done"
        label = {"done": "done", "needs_review": "needs review — not verified or the tests do not pass"}.get(status, status)
        changed = result.get("changed_files") or []
        files = f" · changed {', '.join(changed)}" if changed else " · no files were changed"
        self.say(self.s("32" if ok else "33", ("✓ " if ok else "⚠ ") + label)
                 + self.s("2", f" · {time.monotonic() - started:.0f}s{files}"))

    def run_chat(self, text: str) -> None:
        """Chat through the core's ChatService: no tools ever, the shared model lock, and the chat is saved to history
        like the desktop app's. `chat_history` mirrors what was said for /clear and tests."""
        b = self.backend()
        b.chat = True
        out: list = []
        self.spinner.start("Thinking")
        try:
            b.run(text, out.append)
        except KeyboardInterrupt:
            self.say(self.s("33", "\n! stopped"))
            return
        finally:
            self.spinner.stop()
        answer = next((e.message for e in out if e.type == "assistant.final"), "")
        if not answer:
            err = next((e.message for e in out if e.type == "error"), "no answer")
            self.say(self.s("31", f"✗ {err}"))
            return
        self.chat_history += [{"role": "user", "content": text}, {"role": "assistant", "content": answer}]
        self.say(answer.strip())

    # --- slash commands -----------------------------------------------------------------------------------------
    def cmd_help(self, _: str) -> None:
        for name, (_fn, text) in COMMANDS.items():
            self.say(f"  {self.s('36', name):<24} {text}" if self.s.enabled else f"  {name:<14} {text}")

    def cmd_model(self, arg: str) -> None:
        if arg:
            self.model = arg
        self.say(f"model: {self.provider}/{self.model}")

    def cmd_models(self, _: str) -> None:
        try:
            names = list_provider_models(self.provider, self.base_url)
        except LLMError as exc:
            self.say(self.s("31", f"✗ {exc}"))
            return
        for n in names:
            self.say(("* " if n in (self.model, f"{self.model}:latest") else "  ") + n)

    def cmd_provider(self, arg: str) -> None:
        if arg and arg not in PRESETS:
            self.say(f"unknown provider; choose one of: {', '.join(PRESETS)}")
            return
        if arg:
            self.provider, self.base_url = arg, ""
        self.say(f"provider: {self.provider} ({self.base_url or PRESETS[self.provider].base_url})")

    def cmd_mode(self, arg: str) -> None:
        if arg in MODES:
            self.mode = arg
        elif arg:
            self.say(f"modes: {', '.join(MODES)}")
        self.say(f"mode: {self.mode}")

    def cmd_chat(self, _: str) -> None:
        self.chat_mode = True
        self.say("chat mode: answers only, no file edits or commands")

    def cmd_task(self, _: str) -> None:
        self.chat_mode = False
        self.say(f"task mode: prompts run as tasks in {self.workspace}")

    def cmd_workspace(self, arg: str) -> None:
        if arg:
            path = Path(arg).expanduser().resolve()
            if not path.is_dir():
                self.say(self.s("31", f"✗ not a folder: {path}"))
                return
            self.workspace = path
        self.say(f"workspace: {self.workspace}")

    def cmd_demo(self, _: str) -> None:
        self.workspace = create_demo_project(Path(tempfile.mkdtemp(prefix="omni-demo-"))).resolve()
        self.chat_mode = False
        self.say(f"demo project with failing tests: {self.workspace}")
        self.say(self.s("2", f"try: {DEMO_TASK}"))

    def cmd_check(self, _: str) -> None:
        try:
            names = list_provider_models(self.provider, self.base_url)
        except LLMError as exc:
            self.say(self.s("31", f"✗ {exc}"))
            return
        ok = self.model in names or f"{self.model}:latest" in names
        self.say(self.s("32", f"✓ {self.provider} reachable, {len(names)} models") + "; "
                 + (f"model '{self.model}' ready" if ok else self.s("33", f"model '{self.model}' not installed")))

    def cmd_log(self, arg: str) -> None:
        self.log_path = arg or self.log_path
        self.say(f"event log: {self.log_path or 'off'}")

    def cmd_status(self, _: str) -> None:
        r = self.last
        self.say("no task run yet" if r is None else f"{r.status}: {r.steps} steps, {r.tool_calls} tool calls; "
                 f"changed: {', '.join(r.changed_files) or 'nothing'}")

    def cmd_clear(self, _: str) -> None:
        self.chat_history.clear()
        if getattr(self, "_backend", None) is not None:
            self._backend.new()   # the next chat message starts a new saved conversation
        if self.s.enabled:
            self.write("\033[2J\033[H")
        self.banner()

    def cmd_gui(self, _: str) -> None:
        target = ROOT / "omni_desktop.py"
        cmd = [sys.executable] + ([str(target)] if target.exists() and not getattr(sys, "frozen", False) else [])
        subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=os.name != "nt")
        self.say("opening the OMNI window…")

    def cmd_verbose(self, _: str) -> None:
        self.verbose = not self.verbose
        self.say(f"details: {'shown (steps, tool output, speed)' if self.verbose else 'hidden'}")

    def cmd_quit(self, _: str) -> None:
        self.running = False

    def handle(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        if line.startswith("/"):
            name, _, arg = line.partition(" ")
            entry = COMMANDS.get(name)
            if entry is None:
                self.say(f"unknown command {name}; /help lists them")
                return
            entry[0](self, arg.strip())
        elif self.chat_mode:
            self.run_chat(line)
        else:
            self.run_task(line)

    def loop(self) -> int:
        self.banner()
        while self.running:
            try:
                self.say(self.s("2", "─" * 60))
                prompt = self.s("1;36", "chat ❯ " if self.chat_mode else "❯ ")
                line = self.read(prompt)
            except EOFError:
                break
            except KeyboardInterrupt:
                self.say("")
                continue
            self.handle(line)
        self.say(self.s("2", "bye"))
        return 0


COMMANDS: dict[str, tuple[Callable[[Session, str], None], str]] = {
    "/help": (Session.cmd_help, "list commands"),
    "/model": (Session.cmd_model, "show or switch the model: /model qwen2.5-coder:1.5b"),
    "/models": (Session.cmd_models, "list installed models"),
    "/provider": (Session.cmd_provider, "show or switch the provider: /provider lmstudio"),
    "/mode": (Session.cmd_mode, "approvals: /mode ask | auto | readonly"),
    "/chat": (Session.cmd_chat, "chat mode (no tools)"),
    "/task": (Session.cmd_task, "task mode (default)"),
    "/workspace": (Session.cmd_workspace, "show or change the project folder"),
    "/demo": (Session.cmd_demo, "create a demo project with failing tests"),
    "/check": (Session.cmd_check, "check the provider and model"),
    "/log": (Session.cmd_log, "write events to a JSONL file: /log run.jsonl"),
    "/status": (Session.cmd_status, "last task result"),
    "/clear": (Session.cmd_clear, "clear the screen and chat history"),
    "/gui": (Session.cmd_gui, "open the native OMNI window"),
    "/verbose": (Session.cmd_verbose, "show or hide step details and tool output"),
    "/quit": (Session.cmd_quit, "exit"),
}


def main(args: Any) -> int:
    try:
        import readline  # noqa: F401  line editing and history where available (not on plain Windows)
    except ImportError:
        pass
    session = Session(Path(args.workspace), provider=args.provider, model=args.model or "",
                      base_url=args.base_url or "", mode="readonly" if args.readonly else ("auto" if args.yes else "ask"),
                      max_steps=args.max_steps, num_ctx=args.num_ctx)
    session.log_path = args.log or ""
    return session.loop()
