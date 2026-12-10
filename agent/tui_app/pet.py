"""Omni the companion pet: greets on first run, checks setup, and reacts to task state in the sidebar.

Checks only read (is Ollama reachable, which models exist, is the folder usable); it never installs anything.
"""
from __future__ import annotations

import time

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static

FACES = {"idle": ("(=^･ω･^=)", "(=^-ω-^=)"), "working": ("(=^･ω･^)ﾉ", "ヽ(^･ω･^=)"),
         "done": ("(=^▽^=)✧", "(=^▽^=)☆"), "error": ("(=;ω;=)", "(=;ω;=)"), "waiting": ("(=^･ω･^=)?", "(=^･ω･^=)?")}
MOOD = {"done": "done", "needs_review": "error", "error": "error", "stopped": "error", "max_steps": "error"}


def greeting(hour: int | None = None) -> str:
    h = time.localtime().tm_hour if hour is None else hour
    if 5 <= h < 12:
        return "Good morning"
    if 12 <= h < 17:
        return "Good afternoon"
    if 17 <= h < 22:
        return "Good evening"
    return "Hello, night owl"


def face(state: str, frame: int) -> str:
    return FACES.get(state, FACES["idle"])[frame % 2]


def mood_for(status: str, busy: bool) -> str:
    return "working" if busy else MOOD.get(status.split(" ")[0], "idle")


def setup_checks(backend) -> list[tuple[bool, str]]:
    """(ok, text) rows. Reads only."""
    from pathlib import Path
    rows: list[tuple[bool, str]] = []
    models = []
    try:
        from agent.providers import list_provider_models
        models = list_provider_models(getattr(backend, "provider", "ollama"), getattr(backend, "base_url", ""))
        rows.append((True, f"model server reachable ({len(models)} models)"))
    except Exception as exc:
        rows.append((False, f"model server not reachable: {str(exc)[:80]} — start it with: ollama serve"))
    if models:
        ok = backend.model in models or f"{backend.model}:latest" in models
        rows.append((ok, f"model {backend.model} installed" if ok else
                     f"model {backend.model} missing — install with: ollama pull {backend.model}"))
    folder = Path(str(backend.workspace)).expanduser()
    rows.append((folder.is_dir(), f"project folder {folder}" + ("" if folder.is_dir() else " does not exist")))
    return rows


class PetWelcome(ModalScreen[None]):
    BINDINGS = [Binding("escape", "dismiss(None)", "Close"), Binding("enter", "dismiss(None)", "Let's go")]

    def __init__(self, backend, check: bool = True) -> None:
        super().__init__()
        self.backend, self.check, self.frame = backend, check, 0

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="pet"):
            yield Static(face("idle", 0), id="pet-face")
            yield Label(f"{greeting()}! I'm Omni, your coding buddy.", id="dialog-title")
            yield Static("Let me check your setup…", id="pet-checks")
            yield Static("Tips: ⚙ Code runs tasks in your folder · 💬 Chat only talks · F3 settings · "
                         "Ctrl+S sessions · F6 themes", classes="planned")
            with Horizontal(id="buttons"):
                yield Button("Let's go!", id="go", variant="success")

    def on_mount(self) -> None:
        self.set_interval(0.6, self._blink)
        if self.check:
            self.run_checks()
        else:
            self.query_one("#pet-checks", Static).update("")

    def _blink(self) -> None:
        self.frame += 1
        self.query_one("#pet-face", Static).update(face("idle", self.frame))

    @work(thread=True)
    def run_checks(self) -> None:
        rows = setup_checks(self.backend)
        text = "\n".join(("✓ " if ok else "✗ ") + t for ok, t in rows)
        happy = all(ok for ok, _ in rows)
        self.app.call_from_thread(self._show, text + ("\n\nAll set — let's build something!" if happy else
                                                      "\n\nFix the ✗ items, then press F1 to check again."))

    def _show(self, text: str) -> None:
        self.query_one("#pet-checks", Static).update(text)

    @on(Button.Pressed, "#go")
    def go(self) -> None:
        self.dismiss(None)
