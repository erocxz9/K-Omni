"""Read-only review of what a task changed (Ctrl+D), with undo behind a confirmation. All data comes from the core
(SessionManager.review / undo); this screen changes nothing by itself."""
from __future__ import annotations

from rich.syntax import Syntax
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "dismiss(False)", "Cancel")]

    def __init__(self, question: str, yes: str = "Yes, undo") -> None:
        super().__init__()
        self.question, self.yes = question, yes

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(self.question, id="dialog-title", markup=False)   # wraps; a Label would cut it off
            with Horizontal(id="buttons"):
                yield Button(self.yes, id="yes", variant="error")
                yield Button("Cancel", id="no")

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class ReviewScreen(ModalScreen[str | None]):
    """Returns "undo" when the user asks to undo (the caller still confirms), "merge" when they accept the diff of an
    isolated task (`merge_into` is their folder), else None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "Close"), Binding("u", "undo", "Undo all")]

    def __init__(self, files: list[dict[str, str]], tests: str = "", merge_into: str = "") -> None:
        super().__init__()
        self.files, self.tests, self.merge_into = files, tests, merge_into

    def action_undo(self) -> None:
        if not self.merge_into:   # nothing of an isolated task is in the user's folder yet
            self.dismiss("undo")

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="review"):
            n = len(self.files)
            yield Label(f"Review: {n} file{'s' if n != 1 else ''} changed (read-only)", id="dialog-title")
            if self.tests:
                yield Static(self.tests, classes="planned")
            with VerticalScroll(id="reviewbox"):
                if not self.files:
                    yield Static("This task changed no files.")
                for f in self.files:
                    yield Label(f["path"], classes="head", markup=False)
                    yield Static(Syntax(f["diff"], "diff", word_wrap=True) if f["diff"].startswith("---")
                                 else f["diff"], classes="diffview")
            with Horizontal(id="buttons"):
                yield Button("Close (Esc)", id="close")
                if self.files and self.merge_into:
                    yield Button(f"Merge into {self.merge_into}", id="merge", variant="error")
                elif self.files:
                    yield Button("Undo all (u)…", id="undo", variant="error")

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id if event.button.id in ("undo", "merge") else None)
