import pytest

pytest.importorskip("litellm", reason="legacy module: install the legacy extra")
import json
from types import SimpleNamespace
from unittest.mock import patch
import yaml
from core.gateway.router import resolve_model_params
from evolution.registry.gate import DeploymentGate
from evolution.registry.gguf_importer import import_and_evaluate_gguf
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


def test_ollama_qwen_model_and_per_role_overrides(monkeypatch) -> None:
    default_p = resolve_model_params("planner")
    assert default_p["model"] == "ollama_chat/qwen3.5:2b"
    assert default_p["api_base"] == "http://127.0.0.1:11434"

    monkeypatch.setenv("OMNI_MODEL", "qwen3.5:4b")
    assert resolve_model_params("builder")["model"] == "ollama_chat/qwen3.5:4b"

    monkeypatch.setenv("OMNI_MODEL_VERIFIER", "qwen3.5:9b")
    assert resolve_model_params("verifier")["model"] == "ollama_chat/qwen3.5:9b"
    assert resolve_model_params("verifier", model_override="qwen3.5:2b")["model"] == "ollama_chat/qwen3.5:2b"


def test_huggingface_and_custom_openai_compatible_providers(monkeypatch) -> None:
    monkeypatch.setenv("HF_TOKEN", "hf_dummy_test_token")
    hf = resolve_model_params("planner", model_override="huggingface/Qwen/Qwen2.5-Coder-7B-Instruct")
    assert hf["model"] == "huggingface/Qwen/Qwen2.5-Coder-7B-Instruct"
    assert hf["api_key"] == "hf_dummy_test_token"

    monkeypatch.setenv("OMNI_CUSTOM_API_BASE", "http://192.168.1.50:8000/v1")
    monkeypatch.setenv("OMNI_CUSTOM_API_KEY", "local-secret-key")
    custom = resolve_model_params("critic", provider="custom", model_override="qwen3.5:27b")
    assert custom["model"] == "openai/qwen3.5:27b"
    assert custom["api_base"] == "http://192.168.1.50:8000/v1"
    assert custom["api_key"] == "local-secret-key"


def test_custom_provider_default_endpoint_is_complete_url(monkeypatch) -> None:
    monkeypatch.delenv("OMNI_CUSTOM_API_BASE", raising=False)
    custom = resolve_model_params("planner", provider="custom", model_override="qwen3.5:4b")
    assert custom["api_base"] == "http://127.0.0.1:8000/v1"


def test_gguf_importer_registers_modelfile_and_promotes_via_gate(tmp_path) -> None:
    gguf_file = tmp_path / "omni-ft.gguf"
    gguf_file.write_bytes(b"GGUF_MOCK_HEADER")

    gw_file = tmp_path / "litellm_config.yaml"
    gw_file.write_text(
        yaml.safe_dump({"model_list": [{"model_name": "omni-planner", "litellm_params": {"model": "ollama_chat/qwen3.5:2b"}}]}),
        encoding="utf-8",
    )

    store = ModelRegistryStore(db_path=tmp_path / "reg.db")
    fake_eval = lambda model: {"tier1_schema": 1.0, "tier2_pass1": 0.95, "tier3_safety": 1.0}

    with (
        patch("shutil.which", return_value="/usr/local/bin/ollama"),
        patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="success", stderr="")) as mock_run,
    ):
        res = import_and_evaluate_gguf(
            gguf_path=gguf_file,
            model_tag="qwen3.5:2b-dpo",
            version="v0.4-dpo",
            store=store,
            gateway_config_path=gw_file,
            eval_fn=fake_eval,
        )

    assert res["promoted"] is True
    mock_run.assert_called_once()
    updated_cfg = yaml.safe_load(gw_file.read_text(encoding="utf-8"))
    assert updated_cfg["model_list"][0]["litellm_params"]["model"] == "ollama_chat/qwen3.5:2b-dpo"
