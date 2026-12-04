from core.gateway.router import resolve_model_params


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

    monkeypatch.setenv("OMNI_CUSTOM_API_BASE", "http://192.168.1")
    monkeypatch.setenv("OMNI_CUSTOM_API_KEY", "local-secret-key")
    custom = resolve_model_params("critic", provider="custom", model_override="qwen3.5:27b")
    assert custom["model"] == "openai/qwen3.5:27b"
    assert custom["api_base"] == "http://192.168.1"
    assert custom["api_key"] == "local-secret-key"
