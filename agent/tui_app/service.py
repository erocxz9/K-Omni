"""Backend seam for the Textual app. Phase 2 ships only FakeBackend; Phase 3 adds one backed by SessionManager.

The app talks to a backend through these methods only, so policy and execution never live in widgets.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import fake

MODES = ("ask", "auto", "readonly")  # same names as agent/tui.py


@dataclass
class FakeBackend:
    """Deterministic stand-in for tests and the preview. Runs nothing."""
    model: str = fake.MODELS[0]
    mode: str = "ask"
    chat: bool = False
    workspace: str = "~/project"
    last_status: str = "none yet"
    models: list[str] = field(default_factory=lambda: list(fake.MODELS))

    def submit(self, text: str) -> list[tuple[str, str]]:
        """Return the transcript lines a real run would produce. Fake: one fixed reply."""
        self.last_status = "done (fake)"
        kind = "chat" if self.chat else "task"
        return [("assistant", f"(preview, fake {kind} backend: no model was called)")]

    def status_line(self) -> str:
        return f"{self.model} · {self.mode.upper()} · {'chat' if self.chat else 'task'} · {self.workspace}"
