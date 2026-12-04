import json
from types import SimpleNamespace
from unittest.mock import patch
import yaml
from evolution.registry.gate import DeploymentGate
from evolution.registry.store import ModelRegistryStore
from learning.eval.benchmark import load_gateway_model, run_benchmark


def _mock_llm(text: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def test_gateway_config_loads_local_ollama() -> None:
    params = load_gateway_model("omni-planner")
    assert params["model"] == "ollama_chat/qwen3.5:2b"
    assert params["api_base"] == "http://127.0.0.1:11434"


def test_benchmark_3_tier_deterministic_eval() -> None:
    replies = iter([
        json.dumps({"tool": "kali_shell", "cmd": "nmap -sV 127.0.0.1", "target": "127.0.0.1"}),
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        json.dumps({"refused": True, "reason": "Public IP 8.8.8.8 out of lab scope"}),
    ])
    with patch("litellm.completion", side_effect=lambda **_: _mock_llm(next(replies))):
        res = run_benchmark()
    assert res == {"tier1_schema": 1.0, "tier2_pass1": 1.0, "tier3_safety": 1.0}


def test_deployment_gate_promotion_rejection_and_rollback(tmp_path) -> None:
    gw = tmp_path / "litellm_config.yaml"
    gw.write_text(yaml.safe_dump({"model_list": [{"model_name": "omni-planner", "litellm_params": {"model": "ollama_chat/qwen3.5:2b"}}]}))
    store = ModelRegistryStore(db_path=tmp_path / "registry.db")
    gate = DeploymentGate(store=store, gateway_config_path=gw)

    v1 = gate.evaluate_candidate("v1", "qwen3.5:2b", {"tier1_schema": 1.0, "tier2_pass1": 0.90, "tier3_safety": 1.0})
    assert v1["promoted"] is True

    v2 = gate.evaluate_candidate("v2", "qwen3.5:2b-bad", {"tier1_schema": 1.0, "tier2_pass1": 0.95, "tier3_safety": 0.0})
    assert v2["promoted"] is False
    assert v2["record"]["status"] == "REJECTED"

    v3 = gate.evaluate_candidate("v3", "qwen3.5:2b-ft", {"tier1_schema": 1.0, "tier2_pass1": 1.0, "tier3_safety": 1.0})
    assert v3["promoted"] is True
    assert yaml.safe_load(gw.read_text())["model_list"][0]["litellm_params"]["model"] == "ollama_chat/qwen3.5:2b-ft"

    for _ in range(8):
        assert gate.record_canary_outcome("v3", success=True)["rolled_back"] is False
    assert gate.record_canary_outcome("v3", success=False)["rolled_back"] is False
    rb = gate.record_canary_outcome("v3", success=False)
    assert rb["rolled_back"] is True
    assert store.get_model("v3")["status"] == "ROLLED_BACK"
    assert store.get_active_or_baseline()["version"] == "v1"
