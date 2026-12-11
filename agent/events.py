"""Event stream so any interface (CLI, TUI, desktop, API) can show progress.

`Event` is what the core emits. `Envelope` is the versioned client contract over a session's stored events (Project
Bible §7.2, R1): (session_id, seq) is a stable id, and `Adapter` drops anything at or below the last sequence it
delivered, so a reconnect/replay never shows (or acts on) an event twice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Event:
    kind: str  # info | warn | error | assistant | tool_call | tool_result | approval | final
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)


EventSink = Callable[[Event], None]


def null_sink(_event: Event) -> None:
    return None


VERSION = 1
TYPES = {
    "tool_call": "tool.started", "tool_result": "tool.completed", "approval": "approval.requested",
    "approval_result": "approval.resolved", "assistant": "assistant.message", "final": "assistant.final",
    "end": "task.state_changed", "info": "info", "warn": "warn", "error": "error", "metrics": "metrics",
    "op_started": "op.started", "op_finished": "op.finished",
}
# Strip terminal control sequences (ESC/CSI/OSC and other C0/C1 controls except tab/newline) from untrusted text.
_CONTROL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b.|[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def sanitize(text: str) -> str:
    return _CONTROL.sub("", text)


@dataclass(frozen=True)
class Envelope:
    event_id: str
    session_id: str
    sequence: int
    type: str
    timestamp: float
    message: str
    payload: dict[str, Any] = field(default_factory=dict)
    version: int = VERSION

    def to_dict(self) -> dict[str, Any]:
        """The wire form (Bible §7.2). A session is one task run, so task_id == session_id."""
        from datetime import datetime, timezone
        return {"event_id": self.event_id, "task_id": self.session_id, "session_id": self.session_id,
                "sequence": self.sequence, "type": self.type, "schema_version": self.version,
                "timestamp": datetime.fromtimestamp(self.timestamp, timezone.utc).isoformat(),
                "message": self.message, "payload": self.payload}


@dataclass
class Adapter:
    session_id: str
    last: int = -1

    def feed(self, events: list[dict[str, Any]]) -> list[Envelope]:
        out = []
        for e in events:
            seq = int(e["seq"])
            if seq <= self.last:
                continue  # duplicate from a replay
            self.last = seq
            out.append(Envelope(f"{self.session_id}:{seq}", self.session_id, seq, TYPES.get(e["kind"], "unknown"),
                                float(e.get("time", 0.0)), sanitize(str(e.get("message", ""))),
                                dict(e.get("data") or {})))
        return out


KINDS = {v: k for k, v in TYPES.items()}


def to_event(env: Envelope) -> Event:
    """Back to the core's Event shape, for front ends that already print core events (CLI, classic TUI)."""
    return Event(KINDS.get(env.type, env.type), env.message, dict(env.payload))
