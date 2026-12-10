"""Typed event envelope over the core's session events (client side; the core is unchanged).

Core events carry `seq` = position in the session's list, so (session_id, seq) is a stable id. The adapter drops
anything at or below the last sequence it delivered, so a reconnect/replay never shows (or acts on) an event twice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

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


def to_event(env: Envelope):
    """Back to the core's Event shape, for front ends that already print core events (CLI, classic TUI)."""
    from agent.events import Event
    return Event(KINDS.get(env.type, env.type), env.message, dict(env.payload))
