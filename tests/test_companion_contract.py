"""OMNI-DIR-01: companion event contract. The companion only reads events; it holds no tools, keys or files."""
import ast
from pathlib import Path

import pytest

from agent import companion
from agent.store import LIFECYCLE


def test_every_session_status_maps_to_an_event() -> None:
    for status in LIFECYCLE:
        ev = companion.from_status("t1", status)
        assert ev is not None and ev.kind in companion.EVENT_KINDS


def test_unknown_status_gives_no_event() -> None:
    assert companion.from_status("t1", "something-new") is None


@pytest.mark.parametrize("status, activity", [
    ("running", "working"), ("waiting", "needs_you"), ("done", "celebrating"),
    ("error", "concerned"), ("stopped", "idle"), ("queued", "waiting"),
])
def test_state_follows_task_events(status, activity) -> None:
    state = companion.CompanionState().apply(companion.from_status("t1", status))
    assert state.activity == activity


def test_waiting_tasks_are_counted_until_they_move_on() -> None:
    s = companion.CompanionState()
    s = s.apply(companion.from_status("a", "waiting")).apply(companion.from_status("b", "waiting"))
    assert s.needs_approval == 2
    s = s.apply(companion.from_status("a", "done"))
    assert s.needs_approval == 1


def test_a_disabled_companion_ignores_events() -> None:
    s = companion.CompanionState(enabled=False)
    assert s.apply(companion.from_status("t1", "error")) == s


def test_event_text_is_short_and_carries_no_payload() -> None:
    ev = companion.from_status("t1", "error", "x" * 1000)
    assert len(ev.text) <= companion.MAX_TEXT
    assert set(vars(ev)) == {"kind", "task_id", "text"}


def test_state_round_trips_through_its_persistence_boundary() -> None:
    s = companion.CompanionState(name="Ori").apply(companion.from_status("t1", "waiting"))
    assert companion.CompanionState.from_dict(s.to_dict()) == s
    assert companion.CompanionState.from_dict({"name": "x", "unexpected": "dropped"}).name == "x"


def test_companion_module_cannot_reach_tools_keys_or_the_service() -> None:
    tree = ast.parse(Path(companion.__file__).read_text(encoding="utf-8"))
    imported = {n.module if isinstance(n, ast.ImportFrom) else a.name
                for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                for a in (n.names if isinstance(n, ast.Import) else [n])}
    assert imported <= {"dataclasses", "typing", "agent.store", "__future__"}, imported
