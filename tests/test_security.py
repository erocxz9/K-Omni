import re
from pathlib import Path
import pytest


def test_security_no_hardcoded_secrets_or_paid_cloud_endpoints() -> None:
    repo = Path(__file__).resolve().parents[1]
    secret_patterns = [
        re.compile(r"sk-[A-Za-z0-9]{20,}"),
        re.compile(r"hf_[A-Za-z0-9]{20,}"),
        re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    ]
    banned_hosts = ("api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com")

    for path in repo.rglob("*"):
        if not path.is_file() or any(part in {".git", ".venv", "__pycache__", "dist", "build", "node_modules", ".next"} for part in path.parts):
            continue
        if path.suffix not in {".py", ".yaml", ".yml", ".sh", ".ps1"} or path.name == Path(__file__).name:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pat in secret_patterns:
            assert not pat.search(content), f"Potential hardcoded secret in {path}"
        if path == repo / "agent" / "providers.py":
            continue  # D-016: remote providers live only here, opt-in and marked remote (checked below)
        for host in banned_hosts:
            assert host not in content, f"Paid cloud endpoint {host} found in {path}"

    from agent.providers import PRESETS
    for name, preset in PRESETS.items():
        if any(h in preset.base_url for h in banned_hosts) or preset.kind == "anthropic":
            assert preset.remote and preset.key_env, f"remote provider {name} must be opt-in with a user key"


def test_model_server_address_must_be_http(monkeypatch) -> None:
    import pytest
    from agent import ollama_admin
    from agent.llm import LLMError, OllamaClient
    from agent.providers import OpenAICompatClient
    for bad in ("file:///etc/passwd", "ftp://host", "C:/x"):
        with pytest.raises(LLMError):
            OllamaClient(model="m", base_url=bad)
        with pytest.raises(LLMError):
            OpenAICompatClient(model="m", base_url=bad)
    monkeypatch.setenv("OLLAMA_API_BASE", "file:///etc/passwd")
    assert ollama_admin.health()["ok"] is False
    assert OllamaClient(model="m", base_url="http://127.0.0.1:11434/").base_url == "http://127.0.0.1:11434"
