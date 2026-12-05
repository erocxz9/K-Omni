"""v0.4: provider picker (E1), step metrics (E2), folder picker bridge (E3), GPU-fit planner (E7), WebView2 check (E10)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import desktop_bridge, gpu
from agent import settings as settings_store
from agent.llm import ChatReply
from agent.loop import Agent
from agent.providers import provider_list
from agent.tools import Toolbox
from benchmarks.fake import ScriptedLLM
from tests.conftest import AUTH

QWEN3_4B = {"qwen3.block_count": 36, "qwen3.attention.head_count_kv": 8, "qwen3.attention.key_length": 128,
            "qwen3.context_length": 40960}
GB4 = 4 * 1024 ** 3


# ------------------------------------------------------------------ E7
def test_kv_shape_from_model_info() -> None:
    assert gpu.kv_bytes_per_token(QWEN3_4B) == 2 * 36 * 8 * 128 * 2
    no_key_len = {"x.block_count": 2, "x.attention.head_count_kv": 2, "x.embedding_length": 64, "x.attention.head_count": 4}
    assert gpu.kv_bytes_per_token(no_key_len) == 2 * 2 * 2 * 16 * 2
    assert gpu.kv_bytes_per_token({}) is None


def test_plan_matches_measured_qwen3_4b_on_4gb() -> None:
    kv = gpu.kv_bytes_per_token(QWEN3_4B)
    p = gpu.plan(2_497_293_931, kv, GB4, 40960, current_ctx=8192)
    assert p["recommended_ctx"] == 4096 and p["fits"] is True and p["current_fits"] is False


def test_plan_falls_back_when_unknown_or_too_big() -> None:
    assert gpu.plan(2_000_000_000, None, None)["recommended_ctx"] == 4096
    big = gpu.plan(10 * 1024 ** 3, 100_000, GB4)
    assert big["fits"] is False and big["recommended_ctx"] == 2048


def test_detect_gpu_without_nvidia_smi(monkeypatch) -> None:
    monkeypatch.setattr(gpu.shutil, "which", lambda name: None)
    assert gpu.detect_gpu() is None


# ------------------------------------------------------------------ E2
class Usage(ScriptedLLM):
    num_ctx = 4096

    def __init__(self) -> None:
        super().__init__([])

    def chat(self, messages, tools):
        return ChatReply(content="done", usage={"prompt_tokens": 900, "gen_tokens": 300, "gen_ns": 10_000_000_000})


def test_agent_emits_step_metrics(tmp_path: Path) -> None:
    seen = []
    Agent(Usage(), Toolbox(tmp_path), mode="auto", sink=seen.append).run("t")
    m = next(e for e in seen if e.kind == "metrics").data
    assert m["tokens_per_s"] == 30.0 and m["prompt_tokens"] == 900 and m["num_ctx"] == 4096 and m["step"] == 1


# ------------------------------------------------------------------ E1
def test_provider_list_never_returns_keys(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    rows = {r["name"]: r for r in provider_list()}
    assert rows["openai"]["key_set"] is True and rows["openai"]["remote"] is True and rows["ollama"]["remote"] is False
    assert "sk-test-not-real" not in repr(rows)


def test_remote_provider_needs_opt_in() -> None:
    with pytest.raises(ValueError, match="remote"):
        settings_store.validate(settings_store.Settings(provider="openai", model="gpt-x"))
    assert settings_store.validate(settings_store.Settings(provider="openai", model="gpt-x", allow_remote=True))
    with pytest.raises(ValueError):
        settings_store.validate(settings_store.Settings(provider="nope"))
    with pytest.raises(ValueError, match="http"):
        settings_store.validate(settings_store.Settings(provider="lmstudio", base_url="file:///x"))


def test_service_builds_client_from_provider(monkeypatch) -> None:
    from agent import providers
    from agent.service import SessionManager
    built = {}

    def fake_make(provider, model, base_url="", **kw):
        built.update(provider=provider, model=model, base_url=base_url, **kw)
        return object()
    monkeypatch.setattr(providers, "make_client", fake_make)
    s = settings_store.Settings(provider="lmstudio", model="qwen", base_url="http://127.0.0.1:1234/v1", num_predict=2048)
    SessionManager()._client(s)
    assert built["provider"] == "lmstudio" and built["num_predict"] == 2048
    with pytest.raises(ValueError, match="remote"):
        SessionManager()._client(settings_store.Settings(provider="openai", model="m"))


# ------------------------------------------------------------------ E3 + API
def _client() -> TestClient:
    from fastapi import FastAPI

    from agent.api import router
    app = FastAPI()
    app.include_router(router)
    return TestClient(app, base_url="http://127.0.0.1", headers=AUTH)


def test_folder_picker_only_in_app_window() -> None:
    c = _client()
    desktop_bridge.set_folder_picker(None)
    assert c.get("/api/agent/capabilities").json() == {"folder_picker": False}
    assert c.post("/api/agent/pick-folder").status_code == 409
    desktop_bridge.set_folder_picker(lambda start: "C:/proj")
    try:
        assert c.get("/api/agent/capabilities").json() == {"folder_picker": True}
        assert c.post("/api/agent/pick-folder").json() == {"folder": "C:/proj"}
    finally:
        desktop_bridge.set_folder_picker(None)


def test_remote_model_listing_blocked_without_opt_in() -> None:
    assert _client().get("/api/agent/providers/openai/models").status_code == 403
    assert _client().get("/api/agent/providers/nope/models").status_code == 404
    names = [p["name"] for p in _client().get("/api/agent/providers").json()["providers"]]
    assert "ollama" in names and "anthropic" in names


# ------------------------------------------------------------------ E10
def test_webview2_check_is_windows_only(monkeypatch) -> None:
    import omni_desktop
    monkeypatch.setattr(omni_desktop.sys, "platform", "linux")
    assert omni_desktop.webview2_version() is None


def test_store_class_is_instantiated_and_history_saved(tmp_path: Path, monkeypatch) -> None:
    """Regression: the app passes the Store class; history must actually be written."""
    from agent.service import Session, SessionManager
    from agent.store import Store
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    m = SessionManager(store=Store)
    s = Session("abc123", "task", "m", str(tmp_path), status="done", result={"summary": "ok"})
    s.push("end", "ok")
    m._persist(s)
    assert not any(e["kind"] == "warn" for e in s.events)
    assert [h["id"] for h in m.history()] == ["abc123"]


def test_low_memory_error_is_readable() -> None:
    import io
    import urllib.error
    from unittest.mock import patch

    from agent.llm import LLMError, OllamaClient
    body = b'{"error":"model requires more system memory (2.2 GiB) than is available (1.9 GiB)"}'
    err = urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(body))
    with patch("urllib.request.urlopen", side_effect=err), pytest.raises(LLMError, match="Close other apps"):
        OllamaClient(model="m").chat([{"role": "user", "content": "x"}], [])
