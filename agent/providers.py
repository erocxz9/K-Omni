"""Model providers beyond native Ollama (PR-01..09, PL-04).

* OpenAICompatClient - any OpenAI-compatible /chat/completions server: local (LM Studio, llama.cpp llama-server, vLLM,
  Ollama /v1, Jan, LocalAI, KoboldCpp, TabbyAPI) or remote (OpenAI, Google Gemini, Mistral, Groq, OpenRouter, DeepSeek...).
  Standard library only.
* AnthropicClient - Claude through the official `anthropic` SDK (optional extra: `uv pip install anthropic`).

Remote providers are opt-in: they send the task and project files off this PC and are billed by the vendor. Keys are read
from environment variables only and never logged.
"""
import json
import os
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from agent.llm import ChatReply, LLMCancelled, LLMError, LLMTimeout, OllamaClient, ToolCall, direct_connection_ok, http_url, is_local, open_url, post_json, strip_think


@dataclass(frozen=True)
class Preset:
    kind: str          # openai | anthropic | ollama
    base_url: str
    key_env: str = ""  # environment variable holding the API key ("" = no key)
    remote: bool = False


PRESETS: dict[str, Preset] = {
    # local
    "ollama": Preset("ollama", "http://127.0.0.1:11434"),
    "ollama-openai": Preset("openai", "http://127.0.0.1:11434/v1"),
    "lmstudio": Preset("openai", "http://127.0.0.1:1234/v1"),
    "llamacpp": Preset("openai", "http://127.0.0.1:8080/v1"),
    "vllm": Preset("openai", "http://127.0.0.1:8000/v1"),
    "jan": Preset("openai", "http://127.0.0.1:1337/v1"),
    "localai": Preset("openai", "http://127.0.0.1:8080/v1"),
    "koboldcpp": Preset("openai", "http://127.0.0.1:5001/v1"),
    "tabbyapi": Preset("openai", "http://127.0.0.1:5000/v1"),
    # remote (user's own key, billed by the vendor)
    "openai": Preset("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", True),
    "gemini": Preset("openai", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", True),
    "mistral": Preset("openai", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", True),
    "groq": Preset("openai", "https://api.groq.com/openai/v1", "GROQ_API_KEY", True),
    "openrouter": Preset("openai", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", True),
    "deepseek": Preset("openai", "https://api.deepseek.com/v1", "DEEPSEEK_API_KEY", True),
    "anthropic": Preset("anthropic", "", "ANTHROPIC_API_KEY", True),
}


class RemoteOff(LLMError, ValueError):
    """Remote models are turned off and the server is not on this computer."""


def server_address(provider: str, base_url: str = "") -> str:
    """The address a client for this provider really uses."""
    p = PRESETS[provider]
    return base_url or (os.environ.get("OLLAMA_API_BASE", "") if p.kind == "ollama" else "") or p.base_url


def is_remote(provider: str, base_url: str = "") -> bool:
    """True if this sends data off this PC. A local provider's name proves nothing: the address decides."""
    return PRESETS[provider].remote or not is_local(server_address(provider, base_url))


def refuse_remote(provider: str, base_url: str = "", allow_remote: bool | None = None) -> None:
    """Fail closed unless the user turned remote models on. None = ask the saved settings."""
    if allow_remote is None:
        from agent.settings import load
        allow_remote = load().allow_remote
    if not allow_remote and is_remote(provider, base_url):
        raise RemoteOff("this model server is not on this computer, so your code would leave it; turn on "
                        "'Allow remote models' in Settings first")


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


class _IdQueue:
    """OMNI's loop answers tool calls in order; remember the ids so results can be matched to them."""

    def __init__(self) -> None:
        self.pending: list[str] = []
        self.counter = 0

    def new_id(self) -> str:
        self.counter += 1
        return f"call_{self.counter}"

    def pop(self) -> str:
        return self.pending.pop(0) if self.pending else self.new_id()


# --------------------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompatClient:
    def __init__(self, model: str, base_url: str, api_key: str = "", temperature: float | None = 0.2,
                 num_ctx: int = 8192, timeout: int = 600, seed: int | None = None, max_tokens: int = 4096) -> None:
        self.model, self.base_url, self._key = model, http_url(base_url), api_key
        self.temperature, self.num_ctx, self.timeout, self.seed = temperature, num_ctx, timeout, seed
        self.max_tokens = max_tokens
        self.json_mode = False
        self.totals = {"prompt_tokens": 0, "gen_tokens": 0, "gen_ns": 0, "calls": 0}
        self._ids = _IdQueue()

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        req = urllib.request.Request(self.base_url + path, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        try:
            if getattr(self, "cancel", None) is not None and direct_connection_ok(self.base_url + path):  # P-4
                return post_json(self.base_url + path, payload, self.timeout, self.cancel, headers)
            with open_url(req, self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = _redact(exc.read().decode("utf-8", errors="replace"), self._key)
            raise LLMError(f"{self.base_url} returned HTTP {exc.code}: {body[:400]}") from exc
        except TimeoutError as exc:  # raised while waiting for the answer; connect failures arrive as URLError
            raise LLMTimeout(f"the model did not answer within {self.timeout}s") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach {self.base_url} ({exc})") from exc

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        import time
        # OpenAI's newer models refuse the old name of the limit; other servers may not know the new one
        limit = "max_completion_tokens" if urllib.parse.urlsplit(self.base_url).hostname == "api.openai.com" else "max_tokens"
        payload: dict[str, Any] = {"model": self.model, "messages": messages, limit: self.max_tokens}
        if tools:
            payload["tools"] = tools
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.seed is not None:
            payload["seed"] = self.seed
        start = time.perf_counter_ns()
        data = self._post("/chat/completions", payload)
        elapsed = time.perf_counter_ns() - start
        usage = data.get("usage") or {}
        self.totals["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        self.totals["gen_tokens"] += int(usage.get("completion_tokens") or 0)
        self.totals["gen_ns"] += elapsed  # wall time: remote APIs do not report generation time separately
        self.totals["calls"] += 1
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") or {}
        calls = []
        for item in msg.get("tool_calls") or []:
            fn = item.get("function", {})
            args: Any = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except json.JSONDecodeError:
                    pass
            tc = ToolCall(fn.get("name", ""), args)
            tc.id = item.get("id") or self._ids.new_id()  # type: ignore[attr-defined]
            while any(tc.id == c.id for c in calls):   # results are matched by id, so each needs its own
                tc.id = self._ids.new_id()
            calls.append(tc)
        return ChatReply(content=strip_think(msg.get("content") or ""), tool_calls=calls, raw=msg.get("content") or "",
                         truncated=choices[0].get("finish_reason") == "length" and not calls,
                         usage={"prompt_tokens": int(usage.get("prompt_tokens") or 0),
                                "gen_tokens": int(usage.get("completion_tokens") or 0), "gen_ns": elapsed})

    def assistant_message(self, reply: ChatReply) -> dict[str, Any]:
        if not reply.tool_calls:
            return {"role": "assistant", "content": reply.raw or reply.content}
        self._ids.pending = [getattr(c, "id", "") or self._ids.new_id() for c in reply.tool_calls]
        return {"role": "assistant", "content": reply.content or None,
                "tool_calls": [{"id": cid, "type": "function",
                                "function": {"name": c.name, "arguments": json.dumps(c.arguments if isinstance(c.arguments, dict) else {})}}
                               for cid, c in zip(self._ids.pending, reply.tool_calls)]}

    def tool_result_message(self, name: str, output: str) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": self._ids.pop(), "content": output}

    def list_models(self) -> list[str]:
        req = urllib.request.Request(self.base_url + "/models",
                                     headers={"Authorization": f"Bearer {self._key}"} if self._key else {})
        try:
            with open_url(req, 15) as resp:
                return [m.get("id", "") for m in json.loads(resp.read().decode("utf-8")).get("data", [])]
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach {self.base_url} ({exc})") from exc


# --------------------------------------------------------------------------------------- Anthropic (Claude)
def to_anthropic(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Convert OMNI's message list to (system, messages) for the Messages API.

    Assistant turns keep the exact content blocks the API returned (thinking blocks must be passed back unchanged);
    consecutive tool results are merged into one user message; a tool_use left unanswered gets an error result.
    """
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    out: list[dict[str, Any]] = []
    open_ids: list[str] = []

    def close_open() -> None:
        if open_ids:
            blocks = [{"type": "tool_result", "tool_use_id": i, "content": "not executed (per-turn tool limit)",
                       "is_error": True} for i in open_ids]
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": "user", "content": blocks})
            open_ids.clear()

    for m in messages:
        role = m["role"]
        if role == "system":
            continue
        if role == "assistant":
            close_open()
            blocks = m.get("_blocks") or [{"type": "text", "text": m.get("content") or "(no text)"}]
            out.append({"role": "assistant", "content": blocks})
            open_ids.extend(b["id"] for b in blocks if b.get("type") == "tool_use")
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"] or "(empty)"}
            if m["tool_call_id"] in open_ids:
                open_ids.remove(m["tool_call_id"])
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:  # user text
            close_open()
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append({"type": "text", "text": m["content"]})
            else:
                out.append({"role": "user", "content": [{"type": "text", "text": m["content"]}]})
    close_open()
    return system, out


def to_anthropic_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"name": t["function"]["name"], "description": t["function"]["description"],
             "input_schema": t["function"]["parameters"]} for t in tools]


def _block_dict(block: Any) -> dict[str, Any]:
    return block.model_dump(exclude_none=True) if hasattr(block, "model_dump") else dict(block)


def _claude_sdk() -> Any:
    """The official SDK client, with its open connections listed in `sockets`: on Linux, closing a connection does not
    reach the server while another thread still waits on it; shutting its socket down does."""
    import anthropic  # optional dependency
    sockets: list[Any] = []

    def seen(event: str, info: dict[str, Any]) -> None:   # httpx's "trace" extension
        if event == "connection.connect_tcp.complete":
            sockets.append(info["return_value"].get_extra_info("socket"))

    class Http(anthropic.DefaultHttpxClient):   # type: ignore[misc]
        def send(self, request: Any, **kwargs: Any) -> Any:
            request.extensions = {**request.extensions, "trace": seen}
            return super().send(request, **kwargs)

    client = anthropic.Anthropic(http_client=Http())
    client.sockets = sockets
    return client


class AnthropicClient:
    """Claude via the official SDK. Thinking cannot be disabled on current Opus models; effort controls depth and speed."""

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "low", max_tokens: int = 16000,
                 num_ctx: int = 200000, timeout: int = 600, sdk_client: Any = None, **_: Any) -> None:
        if sdk_client is None:
            self._new_client = _claude_sdk
        else:
            self._new_client = lambda: sdk_client
        try:
            self._client = self._new_client()
        except ImportError as exc:
            raise LLMError("the Claude provider needs the official SDK: run 'uv pip install anthropic' "
                           "(and 'ant auth login' or set ANTHROPIC_API_KEY)") from exc
        self.timeout = timeout
        self.cancel: threading.Event | None = None  # set by the session; Stop sets it (P-4)
        self.model, self.effort, self.max_tokens, self.num_ctx = model, effort, max_tokens, num_ctx
        self.json_mode = False
        self.totals = {"prompt_tokens": 0, "gen_tokens": 0, "gen_ns": 0, "calls": 0}
        self._ids = _IdQueue()

    def _request(self, **request: Any) -> Any:
        """One streamed request on its own thread, so that Stop and the time limit end the wait at once. Ending it
        closes the connection, which tells the server to stop generating."""
        import time
        done, ended, box = threading.Event(), threading.Event(), {}
        client = self._client

        def work() -> None:
            try:
                with client.messages.stream(timeout=self.timeout, **request) as stream:
                    box["stream"] = stream
                    for _ in stream:
                        if ended.is_set():
                            return
                    box["message"] = stream.get_final_message()
            except BaseException as exc:   # handed to the caller below
                box["error"] = exc
            finally:
                done.set()

        threading.Thread(target=work, daemon=True, name="omni-claude").start()
        end = time.monotonic() + self.timeout
        while not done.wait(0.05):
            stopped = self.cancel is not None and self.cancel.is_set()
            if not stopped and time.monotonic() < end:
                continue
            ended.set()
            self._client = self._new_client()   # the old one is closed below; a retry needs a working one
            for sock in getattr(client, "sockets", []):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:   # already closed
                    pass
            for part in (box.get("stream"), client):
                try:
                    part.close()   # type: ignore[union-attr]
                except Exception:   # already closed, or not open yet
                    pass
            if stopped:
                raise LLMCancelled("stopped by the user")
            raise LLMTimeout(f"the model did not answer within {self.timeout}s")
        if "error" in box:
            raise self._explain(box["error"]) from None   # the SDK's error holds the whole request
        return box["message"]

    def _explain(self, exc: BaseException) -> LLMError:
        """What went wrong, without the request's content or the key."""
        name = type(exc).__name__
        if "Timeout" in name:
            return LLMTimeout(f"the model did not answer within {self.timeout}s")
        status = getattr(exc, "status_code", None)
        if status is None:
            return LLMError(f"cannot use the Claude API ({name}); check the connection and ANTHROPIC_API_KEY")
        body = getattr(exc, "body", None)
        error = body.get("error") if isinstance(body, dict) and isinstance(body.get("error"), dict) else {}
        text = _redact(str(error.get("message", "")), os.environ.get("ANTHROPIC_API_KEY", ""))[:200]
        return LLMError(f"Claude API error {status} {error.get('type', '')}: {text} (request {getattr(exc, 'request_id', '')})")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        import time
        system, msgs = to_anthropic(messages)
        start = time.perf_counter_ns()
        resp = self._request(model=self.model, max_tokens=self.max_tokens, system=system, messages=msgs,
                             tools=to_anthropic_tools(tools), output_config={"effort": self.effort})
        self.totals["gen_ns"] += time.perf_counter_ns() - start
        self.totals["prompt_tokens"] += int(getattr(resp.usage, "input_tokens", 0) or 0)
        self.totals["gen_tokens"] += int(getattr(resp.usage, "output_tokens", 0) or 0)
        self.totals["calls"] += 1
        if resp.stop_reason == "refusal":
            return ChatReply(content="The model declined this request.", raw="")
        blocks = [_block_dict(b) for b in resp.content]
        text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        calls = []
        for b in blocks:
            if b.get("type") == "tool_use":
                tc = ToolCall(b["name"], b.get("input") or {})
                tc.id = b["id"]  # type: ignore[attr-defined]
                calls.append(tc)
        # cut off: the last tool call may be half written, so none of them runs and the loop asks again
        truncated = resp.stop_reason in ("max_tokens", "model_context_window_exceeded", "schema_enforcement_failed")
        reply = ChatReply(content=text, tool_calls=[] if truncated else calls, raw=text, truncated=truncated,
                          usage={"prompt_tokens": int(getattr(resp.usage, "input_tokens", 0) or 0),
                                 "gen_tokens": int(getattr(resp.usage, "output_tokens", 0) or 0),
                                 "gen_ns": time.perf_counter_ns() - start})
        reply._blocks = blocks  # type: ignore[attr-defined]
        return reply

    def assistant_message(self, reply: ChatReply) -> dict[str, Any]:
        self._ids.pending = [getattr(c, "id", "") for c in reply.tool_calls]
        return {"role": "assistant", "content": reply.content, "_blocks": getattr(reply, "_blocks", None)}

    def tool_result_message(self, name: str, output: str) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": self._ids.pop(), "content": output}


# --------------------------------------------------------------------------------------- factory
def provider_list() -> list[dict[str, Any]]:
    """Presets for the Settings picker. Says whether the key variable is set; never returns the key."""
    return [{"name": n, "kind": p.kind, "base_url": p.base_url, "remote": p.remote, "key_env": p.key_env,
             "key_set": bool(p.key_env and os.environ.get(p.key_env))} for n, p in PRESETS.items()]


def list_provider_models(provider: str, base_url: str = "") -> list[str]:
    """Model names a provider reports (best effort; an empty list means 'type the name')."""
    refuse_remote(provider, base_url)
    p = PRESETS[provider]
    if p.kind == "anthropic":
        return []
    if p.kind == "ollama":
        return OllamaClient(model="x", base_url=base_url or None).list_models()
    key = os.environ.get(p.key_env, "") if p.key_env else ""
    if p.key_env and not key:
        raise LLMError(f"set the {p.key_env} environment variable to use '{provider}'")
    return OpenAICompatClient("x", base_url or p.base_url, key, timeout=15).list_models()


def make_client(provider: str, model: str, base_url: str = "", seed: int | None = None, temperature: float = 0.2,
                num_ctx: int = 8192, effort: str = "low", think: str = "default", num_predict: int = 4096,
                tool_mode: str = "auto") -> Any:
    """Build a client for a provider preset. Raises LLMError with a helpful message when a key is missing."""
    if provider not in PRESETS:
        raise LLMError(f"unknown provider '{provider}'. Choose one of: {', '.join(PRESETS)}")
    p = PRESETS[provider]
    if p.kind == "ollama":
        return OllamaClient(model=model, base_url=base_url or None, temperature=temperature, num_ctx=num_ctx, seed=seed,
                            think=think, num_predict=num_predict, tool_mode=tool_mode)
    if p.kind == "anthropic":
        return AnthropicClient(model=model or "claude-opus-5-5", effort=effort)
    key = os.environ.get(p.key_env, "") if p.key_env else ""
    if p.key_env and not key:
        raise LLMError(f"set the {p.key_env} environment variable to use '{provider}'")
    if not model:
        raise LLMError(f"give a model name for '{provider}'")
    return OpenAICompatClient(model, base_url or p.base_url, key, temperature=temperature, num_ctx=num_ctx, seed=seed,
                              max_tokens=num_predict)
