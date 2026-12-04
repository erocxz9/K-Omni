"""Event stream so any interface (CLI now, GUI later) can show progress."""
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
