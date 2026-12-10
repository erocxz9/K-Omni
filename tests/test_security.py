import pytest

pytest.importorskip("mcp", reason="legacy module: install the legacy extra")
import re
import sys
from pathlib import Path
import pytest
from core.orchestrator.self_builder import SelfBuilder
from mcp_servers.desktop_ops.server import run_desktop_action
from mcp_servers.filesystem.server import read_workspace_file, write_workspace_file
from mcp_servers.kali_shell.server import run_kali_command


def test_security_workspace_and_self_builder_path_jail(tmp_path) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir()

    with pytest.raises(ValueError, match="traversal|outside|escapes"):
        write_workspace_file("../escaped.txt", "pwned", str(ws))

    with pytest.raises(ValueError, match="traversal|outside|escapes"):
        read_workspace_file("../../etc/passwd", str(ws))

    sb = SelfBuilder(repo_root=tmp_path)
    with pytest.raises(ValueError, match="traversal"):
        sb.inspect_files(["../outside_repo.py"])


def test_security_desktop_action_rejects_forged_and_unapproved_tokens(tmp_path) -> None:
    db_file = tmp_path / "tasks.db"
    with pytest.raises(ValueError, match="non-empty"):
        run_desktop_action("open_dashboard_url", "   ", tasks_db=str(db_file))

    with pytest.raises(ValueError, match="not an approved"):
        run_desktop_action("open_dashboard_url", "forged-token-999", tasks_db=str(db_file))


def test_security_shell_injection_blocked_by_argument_list(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OMNI_WORKSPACE", str(tmp_path))
    marker = tmp_path / "pwned.txt"
    cmd = f'"{sys.executable}" -c "print(123)"; echo injected > "{marker}"'
    res = run_kali_command(cmd, cwd=str(tmp_path))
    assert not marker.exists()
    assert res["exit_code"] != 0 or not marker.exists()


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
