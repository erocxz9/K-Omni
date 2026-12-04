import os
from pathlib import Path
from typing import Any
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GATEWAY_CONFIG = REPO_ROOT / "core" / "gateway" / "litellm_config.yaml"
ROLE_ALIASES = {
    "planner": "omni-planner",
    "builder": "omni-coder",
    "coder": "omni-coder",
    "verifier": "omni-executor",
    "critic": "omni-planner",
    "executor": "omni-executor",
}


def resolve_model_params(
    role: str = "omni-planner",
    config_path: str | Path = DEFAULT_GATEWAY_CONFIG,
    model_override: str | None = None,
    provider: str | None = None,
    api_base_override: str | None = None,
    api_key_env: str | None = None,
) -> dict[str, Any]:
    """Resolve LiteLLM params for Ollama, Hugging Face, or OpenAI-compatible endpoints."""
    canonical_role = ROLE_ALIASES.get(role.lower(), role)
    params: dict[str, Any] = {
        "model": "ollama_chat/qwen3.5:2b",
        "api_base": os.environ.get("OLLAMA_API_BASE", "http://127.0.0.1:11434"),
    }
    cfg_file = Path(config_path)
    if cfg_file.exists():
        cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
        for entry in cfg.get("model_list", []):
            if entry.get("model_name") == canonical_role:
                params.update(entry.get("litellm_params", {}))
                break

    role_env_key = f"OMNI_MODEL_{role.upper().replace('-', '_')}"
    chosen_model = (
        model_override
        or os.environ.get(role_env_key, "")
        or os.environ.get("OMNI_MODEL", "")
    ).strip()
    chosen_provider = (provider or os.environ.get("OMNI_PROVIDER", "")).strip().lower()

    if chosen_provider == "huggingface" or chosen_model.startswith("huggingface/"):
        repo = chosen_model.removeprefix("huggingface/") or "Qwen/Qwen2.5-Coder-3B-Instruct"
        params = {"model": f"huggingface/{repo}"}
        if api_base_override or os.environ.get("HF_API_BASE"):
            params["api_base"] = api_base_override or os.environ["HF_API_BASE"]
        token = os.environ.get(api_key_env or "HF_TOKEN", "").strip()
        if token:
            params["api_key"] = token
        return params

    if chosen_provider in ("custom", "openai") or chosen_model.startswith(("custom/", "openai/")):
        raw_name = chosen_model.removeprefix("custom/").removeprefix("openai/") or "qwen3.5:2b"
        base = (api_base_override or os.environ.get("OMNI_CUSTOM_API_BASE", "http://127.0.0.1:8000/v1")).strip()
        params = {"model": f"openai/{raw_name}", "api_base": base}
        token = os.environ.get(api_key_env or "OMNI_CUSTOM_API_KEY", "").strip()
        if token:
            params["api_key"] = token
        return params

    if chosen_model:
        params["model"] = chosen_model if "/" in chosen_model else f"ollama_chat/{chosen_model}"
    if api_base_override:
        params["api_base"] = api_base_override.strip()
    return params
