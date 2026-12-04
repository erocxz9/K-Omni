"""Ollama chat client (native tool calling with a strict-JSON fallback). Standard library only."""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODEL = "qwen3.5:4b"
DEFAULT_BASE = "http://127.0.0.1:11434"


class LLMError(Exception):
    pass


class ToolsUnsupported(LLMError):
    pass


@dataclass
class ToolCall:
    name: str
    arguments: Any


@dataclass
class ChatReply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: str = ""
    usage: dict[str, int] = field(default_factory=dict)  # prompt_tokens, gen_tokens, gen_ns


def strip_think(text: str) -> str:
    return re.sub(r"<think>.*?(</think>|\Z)", "", text or "", flags=re.DOTALL).strip()


def resolve_model(model: str | None = None) -> str:
    chosen = (model or os.environ.get("OMNI_MODEL", "") or DEFAULT_MODEL).strip()
    return chosen.removeprefix("ollama_chat/").removeprefix("ollama/")


def parse_json_reply(text: str) -> ChatReply | None:
    """Parse the JSON fallback format: {"tool": name, "args": {...}} or {"final": "text"}."""
    cleaned = strip_think(text)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        return None
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    name = obj.get("tool") or obj.get("name") or obj.get("function")
    if isinstance(name, str):
        args = obj.get("args", obj.get("arguments", obj.get("parameters", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                return None
        return ChatReply(tool_calls=[ToolCall(name, args)], raw=text)
    final = obj.get("final") or obj.get("answer") or obj.get("response")
    if isinstance(final, str):
        return ChatReply(content=final, raw=text)
    return None


JSON_MODE_PROMPT = (
    "\n\nTo use a tool, reply with ONLY one JSON object: {\"tool\": \"<name>\", \"args\": {...}}.\n"
    "When the task is finished, reply with ONLY: {\"final\": \"<short summary>\"}.\nTools:\n"
)


class OllamaClient:
    def __init__(self, model: str | None = None, base_url: str | None = None, temperature: float = 0.2,
                 num_ctx: int = 4096, timeout: int = 600, tool_mode: str = "auto", seed: int | None = None) -> None:
        self.seed = seed
        self.totals = {"prompt_tokens": 0, "gen_tokens": 0, "gen_ns": 0, "calls": 0}
        self.model = resolve_model(model)
        self.base_url = (base_url or os.environ.get("OLLAMA_API_BASE", DEFAULT_BASE)).rstrip("/")
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.timeout = timeout
        self.json_mode = tool_mode == "json"
        self.tool_mode = tool_mode

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(self.base_url + path, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 400 and "tool" in body.lower():
                raise ToolsUnsupported(body) from exc
            if exc.code == 404:
                raise LLMError(f"model '{self.model}' not found; run: ollama pull {self.model}") from exc
            raise LLMError(f"Ollama returned HTTP {exc.code}: {body[:300]}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach Ollama at {self.base_url} ({exc}); is it running?") from exc

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False,
                                   "options": {"temperature": self.temperature, "num_ctx": self.num_ctx}}
        if self.seed is not None:
            payload["options"]["seed"] = self.seed
        if self.json_mode:
            payload["format"] = "json"
            payload["messages"] = self._with_json_prompt(messages, tools)
        else:
            payload["tools"] = tools
        try:
            data = self._post("/api/chat", payload)
        except ToolsUnsupported:
            if self.tool_mode != "auto":
                raise
            self.json_mode = True
            return self.chat(messages, tools)
        usage = {"prompt_tokens": int(data.get("prompt_eval_count") or 0), "gen_tokens": int(data.get("eval_count") or 0),
                 "gen_ns": int(data.get("eval_duration") or 0)}
        for k, v in usage.items():
            self.totals[k] += v
        self.totals["calls"] += 1
        message = data.get("message", {})
        content = message.get("content", "") or ""
        if self.json_mode:
            return parse_json_reply(content) or ChatReply(content=strip_think(content), raw=content)
        calls = []
        for item in message.get("tool_calls") or []:
            fn = item.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    pass
            calls.append(ToolCall(fn.get("name", ""), args))
        if not calls and "{" in content:
            parsed = parse_json_reply(content)
            if parsed and parsed.tool_calls:
                return parsed
        return ChatReply(content=strip_think(content), tool_calls=calls, raw=content)

    def _with_json_prompt(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        listing = "\n".join(f"- {t['function']['name']}: {t['function']['description']} "
                            f"args={json.dumps(t['function']['parameters']['properties'])}" for t in tools)
        out = [dict(m) for m in messages]
        if out and out[0]["role"] == "system":
            out[0]["content"] += JSON_MODE_PROMPT + listing
        return out

    def assistant_message(self, reply: ChatReply) -> dict[str, Any]:
        if self.json_mode or not reply.tool_calls:
            return {"role": "assistant", "content": reply.raw or reply.content}
        return {"role": "assistant", "content": reply.content,
                "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments if isinstance(c.arguments, dict) else {}}}
                               for c in reply.tool_calls]}

    def tool_result_message(self, name: str, output: str) -> dict[str, Any]:
        if self.json_mode:
            return {"role": "user", "content": f"Result of {name}:\n{output}"}
        return {"role": "tool", "tool_name": name, "content": output}

    def list_models(self) -> list[str]:
        req = urllib.request.Request(self.base_url + "/api/tags")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return [m.get("name", "") for m in json.loads(resp.read().decode("utf-8")).get("models", [])]
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach Ollama at {self.base_url} ({exc}); is it running?") from exc
