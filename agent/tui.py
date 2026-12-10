"""Interactive terminal app: `omni-agent` with no subcommand. A prompt, streamed agent steps, inline approvals and
slash commands. Standard library only; chat mode sends no tools, so chat never gets task permissions (B.3)."""
import json
import os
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
from agent.llm import LLMCancelled, LLMError, resolve_model
from agent.loop import Agent, ApprovalRequest
from agent.providers import PRESETS, list_provider_models, make_client
from agent.tools import Toolbox

ROOT = Path(__file__).resolve().parent.parent
MODES = ("ask", "auto", "readonly")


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

    # --- output -------------------------------------------------------------------------------------------------
    def say(self, text: str = "") -> None:
        self.write(text)

    def banner(self) -> None:
        s = self.s
        self.say(s("1;36", f"OMNI {version()}") + s("2", "  local coding agent"))
        self.say(f"  workspace  {self.workspace}")
        self.say(f"  model      {self.provider}/{self.model or '(none)'}   mode {self.mode}   "
                 f"{'chat' if self.chat_mode else 'task'}")
        self.say(s("2", "  Type a task, or /help for commands. Ctrl+C stops a task, Ctrl+D quits."))

    def client(self) -> Any:
        return self.client_factory(self.provider, self.model, self.base_url, num_ctx=self.num_ctx)

    def sink(self, event: Event) -> None:
        s, msg = self.s, event.message.strip()
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as log:
                log.write(json.dumps({"kind": event.kind, "message": event.message, "data": event.data},
                                     default=str) + "\n")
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
        elif event.kind == "assistant":
            self.say(s("37", msg))
        elif event.kind == "warn":
            self.say(s("33", "! ") + msg)
        elif event.kind == "error":
            self.say(s("31", "✗ ") + msg)
        elif event.kind == "final":
            self.say("\n" + msg)

    def approve(self, agent: Agent) -> Callable[[ApprovalRequest], bool]:
        def ask(req: ApprovalRequest) -> bool:
            self.say(self.s("1;35", f"\n? {req.tool}") + self.s("2", f"  ({req.reason})" if req.reason else ""))
            self.say(self.s.diff(req.preview or json.dumps(req.args, indent=2)))
            try:
                answer = self.read("Apply? [y]es / [n]o / [a]ll from now on: ").strip().lower()
            except EOFError:
                return False
            if answer.startswith("a"):
                agent.mode = self.mode = "auto"
                return True
            return answer.startswith("y")
        return ask

    # --- prompts ------------------------------------------------------------------------------------------------
    def run_task(self, task: str) -> None:
        try:
            client = self.client()
        except LLMError as exc:
            self.say(self.s("31", f"✗ {exc}"))
            return
        from agent.languages import detect
        from agent.service import project_verifier
        box = Toolbox(self.workspace)
        agent = Agent(client, box, mode=self.mode, sink=self.sink, max_steps=self.max_steps,
                      verifier=project_verifier(box, detect(self.workspace)))  # same final test check as the GUI
        agent.approver = self.approve(agent)
        started = time.monotonic()
        stop = client.cancel = threading.Event()  # Ctrl+C closes the request so the server stops generating (P-4)
        previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
        try:
            result = agent.run(task)
        except (KeyboardInterrupt, LLMCancelled):
            self.say(self.s("33", "\n! stopped"))
            return
        finally:
            signal.signal(signal.SIGINT, previous)
        self.last = result
        colour = "32" if result.status == "done" else "33"
        files = f"  changed: {', '.join(result.changed_files)}" if result.changed_files else "  no files were changed"
        self.say(self.s(colour, f"\n{result.status}") + self.s("2", f"  {result.steps} steps, {result.tool_calls} "
                 f"tool calls, {time.monotonic() - started:.0f}s{files}"))

    def run_chat(self, text: str) -> None:
        try:
            client = self.client()
            self.chat_history.append({"role": "user", "content": text})
            reply = client.chat(self.chat_history, [])  # no tools: chat cannot edit files or run commands
        except LLMError as exc:
            self.chat_history.pop()
            self.say(self.s("31", f"✗ {exc}"))
            return
        except KeyboardInterrupt:
            self.chat_history.pop()
            self.say(self.s("33", "\n! stopped"))
            return
        self.chat_history.append({"role": "assistant", "content": reply.content})
        self.say(reply.content.strip())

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
        if self.s.enabled:
            self.write("\033[2J\033[H")
        self.banner()

    def cmd_gui(self, _: str) -> None:
        target = ROOT / "omni_desktop.py"
        cmd = [sys.executable] + ([str(target)] if target.exists() and not getattr(sys, "frozen", False) else [])
        subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=os.name != "nt")
        self.say("opening the OMNI window…")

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
                prompt = self.s("1;36", "chat› " if self.chat_mode else "omni› ")
                line = self.read("\n" + prompt)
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
