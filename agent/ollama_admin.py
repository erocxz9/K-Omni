"""Local Ollama inspection: health, installed models with details, and model pulls (user-initiated)."""
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Iterator

from agent.llm import DEFAULT_BASE, LLMError, http_url, is_local, open_url

MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]{0,127}(:[A-Za-z0-9._\-]{1,64})?$")


def base_url() -> str:
    from agent.providers import refuse_remote
    try:
        url = http_url(os.environ.get("OLLAMA_API_BASE", DEFAULT_BASE))
        refuse_remote("ollama", url)
        return url
    except LLMError as exc:
        raise ValueError(str(exc)) from exc


def _get(path: str, timeout: float = 5) -> dict[str, Any]:
    with open_url(base_url() + path, timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def health() -> dict[str, Any]:
    shown = os.environ.get("OLLAMA_API_BASE", DEFAULT_BASE)
    out = {"ok": False, "base_url": shown, "remote": not is_local(shown)}
    try:
        return {**out, "ok": True, "base_url": base_url(), "version": _get("/api/version").get("version", "unknown")}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {**out, "error": f"Ollama is not reachable: {exc}"}


def list_models(timeout: float = 5) -> list[dict[str, Any]]:
    data = _get("/api/tags", timeout)
    out = []
    for m in data.get("models", []):
        d = m.get("details", {}) or {}
        out.append({"name": m.get("name", ""), "size_bytes": m.get("size", 0),
                    "parameter_size": d.get("parameter_size", ""), "quantization": d.get("quantization_level", ""),
                    "family": d.get("family", ""), "modified_at": m.get("modified_at", "")})
    return sorted(out, key=lambda m: m["name"])


def model_details(name: str) -> dict[str, Any]:
    """Context length and capabilities (tools, thinking...) as reported by /api/show."""
    req = urllib.request.Request(base_url() + "/api/show", data=json.dumps({"model": name}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with open_url(req, 10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    info = data.get("model_info", {}) or {}
    ctx = next((v for k, v in info.items() if k.endswith(".context_length")), None)
    return {"name": name, "capabilities": data.get("capabilities", []), "context_length": ctx}


def pull(name: str) -> Iterator[dict[str, Any]]:
    """Stream pull progress lines from Ollama. Caller must only invoke this on an explicit user action."""
    if not MODEL_NAME.match(name):
        raise ValueError("invalid model name")
    req = urllib.request.Request(base_url() + "/api/pull", data=json.dumps({"model": name, "stream": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with open_url(req, 3600) as resp:
        for line in resp:
            if line.strip():
                yield json.loads(line.decode("utf-8"))


def model_shape(name: str) -> dict[str, Any]:
    """model_info (layers, heads...), context length and file size of an installed model, for the GPU planner."""
    req = urllib.request.Request(base_url() + "/api/show", data=json.dumps({"model": name}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with open_url(req, 10) as resp:
        info = json.loads(resp.read().decode("utf-8")).get("model_info", {}) or {}
    size = next((m["size_bytes"] for m in list_models() if m["name"] == name), 0)
    ctx = next((v for k, v in info.items() if k.endswith(".context_length")), None)
    return {"model_info": info, "size_bytes": size, "context_length": ctx}


def running() -> list[dict[str, Any]]:
    """Loaded models and how much of each sits in GPU memory (Ollama /api/ps)."""
    out = []
    for m in _get("/api/ps").get("models", []):
        size, vram = int(m.get("size") or 0), int(m.get("size_vram") or 0)
        out.append({"name": m.get("name", ""), "size_bytes": size, "vram_bytes": vram,
                    "gpu_percent": round(100 * vram / size) if size else 0, "context_length": m.get("context_length")})
    return out
