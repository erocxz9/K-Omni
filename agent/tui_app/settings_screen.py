"""Settings (F3). Autonomy text is computed from the core policy (agent/access.py), never hand-written."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, RadioButton, RadioSet, Select, Static, Switch

from .service import MODES

MODE_NAME = {"ask": "Ask — you approve changes", "auto": "Auto — runs allowed actions itself",
             "readonly": "Read-only — reads and answers only"}
WORDS = {"allow": "yes", "ask": "asks you", "deny": "never"}


def autonomy_text(mode: str) -> str:
    from agent.access import rules
    r = rules(mode)
    return (f"read files: {WORDS[r['read_files']]} · change files: {WORDS[r['change_files']]} · "
            f"git commit: {WORDS[r['commit']]} · outside the folder: never")


class SettingsScreen(ModalScreen[dict | None]):
    BINDINGS = [Binding("escape", "dismiss(None)", "Cancel")]

    def __init__(self, backend, theme: str, themes: list[str], pet: bool) -> None:
        super().__init__()
        self.b, self.theme_name, self.themes, self.pet = backend, theme, themes, pet

    def compose(self) -> ComposeResult:
        b = self.b
        with Vertical(id="dialog", classes="settings"):
            yield Label("Settings", id="dialog-title")
            with VerticalScroll():
                yield Label("Autonomy", classes="head")
                with RadioSet(id="mode"):
                    for m in MODES:
                        yield RadioButton(MODE_NAME[m], value=m == b.mode, id=f"mode-{m}")
                yield Static(autonomy_text(b.mode), id="mode-rules")
                yield Label("Model", classes="head")
                models = list(dict.fromkeys([b.model, *b.models]))
                yield Select([(m, m) for m in models], value=b.model, allow_blank=False, id="model")
                with Horizontal(classes="row"):
                    yield Label("Context tokens ")
                    yield Input(str(getattr(b, "num_ctx", 8192)), id="num_ctx", type="integer")
                    yield Label(" Max steps ")
                    yield Input(str(getattr(b, "max_steps", 25)), id="max_steps", type="integer")
                yield Label("Look", classes="head")
                yield Select([(t, t) for t in self.themes], value=self.theme_name, allow_blank=False, id="theme")
                with Horizontal(classes="row"):
                    yield Label("Companion pet ")
                    yield Switch(self.pet, id="pet")
                yield Label("Planned (not built yet)", classes="head")
                yield Static("Model fusion/layering (v0.8) and learning from feedback — RLHF, RLAIF, DPO (v0.9) "
                             "need backend work first; see docs/LLM_FUSION.md and docs/LEARNING_METHODOLOGIES.md.",
                             classes="planned")
            with Horizontal(id="buttons"):
                yield Button("Save", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    @on(RadioSet.Changed, "#mode")
    def mode_changed(self, event: RadioSet.Changed) -> None:
        self.query_one("#mode-rules", Static).update(autonomy_text(event.pressed.id.removeprefix("mode-")))

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        pressed = self.query_one("#mode", RadioSet).pressed_button
        def num(i: str, lo: int, hi: int, default: int) -> int:
            try:
                return max(lo, min(hi, int(self.query_one(f"#{i}", Input).value)))
            except ValueError:
                return default
        self.dismiss({"mode": pressed.id.removeprefix("mode-") if pressed else self.b.mode,
                      "model": self.query_one("#model", Select).value,
                      "num_ctx": num("num_ctx", 1024, 131072, getattr(self.b, "num_ctx", 8192)),
                      "max_steps": num("max_steps", 1, 200, getattr(self.b, "max_steps", 25)),
                      "theme": self.query_one("#theme", Select).value,
                      "pet": self.query_one("#pet", Switch).value})
