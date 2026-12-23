"""OMNI Textual workbench. Talks to a backend (fake, or the real core via SessionManager); runs no agent itself."""
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import Hit, Provider
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from markdown_it import MarkdownIt
from rich.markdown import Markdown
from rich.text import Text
from textual.widgets import Button, Footer, Header, Label, OptionList, Static, Tab, Tabs, TextArea
from textual.widgets.option_list import Option

import time

from agent import containment
from . import fake
from .events import Envelope, sanitize
from .service import MODES, FakeBackend

LABEL = {"user": "You", "assistant": "OMNI", "tool": "Tool", "warn": "!"}
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MODE_STYLE = {"ask": "bold black on yellow", "auto": "bold white on red", "readonly": "bold black on green"}
RESULT_STYLE = {"done": "green", "needs_review": "yellow", "error": "red", "stopped": "red", "max_steps": "yellow"}
THEMES = ("textual-dark", "nord", "tokyo-night", "gruvbox", "dracula", "catppuccin-mocha", "textual-light")


PRESENT = {"Edited": "Edit", "Wrote": "Write", "Ran": "Run", "Searched": "Search", "Listed": "List"}


def present(action: str) -> str:
    """A tool line is shown when the action starts (maybe still awaiting approval), so never in past tense."""
    first, _, rest = action.partition(" ")
    return f"{PRESENT.get(first, first)} {rest}".strip()


class Msg(Static):
    """One transcript entry. `plain` keeps the exact text (tests, copy); the screen shows a styled version."""

    def __init__(self, role: str, text: str, markdown: bool = False) -> None:
        self.plain = f"{LABEL.get(role, role)} · {text}"
        if markdown:
            body = Markdown(text)
            # Rich's parser hides raw HTML, so "<finding>..." showed blank; show it as text instead
            body.parsed = MarkdownIt("commonmark", {"html": False}).enable("strikethrough").enable("table").parse(text)
        elif role == "tool":
            body = Text("  ▸ " + text, style="dim")
        else:
            body = Text(text)
        self.body = body
        super().__init__(body, classes=f"msg {role}")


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


class ApprovalModal(ModalScreen[str]):
    """Shows the exact action, why it is asked and what Always means. Returns "yes", "no" or "always";
    Esc never approves."""

    BINDINGS = [Binding("escape", "dismiss('no')", "Close"), Binding("y", "dismiss('yes')", "Approve"),
                Binding("n", "dismiss('no')", "Decline"), Binding("a", "dismiss('always')", "Always")]

    def __init__(self, title: str = "", detail: str = "", reason: str = "") -> None:
        super().__init__()
        a = fake.APPROVAL
        self.title_text = title or f"Approve: {a['action']} {a['path']}?"
        self.detail = detail if title else a["detail"]
        self.reason = reason

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self.title_text, id="dialog-title", markup=False)
            if self.reason:
                yield Static(f"Why: {self.reason}", classes="planned", markup=False)
            with VerticalScroll(id="diffbox"):
                yield Static(self.detail, id="diff", markup=False)  # exact action text from the core
            with Horizontal(id="buttons"):
                yield Button("Approve (y)", id="yes", variant="success")
                yield Button("Decline (n)", id="no", variant="error")
                yield Button("Always (a)", id="always")
            yield Static("Always = Auto mode for the rest of this task only (the core still blocks denied actions).",
                         classes="planned")

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id)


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
    ENABLE_COMMAND_PALETTE = True
    COMMANDS = App.COMMANDS | {OmniCommands}
    CSS = """
    #purpose { dock: top; }
    #sessions { border: none; height: 1fr; background: transparent; }
    #sidebar { width: 30; border-right: solid $primary-darken-2; padding: 0 1; }
    #sidebar.hidden { display: none; }
    .-narrow #sidebar { display: none; }
    .-narrow #sidebar.show { display: block; width: 100%; }
    .head { text-style: bold; color: $accent; margin-top: 1; }
    #transcript { padding: 0 1; }
    .msg { margin-bottom: 1; }
    .user { border-left: thick $accent; background: $boost; padding: 0 1; text-style: bold; }
    .assistant { border-left: thick $success; padding: 0 1; }
    .tool { margin-bottom: 0; color: $text-muted; }
    .warn { border-left: thick $error; padding: 0 1; color: $error; }
    .welcome { border: round $primary; padding: 1 2; margin: 1 0; }
    #activity { height: 1; padding: 0 1; color: $warning; display: none; }
    #activity.on { display: block; }
    Screen.quiet .tool { display: none; }
    #composer { height: 4; border: round $primary; }
    #status { height: 1; background: $panel; padding: 0 1; }
    #dialog { width: 64; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    ModalScreen { align: center middle; }
    #dialog-title { text-style: bold; margin-bottom: 1; }
    #diffbox { max-height: 16; height: auto; margin-bottom: 1; }
    #diff { background: $panel; padding: 0 1; }
    #buttons { height: auto; }
    .settings { width: 76; max-height: 90%; }
    .settings VerticalScroll { height: auto; max-height: 30; }
    .row { height: 3; align: left middle; }
    .row Input { width: 12; }
    #pet { height: 2; color: $accent; text-align: center; }
    .pet { width: 70; }
    #pet-face { text-align: center; color: $accent; text-style: bold; margin-bottom: 1; }
    #pet-checks { margin: 1 0; }
    .review { width: 100; max-height: 90%; }
    #reviewbox { height: auto; max-height: 30; }
    .diffview { margin-bottom: 1; }
    #access { height: auto; padding: 0 0 0 1; }
    #dialog-title { width: 100%; }
    .planned { color: $text-muted; text-style: italic; }
    """
    # Below 70 columns the sidebar hides by default; F2 still opens it.
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (70, "-wide")]
    # Ctrl+M is Enter in most terminals, so the model picker uses F5 instead.
    BINDINGS = [
        Binding("f2", "toggle_sidebar", "Sidebar"),
        Binding("f5", "models", "Model"),
        Binding("ctrl+s", "sessions", "Sessions"),
        Binding("ctrl+a", "approval", "Approval demo", priority=True),
        Binding("f1", "pet", "Setup check"),
        Binding("f3", "settings", "Settings"),
        Binding("f6", "next_theme", "Theme", priority=True),
        Binding("ctrl+d", "review", "Review", priority=True),   # the input box would take it as delete
        Binding("ctrl+c", "interrupt", "Stop task", priority=True),
        Binding("ctrl+q", "quit", "Quit"),
    ]
    PALETTE = [("Pick model for me: fastest", "pick('fastest')"), ("Pick model for me: best", "pick('best')"),
               ("Pick model for me: balanced", "pick('balanced')"), ("Settings", "settings"), ("Toggle sidebar", "toggle_sidebar"), ("Pick model", "models"), ("Next theme", "next_theme"),
               ("Pick session", "sessions"), ("Show approval demo", "approval"), ("Quit", "quit")]

    # Same command names as the classic TUI (agent/tui.py). Ones that need the live core say so (Phase 3).
    SLASH = {
        "/help": "list commands", "/model": "show or switch the model", "/models": "list models",
        "/mode": "approvals: ask | auto | readonly", "/chat": "chat mode (no tools)", "/task": "task mode",
        "/status": "last result", "/new": "start a new session",
        "/review": "read-only diff of the last task's changes (Ctrl+D)", "/undo": "undo the last task's changes",
        "/pick": "pick a model for me: /pick fastest | best | balanced", "/clear": "clear the transcript", "/verbose": "show or hide tool lines",
        "/theme": "colour theme: /theme nord (F6 cycles)",
        "/rename": "rename the open chat or task: /rename <title>", "/archive": "archive the open chat or task (hidden from the list)",
        "/archived": "list archived chats and tasks", "/restore": "bring an archived item back: /restore <id>",
        "/delete": "delete the open chat or task from history (asks first)",
        "/isolate": "next tasks work in their own copy of the project: /isolate on | off",
        "/workflow": "how the next task runs: /workflow <id> | off (no id lists them)",
        "/worktree": "the open isolated task ([copy kept] in Ctrl+S): /worktree [status | merge | discard]",
        "/diag": "health checks (history, audit log, model source, folder)", "/registry": "providers and agents OMNI knows",
        "/quit": "exit", "/provider": "", "/workspace": "", "/demo": "", "/check": "", "/log": "", "/gui": "",
    }

    def __init__(self, backend=None, demo: bool = True, persist: bool = False) -> None:
        super().__init__()
        from . import prefs
        self.persist = persist                     # tests and the preview never write the config folder
        self.prefs = prefs.load() if persist else prefs.Prefs()
        self.backend = backend or FakeBackend()
        self.demo = demo          # show the fake sample transcript and sidebar (preview only)
        self.busy = False
        self.started, self.step, self.doing, self.frame, self.tests = 0.0, 0, "", 0, ""
        self.usage: dict = {}       # last metrics event; empty until a task has asked the model once

    def check_action(self, action: str, parameters) -> bool | None:
        return self.demo if action == "approval" else True   # the approval demo is preview-only

    def compose(self) -> ComposeResult:
        yield Header()
        yield Tabs(Tab("⚙ Code", id="code"), Tab("💬 Chat", id="chat"), id="purpose")
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Sessions  (Ctrl+S)", classes="head")
                yield OptionList(id="sessions")
                yield Static("", id="access")
                yield Static("", id="pet")
            with Vertical():
                with VerticalScroll(id="transcript"):
                    for role, text in (fake.TRANSCRIPT if self.demo else []):
                        yield self._msg(role, text)
                    if not self.demo:
                        yield Static(self._welcome(), classes="welcome")
                yield Static("", id="activity")
                yield Composer(id="composer")
        yield Static(self._status(), id="status")
        yield Footer()

    @staticmethod
    def _msg(role: str, text: str, markdown: bool = False) -> Msg:
        return Msg(role, text, markdown)

    def _welcome(self) -> Text:
        b = self.backend
        t = Text()
        t.append("OMNI", style="bold magenta")
        t.append("  local coding agent\n\n", style="dim")
        for k, v in (("model", f"{getattr(b, 'provider', 'ollama')}/{b.model}"), ("folder", b.workspace),
                     ("mode", b.mode)):
            t.append(f"{k:>7}  ", style="dim")
            t.append(f"{v}\n", style="bold")
        t.append("\nType a task and press Enter.  /help commands · Ctrl+P palette · F6 theme · Ctrl+C stop",
                 style="dim italic")
        return t

    def _status(self) -> Text:
        b = self.backend
        t = Text(no_wrap=True, overflow="ellipsis")
        t.append(f" {b.mode.upper()} ", style=MODE_STYLE.get(b.mode, "reverse"))
        t.append(f" {getattr(b, 'provider', 'ollama')}/{b.model} ", style="bold cyan")
        t.append("· chat " if b.chat else "· task ", style="magenta" if b.chat else "blue")
        if getattr(b, "isolated", False) and not b.chat:
            t.append("· isolated ", style="green")
        if getattr(b, "workflow", "") and not b.chat:
            t.append(f"· {b.workflow} ", style="cyan")
        t.append(f"· {b.workspace} ", style="dim")
        last = str(b.last_status)
        t.append("· last: ", style="dim")
        t.append(last, style=RESULT_STYLE.get(last.split(" ")[0], "dim"))
        t.append(self._context_line(), style="yellow" if self._ctx_share() >= 0.7 else "dim")
        return t

    def _ctx_share(self) -> float:
        c = self.usage
        return c.get("context_tokens_est", 0) / c["num_ctx"] if c.get("num_ctx") else 0.0

    def _context_line(self) -> str:
        """Context use as the core reports it: an estimate (~3 chars/token), never shown as exact."""
        c = self.usage
        if not c.get("num_ctx"):
            return " · context: n/a until the model runs"
        s = f" · context ~{c.get('context_tokens_est', 0)}/{c['num_ctx']} tok (est.) · {c.get('tokens_per_s', 0)} tok/s"
        # the loop trims older tool output above 70% (agent/loop.py compact_messages); say so before it happens
        return s + (" · older tool output will be trimmed" if self._ctx_share() >= 0.7 else "")

    ICON = {"chat": "💬", "done": "✓", "needs_review": "!", "error": "✗", "stopped": "■", "running": "●",
            "waiting": "?", "max_steps": "…", "interrupted": "■"}

    def load_sessions(self) -> None:
        try:
            self.session_items = self.backend.sessions()
        except Exception as exc:  # history unavailable: say so, keep working
            self.session_items = []
            self.notify(f"history unavailable: {exc}", severity="warning")
        from textual.css.query import NoMatches
        try:   # a task can end while the app is closing: then there is no list to update
            ol = self.screen_stack[0].query_one("#sessions", OptionList)
        except (NoMatches, IndexError):
            return
        ol.clear_options()
        ol.add_options([Option(Text(f"{self.ICON.get(i['status'], '·')} {i['title'][:40]}", no_wrap=True), id=str(n))
                        for n, i in enumerate(self.session_items)])

    @on(OptionList.OptionSelected, "#sessions")
    def session_chosen(self, event: OptionList.OptionSelected) -> None:
        self.open_session(self.session_items[int(event.option.id)])

    def open_session(self, item: dict) -> None:
        if self.busy:
            self.notify("a task is running; stop it first (Ctrl+C)")
            return
        log = self.screen_stack[0].query_one("#transcript")
        log.remove_children()
        self.usage = {}   # a replayed task sets its own figures again; a chat has none
        for env in self.backend.open(item):
            self.show_event(env)
        self._sync_tabs()
        self.refresh_status()

    def _sync_tabs(self) -> None:
        tabs = self.screen_stack[0].query_one("#purpose", Tabs)
        want = "chat" if self.backend.chat else "code"
        if tabs.active != want:
            self._syncing = True
            tabs.active = want

    @on(Tabs.TabActivated, "#purpose")
    def purpose_changed(self, event: Tabs.TabActivated) -> None:
        if getattr(self, "_syncing", False):
            self._syncing = False
            return
        chat = event.tab.id == "chat"
        if chat != self.backend.chat:
            self.backend.chat = chat
            self.backend.new()
            self.refresh_status()

    def on_mount(self) -> None:
        self.query_one(Composer).focus()
        if self.prefs.theme in self.available_themes:
            self.theme = self.prefs.theme
        self.session_items: list[dict] = []
        self.load_sessions()
        if not self.demo:
            self.sub_title = f"{self.backend.workspace}"
        self._bar = self.query_one("#activity", Static)
        self._pet = self.query_one("#pet", Static)
        if self.persist and self.prefs.pet and not self.prefs.welcomed:
            self.prefs.welcomed = True
            self._save_prefs()
            self.action_pet()   # main screen's bar (modals may be on top)
        self.set_interval(0.1, self._tick)
        self.refresh_status()   # status bar and access line are right from the first frame

    def action_pet(self) -> None:
        from .pet import PetWelcome
        self.push_screen(PetWelcome(self.backend, check=not self.demo))

    def _tick(self) -> None:
        """10 Hz, but only touches widgets whose text actually changed."""
        from .pet import face, mood_for
        self._pet.display = self.prefs.pet
        if self.prefs.pet:
            mood = mood_for(str(self.backend.last_status), self.busy)
            text = f"{face(mood, int(time.time() * 2))}\n{'on it…' if self.busy else ''}"
            if text != getattr(self, "_pet_text", None):
                self._pet_text = text
                self._pet.update(text)
        bar = self._bar
        bar.set_class(self.busy, "on")
        if not self.busy:
            return
        self.frame = (self.frame + 1) % len(SPIN)
        secs = int(time.time() - self.started)
        step = f" · step {self.step}" if self.step else ""
        bar.update(f"{SPIN[self.frame]} Working{step} · {self.doing or 'thinking'} · {secs // 60}:{secs % 60:02d}")

    def say(self, text: str, role: str = "assistant") -> None:
        self._post(self._msg(role, text))

    def _post(self, msg: Msg) -> None:
        from textual.css.query import NoMatches
        try:   # a late event while the app is closing has nowhere to go; dropping it loses nothing (it is in history)
            log = self.screen_stack[0].query_one("#transcript")
        except (NoMatches, IndexError):
            return
        log.mount(msg)
        log.call_after_refresh(log.scroll_end, animate=False)   # after layout: else the new line stays hidden

    def refresh_status(self) -> None:
        from textual.css.query import NoMatches
        try:   # a late event can arrive while the app is starting or closing: then there is nothing to update
            main = self.screen_stack[0]
            main.query_one("#status", Static).update(self._status())
            main.query_one("#access", Static).update(self._access())
        except (NoMatches, IndexError):
            pass

    WORD = {"allow": "yes", "ask": "ask", "deny": "no"}

    def _access(self) -> Text:
        """Effective access, from the core's own policy summary (changes with mode and with Always)."""
        try:
            a = self.backend.access()
        except Exception as exc:
            return Text(f"access unknown: {exc}", style="red")
        r, w = a.get("rules", {}), self.WORD
        t = Text()
        t.append("Access", style="bold")
        t.append(f"  {a.get('mode', '?').upper()}\n", style=MODE_STYLE.get(a.get("mode", ""), ""))
        for label, key in (("read", "read_files"), ("edit", "change_files"), ("commit", "commit")):
            t.append(f" {label} {w.get(r.get(key, ''), '?')} ·", style="dim")
        t.append(" outside folder: no", style="dim")
        if self.busy and a.get("mode") != self.backend.mode:
            t.append("\n (this task only)", style="italic dim")
        return t

    @on(Composer.Submitted)
    def submitted(self, event: Composer.Submitted) -> None:
        if event.text.startswith("/"):
            self.slash(event.text)
            return
        if self.busy:
            self.query_one(Composer).text = event.text   # keep what was typed; nothing is lost
            self.notify("a task is running — your text is kept; send it when it finishes (Ctrl+C stops it)")
            return
        self.say(event.text, "user")
        self.busy, self.started, self.step, self.doing, self.tests = True, time.time(), 0, "", ""
        self.run_backend(event.text)

    @work(thread=True, exclusive=True)
    def run_backend(self, text: str) -> None:
        try:
            self.backend.run(text, lambda env: self.call_from_thread(self.show_event, env))
        except Exception as exc:  # never leave the UI stuck in busy
            self.call_from_thread(self.say, f"error: {type(exc).__name__}: {exc}")
        finally:
            self.call_from_thread(self._finished)

    def _finished(self) -> None:
        self.busy = False
        self.refresh_status()
        self.load_sessions()

    def show_event(self, env: Envelope) -> None:
        from agent.tui import clean_answer, describe
        p, t = env.payload, env.type
        if p.get("tests") == "passed":
            self.tests = f"✓ project tests pass ({p.get('command', '')})"
            self.say(self.tests, "tool")
        elif p.get("tests") == "failed":
            self.tests = f"✗ project tests fail ({p.get('command', '')})"
        if t == "user.message":
            self.say(env.message, "user")
        elif t == "info" and env.message.startswith("step "):
            self.step = int(env.message.split()[1].rstrip(":") or 0) if env.message.split()[1].rstrip(":").isdigit() else self.step
            self.doing = "asking the model"
        elif t == "metrics":
            self.usage = p
        elif t == "info" and (p.get("stage") or env.message.startswith("trimmed")):
            self.say(env.message, "tool")
        elif t == "tool.started":
            self.doing = present(describe(str(p.get("tool", "")), p.get("args") or {}))
            self.say(self.doing, "tool")
        elif t == "assistant.final":
            text = clean_answer(env.message) or ("(the model wrote a tool call as text instead of using it; "
                                                 "nothing was run — try rephrasing or another model)")
            self._post(self._msg("assistant", text, markdown=True))
        elif t == "approval.requested":
            title = sanitize(f"Approve: {env.message.removeprefix('approval needed: ')}?")
            detail = sanitize(str(p.get("preview") or p.get("args") or ""))
            aid = str(p.get("approval_id", ""))
            self.push_screen(ApprovalModal(title, detail, sanitize(str(p.get("reason", "")))),
                             lambda ans, a=aid: self._answer(a, ans))
        elif t == "approval.resolved":
            self.say("approved" if p.get("approved") else "declined", "tool")
        elif t in ("warn", "error"):
            self.say(f"{t}: {env.message}", "warn")
        elif t == "task.state_changed":
            steps = f" · {p['steps']} steps" if p.get("steps") else ""
            tests = f" · {self.tests}" if self.tests else " · project tests not run"
            changed = p.get("changed_files") or []
            files = f" · changed {', '.join(changed)} (Ctrl+D to review)" if changed else ""
            self.say(f"result: {p.get('status', env.message)}{steps}{tests}{files}", "tool")
        self.refresh_status()

    def _answer(self, approval_id: str, answer: str | bool | None) -> None:
        if not isinstance(answer, str):
            answer = "yes" if answer else "no"
        try:
            self.backend.answer(approval_id, answer if answer in ("yes", "no", "always") else "no")
        except Exception as exc:  # stale/mismatched/replayed id: the core refuses it
            self.say(f"approval not accepted: {exc}", "warn")
        self.refresh_status()

    def on_unmount(self) -> None:
        if self.busy:
            self.backend.stop()  # never leave a task (or this process) waiting on an approval nobody can answer

    def action_pick(self, goal: str) -> None:
        self.pick_model(goal)

    @work(thread=True, exclusive=True, group="pick")
    def pick_model(self, goal: str) -> None:
        from .models import GOALS, gather, rank
        if goal not in GOALS:
            self.call_from_thread(self.say, "goals: " + ", ".join(GOALS))
            return
        try:
            infos, ram = gather(self.backend)
        except Exception as exc:
            self.call_from_thread(self.say, f"could not list models: {exc}", "warn")
            return
        ranked = rank(infos, goal, ram)
        if not ranked:
            self.call_from_thread(self.say, "no models installed — try: ollama pull qwen2.5-coder:1.5b", "warn")
            return
        labels = [f"{n}  —  {why}" for n, why in ranked]
        self.call_from_thread(self.push_screen, Picker(f"Models for '{goal}' (best first)", labels),
                              lambda l: l and self._set_model(l.split("  —  ")[0]))

    def action_review(self) -> None:
        from .review import ReviewScreen
        if self.busy:
            self.notify("wait for the task to finish (or stop it) before reviewing")
            return
        try:
            files = self.backend.review()
        except Exception as exc:
            self.say(f"review unavailable: {exc}", "warn")
            return
        self.push_screen(ReviewScreen(files, getattr(self, "tests", "")), lambda r: r == "undo" and self.ask_undo())

    def worktree(self, action: str) -> None:
        if action not in ("status", "merge", "discard"):
            self.say("usage: /worktree [status | merge | discard]")
        elif self.busy:
            self.notify("a task is running; stop it first (Ctrl+C)")
        elif action == "status":
            self._worktree("status")
        elif action == "discard":   # merge and discard always ask; the core writes the audit entry
            from .review import ConfirmScreen
            self.push_screen(ConfirmScreen("Delete this task's own copy? Its changes are lost.", "Yes, discard"),
                             lambda ok: ok and self._worktree("discard"))
        else:   # the whole diff is on screen when the user says yes, and only that diff can be merged
            from .review import ReviewScreen
            try:
                st = self.backend.worktree("status")
            except Exception as exc:
                self.say(f"worktree merge not done: {exc}", "warn")
                return
            note = "Look closely, other tools act on these: " + ", ".join(st["flagged"]) if st["flagged"] else ""
            files = [{"path": ", ".join(st["files"]), "diff": st["diff"]}] if st["files"] else []
            self.push_screen(ReviewScreen(files, note, merge_into=st["repo"]),
                             lambda r: r == "merge" and self._worktree("merge", st["review"]))

    def _worktree(self, action: str, review: str = "") -> None:
        try:
            r = self.backend.worktree(action, review)
        except Exception as exc:
            self.say(f"worktree {action} not done: {exc}", "warn")
            return
        if action == "status":
            self.say(f"from commit {r['commit'][:7]} · {len(r['files'])} changed: {', '.join(r['files']) or 'nothing'}"
                     + "\n/worktree merge to review it and bring it into your folder · /worktree discard to delete it", "tool")
        else:
            self.say(f"merged {', '.join(r)}" if action == "merge" else "the task's copy was deleted", "tool")

    def ask_delete(self) -> None:
        from .review import ConfirmScreen
        if self.busy:
            self.notify("stop the task before deleting it (Ctrl+C)")
            return
        self.push_screen(ConfirmScreen("Delete the open chat or task and its transcript from history? This cannot be "
                                       "undone. Your files are not touched, and the audit log keeps its record.",
                                       yes="Yes, delete"), lambda ok: ok and self._delete())

    def _delete(self) -> None:
        try:
            self.backend.delete()
        except Exception as exc:   # nothing open, still running, has a worktree
            self.say(f"delete not done: {exc}", "warn")
            return
        self.query_one("#transcript").remove_children()
        self.say("deleted from history", "tool")
        self.load_sessions()

    def ask_undo(self) -> None:
        from .review import ConfirmScreen
        if self.busy:
            self.notify("stop the task before undoing (Ctrl+C)")
            return
        self.push_screen(ConfirmScreen("Undo every change the last task made? Files you edited since are kept."),
                         lambda ok: ok and self._undo())

    def _undo(self) -> None:
        try:
            restored = self.backend.undo()
        except Exception as exc:   # e.g. still running, or only backups left after a restart
            self.say(f"undo not done: {exc}", "warn")
            return
        self.say(f"undid changes to {len(restored)} file(s): {', '.join(restored) or 'none'}", "tool")
        self.refresh_status()

    def action_settings(self) -> None:
        from .settings_screen import SettingsScreen
        themes = [t for t in THEMES if t in self.available_themes]
        self.push_screen(SettingsScreen(self.backend, self.theme, themes, self.prefs.pet), self._apply_settings)

    def _apply_settings(self, v: dict | None) -> None:
        if not v:
            return
        b = self.backend
        b.mode, b.model = v["mode"], v["model"]
        for k in ("num_ctx", "max_steps"):
            if hasattr(b, k):
                setattr(b, k, v[k])
        self.theme, self.prefs.theme, self.prefs.pet = v["theme"], v["theme"], v["pet"]
        self._save_prefs()
        self.refresh_status()
        self.notify("settings saved (autonomy and model apply to the next task)")

    def _save_prefs(self) -> None:
        if self.persist:
            from . import prefs
            prefs.save(self.prefs)

    def action_next_theme(self) -> None:
        names = [n for n in THEMES if n in self.available_themes]
        self.theme = names[(names.index(self.theme) + 1) % len(names)] if self.theme in names else names[0]
        self.notify(f"theme: {self.theme}")

    def action_interrupt(self) -> None:
        if self.busy:
            self.backend.stop()
            self.say("stopping…", "tool")
        else:
            self.notify("nothing is running (Ctrl+Q quits)")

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
            self._sync_tabs()
            self.say("chat mode: answers only, no file edits or commands" if b.chat else "task mode")
        elif name == "/new":
            b.new()
            self.usage = {}
            self.screen_stack[0].query_one("#transcript").remove_children()
            self.say("new session", "tool")
        elif name == "/status":
            self.say(f"last result: {b.last_status}")
        elif name == "/clear":
            self.query_one("#transcript").remove_children()
        elif name == "/verbose":
            self.screen.toggle_class("quiet")
            self.say("tool lines " + ("hidden" if self.screen.has_class("quiet") else "shown"))
        elif name == "/review":
            self.action_review()
        elif name == "/undo":
            self.ask_undo()
        elif name == "/pick":
            self.pick_model(arg or "balanced")
        elif name == "/theme":
            if arg and arg not in self.available_themes:
                self.say("themes: " + ", ".join(sorted(self.available_themes)))
            elif arg:
                self.theme = arg
            self.say(f"theme: {self.theme}")
        elif name == "/rename" and not arg:
            self.say("usage: /rename <title>")
        elif name in ("/rename", "/archive"):
            try:
                b.rename(arg) if name == "/rename" else b.archive()
                self.say(f"renamed to {arg}" if name == "/rename" else "archived (/archived lists, /restore brings back)", "tool")
                self.load_sessions()
            except Exception as exc:
                self.say(f"{name[1:]} not done: {exc}", "warn")
        elif name == "/archived":
            items = b.archived()
            self.say("\n".join(f"{i['id']}  {i['kind']:4}  {i['title'][:60]}" for i in items) or "nothing archived")
        elif name == "/restore" and not arg:
            self.say("usage: /restore <id> (see /archived)")
        elif name == "/restore":
            try:
                item = b.restore(arg)
                self.say(f"restored {item['kind']}: {item['title'][:60]}", "tool")
                self.load_sessions()
            except Exception as exc:
                self.say(f"restore not done: {exc}", "warn")
        elif name == "/delete":
            self.ask_delete()
        elif name == "/isolate":
            if arg in ("on", "off"):
                b.isolated = arg == "on"
            self.say("isolated tasks: " + ("on (your folder changes only when you merge)" if b.isolated else "off"))
        elif name == "/workflow":
            from agent import workflows
            if arg == "off":
                b.workflow = ""
            elif arg:
                try:
                    workflows.get(arg, b.mode)
                    b.workflow = arg
                except ValueError as exc:
                    self.say(str(exc), "warn")
            if not arg:
                self.say("\n".join(f"{'* ' if w == b.workflow else '  '}{w}: {d['name']} (methodology "
                                   f"{d['methodology']}) · stages: {' → '.join(s['id'] for s in d['stages'])} · "
                                   f"use for {d['use_when']}" for w, d in workflows.BUILTIN.items())
                         + "\n/workflow <id> to choose · /workflow off for the default flow")
            self.say(f"workflow: {b.workflow or 'default (one agent loop with a test check)'}")
        elif name == "/worktree":
            self.worktree(arg or "status")
        elif name == "/diag":
            try:
                d = b.diagnostics()
                mark = {"ok": "✓", "warn": "!", "error": "✗"}
                self.say("\n".join(f"{mark.get(c['status'], '?')} {c['name']}: {c['detail']}" for c in d["checks"])
                         + "\n" + " · ".join(f"{k} {v}" for k, v in d.get("system", {}).items()))
            except Exception as exc:
                self.say(f"diagnostics unavailable: {exc}", "warn")
        elif name == "/registry":
            try:
                self.say("\n".join(f"{e['name']} ({e['kind']}): "
                                   + (", ".join(f"{r['access']}/{r['verification']}" for r in e.get("routes", ())) or "no route")
                                   + (f" · {e['notes']}" if e.get("notes") else "") for e in b.registry()) or "(empty registry)")
            except Exception as exc:
                self.say(f"registry unavailable: {exc}", "warn")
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
            self.notify(f"model: {m}")

    def action_sessions(self) -> None:
        self.load_sessions()
        labels = [f"{self.ICON.get(i['status'], '·')} {i['title'][:60]}  #{n}" for n, i in enumerate(self.session_items)]
        self.push_screen(Picker("Switch session", labels or ["(no sessions yet)"]), self._picked_session)

    def _picked_session(self, label: str | None) -> None:
        if label and "#" in label:
            self.open_session(self.session_items[int(label.rsplit("#", 1)[1])])

    def action_approval(self) -> None:
        self.push_screen(ApprovalModal(), lambda ok: self.notify("Approved (demo)" if ok else "Declined (demo)"))


def main(args=None) -> int:
    """`omni-agent tui --textual`: real core; with --fake, the preview backend."""
    if args is None or getattr(args, "fake", False):
        OmniApp().run()
        return 0
    from pathlib import Path

    from agent.llm import resolve_model
    from .service import CoreBackend
    mode = "readonly" if args.readonly else ("auto" if args.yes else "ask")
    model = args.model if args.provider != "ollama" else resolve_model(args.model)
    backend = CoreBackend(model, str(Path(args.workspace).resolve()), mode, args.provider, args.base_url or "",
                          args.num_ctx, args.max_steps)
    backend.isolated = True   # this app can review and merge; /isolate off works in the folder itself (D-056)
    OmniApp(backend, demo=False, persist=True).run()
    return 0


if __name__ == "__main__":
    main()
