"""Ollama chat client (native tool calling with a strict-JSON fallback). Standard library only."""
import http.client
import io
import json
import os
import re
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODEL = "qwen3.5:4b"
DEFAULT_BASE = "http://127.0.0.1:11434"


class LLMError(Exception):
    pass


class ToolsUnsupported(LLMError):
    pass


class LLMCancelled(LLMError):
    """The user stopped the task while a model request was in flight (P-4)."""


def post_json(url: str, payload: dict[str, Any], timeout: float, cancel: threading.Event,
              headers: dict[str, str] | None = None) -> dict[str, Any]:
    """POST JSON and return the decoded reply. The request runs on a worker thread; when `cancel` is set the caller
    returns at once with LLMCancelled and the connection is closed, so the server sees the client go away and stops
    generating (on Windows a blocked read is not woken by closing its socket, hence the worker thread). HTTP errors
    are raised as urllib.error.HTTPError and network failures as OSError, like urllib, so callers handle them the
    same way."""
    parts = urllib.parse.urlsplit(url)
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname, parts.port, timeout=timeout)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    done = threading.Event()
    box: dict[str, Any] = {}

    def work() -> None:
        try:
            conn.request("POST", path, body=json.dumps(payload).encode("utf-8"),
                         headers={"Content-Type": "application/json", **(headers or {})})
            resp = conn.getresponse()
            box["reply"] = (resp.status, resp.reason, resp.headers, resp.read())
        except BaseException as exc:  # handed to the caller below
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=work, daemon=True).start()
    while not done.wait(0.05):
        if cancel.is_set():
            break
    if cancel.is_set():
        sock = conn.sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        conn.close()
        raise LLMCancelled("stopped by the user")
    conn.close()
    if "error" in box:
        raise box["error"]
    status, reason, resp_headers, data = box["reply"]
    if status >= 400:
        raise urllib.error.HTTPError(url, status, reason, resp_headers, io.BytesIO(data))
    return json.loads(data.decode("utf-8"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None   # urllib then raises the 3xx answer as an HTTPError


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def open_url(req: Any, timeout: float):
    """urlopen for model servers. A server on this computer is reached directly: no proxy sees the request, and it
    cannot redirect OMNI to another address."""
    url = req if isinstance(req, str) else req.full_url
    return _DIRECT.open(req, timeout=timeout) if is_local(url) else urllib.request.urlopen(req, timeout=timeout)


def direct_connection_ok(url: str) -> bool:
    """True when no proxy applies to url, so the cancellable direct connection (post_json) behaves like urllib.
    With a proxy configured, callers keep urllib, which honours it (Stop then takes effect after the request)."""
    if is_local(url):
        return True
    parts = urllib.parse.urlsplit(url)
    proxies = urllib.request.getproxies()
    if not proxies.get(parts.scheme):
        return True
    return bool(urllib.request.proxy_bypass(parts.hostname or ""))


class LLMTimeout(LLMError):
    """One request took too long; the agent may retry the step."""


class LLMBadOutput(LLMError):
    """The server could not parse the model's tool call (Ollama answers HTTP 500); the agent may retry the step."""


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
    truncated: bool = False  # the reply hit the per-step token cap


def http_url(url: str) -> str:
    """Only http(s) model servers: a file:// or other scheme in settings or the environment is refused."""
    url = (url or "").strip().rstrip("/")
    if not url.lower().startswith(("http://", "https://")):
        raise LLMError(f"model server address must start with http:// or https:// (got {url[:60]!r})")
    return url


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


def is_local(url: str) -> bool:
    """True only for an address on this computer: 127.x.x.x, ::1, or localhost when it resolves to those. Anything
    unclear is False."""
    import ipaddress
    try:
        host = (urllib.parse.urlsplit(url if "//" in url else f"//{url}").hostname or "").lower()
        hosts = [i[4][0] for i in socket.getaddrinfo(host, None)] if host == "localhost" else [host]
        return bool(hosts) and all(ipaddress.ip_address(h).is_loopback for h in hosts)
    except (ValueError, OSError):
        return False


def num_threads(base_url: str) -> int:
    """CPU threads for Ollama, 0 = let Ollama choose. OMNI_NUM_THREAD always wins (local or remote). Otherwise only a
    local Ollama gets half this machine's CPUs: measured on Kali (6 vCPU VM, 1.5B model) Ollama's own default gave
    3.3 tok/s, 3 threads 22.7, 2 threads 22.1, 4 threads 16.7. A remote server's CPUs are unknown here, so send none."""
    raw = os.environ.get("OMNI_NUM_THREAD", "").strip()
    if raw.isdigit():
        return int(raw)
    return max(1, (os.cpu_count() or 2) // 2) if is_local(base_url) else 0


class OllamaClient:
    def __init__(self, model: str | None = None, base_url: str | None = None, temperature: float = 0.2,
                 num_ctx: int = 4096, timeout: int = 600, tool_mode: str = "auto", seed: int | None = None,
                 think: str = "default", num_predict: int = 4096, keep_alive: str = "30m") -> None:
        self.seed = seed
        self.think, self.num_predict, self.keep_alive = think, num_predict, keep_alive  # PF-02, PF-03
        self.totals = {"prompt_tokens": 0, "gen_tokens": 0, "gen_ns": 0, "calls": 0}
        self.cancel: threading.Event | None = None  # set by the session; Stop sets it (P-4)
        self.model = resolve_model(model)
        self.base_url = http_url(base_url or os.environ.get("OLLAMA_API_BASE", DEFAULT_BASE))
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.timeout = timeout
        self.json_mode = tool_mode == "json"
        self.tool_mode = tool_mode

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(self.base_url + path, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            if self.cancel is not None and direct_connection_ok(self.base_url + path):  # stoppable request (P-4)
                return post_json(self.base_url + path, payload, self.timeout, self.cancel)
            with open_url(req, self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 400 and "think" in body.lower() and "think" in payload:
                payload.pop("think")  # model without a thinking switch: retry without it
                self.think = "default"
                return self._post(path, payload)
            if exc.code == 400 and "tool" in body.lower():
                raise ToolsUnsupported(body) from exc
            if exc.code == 404:
                raise LLMError(f"model '{self.model}' not found; run: ollama pull {self.model}") from exc
            if "more system memory" in body or "memory layout cannot be allocated" in body:
                raise LLMError("not enough free memory to load the model (" + body[:160] + "). Close other apps or "
                               "choose a smaller model, then try again") from exc
            if exc.code == 500 and ("XML syntax error" in body or "error parsing tool call" in body):
                raise LLMBadOutput(f"the model wrote a tool call Ollama could not parse: {body[:200]}") from exc
            raise LLMError(f"Ollama returned HTTP {exc.code}: {body[:300]}") from exc
        except TimeoutError as exc:  # raised while waiting for the answer; connect failures arrive as URLError
            raise LLMTimeout(f"the model did not answer within {self.timeout}s") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach Ollama at {self.base_url} ({exc}); is it running?") from exc

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False,
                                   "options": {"temperature": self.temperature, "num_ctx": self.num_ctx}}
        if self.seed is not None:
            payload["options"]["seed"] = self.seed
        if self.num_predict and self.num_predict > 0:
            payload["options"]["num_predict"] = self.num_predict  # one step can never run away until the timeout
        if self.keep_alive:
            payload["keep_alive"] = self.keep_alive  # keep the model loaded between agent steps
        threads = num_threads(self.base_url)
        if threads:
            payload["options"]["num_thread"] = threads
        if self.think in ("on", "low", "medium", "high"):
            payload["think"] = True if self.think == "on" else self.think
        elif self.think == "off":
            payload["think"] = False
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
        truncated = data.get("done_reason") == "length"
        if self.json_mode:
            parsed = parse_json_reply(content)
            if parsed:
                parsed.usage = usage
                return parsed
            return ChatReply(content=strip_think(content), raw=content, truncated=truncated, usage=usage)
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
                parsed.usage = usage
                return parsed
        return ChatReply(content=strip_think(content), tool_calls=calls, raw=content, truncated=truncated and not calls,
                         usage=usage)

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
            with open_url(req, 10) as resp:
                return [m.get("name", "") for m in json.loads(resp.read().decode("utf-8")).get("models", [])]
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"cannot reach Ollama at {self.base_url} ({exc}); is it running?") from exc
