"""Provider and agent registry contract (OMNI-DIR-01).

One catalogue of everything OMNI can talk to or has looked at, with the kinds kept apart: a model provider is not a
gateway, and neither is an agent runtime. Each entry has one or more access routes; every route carries its own
verification status and capabilities.

Routes built from `agent.providers.PRESETS` describe OMNI's own adapters, and their capabilities come from the code and
its tests (see `_PRESET_EVIDENCE`). Catalogue routes have no adapter: their capabilities are unknown (None or empty) and
they stay unverified until a real adapter and test exist. Nothing here makes a network call or reads a key: `key_env`
names the environment variable, never its value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from agent.providers import PRESETS

KINDS = frozenset({"model_provider", "gateway", "agent_runtime", "desktop_app", "cli_tool", "mcp_connector", "sdk"})
# local = runs on this PC; api_key = usage-billed key; subscription = the vendor's own sign-in in its own app or CLI
ACCESS = frozenset({"local", "api_key", "subscription", "unknown"})
# unit_tested = adapter covered by fake-server tests only; verified = a recorded live test (none yet)
VERIFICATION = frozenset({"verified", "unit_tested", "unverified", "rejected"})
PLATFORMS = frozenset({"windows", "linux", "macos"})
GATEWAYS = frozenset({"openrouter"})


@dataclass(frozen=True)
class Route:
    """One way to reach an entry, with what is known about it. None / () = unknown."""
    access: str
    adapter: str = ""                  # OMNI client kind ("openai", "anthropic", "ollama"); "" = none
    key_env: str = ""                  # environment variable holding a usage-billed key; never the key itself
    base_url: str = ""
    verification: str = "unverified"
    tool_use: bool | None = None
    streaming: bool | None = None
    headless: bool | None = None
    platforms: tuple[str, ...] = ()
    evidence: str = ""                 # where the capabilities above were checked


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    kind: str
    routes: tuple[Route, ...] = ()
    notes: str = ""


def _check_route(eid: str, r: Route) -> None:
    if r.access not in ACCESS:
        raise ValueError(f"{eid}: unknown access {r.access!r}")
    if r.verification not in VERIFICATION:
        raise ValueError(f"{eid}: unknown verification {r.verification!r}")
    if r.access == "subscription" and r.key_env:
        raise ValueError(f"{eid}: subscription access must not use an API key; keep billing methods separate")
    if r.key_env and not re.fullmatch(r"[A-Z][A-Z0-9_]*", r.key_env):
        raise ValueError(f"{eid}: key_env must name an environment variable")
    if not set(r.platforms) <= PLATFORMS:
        raise ValueError(f"{eid}: unknown platform in {r.platforms}")
    known = (r.tool_use, r.streaming, r.headless)
    if r.verification in ("verified", "unit_tested"):
        if not r.adapter:
            raise ValueError(f"{eid}: {r.verification} needs an OMNI adapter")
        if None in known or not r.platforms:
            raise ValueError(f"{eid}: a tested route must state every capability")
        if not r.evidence:
            raise ValueError(f"{eid}: a tested route must name its evidence")
    elif any(v is not None for v in known) or r.platforms:
        raise ValueError(f"{eid}: an {r.verification} route cannot claim capabilities")


def validate(e: Entry) -> Entry:
    if e.kind not in KINDS:
        raise ValueError(f"{e.id}: unknown kind {e.kind!r}")
    if not e.routes:
        raise ValueError(f"{e.id}: needs at least one route")
    for r in e.routes:
        _check_route(e.id, r)
    return e


def build(entries: list[Entry]) -> dict[str, Entry]:
    out: dict[str, Entry] = {}
    for e in entries:
        if e.id in out:
            raise ValueError(f"duplicate registry id {e.id!r}")
        out[e.id] = validate(e)
    return out


# What OMNI's three adapters do today, per the code and fake-server tests (no live test recorded).
_PRESET_EVIDENCE = {
    "openai": "providers.OpenAICompatClient (non-streaming /chat/completions); "
              "tests/test_providers.py::test_openai_compat_agent_round_trip",
    "anthropic": "providers.AnthropicClient (messages.create, non-streaming); "
                 "tests/test_providers.py::test_anthropic_client_agent_round_trip",
    "ollama": "llm.OllamaClient (\"stream\": False, native tools or JSON fallback); tests/test_agent.py OllamaClient tests",
}
_CI_PLATFORMS = ("linux", "windows")   # .github/workflows/omni-ci.yml test matrix: ubuntu-latest, windows-latest


def _from_presets() -> list[Entry]:
    return [Entry(id=name, name=name, kind="gateway" if name in GATEWAYS else "model_provider",
                  routes=(Route(access="api_key" if p.remote else "local", adapter=p.kind, key_env=p.key_env,
                                base_url=p.base_url, verification="unit_tested", tool_use=True, streaming=False,
                                headless=True, platforms=_CI_PLATFORMS, evidence=_PRESET_EVIDENCE[p.kind]),),
                  notes="no live test recorded")
            for name, p in PRESETS.items()]


def _c(id: str, name: str, kind: str, notes: str = "", verification: str = "unverified") -> Entry:
    return Entry(id=id, name=name, kind=kind, routes=(Route(access="unknown", verification=verification),), notes=notes)


# Catalogue only: no adapter, nothing verified, every capability unknown. To be confirmed from official docs.
CATALOGUE: list[Entry] = [
    _c("xai", "xAI", "model_provider"), _c("cohere", "Cohere", "model_provider"),
    _c("ai21", "AI21", "model_provider"), _c("qwen-cloud", "Qwen (Alibaba Cloud)", "model_provider"),
    _c("glm", "GLM (Zhipu)", "model_provider"), _c("kimi", "Kimi (Moonshot)", "model_provider"),
    _c("minimax", "MiniMax", "model_provider"), _c("perplexity", "Perplexity", "model_provider"),
    _c("nvidia-nim", "NVIDIA NIM", "model_provider"), _c("bedrock", "Amazon Bedrock", "model_provider"),
    _c("azure-foundry", "Azure AI Foundry", "model_provider"), _c("vertex", "Vertex AI", "model_provider"),
    _c("huggingface", "Hugging Face Inference", "model_provider"),
    _c("litellm", "LiteLLM", "gateway", "already a dependency of the older core/ tree (D-037)"),
    _c("together", "Together AI", "gateway"), _c("fireworks", "Fireworks", "gateway"),
    _c("cerebras", "Cerebras", "gateway"), _c("sambanova", "SambaNova", "gateway"),
    _c("replicate", "Replicate", "gateway"), _c("sglang", "SGLang", "gateway"),
    _c("claude-code", "Claude Code", "agent_runtime"), _c("codex", "Codex", "agent_runtime"),
    _c("antigravity", "Google Antigravity", "desktop_app"), _c("opencode", "OpenCode", "agent_runtime"),
    _c("aider", "Aider", "cli_tool"), _c("cline", "Cline", "agent_runtime"), _c("roo-code", "Roo Code", "agent_runtime"),
    _c("continue", "Continue", "agent_runtime"), _c("cursor", "Cursor", "desktop_app"),
    _c("windsurf", "Windsurf", "desktop_app"), _c("copilot", "GitHub Copilot", "agent_runtime"),
    _c("goose", "Goose", "agent_runtime"), _c("openhands", "OpenHands", "agent_runtime"),
    _c("hermes", "Hermes Agent", "agent_runtime"),
    _c("pi", "Pi coding agent", "cli_tool", "not used by owner decision D-039", "rejected"),
    _c("mcp-filesystem", "OMNI filesystem MCP server", "mcp_connector", "in mcp_servers/; not wired to agent/"),
    _c("mcp-git", "OMNI git MCP server", "mcp_connector", "in mcp_servers/; not wired to agent/"),
]


def load() -> dict[str, Entry]:
    return build(_from_presets() + CATALOGUE)
