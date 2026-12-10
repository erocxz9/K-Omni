"""OMNI Textual workbench — Phase 2 shell. Talks to a backend (fake for now); runs no agent itself."""
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import Hit, Provider
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Label, OptionList, Static, TextArea

from . import fake
from .service import MODES, FakeBackend

LABEL = {"user": "You", "assistant": "OMNI", "tool": "Tool"}


class Composer(TextArea):
    """Enter submits; Shift+Enter inserts a newline (where the terminal reports it)."""

    class Submitted(Message):
        def __init__(self, text: str) -> None:
            self.text = text
            super().__init__()

    async def _on_key(self, event) -> None:
        if event.key == "enter":
            event.prevent_default()
            event.stop()
            if self.text.strip():
                self.post_message(self.Submitted(self.text.strip()))
                self.clear()
            return
        if event.key == "shift+enter":
            event.prevent_default()
            event.stop()
            self.insert("\n")
            return
        await super()._on_key(event)


class Picker(ModalScreen[str | None]):
    """Generic list picker (models, sessions). Esc closes."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Close")]

    def __init__(self, title: str, items: list[str]) -> None:
        super().__init__()
        self.title_text, self.items = title, items

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self.title_text, id="dialog-title")
            yield OptionList(*self.items)

    @on(OptionList.OptionSelected)
    def chosen(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.prompt))


class ApprovalModal(ModalScreen[bool]):
    """Shows the exact action before a decision. Esc closes without approving."""

    BINDINGS = [Binding("escape", "dismiss(False)", "Close"), Binding("y", "dismiss(True)", "Approve"),
                Binding("n", "dismiss(False)", "Decline")]

    def compose(self) -> ComposeResult:
        a = fake.APPROVAL
        with Vertical(id="dialog"):
            yield Label(f"Approve: {a['action']} {a['path']}?", id="dialog-title")
            yield Static(a["detail"], id="diff")
            with Horizontal(id="buttons"):
                yield Button("Approve (y)", id="yes", variant="success")
                yield Button("Decline (n)", id="no", variant="error")

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class OmniCommands(Provider):
    """Command palette entries (Ctrl+P)."""

    async def search(self, query: str):
        matcher = self.matcher(query)
        for name, action in self.app.PALETTE:
            score = matcher.match(name)
            if score > 0:
                yield Hit(score, matcher.highlight(name), lambda a=action: self.app.run_action(a))


class OmniApp(App):
    TITLE = "OMNI"
    SUB_TITLE = "preview · fake backend"
    COMMANDS = App.COMMANDS | {OmniCommands}
    CSS = """
    #sidebar { width: 28; border-right: solid $primary-darken-2; padding: 0 1; }
    #sidebar.hidden { display: none; }
    .-narrow #sidebar { display: none; }
    .-narrow #sidebar.show { display: block; width: 100%; }
    .head { text-style: bold; color: $accent; margin-top: 1; }
    #transcript { padding: 0 1; }
    .msg { margin-bottom: 1; }
    .user { color: $text; text-style: bold; }
    .tool { color: $text-muted; }
    Screen.quiet .tool { display: none; }
    #composer { height: 4; border: round $primary; }
    #status { height: 1; background: $panel; padding: 0 1; }
    #dialog { width: 64; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    ModalScreen { align: center middle; }
    #dialog-title { text-style: bold; margin-bottom: 1; }
    #diff { background: $panel; padding: 0 1; margin-bottom: 1; }
    #buttons { height: auto; }
    """
    # Below 70 columns the sidebar hides by default; F2 still opens it.
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (70, "-wide")]
    # Ctrl+M is Enter in most terminals, so the model picker uses F5 instead.
    BINDINGS = [
        Binding("f2", "toggle_sidebar", "Sidebar"),
        Binding("f5", "models", "Model"),
        Binding("ctrl+s", "sessions", "Sessions"),
        Binding("ctrl+a", "approval", "Approval demo"),
        Binding("ctrl+q", "quit", "Quit"),
    ]
    PALETTE = [("Toggle sidebar", "toggle_sidebar"), ("Pick model", "models"),
               ("Pick session", "sessions"), ("Show approval demo", "approval"), ("Quit", "quit")]

    # Same command names as the classic TUI (agent/tui.py). Ones that need the live core say so (Phase 3).
    SLASH = {
        "/help": "list commands", "/model": "show or switch the model", "/models": "list models",
        "/mode": "approvals: ask | auto | readonly", "/chat": "chat mode (no tools)", "/task": "task mode",
        "/status": "last result", "/clear": "clear the transcript", "/verbose": "show or hide tool lines",
        "/quit": "exit", "/provider": "", "/workspace": "", "/demo": "", "/check": "", "/log": "", "/gui": "",
    }

    def __init__(self, backend=None) -> None:
        super().__init__()
        self.backend = backend or FakeBackend()

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Sessions", classes="head")
                for mark, name, state in fake.SESSIONS:
                    yield Label(f"{mark} {name} [{state}]", markup=False)
                yield Label("Changed files", classes="head")
                for f in fake.CHANGED:
                    yield Label(f, markup=False)
            with Vertical():
                with VerticalScroll(id="transcript"):
                    for role, text in fake.TRANSCRIPT:
                        yield self._msg(role, text)
                yield Composer(id="composer")
        yield Static(self.backend.status_line(), id="status", markup=False)
        yield Footer()

    @staticmethod
    def _msg(role: str, text: str) -> Static:
        return Static(f"{LABEL[role]} · {text}", classes=f"msg {role}", markup=False)

    def on_mount(self) -> None:
        self.query_one(Composer).focus()

    def say(self, text: str, role: str = "assistant") -> None:
        log = self.query_one("#transcript")
        log.mount(self._msg(role, text))
        log.scroll_end(animate=False)

    def refresh_status(self) -> None:
        self.query_one("#status", Static).update(self.backend.status_line())

    @on(Composer.Submitted)
    def submitted(self, event: Composer.Submitted) -> None:
        if event.text.startswith("/"):
            self.slash(event.text)
            return
        self.say(event.text, "user")
        for role, text in self.backend.submit(event.text):
            self.say(text, role)
        self.refresh_status()

    def slash(self, line: str) -> None:
        name, _, arg = line.partition(" ")
        arg, b = arg.strip(), self.backend
        if name not in self.SLASH:
            self.say(f"unknown command {name}; try /help")
        elif name == "/help":
            self.say("\n".join(f"{n}  {t or '(classic TUI only for now)'}" for n, t in self.SLASH.items()))
        elif name == "/model":
            if arg:
                b.model = arg
            self.say(f"model: {b.model}")
        elif name == "/models":
            self.say("\n".join(("* " if m == b.model else "  ") + m for m in b.models))
        elif name == "/mode":
            if arg in MODES:
                b.mode = arg
            elif arg:
                self.say(f"modes: {', '.join(MODES)}")
            self.say(f"mode: {b.mode}")
        elif name in ("/chat", "/task"):
            b.chat = name == "/chat"
            self.say("chat mode: answers only, no file edits or commands" if b.chat else "task mode")
        elif name == "/status":
            self.say(f"last result: {b.last_status}")
        elif name == "/clear":
            self.query_one("#transcript").remove_children()
        elif name == "/verbose":
            self.screen.toggle_class("quiet")
            self.say("tool lines " + ("hidden" if self.screen.has_class("quiet") else "shown"))
        elif name == "/quit":
            self.exit()
        else:
            self.say(f"{name} is not wired to the core yet; use `omni tui` (classic) for it")
        self.refresh_status()

    def action_toggle_sidebar(self) -> None:
        self.query_one("#sidebar").toggle_class("show" if self.screen.has_class("-narrow") else "hidden")

    def action_models(self) -> None:
        self.push_screen(Picker("Model", self.backend.models), self._set_model)

    def _set_model(self, m: str | None) -> None:
        if m:
            self.backend.model = m
            self.refresh_status()

    def action_sessions(self) -> None:
        names = [n for _, n, _ in fake.SESSIONS]
        self.push_screen(Picker("Sessions", names), lambda s: s and self.notify(f"Session: {s} (not opened)"))

    def action_approval(self) -> None:
        self.push_screen(ApprovalModal(), lambda ok: self.notify("Approved (demo)" if ok else "Declined (demo)"))


def main(args=None) -> int:
    OmniApp().run()
    return 0


if __name__ == "__main__":
    main()
