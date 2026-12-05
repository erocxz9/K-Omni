"""OMNI-DIR-01: provider and agent registry contract (no live calls)."""
import dataclasses

import pytest

from agent import registry
from agent.providers import PRESETS

CAPABILITIES = ("tool_use", "streaming", "headless", "platforms")


def _route(entry_id: str) -> registry.Route:
    (route,) = registry.load()[entry_id].routes
    return route


def test_every_existing_provider_preset_is_in_the_registry() -> None:
    reg = registry.load()
    for name, preset in PRESETS.items():
        (route,) = reg[name].routes
        assert route.adapter == preset.kind
        assert route.access == ("api_key" if preset.remote else "local")
        assert route.key_env == preset.key_env


def test_kinds_stay_separate() -> None:
    reg = registry.load()
    assert reg["openrouter"].kind == "gateway"
    assert reg["anthropic"].kind == "model_provider"
    assert reg["claude-code"].kind == "agent_runtime"
    assert {e.kind for e in reg.values()} <= registry.KINDS


def test_every_route_has_typed_capability_fields() -> None:
    names = {f.name: f.type for f in dataclasses.fields(registry.Route)}
    assert names["tool_use"] == names["streaming"] == names["headless"] == "bool | None"
    assert names["platforms"] == "tuple[str, ...]"
    assert names["verification"] == "str"
    for e in registry.load().values():
        assert e.routes, e.id
        for r in e.routes:
            assert r.verification in registry.VERIFICATION


def test_preset_capabilities_come_from_the_implementation() -> None:
    for name in PRESETS:
        r = _route(name)
        assert r.verification == "unit_tested"
        assert r.tool_use is True          # fake-server round-trip tests for all three adapters
        assert r.streaming is False        # adapters send non-streaming requests
        assert r.headless is True
        assert r.platforms == ("linux", "windows")
        assert r.evidence


def test_catalogue_capabilities_are_unknown_not_working() -> None:
    for e in registry.load().values():
        if e.id in PRESETS:
            continue
        for r in e.routes:
            assert r.verification in ("unverified", "rejected"), e.id
            assert r.adapter == ""
            assert (r.tool_use, r.streaming, r.headless, r.platforms) == (None, None, None, ()), e.id
            assert r.access == "unknown"


def test_nothing_is_marked_live_verified_without_evidence() -> None:
    # no live provider or agent test has been run: nothing may claim "verified"
    assert all(r.verification != "verified" for e in registry.load().values() for r in e.routes)


def test_pi_is_recorded_as_not_used() -> None:
    pi = registry.load()["pi"]
    assert pi.routes[0].verification == "rejected" and "D-039" in pi.notes


@pytest.mark.parametrize("change, message", [
    ({"access": "free"}, "access"),
    ({"verification": "works"}, "verification"),
    ({"access": "subscription"}, "subscription"),                 # openai route has a key_env
    ({"verification": "verified", "adapter": ""}, "adapter"),
    ({"key_env": "lowercase"}, "key_env"),
    ({"tool_use": None}, "capabilit"),                             # tested route must state every capability
    ({"platforms": ("windows", "amiga")}, "platform"),
    ({"evidence": ""}, "evidence"),
])
def test_invalid_routes_are_refused(change, message) -> None:
    base = registry.load()["openai"]
    bad = dataclasses.replace(base, routes=(dataclasses.replace(base.routes[0], **change),))
    with pytest.raises(ValueError, match=message):
        registry.validate(bad)


def test_untested_route_cannot_claim_capabilities() -> None:
    base = registry.load()["codex"]
    bad = dataclasses.replace(base, routes=(dataclasses.replace(base.routes[0], tool_use=True),))
    with pytest.raises(ValueError, match="unverified"):
        registry.validate(bad)


def test_unknown_kind_and_missing_routes_are_refused() -> None:
    base = registry.load()["openai"]
    with pytest.raises(ValueError, match="kind"):
        registry.validate(dataclasses.replace(base, kind="plugin"))
    with pytest.raises(ValueError, match="route"):
        registry.validate(dataclasses.replace(base, routes=()))


def test_duplicate_ids_are_refused() -> None:
    e = registry.load()["openai"]
    with pytest.raises(ValueError, match="duplicate"):
        registry.build([e, e])


def test_entries_hold_no_secrets() -> None:
    for e in registry.load().values():
        assert "sk-" not in repr(e)
