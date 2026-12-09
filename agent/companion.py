"""Companion event contract (OMNI-DIR-01).

The companion is an optional, read-only view of task progress. It receives small events derived from task status
(through `agent.store.LIFECYCLE`) and keeps its own state. It never gets tools, keys, file contents or the session
manager; this module imports only the standard library and the lifecycle table. Turning it off changes nothing else.
Not yet wired into the service or UI.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any

from agent.store import LIFECYCLE

MAX_TEXT = 140
# lifecycle -> companion event kind
_KIND = {"queued": "task_queued", "running": "task_started", "awaiting_approval": "approval_needed",
         "completed": "task_completed", "cancelled": "task_cancelled", "blocked": "task_failed"}
EVENT_KINDS = frozenset(_KIND.values())
_ACTIVITY = {"task_queued": "waiting", "task_started": "working", "approval_needed": "needs_you",
             "task_completed": "celebrating", "task_cancelled": "idle", "task_failed": "concerned"}


@dataclass(frozen=True)
class CompanionEvent:
    kind: str
    task_id: str
    text: str = ""


def from_status(task_id: str, status: str, text: str = "") -> CompanionEvent | None:
    lifecycle = LIFECYCLE.get(status)
    if lifecycle is None:
        return None
    return CompanionEvent(_KIND[lifecycle], task_id, text[:MAX_TEXT])


@dataclass(frozen=True)
class CompanionState:
    enabled: bool = True
    name: str = "OMNI"
    personality: str = "calm"          # appearance/personality metadata only; no behaviour attached yet
    activity: str = "idle"
    last_text: str = ""
    waiting_on: tuple[str, ...] = field(default=())

    @property
    def needs_approval(self) -> int:
        return len(self.waiting_on)

    def apply(self, ev: CompanionEvent | None) -> "CompanionState":
        if not self.enabled or ev is None:
            return self
        waiting = tuple(t for t in self.waiting_on if t != ev.task_id)
        if ev.kind == "approval_needed":
            waiting += (ev.task_id,)
        return replace(self, activity=_ACTIVITY[ev.kind], last_text=ev.text, waiting_on=waiting)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["waiting_on"] = list(self.waiting_on)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CompanionState":
        known = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in known}
        if "waiting_on" in clean:
            clean["waiting_on"] = tuple(clean["waiting_on"])
        return cls(**clean)


_URGENCY = {"queued": 1, "running": 2, "waiting": 3}   # finished tasks first, so the most urgent status wins


def from_sessions(sessions: list[tuple[str, str]], base: CompanionState) -> CompanionState:
    """Companion state from the tasks' current (id, status) pairs. Reads status only: no text, no events, no data."""
    if not base.enabled:
        return base
    state = base
    for task_id, status in sorted(sessions, key=lambda p: _URGENCY.get(p[1], 0)):
        state = state.apply(from_status(task_id, status))
    return state


def public_view(state: CompanionState) -> dict[str, Any]:
    """What the status API shows: no task ids, no text."""
    return {"enabled": state.enabled, "name": state.name, "activity": state.activity,
            "needs_approval": state.needs_approval}
