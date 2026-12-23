"""Text, diffs and the transcript of a task or chat. Everything shown here may come from a model or a project file, so it
is always plain text: no widget in this file interprets markup."""
from __future__ import annotations

import json
import math
import sys
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QKeyEvent, QPalette, QSyntaxHighlighter, QTextCharFormat, QTextOption
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QTextEdit,
                               QVBoxLayout, QWidget)

from agent.tools import visible

ACTIVE = ("queued", "running", "waiting")
STATUS = {"queued": "Waiting to start", "running": "Working", "waiting": "Needs your approval", "done": "Finished",
          "needs_review": "Finished, needs review", "error": "Failed", "stopped": "Stopped", "interrupted": "Interrupted",
          "max_steps": "Stopped at the step limit", "time_limit": "Stopped at the time limit"}
MARK = {"queued": "…", "running": "▶", "waiting": "❗", "done": "✓", "needs_review": "✓", "error": "✕"}


def dark(widget: QWidget) -> bool:
    return widget.palette().color(QPalette.ColorRole.Base).lightness() < 128


def tint(widget: QWidget, kind: str) -> QColor:
    """Text colours that keep a contrast of at least 4.5:1 on a light and on a dark background."""
    light, dim = {"ok": ("#1a6b2f", "#7ee08f"), "bad": ("#a31621", "#ff9a94"), "warn": ("#7a4b00", "#f0c062"),
                  "note": ("#1f4e9c", "#9cc2ff")}[kind]
    return QColor(dim if dark(widget) else light)


def mono() -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    if sys.platform == "win32":   # Windows names Courier New there
        font.setFamilies(["Cascadia Mono", "Consolas", font.family()])
    return font


def label(text: str = "", kind: str = "", bold: bool = False) -> QLabel:
    out = QLabel()
    out.setTextFormat(Qt.TextFormat.PlainText)
    out.setText(text)
    out.setWordWrap(True)
    out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if kind:
        p = out.palette()
        p.setColor(QPalette.ColorRole.WindowText, tint(out, kind))
        out.setPalette(p)
    if bold:
        f = out.font()
        f.setBold(True)
        out.setFont(f)
    return out


def heading(text: str) -> QLabel:
    out = label(text, bold=True)
    f = out.font()
    f.setPointSizeF(f.pointSizeF() * 1.4)
    out.setFont(f)
    return out


class Text(QTextEdit):
    """Read-only text as tall as its content; long words wrap, and it can be selected and copied with mouse or keyboard."""

    def __init__(self, text: str, name: str, fixed: bool = False) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setAccessibleName(name)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if fixed:
            self.setFont(mono())
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.setPlainText(text)

    def _fit(self) -> None:
        self.setFixedHeight(max(24, math.ceil(self.document().size().height()) + 2))

    def wheelEvent(self, event) -> None:   # the transcript scrolls, not the message
        event.ignore()


class _DiffColours(QSyntaxHighlighter):
    def __init__(self, view: QPlainTextEdit) -> None:
        super().__init__(view.document())
        self.view = view

    def highlightBlock(self, text: str) -> None:
        kind = "" if text.startswith(("+++", "---")) else {"+": "ok", "-": "bad", "@": "note"}.get(text[:1], "")
        if kind:
            fmt = QTextCharFormat()
            fmt.setForeground(tint(self.view, kind))
            self.setFormat(0, len(text), fmt)


class Diff(QPlainTextEdit):
    """A diff in full: it scrolls, and is never shortened. `plain`: the text is a new file, where a line that starts with a
    minus sign is not a deletion."""

    def __init__(self, text: str = "", name: str = "Changes", plain: bool = False) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setAccessibleName(name)
        self.setTabChangesFocus(True)
        self.setFont(mono())
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._colours = None if plain else _DiffColours(self)
        self.setPlainText(text)

    def fit(self, most: int = 420) -> "Diff":
        self.setFixedHeight(min(most, (self.blockCount() + 2) * self.fontMetrics().lineSpacing() + 12))
        return self


class Section(QWidget):
    """A line that opens to show details; the details are made on first use."""

    def __init__(self, title: str, make=None) -> None:
        super().__init__()
        self._make, self._body = make, None
        self.button = QPushButton()
        self.button.setCheckable(True)
        self.button.setFlat(True)
        self.button.setAutoDefault(False)
        self.button.setStyleSheet("text-align: left; border: none; padding: 4px; background: transparent")
        self.button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.button.toggled.connect(self._toggle)
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(2)
        self._box.addWidget(self.button)
        self.retitle(title)

    def retitle(self, title: str) -> None:
        self._title = " ".join(title.split())[:300]
        self.button.setText(("▾ " if self.button.isChecked() else "▸ ") + self._title.replace("&", "&&"))
        self.button.setAccessibleName(f"{self._title}, details {'shown' if self.button.isChecked() else 'hidden'}")

    def content(self, make) -> None:
        self._make = make

    def _toggle(self, opened: bool) -> None:
        self.retitle(self._title)
        if opened and self._body is None and self._make:
            self._body = self._make()
            self._box.addWidget(self._body)
        if self._body is not None:
            self._body.setVisible(opened)


def short_args(args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    key = next((args[k] for k in ("path", "command", "pattern", "message") if args.get(k) is not None), None)
    return visible(key if isinstance(key, str) else json.dumps(args, default=str))


class Card(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.box = QVBoxLayout(self)


class ApprovalCard(Card):
    """One request to change something. No button is ever preselected, so Enter alone approves nothing."""
    answered = Signal(str, str)   # answer, approval id

    def __init__(self, event: dict[str, Any], pending: bool) -> None:
        super().__init__()
        data = event["data"]
        self.approval_id = str(data.get("approval_id", ""))
        what = f"{visible(str(data.get('tool', '')))} {short_args(data.get('args'))}"
        self.setAccessibleName(f"Approval request: {what}")
        self.title = label("", bold=True)
        self.box.addWidget(self.title)
        self._what = what
        if data.get("preview"):
            preview = str(data["preview"])
            self.box.addWidget(Diff(preview, "What will change", plain=not preview.startswith("--- ")).fit())
        self.buttons = QWidget()
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        for text, answer in (("&Approve", "yes"), ("Approve a&ll for this task", "always"), ("&Deny", "no")):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, a=answer: self._answer(a))
            row.addWidget(b)
        row.addStretch()
        self.box.addWidget(self.buttons)
        self.set_pending(pending)

    def set_pending(self, pending: bool) -> None:
        self.title.setText(("Approve: " if pending else "Requested: ") + self._what)
        self.buttons.setVisible(pending)
        self.buttons.setEnabled(pending)

    def _answer(self, answer: str) -> None:
        self.buttons.setEnabled(False)   # until the core has decided: a second click must not answer again
        self.answered.emit(answer, self.approval_id)


ACTION = {"allow": "allowed", "ask": "asks you first", "deny": "blocked"}
MODES = {"ask": "Ask first", "auto": "Automatic", "readonly": "Read-only"}


def access_text(a: dict[str, Any] | None) -> str:
    """What the task can access, as recorded when it started (OMNI-CHAT-005)."""
    if not a:
        return "Not recorded for this task (it was started before this OMNI session)."
    rows = (("Read files in the project folder", "read_files"), ("Change files", "change_files"),
            ("Run the project's tests", "test_commands"), ("Read-only git commands", "readonly_git"),
            ("Other commands", "other_commands"), ("Git commit", "commit"), ("Anything outside the project folder", "outside_folder"))
    where = "online: sends the task and files off this PC" if a["remote"] else "on this PC"
    return "\n".join([
        f"Works in: {a['workspace']}",
        f"Model: {a['provider']} · {a['model'] or 'default'} ({where}){' · ' + a['endpoint'] if a['endpoint'] else ''}",
        f"Approvals: {MODES.get(a['mode'], a['mode'])} · up to {a['max_steps']} steps" + (f", {a['max_minutes']} min" if a["max_minutes"] else ""),
        f"Tools: read {', '.join(a['tools']['read'])}; change {', '.join(a['tools']['write'])}; run {', '.join(a['tools']['command']) or 'nothing'}",
        *(f"{text}: {ACTION.get(a['rules'][key], a['rules'][key])}" for text, key in rows),
        f"Always blocked: {', '.join(a['always_denied']['programs'])}; git {', '.join(a['always_denied']['git'])}",
        "These are the settings this task started with; changing Settings now does not change them."])


class Thread(QScrollArea):
    """A scrolling column of messages that stays at the end unless the user scrolled up."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._at_end = True
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(lambda v: setattr(self, "_at_end", v >= bar.maximum() - 40))
        bar.rangeChanged.connect(lambda _, top: self._at_end and bar.setValue(top))
        self.clear()

    def clear(self) -> None:
        body = QWidget()
        self._column = QVBoxLayout(body)
        self._column.setSpacing(8)
        self._column.addStretch()
        self.setWidget(body)   # deletes the old column, and moves the scroll bar
        self._at_end = True

    def add(self, widget: QWidget) -> QWidget:
        self._column.insertWidget(self._column.count() - 1, widget)
        return widget

    def say(self, who: str, text: str) -> None:
        card = Card()
        card.box.addWidget(label(who, bold=True))
        card.box.addWidget(Text(visible(text), f"{who} says"))
        self.add(card)


class Transcript(Thread):
    """One task: its request, each step, the approvals, and what can be done at the end."""
    answered = Signal(str, str)
    action = Signal(str)   # review | changes | undo | rerun | ask

    def __init__(self) -> None:
        super().__init__("Task transcript")

    def show_task(self, session: dict[str, Any], events: list[dict[str, Any]]) -> None:
        self.clear()
        self._tool: Section | None = None
        self._tool_title = ""
        self._approval: ApprovalCard | None = None
        self._end: QHBoxLayout | None = None
        self.say("You", session["task"])
        self.access = self.add(Section("What this task can access"))
        self.set_access(session)
        for e in events:
            self.add_event(e)
        if session["status"] != "waiting" and self._approval:
            self._approval.set_pending(False)
        self.set_actions(session)

    def set_access(self, session: dict[str, Any]) -> None:
        access = session.get("access")
        self.access.content(lambda: Text(access_text(access), "What this task can access"))

    def add_event(self, e: dict[str, Any]) -> None:
        kind, text, data = e["kind"], visible(e["message"]), e["data"]
        if kind == "tool_call":
            self._tool_title = f"{visible(str(data.get('tool', '')))}  {short_args(data.get('args'))}"
            self._tool = self.add(Section(f"… {self._tool_title}"))
        elif kind == "tool_result" and self._tool:
            self._tool.retitle(("✕ failed: " if data.get("ok") is False else "✓ ") + self._tool_title)
            self._tool.content(lambda: Text(text, "Result", fixed=True))
            self._tool = None
        elif kind == "assistant":
            self.say("OMNI", e["message"])
        elif kind == "final":
            self.say("OMNI, at the end", e["message"])
        elif kind in ("warn", "error"):
            self.add(label(("Note: " if kind == "warn" else "Error: ") + text, "warn" if kind == "warn" else "bad"))
        elif kind == "approval":
            self._approval = self.add(ApprovalCard(e, True))
            self._approval.answered.connect(self.answered)
        elif kind == "approval_result":
            if self._approval:
                self._approval.set_pending(False)
            ok = bool(data.get("approved"))
            self.add(label(("✓ Approved" if ok else "✕ Denied") + (" (all further changes of this task too)" if text == "always" else ""),
                           "ok" if ok else "bad"))
        elif kind == "end":
            if self._approval:
                self._approval.set_pending(False)
            self._add_end(text, data)
        elif kind == "info" and text.startswith(("undid", "this task works in its own copy", "waiting for", "merged", "discarded")):
            self.add(label(text, "note"))

    def _add_end(self, text: str, data: dict[str, Any]) -> None:
        card, status = Card(), str(data.get("status"))
        files = data.get("changed_files") or []
        card.box.addWidget(label(STATUS.get(status, status) + (f" · {data['steps']} steps" if data.get("steps") is not None else ""),
                                 "ok" if status == "done" else "warn", bold=True))
        if files:
            card.box.addWidget(label("Changed: " + visible(", ".join(files))))
        if status != "done" and text:
            card.box.addWidget(Text(text, "Reason"))
        self._end = QHBoxLayout()
        card.box.addLayout(self._end)
        self.add(card)

    def set_actions(self, session: dict[str, Any]) -> None:
        """The buttons under a finished task, from what the core says is still possible."""
        if self._end is None:
            return
        while self._end.count():
            item = self._end.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for name, text in actions_of(session):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, n=name: self.action.emit(n))
            self._end.addWidget(b)
        self._end.addStretch()


def actions_of(s: dict[str, Any]) -> list[tuple[str, str]]:
    if s["status"] in ACTIVE:
        return []
    out = []
    changed = bool((s.get("result") or {}).get("changed_files"))
    if s.get("kept_copy"):
        out.append(("review", "Review and merge…"))
    elif changed and not s.get("folder_gone"):
        out.append(("changes", "View changes"))
    if s.get("can_undo"):
        out.append(("undo", "Undo changes"))
    if s["status"] == "interrupted":
        out.append(("rerun", "Run again"))
    return [*out, ("ask", "Ask about this task")]


class Composer(QPlainTextEdit):
    """Enter sends, Shift+Enter starts a new line."""
    submitted = Signal()

    def __init__(self, name: str, placeholder: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setPlaceholderText(placeholder)
        self.setTabChangesFocus(True)
        self.setFixedHeight(4 * self.fontMetrics().lineSpacing() + 12)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            if not event.isAutoRepeat():
                self.submitted.emit()
            return
        super().keyPressEvent(event)
