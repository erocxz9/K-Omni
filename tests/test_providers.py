"""Provider clients: OpenAI-compatible (local + remote) and Claude, tested offline with fakes."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.llm import LLMError
from agent.loop import Agent
from agent.providers import AnthropicClient, OpenAICompatClient, make_client, to_anthropic
from agent.tools import Toolbox


def _openai_server(script: list[dict], seen: list[dict]):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append({"body": body, "auth": self.headers.get("Authorization")})
            msg = script.pop(0)
            out = json.dumps({"choices": [{"message": msg}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_openai_compat_agent_round_trip(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    script = [
        {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "edit_file", "arguments": json.dumps({"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})}}]},
        {"content": "Changed x to 2."},
    ]
    seen: list[dict] = []
    srv = _openai_server(script, seen)
    try:
        client = OpenAICompatClient("m", f"http://127.0.0.1:{srv.server_port}/v1", api_key="sk-test")
        result = Agent(client, Toolbox(tmp_path), mode="auto").run("set x to 2")
    finally:
        srv.shutdown()
    assert result.status == "done" and (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    second = seen[1]["body"]["messages"]
    assert second[-2]["tool_calls"][0]["id"] == "c1"
    assert second[-1] == {"role": "tool", "tool_call_id": "c1", "content": second[-1]["content"]}
    assert seen[0]["auth"] == "Bearer sk-test"
    assert client.totals["gen_tokens"] == 10


def test_remote_preset_needs_key(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        make_client("gemini", "some-model")
    with pytest.raises(LLMError, match="unknown provider"):
        make_client("nope", "m")
    assert make_client("lmstudio", "local-model").base_url == "http://127.0.0.1:1234/v1"


def test_to_anthropic_merges_results_and_keeps_blocks() -> None:
    blocks = [{"type": "thinking", "thinking": "", "signature": "s"},
              {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "a"}},
              {"type": "tool_use", "id": "t2", "name": "grep", "input": {"pattern": "x"}}]
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "task"},
            {"role": "assistant", "content": "", "_blocks": blocks},
            {"role": "tool", "tool_call_id": "t1", "content": "file"}]
    system, out = to_anthropic(msgs)
    assert system == "sys"
    assert out[1]["content"] is blocks  # thinking block passed back unchanged
    results = out[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"] and results[1]["is_error"]


class _FakeSDK:
    def __init__(self, responses):
        self.responses, self.calls = responses, []
        self.messages = self

    def stream(self, **kw):
        self.calls.append(kw)
        response = self.responses.pop(0)

        class Stream:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def __iter__(self): return iter(())
            def get_final_message(self): return response
        return Stream()


def _resp(content, stop="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop, usage=SimpleNamespace(input_tokens=7, output_tokens=3))


def test_anthropic_client_agent_round_trip(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    sdk = _FakeSDK([
        _resp([{"type": "tool_use", "id": "tu1", "name": "edit_file",
                "input": {"path": "a.py", "old_text": "x = 1", "new_text": "x = 3"}}], "tool_use"),
        _resp([{"type": "text", "text": "Done."}]),
    ])
    client = AnthropicClient(model="claude-opus-5-5", sdk_client=sdk)
    result = Agent(client, Toolbox(tmp_path), mode="auto").run("set x to 3")
    assert result.status == "done" and (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 3\n"
    first, second = sdk.calls
    assert first["model"] == "claude-opus-5-5" and first["output_config"] == {"effort": "low"}
    assert "temperature" not in first and "thinking" not in first
    assert second["messages"][-1]["content"][0]["tool_use_id"] == "tu1"
    assert client.totals["prompt_tokens"] == 14


def test_anthropic_refusal_is_reported() -> None:
    client = AnthropicClient(sdk_client=_FakeSDK([_resp([], "refusal")]))
    assert client.chat([{"role": "user", "content": "x"}], []).content.startswith("The model declined")
